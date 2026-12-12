"""Reviewer-Grade ML & Optimization Upgrade (Zero Leakage, Physics-Informed, Equal-Mass):
1. Re-extracts robust P_init (first local peak or fixed yield-knee strain eps=0.06) and
   NON-CIRCULAR failure modes (zero dependence on input alpha) from saved F-u curves.
2. Evaluates Direct GPR vs. Physics-Informed GPR (SEA = EA_GPR / m_exact,
   CFE = (EA_GPR / stroke) / P_peak_GPR) on the strictly independent 20-point hold-out test set.
3. Computes honest, leakage-free Active-Learning comparison (N=90 vs N=98) on the fixed
   20-point hold-out test set + 95% GPR Prediction Interval Coverage.
4. Computes Global Sobol Sensitivity Indices (S1, ST) AND KernelSHAP directly on the winning
   GPR surrogate (replacing XGBoost SHAP).
5. Runs Uncertainty-Aware Equal-Mass NSGA-II (mu + 2*sigma constraints, mass <= 2.85 g)
   and verifies 3 optima directly in Abaqus/Standard with 95% GPR prediction intervals.
"""
from __future__ import annotations

import json
import subprocess
import sys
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
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.core.problem import Problem
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PM
from pymoo.optimize import minimize
from pymoo.termination import get_termination
from scipy.stats import qmc
from sklearn.ensemble import RandomForestClassifier
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_percentage_error,
    r2_score,
    root_mean_squared_error,
)
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, StandardScaler

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import make_meta, run_batch
from inp_builder import DENS, NOMINAL_STRAIN
from mesher import analytical_volume_mm3

DATA_DIR = ROOT / "data"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"
VER_EQM_DIR = ROOT / "runs" / "verify_eqm"
VER_EQM_DIR.mkdir(parents=True, exist_ok=True)

FEATURES = ["Db", "alpha", "H0", "beta"]
FEATURE_LABELS = [r"$D_b$ (mm)", r"$\alpha = D_t/D_b$", r"$H_0$ (mm)", r"$\beta = t/R_o$"]
XL = np.array([10.0, 0.50, 16.0, 0.35], dtype=float)
XU = np.array([16.0, 1.00, 40.0, 1.00], dtype=float)

V11_MASS_G = 2.84504
P_INIT_MAX_KN = 6.00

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


def compute_robust_metrics(rec: dict) -> dict:
    """Compute robust P_init and strictly NON-CIRCULAR failure mode from saved F-u curve."""
    u = np.asarray(rec["curve_u_mm"], dtype=float)
    f = np.asarray(rec["curve_f_kN"], dtype=float)
    H0 = float(rec["H0"])
    Db = float(rec["Db"])
    eps = u / max(H0, 1e-6)

    # 1. Robust P_init: first local maximum in eps in [0.015, 0.14], else force at eps = 0.06
    p_init = None
    u_init = None
    for i in range(1, len(f) - 1):
        if 0.015 <= eps[i] <= 0.14 and f[i] >= f[i - 1] and f[i] > f[i + 1]:
            p_init = float(f[i])
            u_init = float(u[i])
            break
    if p_init is None:
        p_init = float(np.interp(0.06, eps, f))
        u_init = 0.06 * H0

    p_end = float(f[-1])
    p_peak = float(np.max(f))
    post_mask = eps >= max(u_init / H0, 0.08)
    p_min_post = float(np.min(f[post_mask])) if np.any(post_mask) else p_init

    sway_ratio = float(rec["max_sway_x_mm"]) / max(Db, 1e-6)
    drop_ratio = p_min_post / max(p_init, 1e-6)
    end_ratio = p_end / max(p_init, 1e-6)

    # Strictly NON-CIRCULAR failure mode (ZERO dependence on input alpha!)
    if sway_ratio >= 0.30 or (drop_ratio < 0.72 and sway_ratio >= 0.18):
        mode = "Global_Buckling"
    elif end_ratio >= 1.15:
        mode = "Progressive_Hardening"
    else:
        mode = "Axial_Barreling"

    out = {k: v for k, v in rec.items() if not k.startswith("curve_")}
    out["P_init_kN"] = round(p_init, 4)
    out["P_peak_kN"] = round(p_peak, 4)
    out["sway_ratio"] = round(sway_ratio, 5)
    out["failure_mode"] = mode
    return out


