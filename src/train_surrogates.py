"""Train and compare 4 Surrogate models (GPR/Kriging, XGBoost, RF, SVR) with Repeated 5-Fold CV,
train a Failure-Mode Classifier, and run SHAP interpretability analysis.
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import shap
from sklearn.compose import TransformedTargetRegressor
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_absolute_percentage_error,
    r2_score,
    root_mean_squared_error,
)
from sklearn.model_selection import KFold, RepeatedKFold, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.svm import SVR
from xgboost import XGBClassifier, XGBRegressor

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
DATA_CSV = ROOT / "data" / "doe_dataset.csv"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"
RES_DIR.mkdir(parents=True, exist_ok=True)
FIG_DIR.mkdir(parents=True, exist_ok=True)

FEATURES = ["Db", "alpha", "H0", "beta"]
FEATURE_LABELS = [r"$D_b$ (mm)", r"$\alpha = D_t/D_b$", r"$H_0$ (mm)", r"$\beta = t/R_o$"]
TARGETS = ["P_init_kN", "EA_J", "SEA_kJ_kg", "CFE"]
TARGET_LABELS = {
    "P_init_kN": r"$P_{\mathrm{init}}$ (kN)",
    "EA_J": r"EA (J)",
    "SEA_kJ_kg": r"SEA (kJ/kg)",
    "CFE": r"CFE (-)",
}

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.labelsize": 10,
    "figure.dpi": 300,
    "savefig.dpi": 300,
    "axes.grid": True,
    "grid.alpha": 0.25,
})


def make_regressors(random_state: int = 42) -> dict:
    gpr_kernel = (
        ConstantKernel(1.0, (1e-3, 1e3))
        * Matern(length_scale=np.ones(len(FEATURES)), length_scale_bounds=(1e-2, 1e2), nu=2.5)
        + WhiteKernel(noise_level=1e-4, noise_level_bounds=(1e-8, 1e0))
    )
    return {
        "GPR (Kriging)": Pipeline([
            ("scaler", StandardScaler()),
            ("model", GaussianProcessRegressor(
                kernel=gpr_kernel,
                normalize_y=True,
                n_restarts_optimizer=8,
                random_state=random_state,
            )),
        ]),
        "XGBoost": XGBRegressor(
            n_estimators=220,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.90,
            reg_lambda=1.0,
            random_state=random_state,
            n_jobs=4,
        ),
        "Random Forest": RandomForestRegressor(
            n_estimators=300,
            max_depth=12,
            min_samples_leaf=2,
            random_state=random_state,
            n_jobs=4,
        ),
        "SVR (RBF)": TransformedTargetRegressor(
            regressor=Pipeline([
                ("scaler", StandardScaler()),
                ("svr", SVR(kernel="rbf", C=40.0, epsilon=0.01, gamma="scale")),
            ]),
            transformer=StandardScaler(),
        ),
    }


def evaluate_regressors(df: pd.DataFrame):
    X = df[FEATURES].to_numpy(dtype=float)
    rkf = RepeatedKFold(n_splits=5, n_repeats=3, random_state=42)
    kf_oof = KFold(n_splits=5, shuffle=True, random_state=42)

    cv_rows = []
    oof_preds: dict[str, dict[str, np.ndarray]] = {t: {} for t in TARGETS}
    best_models: dict[str, tuple[str, object]] = {}
    all_fitted: dict[str, dict[str, object]] = {t: {} for t in TARGETS}

    for target in TARGETS:
        y = df[target].to_numpy(dtype=float)
        best_r2 = -np.inf
        best_name = ""

        for name in make_regressors().keys():
            r2s, rmses, maes, mapes = [], [], [], []
            for tr, te in rkf.split(X):
                mdl = make_regressors()[name]
                mdl.fit(X[tr], y[tr])
                yp = mdl.predict(X[te])
                r2s.append(r2_score(y[te], yp))
                rmses.append(root_mean_squared_error(y[te], yp))
                maes.append(mean_absolute_error(y[te], yp))
                mapes.append(100.0 * mean_absolute_percentage_error(y[te], yp))

            # Single 5-fold OOF predictions for parity plots
            oof = np.zeros_like(y)
            for tr, te in kf_oof.split(X):
                mdl = make_regressors()[name]
                mdl.fit(X[tr], y[tr])
                oof[te] = mdl.predict(X[te])
            oof_preds[target][name] = oof

            # Fit final model on full dataset
            final_mdl = make_regressors()[name]
            final_mdl.fit(X, y)
            all_fitted[target][name] = final_mdl

            mean_r2 = float(np.mean(r2s))
            cv_rows.append({
                "Target": target,
                "Model": name,
                "R2_mean": round(mean_r2, 4),
                "R2_std": round(float(np.std(r2s)), 4),
                "RMSE_mean": round(float(np.mean(rmses)), 4),
                "MAE_mean": round(float(np.mean(maes)), 4),
                "MAPE_pct": round(float(np.mean(mapes)), 2),
            })
            if mean_r2 > best_r2:
                best_r2 = mean_r2
                best_name = name

        best_models[target] = (best_name, all_fitted[target][best_name])
        print(f"Target {target:10s} -> Best CV model: {best_name:14s} (R2={best_r2:.4f})")

    cv_df = pd.DataFrame(cv_rows)
    return cv_df, oof_preds, best_models, all_fitted


def evaluate_classifier(df: pd.DataFrame):
    X = df[FEATURES].to_numpy(dtype=float)
    le = LabelEncoder()
    y = le.fit_transform(df["failure_mode"].astype(str))
    classes = list(le.classes_)

    if len(classes) < 2:
        print(f"Only 1 failure mode present ({classes}); skipping classifier CV.")
        return None, None, None, None

    min_count = int(np.min(np.bincount(y)))
    n_splits = min(5, max(2, min_count))
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)

    clf_candidates = {
        "XGBoost": lambda: XGBClassifier(
            n_estimators=150, max_depth=4, learning_rate=0.05,
            subsample=0.85, eval_metric="mlogloss", random_state=42, n_jobs=4,
        ),
        "Random Forest": lambda: RandomForestClassifier(
            n_estimators=300, max_depth=10, random_state=42, n_jobs=4,
        ),
    }

    best_f1 = -1.0
    best_info = {}
    for name, fn in clf_candidates.items():
        oof = np.zeros_like(y)
        for tr, te in skf.split(X, y):
            m = fn()
            m.fit(X[tr], y[tr])
            oof[te] = m.predict(X[te])
        acc = float(accuracy_score(y, oof))
        f1 = float(f1_score(y, oof, average="macro"))
        cm = confusion_matrix(y, oof)
        print(f"Failure-Mode Classifier [{name:13s}]: Acc={acc:.3f}, F1-macro={f1:.3f}")
        if f1 > best_f1:
            best_f1 = f1
            final_clf = fn()
            final_clf.fit(X, y)
            best_info = {
                "model_name": name,
                "accuracy": round(acc, 4),
                "f1_macro": round(f1, 4),
                "classes": classes,
                "confusion_matrix": cm.tolist(),
                "classifier": final_clf,
                "label_encoder": le,
            }
    return best_info


def plot_doe_overview(df: pd.DataFrame):
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.6))

    # Left: Slenderness H0/Db vs Taper alpha colored by failure mode
    df = df.copy()
    df["slenderness"] = df["H0"] / df["Db"]
    palette = {
        "Axial_Barreling": "#1f77b4",
        "Local_Taper_Collapse": "#2ca02c",
        "Global_Buckling": "#d62728",
    }
    for mode, grp in df.groupby("failure_mode"):
        axes[0].scatter(
            grp["slenderness"], grp["alpha"],
            s=30 + 60 * grp["beta"],
            alpha=0.85, edgecolors="k", linewidths=0.5,
            color=palette.get(mode, "#7f7f7f"),
            label=f"{mode.replace('_', ' ')} (n={len(grp)})",
        )
    axes[0].set_xlabel(r"Slenderness Ratio $H_0 / D_b$ (-)")
    axes[0].set_ylabel(r"Taper Ratio $\alpha = D_t / D_b$ (-)")
    axes[0].set_title("(a) Deformation & Failure Mode Map (marker size $\propto \\beta$)")
    axes[0].legend(frameon=True, fontsize=8.5, loc="best")

    # Right: SEA vs CFE across DoE colored by P_init
    sc = axes[1].scatter(
        df["CFE"], df["SEA_kJ_kg"], c=df["P_init_kN"],
        cmap="viridis", s=55, edgecolors="k", linewidths=0.4, alpha=0.9,
    )
    cbar = fig.colorbar(sc, ax=axes[1])
    cbar.set_label(r"$P_{\mathrm{init}}$ (kN)")
    axes[1].set_xlabel("Crush Force Efficiency, CFE (-)")
    axes[1].set_ylabel("Specific Energy Absorption, SEA (kJ/kg)")
    axes[1].set_title(f"(b) DoE Performance Landscape (N = {len(df)} FEA runs)")

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig1_doe_overview.png", bbox_inches="tight")
    plt.close(fig)


def plot_surrogate_comparison(df: pd.DataFrame, cv_df: pd.DataFrame, oof_preds: dict, best_models: dict):
    fig, axes = plt.subplots(2, 4, figsize=(15.0, 7.6))

    # Top row: CV R2 bar comparison for each target
    model_order = ["GPR (Kriging)", "XGBoost", "Random Forest", "SVR (RBF)"]
    colors = ["#1b9e77", "#d95f02", "#7570b3", "#e7298a"]

    for idx, target in enumerate(TARGETS):
        ax = axes[0, idx]
        sub = cv_df[cv_df["Target"] == target].set_index("Model").loc[model_order]
        bars = ax.bar(range(len(model_order)), sub["R2_mean"], yerr=sub["R2_std"],
                      color=colors, alpha=0.88, capsize=3, edgecolor="k", linewidth=0.5)
        ax.set_xticks(range(len(model_order)))
        ax.set_xticklabels(["GPR", "XGB", "RF", "SVR"], fontsize=8.5)
        ax.set_ylim(max(0.0, float(sub["R2_mean"].min()) - 0.12), 1.03)
        ax.set_title(TARGET_LABELS[target])
        if idx == 0:
            ax.set_ylabel("5-Fold CV $R^2$")
        for b, val in zip(bars, sub["R2_mean"]):
            ax.text(b.get_x() + b.get_width() / 2.0, val + 0.012, f"{val:.3f}",
                    ha="center", va="bottom", fontsize=8, fontweight="bold")

    # Bottom row: Out-of-fold Parity plots for the winning model
    for idx, target in enumerate(TARGETS):
        ax = axes[1, idx]
        y_true = df[target].to_numpy(dtype=float)
        best_name = best_models[target][0]
        y_pred = oof_preds[target][best_name]
        r2 = r2_score(y_true, y_pred)
        mape = 100.0 * mean_absolute_percentage_error(y_true, y_pred)

        lo = min(y_true.min(), y_pred.min())
        hi = max(y_true.max(), y_pred.max())
        pad = 0.05 * (hi - lo)
        ax.plot([lo - pad, hi + pad], [lo - pad, hi + pad], "k--", lw=1.0, alpha=0.7)
        ax.scatter(y_true, y_pred, s=28, alpha=0.8, color="#1f77b4", edgecolors="k", linewidths=0.35)
        ax.set_xlim(lo - pad, hi + pad)
        ax.set_ylim(lo - pad, hi + pad)
        ax.set_xlabel(f"FEA {TARGET_LABELS[target]}")
        if idx == 0:
            ax.set_ylabel("CV Predicted")
        ax.set_title(f"Best: {best_name}\n$R^2={r2:.3f}$, MAPE={mape:.1f}%", fontsize=9.5)

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig2_surrogate_comparison.png", bbox_inches="tight")
    plt.close(fig)


def plot_shap_analysis(df: pd.DataFrame, all_fitted: dict):
    X_df = df[FEATURES].copy()
    X_df.columns = FEATURE_LABELS

    fig, axes = plt.subplots(2, 2, figsize=(12.5, 8.8))
    shap_importance = {}

    for idx, target in enumerate(TARGETS):
        ax = axes[idx // 2, idx % 2]
        xgb_mdl = all_fitted[target]["XGBoost"]
        explainer = shap.TreeExplainer(xgb_mdl)
        sv = explainer.shap_values(df[FEATURES].to_numpy(dtype=float))

        mean_abs = np.mean(np.abs(sv), axis=0)
        shap_importance[target] = {f: round(float(v), 4) for f, v in zip(FEATURES, mean_abs)}

        # Custom clean beeswarm-style strip plot on subplot axis
        order = np.argsort(mean_abs)
        for pos, f_idx in enumerate(order):
            vals = sv[:, f_idx]
            fvals = df[FEATURES[f_idx]].to_numpy(dtype=float)
            fnorm = (fvals - fvals.min()) / max(fvals.max() - fvals.min(), 1e-9)
            jitter = np.random.default_rng(42 + f_idx).normal(0, 0.09, size=len(vals))
            sc = ax.scatter(vals, pos + jitter, c=fnorm, cmap="coolwarm", s=22, alpha=0.85, edgecolors="none")
        ax.axvline(0.0, color="k", lw=0.8, ls="--")
        ax.set_yticks(range(len(FEATURES)))
        ax.set_yticklabels([FEATURE_LABELS[i] for i in order])
        ax.set_xlabel(f"SHAP value (impact on {TARGET_LABELS[target]})")
        ax.set_title(f"({chr(97 + idx)}) {TARGET_LABELS[target]}")
        cbar = fig.colorbar(sc, ax=ax, pad=0.02, aspect=25)
        cbar.set_ticks([0.0, 1.0])
        cbar.set_ticklabels(["Low", "High"])

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig3_shap_analysis.png", bbox_inches="tight")
    plt.close(fig)
    return shap_importance


def plot_failure_mode_cm(clf_info: dict):
    if not clf_info:
        return
    cm = np.asarray(clf_info["confusion_matrix"])
    labels = [c.replace("_", "\n") for c in clf_info["classes"]]
    fig, ax = plt.subplots(figsize=(5.6, 4.6))
    sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", xticklabels=labels, yticklabels=labels, ax=ax, cbar=False)
    ax.set_xlabel("Predicted Failure Mode")
    ax.set_ylabel("True FEA Failure Mode")
    ax.set_title(
        f"Failure-Mode Classifier ({clf_info['model_name']})\n"
        f"CV Acc = {clf_info['accuracy']*100:.1f}%, Macro-F1 = {clf_info['f1_macro']:.3f}"
    )
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig4_failure_mode_cm.png", bbox_inches="tight")
    plt.close(fig)


def main():
    df_raw = pd.read_csv(DATA_CSV)
    # Quality gate: >=98% stroke completed and stabilization energy < 10%
    df = df_raw[(df_raw["completion_ratio"] >= 0.98) & (df_raw["ALLSD_pct"] <= 10.0)].copy().reset_index(drop=True)
    print(f"Loaded {len(df_raw)} DoE rows -> {len(df)} passed quality gates (comp>=0.98, ALLSD<=10%).")
    print("Failure mode counts:\n", df["failure_mode"].value_counts().to_string())

    cv_df, oof_preds, best_models, all_fitted = evaluate_regressors(df)
    cv_df.to_csv(RES_DIR / "cv_metrics.csv", index=False)
    print("\n=== Cross-Validation Summary ===")
    print(cv_df.to_string(index=False))

    clf_info = evaluate_classifier(df)

    plot_doe_overview(df)
    plot_surrogate_comparison(df, cv_df, oof_preds, best_models)
    shap_imp = plot_shap_analysis(df, all_fitted)
    plot_failure_mode_cm(clf_info)

    # Save trained models for NSGA-II
    bundle = {
        "features": FEATURES,
        "targets": TARGETS,
        "best_models": best_models,
        "all_fitted": all_fitted,
        "classifier_info": clf_info,
    }
    joblib.dump(bundle, RES_DIR / "models.joblib")

    summary = {
        "n_total": int(len(df_raw)),
        "n_valid": int(len(df)),
        "failure_mode_counts": df["failure_mode"].value_counts().to_dict(),
        "best_regressors": {t: best_models[t][0] for t in TARGETS},
        "shap_mean_abs": shap_imp,
        "classifier": {
            k: v for k, v in (clf_info or {}).items()
            if k not in ("classifier", "label_encoder")
        },
    }
    (RES_DIR / "surrogate_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nSaved models -> {RES_DIR / 'models.joblib'} and figures -> {FIG_DIR}")


if __name__ == "__main__":
    main()
