"""Regenerate all publication figures (fig1, fig2, fig5, fig6, fig8) with:
  - Non-circular failure-mode labels (fig1)
  - Independent 20-point hold-out parity plots + bootstrap 95% CI on R2 (fig2)
  - Direct-GPR Equal-Mass Pareto Front + Causal Control + Abaqus verification (fig5, fig6)
  - Strictly Equal-Mass Multi-Material Scaling & SEA/(sigma_y/rho) collapse (fig8)
  - Per-class recall report & bootstrap 95% CI summary (results/round2_stats.json)
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, mean_absolute_percentage_error, r2_score
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import LabelEncoder

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from run_multimaterial import MATERIALS
from upgrade_ml_and_pareto import (
    FEATURES,
    P_INIT_MAX_KN,
    V11_MASS_G,
    compute_robust_metrics,
    fit_gpr,
    gpr_pred_with_std,
    load_clean_records,
)

DATA_DIR = ROOT / "data"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"
R2_DIR = ROOT / "runs" / "round2_checks"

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


def bootstrap_r2_ci(y_true: np.ndarray, y_pred: np.ndarray, n_boot: int = 2000, seed: int = 42):
    rng = np.random.default_rng(seed)
    n = len(y_true)
    vals = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        if np.std(y_true[idx]) < 1e-9:
            continue
        vals.append(r2_score(y_true[idx], y_pred[idx]))
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return round(float(lo), 3), round(float(hi), 3)


def main():
    df_90 = load_clean_records(DATA_DIR / "doe_metrics.json")
    df_inf = load_clean_records(ROOT / "runs" / "infill" / "infill_metrics.json")
    df_98 = pd.concat([df_90, df_inf], ignore_index=True)
    df_test = load_clean_records(DATA_DIR / "holdout_test_metrics.json")

    pilot_raw = json.loads((ROOT / "runs" / "pilot" / "pilot_metrics.json").read_text(encoding="utf-8"))
    v11_base = compute_robust_metrics(pilot_raw["pilot_v11_base"])
    v11_base["curve_u_mm"] = pilot_raw["pilot_v11_base"]["curve_u_mm"]
    v11_base["curve_f_kN"] = pilot_raw["pilot_v11_base"]["curve_f_kN"]
    print(
        f"Re-extracted V11 Baseline (robust P_init): P_init={v11_base['P_init_kN']} kN, "
        f"SEA={v11_base['SEA_kJ_kg']} kJ/kg, CFE={v11_base['CFE']}, mode={v11_base['failure_mode']}"
    )

    # --- Per-class precision/recall on Non-Circular Failure-Mode Classifier ---
    X98 = df_98[FEATURES].to_numpy(float)
    Xte = df_test[FEATURES].to_numpy(float)
    le = LabelEncoder()
    y98 = le.fit_transform(df_98["failure_mode"].astype(str))
    yte = le.transform(df_test["failure_mode"].astype(str))
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    oof_cls = np.zeros_like(y98)
    for tr, te in skf.split(X98, y98):
        c = RandomForestClassifier(n_estimators=300, max_depth=10, random_state=42).fit(X98[tr], y98[tr])
        oof_cls[te] = c.predict(X98[te])
    clf_rep = classification_report(y98, oof_cls, target_names=list(le.classes_), output_dict=True)
    print("\n=== Non-Circular Failure-Mode Per-Class CV Metrics (N=98) ===")
    for cname in le.classes_:
        r = clf_rep[cname]
        print(f"  {cname:22s}: Precision={r['precision']:.3f}, Recall={r['recall']:.3f}, F1={r['f1-score']:.3f} (n={int(r['support'])})")

    # --- 1. Regenerate fig1_doe_overview.png (Non-Circular Labels on N=98) ---
    fig, axes = plt.subplots(1, 2, figsize=(11.6, 4.6))
    dfp = df_98.copy()
    dfp["slenderness"] = dfp["H0"] / dfp["Db"]
    palette = {
        "Axial_Barreling": "#1f77b4",
        "Progressive_Hardening": "#2ca02c",
        "Global_Buckling": "#d62728",
    }
    for mode, grp in dfp.groupby("failure_mode"):
        axes[0].scatter(
            grp["slenderness"], grp["alpha"],
            s=30 + 60 * grp["beta"], alpha=0.85, edgecolors="k", linewidths=0.5,
            color=palette.get(mode, "#7f7f7f"),
            label=f"{mode.replace('_', ' ')} (n={len(grp)})",
        )
    axes[0].set_xlabel(r"Slenderness Ratio $H_0 / D_b$ (-)")
    axes[0].set_ylabel(r"Taper Ratio $\alpha = D_t / D_b$ (-)")
    axes[0].set_title(r"(a) Non-Circular Failure-Mode Map (marker size $\propto \beta$)")
    axes[0].legend(frameon=True, fontsize=8.5, loc="best")

    sc = axes[1].scatter(
        dfp["CFE"], dfp["SEA_kJ_kg"], c=dfp["P_init_kN"],
        cmap="viridis", s=52, edgecolors="k", linewidths=0.4, alpha=0.9,
    )
    fig.colorbar(sc, ax=axes[1]).set_label(r"$P_{\mathrm{init}}$ (kN)")
    axes[1].set_xlabel("Crush Force Efficiency, CFE (-)")
    axes[1].set_ylabel("Specific Energy Absorption, SEA (kJ/kg)")
    axes[1].set_title(f"(b) DoE Performance Landscape (N = {len(dfp)} FEA runs)")
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig1_doe_overview.png", bbox_inches="tight")
    plt.close(fig)

    # --- 2. Regenerate fig2_surrogate_comparison.png (4-Model CV + Hold-Out Parity with 95% PI & Bootstrap CI) ---
    cv_df = pd.read_csv(RES_DIR / "cv_metrics.csv")
    targets = ["P_init_kN", "EA_J", "SEA_kJ_kg", "CFE"]
    t_labels = {
        "P_init_kN": r"$P_{\mathrm{init}}$ (kN)",
        "EA_J": r"EA (J)",
        "SEA_kJ_kg": r"SEA (kJ/kg)",
        "CFE": r"CFE (-)",
    }
    model_order = ["GPR (Kriging)", "XGBoost", "Random Forest", "SVR (RBF)"]
    colors = ["#1b9e77", "#d95f02", "#7570b3", "#e7298a"]

    fig, axes = plt.subplots(2, 4, figsize=(15.4, 7.8))
    boot_summary = {}

    for idx, t in enumerate(targets):
        ax = axes[0, idx]
        sub = cv_df[cv_df["Target"] == t].set_index("Model").loc[model_order]
        bars = ax.bar(range(4), sub["R2_mean"], yerr=sub["R2_std"],
                      color=colors, alpha=0.88, capsize=3, edgecolor="k", lw=0.5)
        ax.set_xticks(range(4))
        ax.set_xticklabels(["GPR", "XGB", "RF", "SVR"], fontsize=8.5)
        ax.set_ylim(max(0.0, float(sub["R2_mean"].min()) - 0.12), 1.05)
        ax.set_title(t_labels[t])
        if idx == 0:
            ax.set_ylabel("5-Fold CV $R^2$ (N=90)")
        for b, val in zip(bars, sub["R2_mean"]):
            ax.text(b.get_x() + b.get_width() / 2.0, val + 0.012, f"{val:.3f}",
                    ha="center", va="bottom", fontsize=8, fontweight="bold")

        # Bottom row: Independent 20-Point Hold-Out Parity with 95% GPR Prediction Bars
        ax2 = axes[1, idx]
        mdl = fit_gpr(X98, df_98[t].to_numpy(float))
        yt = df_test[t].to_numpy(float)
        yp, sd = gpr_pred_with_std(mdl, Xte)
        r2 = float(r2_score(yt, yp))
        mape = float(100.0 * mean_absolute_percentage_error(yt, yp))
        ci_lo, ci_hi = bootstrap_r2_ci(yt, yp)
        boot_summary[t] = {"test_R2": round(r2, 4), "R2_95CI": [ci_lo, ci_hi], "test_MAPE_pct": round(mape, 2)}

        lo = min(yt.min(), (yp - 1.96 * sd).min())
        hi = max(yt.max(), (yp + 1.96 * sd).max())
        pad = 0.05 * (hi - lo)
        ax2.plot([lo - pad, hi + pad], [lo - pad, hi + pad], "k--", lw=1.0, alpha=0.7)
        ax2.errorbar(yt, yp, yerr=1.96 * sd, fmt="o", ms=5, color="#1f77b4", ecolor="#9ecae1",
                     elinewidth=1.2, capsize=2, markeredgecolor="k", markeredgewidth=0.4)
        ax2.set_xlim(lo - pad, hi + pad)
        ax2.set_ylim(lo - pad, hi + pad)
        ax2.set_xlabel(f"FEA Hold-Out {t_labels[t]}")
        if idx == 0:
            ax2.set_ylabel("Direct GPR Predicted (±95% PI)")
        ax2.set_title(f"Hold-Out (N=20): $R^2={r2:.3f}$\n95% CI [{ci_lo:.2f}, {ci_hi:.2f}], MAPE={mape:.1f}%", fontsize=8.8)

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig2_surrogate_comparison.png", bbox_inches="tight")
    plt.close(fig)

    # --- 3. Regenerate fig5_pareto_front.png & fig6_verification_curves.png (Direct-GPR Equal-Mass!) ---
    pf_df = pd.read_csv(RES_DIR / "pareto_equal_mass_direct_gpr.csv")
    vdf = pd.read_csv(RES_DIR / "verification_equal_mass_direct_gpr.csv").set_index("Design")
    r2_raw = json.loads((R2_DIR / "r2_metrics.json").read_text(encoding="utf-8"))
    ctrl = compute_robust_metrics(r2_raw["ctrl_solid_H2277"])
    ctrl["curve_u_mm"] = r2_raw["ctrl_solid_H2277"]["curve_u_mm"]
    ctrl["curve_f_kN"] = r2_raw["ctrl_solid_H2277"]["curve_f_kN"]

    fig, ax = plt.subplots(figsize=(8.0, 5.5))
    is_buck = df_98["failure_mode"] == "Global_Buckling"
    is_eqm = (df_98["mass_g"] <= V11_MASS_G) & (df_98["P_init_kN"] <= P_INIT_MAX_KN) & (~is_buck)

    ax.scatter(df_98.loc[is_buck, "CFE"], df_98.loc[is_buck, "SEA_kJ_kg"],
               c="#f4a582", s=34, alpha=0.75, marker="x", lw=1.2, label="DoE: Global Buckling")
    ax.scatter(df_98.loc[(~is_buck) & (~is_eqm), "CFE"], df_98.loc[(~is_buck) & (~is_eqm), "SEA_kJ_kg"],
               c="#cccccc", s=32, alpha=0.65, label=r"DoE: Stable ($m > 2.85$ g or $P_{init} > 6$ kN)")
    ax.scatter(df_98.loc[is_eqm, "CFE"], df_98.loc[is_eqm, "SEA_kJ_kg"],
               c="#6baed6", s=46, alpha=0.88, edgecolors="k", lw=0.35, label=r"DoE: Stable & Equal-Mass ($m \leq 2.85$ g)")

    ax.plot(pf_df["CFE_mu"], pf_df["SEA_mu"], color="#d62728", lw=2.4, label="Direct-GPR Equal-Mass Pareto Front")

    ax.scatter([v11_base["CFE"]], [v11_base["SEA_kJ_kg"]], marker="*", s=230, color="#ff7f0e",
               edgecolors="k", lw=0.8, zorder=7,
               label=f"V11 Baseline Solid Cyl. (H0=20, SEA={v11_base['SEA_kJ_kg']:.2f})")
    ax.scatter([ctrl["CFE"]], [ctrl["SEA_kJ_kg"]], marker="P", s=130, color="#8c564b",
               edgecolors="k", lw=0.7, zorder=7,
               label=f"Equal-Mass Solid Control (H0=22.8, SEA={ctrl['SEA_kJ_kg']:.2f})")

    styles = {
        "eqm_dir_max_sea": ("^", "#2ca02c", "EqM Max-SEA"),
        "eqm_dir_knee":    ("D", "#9467bd", "EqM Knee"),
        "eqm_dir_max_cfe": ("s", "#1f77b4", "EqM Max-CFE"),
    }
    for k, (mk, col, short) in styles.items():
        r = vdf.loc[k]
        ax.scatter([r["CFE_ML"]], [r["SEA_ML"]], marker=mk, s=85, facecolors="none", edgecolors=col, lw=1.8, zorder=8)
        ax.scatter([r["CFE_FEA"]], [r["SEA_FEA"]], marker=mk, s=90, color=col, edgecolors="k", lw=0.7, zorder=9,
                   label=f"{short} FEA (SEA={r['SEA_FEA']:.2f}, CFE={r['CFE_FEA']:.3f})")
        ax.annotate("", xy=(r["CFE_FEA"], r["SEA_FEA"]), xytext=(r["CFE_ML"], r["SEA_ML"]),
                    arrowprops=dict(arrowstyle="->", color=col, lw=1.2))

    ax.set_xlabel("Crush Force Efficiency, CFE (-)")
    ax.set_ylabel("Specific Energy Absorption, SEA (kJ/kg)")
    ax.set_title(r"Equal-Mass ($m \leq 2.85$ g) Direct-GPR Pareto Front & Abaqus Verification")
    ax.legend(frameon=True, fontsize=7.6, loc="lower left")
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig5_pareto_front.png", bbox_inches="tight")
    plt.close(fig)

    # fig6: Equal-Mass Force-Strain Curves & Bar Comparison
    fig, axes = plt.subplots(1, 2, figsize=(12.4, 4.8))
    axes[0].plot(np.array(v11_base["curve_u_mm"]) / float(v11_base["H0"]), v11_base["curve_f_kN"],
                 "k--", lw=2.0, label="V11 Baseline (Solid, H0=20 mm)")
    axes[0].plot(np.array(ctrl["curve_u_mm"]) / float(ctrl["H0"]), ctrl["curve_f_kN"],
                 color="#8c564b", ls="-.", lw=1.8, label="Solid Control (Equal-Mass, H0=22.8 mm)")
    for k, (mk, col, short) in styles.items():
        rec = r2_raw[k]
        axes[0].plot(np.array(rec["curve_u_mm"]) / float(rec["H0"]), rec["curve_f_kN"],
                     color=col, lw=2.0, label=f"{short} (m={vdf.loc[k,'mass_g']:.2f} g)")
    axes[0].axhline(P_INIT_MAX_KN, color="#d62728", ls=":", lw=1.2, label=r"$P_{init}$ Limit (6.0 kN)")
    axes[0].set_xlabel(r"Nominal Compressive Strain $\varepsilon = u / H_0$ (-)")
    axes[0].set_ylabel("Axial Crushing Force (kN)")
    axes[0].set_title("(a) Equal-Mass Abaqus/Standard Force-Strain Curves")
    axes[0].legend(frameon=True, fontsize=7.8, loc="lower right")

    names = ["V11 Base\n(2.85 g)", "Solid Ctrl\n(2.85 g)", "EqM\nMax-SEA", "EqM\nKnee", "EqM\nMax-CFE"]
    seas = [v11_base["SEA_kJ_kg"], ctrl["SEA_kJ_kg"]] + [float(vdf.loc[k, "SEA_FEA"]) for k in styles]
    cfes = [v11_base["CFE"] * 20, ctrl["CFE"] * 20] + [float(vdf.loc[k, "CFE_FEA"]) * 20 for k in styles]
    xp = np.arange(len(names))
    w = 0.36
    b1 = axes[1].bar(xp - w / 2, seas, width=w, color="#1b9e77", edgecolor="k", lw=0.5, label="SEA (kJ/kg)")
    b2 = axes[1].bar(xp + w / 2, cfes, width=w, color="#7570b3", edgecolor="k", lw=0.5, label="CFE × 20 (-)")
    for b, v in zip(b1, seas):
        axes[1].text(b.get_x() + b.get_width() / 2, v + 0.3, f"{v:.2f}", ha="center", va="bottom", fontsize=7.8)
    for b, v in zip(b2, cfes):
        axes[1].text(b.get_x() + b.get_width() / 2, v + 0.3, f"{v/20:.3f}", ha="center", va="bottom", fontsize=7.8)
    axes[1].set_xticks(xp)
    axes[1].set_xticklabels(names, fontsize=8.5)
    axes[1].set_ylim(0, 22.0)
    axes[1].set_ylabel("SEA (kJ/kg)  |  Scaled CFE")
    axes[1].set_title("(b) Equal-Mass Verified Performance vs. Controls")
    axes[1].legend(frameon=True, fontsize=8.2, loc="upper center", ncol=2)
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig6_verification_curves.png", bbox_inches="tight")
    plt.close(fig)

    # --- 4. Regenerate fig8_multimaterial_synergy.png (Strictly Equal-Mass + Material-Index Scaling!) ---
    mm_df = pd.read_csv(RES_DIR / "multimaterial_results.csv")
    mat_order = ["PLA_CF", "PP_GF", "PP_CF", "PLA", "PLA_GF", "PP"]
    mat_labels = [MATERIALS[k]["label"] for k in mat_order]

    fig, axes = plt.subplots(1, 2, figsize=(13.0, 4.9))
    x = np.arange(len(mat_order))
    w = 0.34
    sub_b = mm_df[mm_df["Geometry"] == "V11_Base"].set_index("Material")
    sub_k = mm_df[mm_df["Geometry"] == "Opt_Knee"].set_index("Material")

    vb = [float(sub_b.loc[m, "SEA_kJ_kg"]) for m in mat_order]
    vk = [float(sub_k.loc[m, "SEA_kJ_kg"]) for m in mat_order]
    b1 = axes[0].bar(x - w / 2, vb, width=w, color="#636363", edgecolor="k", lw=0.45, label="V11 Solid Cyl. (Equal-Mass)")
    b2 = axes[0].bar(x + w / 2, vk, width=w, color="#1b9e77", edgecolor="k", lw=0.45, label="Hollow Tapered Opt. Knee (Equal-Mass)")
    for b, v in zip(b1, vb):
        axes[0].text(b.get_x() + b.get_width() / 2, v + 0.4, f"{v:.1f}", ha="center", va="bottom", fontsize=7.6)
    for b, v in zip(b2, vk):
        axes[0].text(b.get_x() + b.get_width() / 2, v + 0.4, f"{v:.1f}", ha="center", va="bottom", fontsize=7.6, fontweight="bold")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(mat_labels, rotation=18, ha="right")
    axes[0].set_ylim(0, 36.5)
    axes[0].set_ylabel("Specific Energy Absorption, SEA (kJ/kg)")
    axes[0].set_title("(a) Equal-Mass Geometry Transferability Across 6 Materials")
    axes[0].legend(frameon=True, fontsize=8.2, loc="upper right")

    # Right: Dimensionless Material-Index Collapse SEA / (sigma_y / rho)
    idx_b, idx_k = [], []
    for m in mat_order:
        sig_y = MATERIALS[m]["plastic"][0][0]  # MPa
        rho_g_cm3 = MATERIALS[m]["dens"] * 1e9  # g/cm^3 -> sigma_y/rho has units kJ/kg!
        mat_idx = sig_y / rho_g_cm3
        idx_b.append(float(sub_b.loc[m, "SEA_kJ_kg"]) / mat_idx)
        idx_k.append(float(sub_k.loc[m, "SEA_kJ_kg"]) / mat_idx)

    axes[1].bar(x - w / 2, idx_b, width=w, color="#636363", edgecolor="k", lw=0.45, label="V11 Solid Cyl.")
    axes[1].bar(x + w / 2, idx_k, width=w, color="#1b9e77", edgecolor="k", lw=0.45, label="Hollow Tapered Opt. Knee")
    axes[1].axhline(0.568, color="#d62728", ls="--", lw=1.2, label=r"EPP Collapse ($\approx 0.57$)")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(mat_labels, rotation=18, ha="right")
    axes[1].set_ylim(0, 0.72)
    axes[1].set_ylabel(r"Normalized Efficiency $\mathrm{SEA} / (\sigma_y / \rho)$ (-)")
    axes[1].set_title("(b) Material-Index Collapse: EPP vs. Strain-Softening PLA")
    axes[1].legend(frameon=True, fontsize=8.2, loc="lower right")

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig8_multimaterial_synergy.png", bbox_inches="tight")
    plt.close(fig)

    stats = {
        "v11_baseline_robust": {k: v for k, v in v11_base.items() if not k.startswith("curve_")},
        "holdout_bootstrap_95CI": boot_summary,
        "classifier_per_class_cv": {
            cname: {k: round(float(v), 4) for k, v in clf_rep[cname].items()}
            for cname in le.classes_
        },
    }
    (RES_DIR / "round2_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print("\nSaved regenerated fig1, fig2, fig5, fig6, fig8 and results/round2_stats.json")


if __name__ == "__main__":
    main()