def load_clean_records(json_path: Path) -> pd.DataFrame:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    rows = [compute_robust_metrics(r) for r in raw.values() if r.get("status") == "OK"]
    return pd.DataFrame(rows)


def fit_gpr(X: np.ndarray, y: np.ndarray, seed: int = 42) -> Pipeline:
    kernel = (
        ConstantKernel(1.0, (1e-3, 1e3))
        * Matern(length_scale=np.ones(X.shape[1]), length_scale_bounds=(1e-2, 1e2), nu=2.5)
        + WhiteKernel(noise_level=1e-4, noise_level_bounds=(1e-8, 1e0))
    )
    pipe = Pipeline([
        ("scaler", StandardScaler()),
        ("gpr", GaussianProcessRegressor(
            kernel=kernel, normalize_y=True, n_restarts_optimizer=8, random_state=seed
        )),
    ])
    pipe.fit(X, y)
    return pipe


def gpr_pred_with_std(pipe: Pipeline, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    Xs = pipe.named_steps["scaler"].transform(X)
    return pipe.named_steps["gpr"].predict(Xs, return_std=True)


def exact_mass_g_vec(X: np.ndarray) -> np.ndarray:
    return np.array([
        analytical_volume_mm3(float(r[0]), float(r[1]), float(r[2]), float(r[3])) * DENS * 1e6
        for r in X
    ])


def predict_physics_informed(models: dict, X: np.ndarray) -> dict:
    """Physics-informed predictions + propagated uncertainties."""
    ea_mu, ea_sd = gpr_pred_with_std(models["EA_J"], X)
    pk_mu, pk_sd = gpr_pred_with_std(models["P_peak_kN"], X)
    pi_mu, pi_sd = gpr_pred_with_std(models["P_init_kN"], X)
    sw_mu, sw_sd = gpr_pred_with_std(models["sway_ratio"], X)

    mass = exact_mass_g_vec(X)
    stroke = NOMINAL_STRAIN * X[:, 2]

    sea_mu = ea_mu / mass
    sea_sd = ea_sd / mass

    pmean_mu = ea_mu / stroke
    pmean_sd = ea_sd / stroke
    cfe_mu = pmean_mu / np.maximum(pk_mu, 1e-6)
    # First-order error propagation for ratio CFE = P_mean / P_peak
    cfe_sd = np.abs(cfe_mu) * np.hypot(pmean_sd / np.maximum(pmean_mu, 1e-6), pk_sd / np.maximum(pk_mu, 1e-6))

    return {
        "P_init_kN": (pi_mu, pi_sd),
        "EA_J": (ea_mu, ea_sd),
        "SEA_kJ_kg": (sea_mu, sea_sd),
        "CFE": (cfe_mu, cfe_sd),
        "sway_ratio": (sw_mu, sw_sd),
    }


def compute_sobol_indices(pred_fn, n_base: int = 4096, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Saltelli / Jansen estimators for First-Order (S1) and Total-Effect (ST) Sobol indices."""
    d = 4
    sampler = qmc.Sobol(d=2 * d, scramble=True, seed=seed)
    AB = sampler.random(n=n_base)
    A = qmc.scale(AB[:, :d], XL, XU)
    B = qmc.scale(AB[:, d:], XL, XU)

    fA = pred_fn(A)
    fB = pred_fn(B)
    var_y = float(np.var(np.concatenate([fA, fB])))

    S1 = np.zeros(d)
    ST = np.zeros(d)
    for i in range(d):
        ABi = A.copy()
        ABi[:, i] = B[:, i]
        fABi = pred_fn(ABi)
        # Saltelli S1 and Jansen ST
        S1[i] = float(np.mean(fB * (fABi - fA)) / max(var_y, 1e-12))
        ST[i] = float(0.5 * np.mean((fA - fABi) ** 2) / max(var_y, 1e-12))
    return np.clip(S1, 0.0, 1.0), np.clip(ST, 0.0, 1.0)


class EqualMassRobustPinProblem(Problem):
    """Fair Equal-Mass & Uncertainty-Aware NSGA-II (mu + 2*sigma constraints):
      Maximize SEA_PI and CFE_PI
      Subject to:
        1) mu(P_init) + 2*sigma(P_init) <= 6.00 kN
        2) mu(sway_ratio) + 2*sigma(sway_ratio) <= 0.12
        3) H0 / Db <= 2.15
        4) exact_mass(x) <= V11_MASS_G (2.845 g)  [strict equal-mass comparison!]
    """
    def __init__(self, models: dict, max_mass_g: float = V11_MASS_G):
        # Fair height range [16, 24] mm around V11 H0=20 mm
        xl_eq = np.array([10.0, 0.50, 16.0, 0.35], dtype=float)
        xu_eq = np.array([16.0, 1.00, 24.0, 1.00], dtype=float)
        super().__init__(n_var=4, n_obj=2, n_ieq_constr=4, xl=xl_eq, xu=xu_eq)
        self.models = models
        self.max_mass_g = max_mass_g

    def _evaluate(self, X, out, *args, **kwargs):
        p = predict_physics_informed(self.models, X)
        sea_mu, _ = p["SEA_kJ_kg"]
        cfe_mu, _ = p["CFE"]
        pi_mu, pi_sd = p["P_init_kN"]
        sw_mu, sw_sd = p["sway_ratio"]
        mass = exact_mass_g_vec(X)
        slend = X[:, 2] / X[:, 0]

        out["F"] = np.column_stack([-sea_mu, -cfe_mu])
        out["G"] = np.column_stack([
            (pi_mu + 2.0 * pi_sd) - P_INIT_MAX_KN,
            (sw_mu + 2.0 * sw_sd) - 0.12,
            slend - 2.15,
            mass - self.max_mass_g,
        ])


def main():
    df_90 = load_clean_records(DATA_DIR / "doe_metrics.json")
    df_inf = load_clean_records(ROOT / "runs" / "infill" / "infill_metrics.json")
    df_test = load_clean_records(DATA_DIR / "holdout_test_metrics.json")
    df_98 = pd.concat([df_90, df_inf], ignore_index=True)  # Zero leakage: NO Pareto verify points!

    print(f"Datasets (clean non-circular labels & robust P_init): N_init={len(df_90)}, N_AL={len(df_98)}, N_holdout={len(df_test)}")
    print("Non-circular failure mode counts (N=98):\n", df_98["failure_mode"].value_counts().to_string())

    X90, X98, Xte = df_90[FEATURES].to_numpy(float), df_98[FEATURES].to_numpy(float), df_test[FEATURES].to_numpy(float)

    # Fit Direct & Physics-Informed GPR suites on N=90 and N=98 (zero leakage!)
    def fit_suite(X_tr, df_tr):
        return {
            t: fit_gpr(X_tr, df_tr[t].to_numpy(float))
            for t in ("P_init_kN", "EA_J", "P_peak_kN", "SEA_kJ_kg", "CFE", "sway_ratio")
        }

    m90 = fit_suite(X90, df_90)
    m98 = fit_suite(X98, df_98)

    # Evaluate on FIXED 20-point Independent Hold-Out Test Set!
    eval_rows = []
    for tag, mdl in [("Initial_N90", m90), ("AL_NoLeak_N98", m98)]:
        pi_preds = predict_physics_informed(mdl, Xte)
        for t in ("P_init_kN", "EA_J", "SEA_kJ_kg", "CFE"):
            yt = df_test[t].to_numpy(float)
            # Direct GPR
            yd, sd_d = gpr_pred_with_std(mdl[t], Xte)
            cov_d = float(np.mean(np.abs(yt - yd) <= 1.96 * sd_d) * 100.0)
            eval_rows.append({
                "Dataset": tag, "Formulation": "Direct GPR", "Target": t,
                "Test_R2": round(float(r2_score(yt, yd)), 4),
                "Test_RMSE": round(float(root_mean_squared_error(yt, yd)), 4),
                "Test_MAPE_pct": round(float(100.0 * mean_absolute_percentage_error(yt, yd)), 2),
                "PI95_Coverage_pct": round(cov_d, 1),
            })
            # Physics-Informed GPR for SEA & CFE
            if t in ("SEA_kJ_kg", "CFE"):
                yp, sd_p = pi_preds[t]
                cov_p = float(np.mean(np.abs(yt - yp) <= 1.96 * sd_p) * 100.0)
                eval_rows.append({
                    "Dataset": tag, "Formulation": "Physics-Informed GPR", "Target": t,
                    "Test_R2": round(float(r2_score(yt, yp)), 4),
                    "Test_RMSE": round(float(root_mean_squared_error(yt, yp)), 4),
                    "Test_MAPE_pct": round(float(100.0 * mean_absolute_percentage_error(yt, yp)), 2),
                    "PI95_Coverage_pct": round(cov_p, 1),
                })
    eval_df = pd.DataFrame(eval_rows)
    eval_df.to_csv(RES_DIR / "holdout_test_evaluation.csv", index=False)
    print("\n=== Strictly Independent 20-Point Hold-Out Test Set Evaluation (Zero Leakage) ===")
    print(eval_df.to_string(index=False))

    # --- Non-Circular Failure-Mode Classifier (5-Fold Stratified CV on N=98 + Hold-Out Test) ---
    le = LabelEncoder()
    y_cls_98 = le.fit_transform(df_98["failure_mode"].astype(str))
    y_cls_te = le.transform(df_test["failure_mode"].astype(str))
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    oof_cls = np.zeros_like(y_cls_98)
    for tr, te in skf.split(X98, y_cls_98):
        c = RandomForestClassifier(n_estimators=300, max_depth=10, random_state=42)
        c.fit(X98[tr], y_cls_98[tr])
        oof_cls[te] = c.predict(X98[te])
    clf_final = RandomForestClassifier(n_estimators=300, max_depth=10, random_state=42).fit(X98, y_cls_98)
    te_pred_cls = clf_final.predict(Xte)
    cv_acc = float(accuracy_score(y_cls_98, oof_cls))
    cv_f1 = float(f1_score(y_cls_98, oof_cls, average="macro"))
    te_acc = float(accuracy_score(y_cls_te, te_pred_cls))
    te_f1 = float(f1_score(y_cls_te, te_pred_cls, average="macro"))
    print(f"\nNon-Circular Failure-Mode Classifier (RF): CV Acc={cv_acc:.3f} (F1={cv_f1:.3f}) | Hold-Out Acc={te_acc:.3f} (F1={te_f1:.3f})")

    # Update fig4_failure_mode_cm.png with Non-Circular Labels
    cm = confusion_matrix(y_cls_98, oof_cls)
    fig, ax = plt.subplots(figsize=(5.8, 4.7))
    labels = [c.replace("_", "\n") for c in le.classes_]
    sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", xticklabels=labels, yticklabels=labels, ax=ax, cbar=False)
    ax.set_xlabel("Predicted Mode")
    ax.set_ylabel("True FEA Mode (Non-Circular)")
    ax.set_title(
        f"Non-Circular Failure-Mode Classifier (RF)\n"
        f"CV Acc={cv_acc*100:.1f}% (F1={cv_f1:.3f}) | Hold-Out Acc={te_acc*100:.1f}%"
    )
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig4_failure_mode_cm.png", bbox_inches="tight")
    plt.close(fig)

    # --- Global Sobol Sensitivity (S1, ST) + KernelSHAP directly on Winning GPR (N=98) ---
    sobol_fns = {
        "P_init_kN": lambda X: gpr_pred_with_std(m98["P_init_kN"], X)[0],
        "EA_J":      lambda X: gpr_pred_with_std(m98["EA_J"], X)[0],
        "SEA_kJ_kg": lambda X: predict_physics_informed(m98, X)["SEA_kJ_kg"][0],
        "CFE":       lambda X: predict_physics_informed(m98, X)["CFE"][0],
    }
    sobol_rows = []
    sobol_dict = {}
    for t, fn in sobol_fns.items():
        s1, st = compute_sobol_indices(fn, n_base=2048, seed=42)
        sobol_dict[t] = (s1, st)
        for f, v1, vt in zip(FEATURES, s1, st):
            sobol_rows.append({"Target": t, "Feature": f, "S1": round(float(v1), 4), "ST": round(float(vt), 4)})
    pd.DataFrame(sobol_rows).to_csv(RES_DIR / "sobol_gpr_indices.csv", index=False)
    print("\n=== Global Sobol Sensitivity Indices on Winning Physics-Informed GPR ===")
    print(pd.DataFrame(sobol_rows).to_string(index=False))

    # Plot Updated fig3_shap_analysis.png: GPR KernelSHAP Beeswarm (top) + GPR Sobol S1/ST (bottom)
    bg = shap.kmeans(X98, 25)
    fig, axes = plt.subplots(2, 4, figsize=(15.5, 7.8))
    t_labels = {
        "P_init_kN": r"$P_{\mathrm{init}}$ (kN)",
        "EA_J": r"EA (J)",
        "SEA_kJ_kg": r"SEA$_{\mathrm{PI}}$ (kJ/kg)",
        "CFE": r"CFE$_{\mathrm{PI}}$ (-)",
    }
    for idx, t in enumerate(("P_init_kN", "EA_J", "SEA_kJ_kg", "CFE")):
        fn = sobol_fns[t]
        explainer = shap.KernelExplainer(fn, bg)
        sv = explainer.shap_values(X98, nsamples=120, silent=True)
        mean_abs = np.mean(np.abs(sv), axis=0)
        order = np.argsort(mean_abs)

        ax_top = axes[0, idx]
        for pos, fi in enumerate(order):
            vals = sv[:, fi]
            fv = X98[:, fi]
            fnorm = (fv - fv.min()) / max(fv.max() - fv.min(), 1e-9)
            jitter = np.random.default_rng(42 + fi).normal(0, 0.09, size=len(vals))
            sc = ax_top.scatter(vals, pos + jitter, c=fnorm, cmap="coolwarm", s=16, alpha=0.85, edgecolors="none")
        ax_top.axvline(0.0, color="k", lw=0.8, ls="--")
        ax_top.set_yticks(range(4))
        ax_top.set_yticklabels([FEATURE_LABELS[i] for i in order], fontsize=8.5)
        ax_top.set_xlabel("GPR KernelSHAP")
        ax_top.set_title(f"({chr(97+idx)}) {t_labels[t]}")

        # Bottom row: Sobol S1 and ST
        ax_bot = axes[1, idx]
        s1, st = sobol_dict[t]
        y_pos = np.arange(4)
        w = 0.35
        ax_bot.barh(y_pos - w / 2, s1[order], height=w, color="#2171b5", edgecolor="k", lw=0.4, label="First-Order $S_1$")
        ax_bot.barh(y_pos + w / 2, st[order], height=w, color="#6baed6", edgecolor="k", lw=0.4, label="Total-Effect $S_T$")
        ax_bot.set_yticks(y_pos)
        ax_bot.set_yticklabels([FEATURE_LABELS[i] for i in order], fontsize=8.5)
        ax_bot.set_xlim(0.0, 1.05)
        ax_bot.set_xlabel("Sobol Index")
        if idx == 3:
            ax_bot.legend(frameon=True, fontsize=7.5, loc="lower right")
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig3_shap_analysis.png", bbox_inches="tight")
    plt.close(fig)

    # --- Plot Honest Leakage-Free Hold-Out Test Comparison (fig7_active_learning_gain.png) ---
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.7))
    targets_plot = ["P_init_kN", "EA_J", "SEA_kJ_kg", "CFE"]
    x = np.arange(len(targets_plot))
    w = 0.25

    def get_metric(ds, form, col):
        out = []
        for t in targets_plot:
            f_use = form if (t in ("SEA_kJ_kg", "CFE") or form == "Direct GPR") else "Direct GPR"
            v = eval_df[(eval_df["Dataset"] == ds) & (eval_df["Formulation"] == f_use) & (eval_df["Target"] == t)][col].iloc[0]
            out.append(float(v))
        return out

    r2_90_d = get_metric("Initial_N90", "Direct GPR", "Test_R2")
    r2_98_d = get_metric("AL_NoLeak_N98", "Direct GPR", "Test_R2")
    r2_98_p = get_metric("AL_NoLeak_N98", "Physics-Informed GPR", "Test_R2")

    b1 = axes[0].bar(x - w, r2_90_d, width=w, color="#bdd7e7", edgecolor="k", lw=0.45, label="Direct GPR (N=90)")
    b2 = axes[0].bar(x,     r2_98_d, width=w, color="#6baed6", edgecolor="k", lw=0.45, label="Direct GPR (N=98 AL)")
    b3 = axes[0].bar(x + w, r2_98_p, width=w, color="#08519c", edgecolor="k", lw=0.45, label="Physics-Informed GPR (N=98 AL)")
    for bars in (b1, b2, b3):
        for b in bars:
            v = b.get_height()
            axes[0].text(b.get_x() + b.get_width() / 2, v + 0.012, f"{v:.2f}", ha="center", va="bottom", fontsize=7.2)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels([r"$P_{\mathrm{init}}$", "EA", "SEA", "CFE"])
    axes[0].set_ylim(0.50, 1.12)
    axes[0].set_ylabel("Independent Hold-Out Test $R^2$ (N = 20)")
    axes[0].set_title("(a) Hold-Out $R^2$: Direct vs. Physics-Informed GPR")
    axes[0].legend(frameon=True, fontsize=7.8, loc="lower left")

    mp_90_d = get_metric("Initial_N90", "Direct GPR", "Test_MAPE_pct")
    mp_98_d = get_metric("AL_NoLeak_N98", "Direct GPR", "Test_MAPE_pct")
    mp_98_p = get_metric("AL_NoLeak_N98", "Physics-Informed GPR", "Test_MAPE_pct")

    b4 = axes[1].bar(x - w, mp_90_d, width=w, color="#fdbe85", edgecolor="k", lw=0.45, label="Direct GPR (N=90)")
    b5 = axes[1].bar(x,     mp_98_d, width=w, color="#fd8d3c", edgecolor="k", lw=0.45, label="Direct GPR (N=98 AL)")
    b6 = axes[1].bar(x + w, mp_98_p, width=w, color="#2ca02c", edgecolor="k", lw=0.45, label="Physics-Informed GPR (N=98 AL)")
    for bars in (b4, b5, b6):
        for b in bars:
            v = b.get_height()
            axes[1].text(b.get_x() + b.get_width() / 2, v + 0.12, f"{v:.1f}%", ha="center", va="bottom", fontsize=7.2)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels([r"$P_{\mathrm{init}}$", "EA", "SEA", "CFE"])
    axes[1].set_ylim(0.0, max(mp_90_d + mp_98_d + mp_98_p) + 1.5)
    axes[1].set_ylabel("Independent Hold-Out Test MAPE (%)")
    axes[1].set_title("(b) Hold-Out MAPE on Unseen 20-Point Test Set")
    axes[1].legend(frameon=True, fontsize=7.8, loc="upper left")

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig7_active_learning_gain.png", bbox_inches="tight")
    plt.close(fig)

    # --- Fair Equal-Mass, Uncertainty-Aware NSGA-II + Direct Abaqus Verification ---
    eqm_prob = EqualMassRobustPinProblem(m98, max_mass_g=V11_MASS_G)
    alg = NSGA2(pop_size=140, crossover=SBX(prob=0.9, eta=15), mutation=PM(eta=20), eliminate_duplicates=True)
    res = minimize(eqm_prob, alg, get_termination("n_gen", 180), seed=42, verbose=False)

    X_eq = np.atleast_2d(res.X)
    p_eq = predict_physics_informed(m98, X_eq)
    sea_mu, sea_sd = p_eq["SEA_kJ_kg"]
    cfe_mu, cfe_sd = p_eq["CFE"]
    pi_mu, pi_sd = p_eq["P_init_kN"]
    mass_eq = exact_mass_g_vec(X_eq)

    order = np.argsort(sea_mu)
    X_eq = X_eq[order]
    sea_mu, sea_sd = sea_mu[order], sea_sd[order]
    cfe_mu, cfe_sd = cfe_mu[order], cfe_sd[order]
    pi_mu, pi_sd = pi_mu[order], pi_sd[order]
    mass_eq = mass_eq[order]

    sea_n = (sea_mu - sea_mu.min()) / max(sea_mu.max() - sea_mu.min(), 1e-9)
    cfe_n = (cfe_mu - cfe_mu.min()) / max(cfe_mu.max() - cfe_mu.min(), 1e-9)
    idx_knee = int(np.argmin(np.hypot(1.0 - sea_n, 1.0 - cfe_n)))

    selected = [
        ("eqm_max_sea", int(np.argmax(sea_mu))),
        ("eqm_knee",    idx_knee),
        ("eqm_max_cfe", int(np.argmax(cfe_mu))),
    ]

    manifest = []
    pred_map = {}
    for label, idx in selected:
        x_pt = X_eq[idx]
        manifest.append(make_meta(label, Db=x_pt[0], alpha=x_pt[1], H0=x_pt[2], beta=x_pt[3]))
        pred_map[label] = {
            "Db": round(float(x_pt[0]), 4), "alpha": round(float(x_pt[1]), 4),
            "H0": round(float(x_pt[2]), 4), "beta": round(float(x_pt[3]), 4),
            "mass_g": round(float(mass_eq[idx]), 4),
            "SEA_mu": round(float(sea_mu[idx]), 4), "SEA_sd": round(float(sea_sd[idx]), 4),
            "CFE_mu": round(float(cfe_mu[idx]), 5), "CFE_sd": round(float(cfe_sd[idx]), 5),
            "Pinit_mu": round(float(pi_mu[idx]), 4), "Pinit_sd": round(float(pi_sd[idx]), 4),
        }

    mp = VER_EQM_DIR / "verify_eqm_manifest.json"
    mp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("\n=== Verifying 3 Equal-Mass Uncertainty-Aware Pareto Designs in Abaqus ===", flush=True)
    run_batch(manifest, VER_EQM_DIR, max_workers=3, cpus_per_job=2, do_datacheck=True)

    vj = VER_EQM_DIR / "verify_eqm_metrics.json"
    proc = subprocess.run(
        f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{VER_EQM_DIR}" "{mp}" "{vj}"',
        shell=True, text=True,
    )
    if proc.returncode != 0:
        sys.exit(proc.returncode)

    ver_raw = json.loads(vj.read_text(encoding="utf-8"))
    ver_rows = []
    for label, _ in selected:
        p = pred_map[label]
        f = compute_robust_metrics(ver_raw[label])
        in_sea_95 = abs(f["SEA_kJ_kg"] - p["SEA_mu"]) <= 1.96 * p["SEA_sd"]
        in_cfe_95 = abs(f["CFE"] - p["CFE_mu"]) <= 1.96 * p["CFE_sd"]
        in_pi_95 = abs(f["P_init_kN"] - p["Pinit_mu"]) <= 1.96 * p["Pinit_sd"]
        ver_rows.append({
            "Design": label, "Db": p["Db"], "alpha": p["alpha"], "H0": p["H0"], "beta": p["beta"],
            "mass_g": p["mass_g"],
            "SEA_ML": p["SEA_mu"], "SEA_95CI": round(1.96 * p["SEA_sd"], 3), "SEA_FEA": f["SEA_kJ_kg"],
            "SEA_err_pct": round(100.0 * abs(p["SEA_mu"] - f["SEA_kJ_kg"]) / f["SEA_kJ_kg"], 2),
            "SEA_in_95CI": in_sea_95,
            "CFE_ML": p["CFE_mu"], "CFE_95CI": round(1.96 * p["CFE_sd"], 4), "CFE_FEA": f["CFE"],
            "CFE_err_pct": round(100.0 * abs(p["CFE_mu"] - f["CFE"]) / f["CFE"], 2),
            "CFE_in_95CI": in_cfe_95,
            "Pinit_ML": p["Pinit_mu"], "Pinit_FEA": f["P_init_kN"],
            "Pinit_err_pct": round(100.0 * abs(p["Pinit_mu"] - f["P_init_kN"]) / f["P_init_kN"], 2),
            "Pinit_in_95CI": in_pi_95,
            "EA_FEA_J": f["EA_J"], "sway_mm": f["max_sway_x_mm"], "Mode_FEA": f["failure_mode"],
        })
    vdf = pd.DataFrame(ver_rows)
    vdf.to_csv(RES_DIR / "verification_equal_mass.csv", index=False)
    print("\n=== Fair Equal-Mass (m <= 2.85 g) Uncertainty-Aware Optima vs. Abaqus FEA ===")
    print(vdf.to_string(index=False))


if __name__ == "__main__":
    main()
