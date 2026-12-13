"""Step 3 of Round-7 Closure: Regenerate stale figures in Elsevier Structures Times New Roman
style (600 DPI PNG + Illustrator-editable SVG):
  - fig5_pareto_front.png (Fig. 12): Exact Table 8 P_peak <= 6.50 kN Pareto front & optima
  - fig6_verification_curves.png (Fig. 13): Exact Table 8 verified F-eps curves + bar chart
  - fig9_softening_dose_response.png (Fig. 4): All 8 softening levels, fixed non-monotonic title
  - fig_p0_eta_and_lc.png (Fig. 2): Explicit beta=0.70 slice on (a), Post-Selection label on (b)
  - fig7_active_learning_gain.png (Fig. 10): Post-Selection Hold-Out label
  - fig8_multimaterial_synergy.png (Fig. 15): Clean labels matching Section 4.7
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.core.problem import Problem
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PM
from pymoo.optimize import minimize
from pymoo.termination import get_termination
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from plot_style_structures import apply_structures_style
apply_structures_style(lock=True, also_save_svg=True)

from inp_builder import DENS, NOMINAL_STRAIN
from mesher import analytical_volume_mm3
from run_multimaterial import MATERIALS
from upgrade_ml_and_pareto import (
    FEATURES, V11_MASS_G, compute_robust_metrics, fit_gpr, gpr_pred_with_std,
    load_clean_records,
)

DATA_DIR = ROOT / "data"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"


def rebuild_fig5_and_fig6(df_98: pd.DataFrame):
    """Exact Table 8 P_peak <= 6.50 kN Direct-GPR Pareto front, F-eps curves, and bars."""
    X98 = df_98[FEATURES].to_numpy(float)
    m_sea = fit_gpr(X98, df_98["SEA_kJ_kg"].to_numpy(float))
    m_cfe = fit_gpr(X98, df_98["CFE"].to_numpy(float))
    m_ppk = fit_gpr(X98, df_98["P_peak_kN"].to_numpy(float))
    m_sw  = fit_gpr(X98, df_98["sway_ratio"].to_numpy(float))

    class TruePPeakProblem(Problem):
        def __init__(self):
            super().__init__(n_var=4, n_obj=2, n_ieq_constr=4,
                             xl=np.array([10.0, 0.50, 16.0, 0.35]),
                             xu=np.array([16.0, 1.00, 24.0, 1.00]))
        def _evaluate(self, X, out, *args, **kwargs):
            sea, _ = gpr_pred_with_std(m_sea, X)
            cfe, _ = gpr_pred_with_std(m_cfe, X)
            ppk, ppk_s = gpr_pred_with_std(m_ppk, X)
            sw, sw_s = gpr_pred_with_std(m_sw, X)
            mass = np.array([analytical_volume_mm3(*r) * DENS * 1e6 for r in X])
            slend = X[:, 2] / X[:, 0]
            out["F"] = np.column_stack([-sea, -cfe])
            out["G"] = np.column_stack([
                (ppk + 2.0 * ppk_s) - 6.50,
                (sw + 2.0 * sw_s) - 0.12,
                slend - 2.15,
                mass - V11_MASS_G,
            ])

    alg = NSGA2(pop_size=140, crossover=SBX(prob=0.9, eta=15), mutation=PM(eta=20), eliminate_duplicates=True)
    res = minimize(TruePPeakProblem(), alg, get_termination("n_gen", 180), seed=42, verbose=False)
    X_pf = np.atleast_2d(res.X)
    sea_mu, _ = gpr_pred_with_std(m_sea, X_pf)
    cfe_mu, _ = gpr_pred_with_std(m_cfe, X_pf)
    ord_i = np.argsort(cfe_mu)
    cfe_pf, sea_pf = cfe_mu[ord_i], sea_mu[ord_i]

    vdf = pd.read_csv(RES_DIR / "verification_ppeak_equal_mass.csv").set_index("Design")
    b1_raw = json.loads((ROOT / "runs" / "blocking_batch1" / "b1_3d_metrics.json").read_text(encoding="utf-8"))
    r4_raw = json.loads((ROOT / "runs" / "round4_closure" / "r4_3d_metrics.json").read_text(encoding="utf-8"))
    pil_raw = json.loads((ROOT / "runs" / "pilot" / "pilot_metrics.json").read_text(encoding="utf-8"))
    base_h20 = pil_raw["pilot_v11_base"]
    base_rob = compute_robust_metrics(base_h20)
    ctrl_maxsea = compute_robust_metrics(r4_raw["ctrl_solid_ppk_max_sea"])
    ctrl_knee   = compute_robust_metrics(r4_raw["ctrl_solid_ppk_knee"])
    ctrl_maxcfe = compute_robust_metrics(r4_raw["ctrl_solid_ppk_max_cfe"])

    # --- Fig. 12: Pareto Front ---
    fig, ax = plt.subplots(figsize=(8.2, 5.5))
    is_buck = df_98["failure_mode"] == "Global_Buckling"
    is_feas_doe = (df_98["mass_g"] <= V11_MASS_G) & (df_98["P_peak_kN"] <= 6.50) & (~is_buck)
    ax.scatter(df_98.loc[is_buck, "CFE"], df_98.loc[is_buck, "SEA_kJ_kg"],
               c="#f4a582", s=34, alpha=0.78, marker="x", lw=1.2, label="DoE: Global Buckling")
    ax.scatter(df_98.loc[(~is_buck) & (~is_feas_doe), "CFE"], df_98.loc[(~is_buck) & (~is_feas_doe), "SEA_kJ_kg"],
               c="#cccccc", s=32, alpha=0.65, label=r"DoE: Stable ($m > 2.85$ g or $P_{\mathrm{peak}} > 6.5$ kN)")
    ax.scatter(df_98.loc[is_feas_doe, "CFE"], df_98.loc[is_feas_doe, "SEA_kJ_kg"],
               c="#6baed6", s=46, alpha=0.88, edgecolors="k", lw=0.35, label=r"DoE: Stable & $P_{\mathrm{peak}} \leq 6.5$ kN")

    ax.plot(cfe_pf, sea_pf, color="#d62728", lw=2.3, label=r"Direct-GPR Pareto Front ($P_{\mathrm{peak}} \leq 6.5$ kN)")
    ax.scatter([base_rob["CFE"]], [base_rob["SEA_kJ_kg"]], marker="*", s=220, color="#ff7f0e",
               edgecolors="k", lw=0.8, zorder=7,
               label=f"Solid Baseline ($H_0=20$ mm, SEA={base_rob['SEA_kJ_kg']:.2f})")
    ax.scatter([ctrl_maxsea["CFE"]], [ctrl_maxsea["SEA_kJ_kg"]], marker="P", s=125, color="#8c564b",
               edgecolors="k", lw=0.7, zorder=7,
               label=f"Ctrl (Max-SEA H0=24.0, SEA={ctrl_maxsea['SEA_kJ_kg']:.2f})")

    styles = {
        "ppk_max_sea": ("^", "#2ca02c", "Ppeak-MaxSEA"),
        "ppk_knee":    ("D", "#9467bd", "Ppeak-Knee"),
        "ppk_max_cfe": ("s", "#1f77b4", "Ppeak-MaxCFE"),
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
    ax.set_title(r"Mass-Capped ($m \leq 2.85$ g, $P_{\mathrm{peak}} \leq 6.50$ kN) Direct-GPR Pareto Front")
    ax.legend(frameon=True, fontsize=7.6, loc="lower left")
    plt.tight_layout()
    fig.savefig(FIG_DIR / "fig5_pareto_front.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved Table-8 fig5_pareto_front.png (+ SVG)")

    # --- Fig. 13: Verified Force-Strain Curves & Bar Comparison ---
    fig, axes = plt.subplots(1, 2, figsize=(12.4, 4.8))
    axes[0].plot(np.array(base_h20["curve_u_mm"]) / float(base_h20["H0"]), base_h20["curve_f_kN"],
                 "k--", lw=2.0, label=r"Solid Baseline ($H_0=20$ mm, 2.85 g)")
    c24 = r4_raw["ctrl_solid_ppk_max_sea"]
    axes[0].plot(np.array(c24["curve_u_mm"]) / float(c24["H0"]), c24["curve_f_kN"],
                 color="#8c564b", ls="-.", lw=1.8, label=r"Solid Control ($H_0=24.0$ mm, 2.85 g)")
    for k, (mk, col, short) in styles.items():
        rec = b1_raw[k]
        axes[0].plot(np.array(rec["curve_u_mm"]) / float(rec["H0"]), rec["curve_f_kN"],
                     color=col, lw=2.0, label=f"{short} ($m={vdf.loc[k,'mass_g']:.2f}$ g)")
    axes[0].axhline(6.50, color="#d62728", ls=":", lw=1.3, label=r"True $P_{\mathrm{peak}}$ Limit (6.50 kN)")
    axes[0].set_xlabel(r"Nominal Compressive Strain $\varepsilon = u / H_0$ (-)")
    axes[0].set_ylabel("Axial Crushing Force (kN)")
    axes[0].set_title(r"(a) Abaqus/Standard Force–Strain Curves ($P_{\mathrm{peak}} \leq 6.50$ kN)")
    axes[0].legend(frameon=True, fontsize=7.8, loc="lower right")

    names = [
        "Solid Base\n(2.85 g)",
        "MaxSEA\nCtrl", "Ppeak-\nMaxSEA",
        "Knee\nCtrl",   "Ppeak-\nKnee",
        "MaxCFE\nCtrl", "Ppeak-\nMaxCFE",
    ]
    seas = [
        base_rob["SEA_kJ_kg"],
        ctrl_maxsea["SEA_kJ_kg"], float(vdf.loc["ppk_max_sea", "SEA_FEA"]),
        ctrl_knee["SEA_kJ_kg"],   float(vdf.loc["ppk_knee", "SEA_FEA"]),
        ctrl_maxcfe["SEA_kJ_kg"], float(vdf.loc["ppk_max_cfe", "SEA_FEA"]),
    ]
    cfes = [
        base_rob["CFE"] * 20,
        ctrl_maxsea["CFE"] * 20, float(vdf.loc["ppk_max_sea", "CFE_FEA"]) * 20,
        ctrl_knee["CFE"] * 20,   float(vdf.loc["ppk_knee", "CFE_FEA"]) * 20,
        ctrl_maxcfe["CFE"] * 20, float(vdf.loc["ppk_max_cfe", "CFE_FEA"]) * 20,
    ]
    xp = np.arange(len(names))
    w = 0.36
    b1 = axes[1].bar(xp - w / 2, seas, width=w, color="#1b9e77", edgecolor="k", lw=0.5, label="SEA (kJ/kg)")
    b2 = axes[1].bar(xp + w / 2, cfes, width=w, color="#7570b3", edgecolor="k", lw=0.5, label=r"CFE $\times 20$ (-)")
    for b, v in zip(b1, seas):
        axes[1].text(b.get_x() + b.get_width() / 2, v + 0.25, f"{v:.2f}", ha="center", va="bottom", fontsize=7.2)
    for b, v in zip(b2, cfes):
        axes[1].text(b.get_x() + b.get_width() / 2, v + 0.25, f"{v/20:.3f}", ha="center", va="bottom", fontsize=7.2)
    axes[1].set_xticks(xp)
    axes[1].set_xticklabels(names, fontsize=8.0)
    axes[1].set_ylim(0, 22.0)
    axes[1].set_ylabel("SEA (kJ/kg)  |  Scaled CFE")
    axes[1].set_title("(b) Verified Optima vs. Equal-Height Solid Controls")
    axes[1].legend(frameon=True, fontsize=8.2, loc="upper center", ncol=2)
    plt.tight_layout()
    fig.savefig(FIG_DIR / "fig6_verification_curves.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved Table-8 fig6_verification_curves.png (+ SVG)")


def rebuild_fig9_all8_levels():
    """Merge all 8 softening levels cleanly on Fig. 4."""
    from run_campaign_a_softening import sea_hom_parametric
    df6 = pd.read_csv(RES_DIR / "campaign_a_softening_results.csv")
    df2 = pd.read_csv(RES_DIR / "campaign_a_extra_s.csv")
    df2["eta_hom"] = [sea / sea_hom_parametric(sv) for sea, sv in zip(df2["SEA_kJ_kg"], df2["s"])]
    df = pd.concat([
        df6[["geometry", "s", "SEA_kJ_kg", "eta_hom"]],
        df2[["geometry", "s", "SEA_kJ_kg", "eta_hom"]],
    ], ignore_index=True)

    fig, axes = plt.subplots(1, 2, figsize=(12.6, 4.9))
    g_styles = {
        "Solid_H20":    ("o--", "#636363", r"Solid Cyl. ($H_0=20$ mm, 2.85 g)"),
        "Solid_H228":   ("s-.", "#8c564b", r"Solid Control ($H_0=22.8$ mm, 2.85 g)"),
        "Hollow_Taper": ("^-",  "#1b9e77", r"Hollow Tapered ($H_0=22.8$ mm, 2.84 g)"),
    }
    for g, (st, col, lbl) in g_styles.items():
        sub = df[df["geometry"] == g].sort_values("s")
        axes[0].plot(sub["s"], sub["eta_hom"], st, lw=2.2, ms=6.8, color=col, label=lbl)
    axes[0].axvline(0.0, color="k", ls=":", lw=1.0, alpha=0.6)
    axes[0].axhline(1.0, color="#d62728", ls="--", lw=1.1, alpha=0.75, label=r"Homogeneous Reference ($\eta = 1.0$)")
    axes[0].set_xlabel(r"Constitutive Softening Index $s$  ($s<0$: hardening, $s=0$: EPP, $s>0$: softening)")
    axes[0].set_ylabel(r"Normalized Efficiency $\eta = \mathrm{SEA} / \mathrm{SEA}_{\mathrm{hom}}(s)$ (-)")
    axes[0].set_title("(a) Softening Dose–Response Relative to Homogeneous Reference")
    axes[0].legend(frameon=True, fontsize=8.0, loc="lower left")

    piv_sea = df.pivot(index="s", columns="geometry", values="SEA_kJ_kg")
    s_h20 = piv_sea["Solid_H20"].dropna().index
    g_h20 = 100.0 * (piv_sea.loc[s_h20, "Hollow_Taper"] - piv_sea.loc[s_h20, "Solid_H20"]) / piv_sea.loc[s_h20, "Solid_H20"]
    g_h228 = 100.0 * (piv_sea["Hollow_Taper"] - piv_sea["Solid_H228"]) / piv_sea["Solid_H228"]

    axes[1].plot(s_h20, g_h20, "^-", lw=2.2, ms=6.8, color="#1b9e77", label=r"$\Delta$SEA vs. Solid ($H_0=20$ mm, 6 levels)")
    axes[1].plot(piv_sea.index, g_h228, "s--", lw=2.0, ms=6.3, color="#2171b5", label=r"$\Delta$SEA vs. Equal-Height Solid ($H_0=22.8$ mm, 8 levels)")
    axes[1].axhline(0.0, color="k", lw=0.8)
    axes[1].axvline(0.0, color="k", ls=":", lw=1.0, alpha=0.6)
    axes[1].set_xlabel(r"Constitutive Softening Index $s$ (-)")
    axes[1].set_ylabel("Mass-Matched 3D SEA Difference (%)")
    axes[1].set_title(r"(b) 3D Equal-Mass $\Delta$SEA Across All 8 Softening Levels")
    axes[1].legend(frameon=True, fontsize=8.0, loc="upper left")
    plt.tight_layout()
    fig.savefig(FIG_DIR / "fig9_softening_dose_response.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved all-8-level fig9_softening_dose_response.png (+ SVG)")


def rebuild_fig_p0_and_fig7(df_98: pd.DataFrame):
    """Update Fig. 2 (beta=0.70 label + Post-Selection label) and Fig. 10 (Post-Selection label)."""
    sea_hom_pla = 18.558
    df_98 = df_98.copy()
    df_98["slenderness"] = df_98["H0"] / df_98["Db"]
    df_98["eta_hom"] = df_98["SEA_kJ_kg"] / sea_hom_pla
    y_buck = (df_98["failure_mode"] == "Global_Buckling").astype(int).to_numpy()
    X_buck = np.column_stack([np.log(df_98["slenderness"]), df_98["alpha"], df_98["beta"]])
    lr3 = LogisticRegression(C=10.0).fit(X_buck, y_buck)
    lc_df = pd.read_csv(RES_DIR / "learning_curve_holdout.csv")

    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.7))
    sc = axes[0].scatter(df_98["slenderness"], df_98["alpha"], c=df_98["eta_hom"],
                         cmap="RdYlGn", vmin=0.65, vmax=1.02, s=55, edgecolors="k", lw=0.45)
    fig.colorbar(sc, ax=axes[0]).set_label(r"Normalized Efficiency $\eta = \mathrm{SEA}/\mathrm{SEA}_{\mathrm{hom}}$ (-)")
    lam_grid = np.linspace(1.1, 3.7, 200)
    w0, w1, w2 = lr3.coef_[0]
    b0 = lr3.intercept_[0]
    alpha_bound = -(w0 * np.log(lam_grid) + w2 * 0.70 + b0) / w1
    mask = (alpha_bound >= 0.50) & (alpha_bound <= 1.00)
    axes[0].plot(lam_grid[mask], alpha_bound[mask], "k--", lw=2.0,
                 label="Logistic Boundary Eq. (7)\n" + r"($\beta = 0.70$ slice, LOO Acc = 95.9%)")
    axes[0].set_xlabel(r"Slenderness Ratio $H_0 / D_b$ (-)")
    axes[0].set_ylabel(r"Taper Ratio $\alpha = D_t / D_b$ (-)")
    axes[0].set_title(r"(a) Efficiency $\eta = \mathrm{SEA}/\mathrm{SEA}_{\mathrm{hom}}$ & Buckling Classifier")
    axes[0].legend(frameon=True, fontsize=8.0, loc="lower left")

    axes[1].plot(lc_df["N_train"], lc_df["SEA_kJ_kg_R2"], "o-", lw=2.0, color="#1b9e77", label="SEA Hold-Out $R^2$")
    axes[1].plot(lc_df["N_train"], lc_df["CFE_R2"], "s-", lw=2.0, color="#7570b3", label="CFE Hold-Out $R^2$")
    axes[1].plot(lc_df["N_train"], lc_df["EA_J_R2"], "^-", lw=2.0, color="#d95f02", label="EA Hold-Out $R^2$")
    axes[1].set_xlabel("Training Sample Size $N$")
    axes[1].set_ylabel(r"Post-Selection Hold-Out $R^2$ ($N = 20$)")
    axes[1].set_ylim(0.45, 1.05)
    axes[1].set_title("(b) GPR Learning Curve on Post-Selection Hold-Out Set")
    axes[1].legend(frameon=True, fontsize=8.5, loc="lower right")
    plt.tight_layout()
    fig.savefig(FIG_DIR / "fig_p0_eta_and_lc.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved updated fig_p0_eta_and_lc.png (+ SVG)")

    # Fig. 10 (fig7_active_learning_gain.png)
    eval_df = pd.read_csv(RES_DIR / "holdout_test_evaluation.csv")
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.7))
    targets_plot = ["P_init_kN", "EA_J", "SEA_kJ_kg", "CFE"]
    x = np.arange(len(targets_plot))
    w = 0.25

    def get_m(ds, form, col):
        out = []
        for t in targets_plot:
            f_use = form if (t in ("SEA_kJ_kg", "CFE") or form == "Direct GPR") else "Direct GPR"
            v = eval_df[(eval_df["Dataset"] == ds) & (eval_df["Formulation"] == f_use) & (eval_df["Target"] == t)][col].iloc[0]
            out.append(float(v))
        return out

    r2_90_d = get_m("Initial_N90", "Direct GPR", "Test_R2")
    r2_98_d = get_m("AL_NoLeak_N98", "Direct GPR", "Test_R2")
    r2_98_p = get_m("AL_NoLeak_N98", "Physics-Informed GPR", "Test_R2")
    mp_90_d = get_m("Initial_N90", "Direct GPR", "Test_MAPE_pct")
    mp_98_d = get_m("AL_NoLeak_N98", "Direct GPR", "Test_MAPE_pct")
    mp_98_p = get_m("AL_NoLeak_N98", "Physics-Informed GPR", "Test_MAPE_pct")

    for ax, vals, ylab, title, ylim in [
        (axes[0], (r2_90_d, r2_98_d, r2_98_p), r"Post-Selection Hold-Out $R^2$ ($N=20$)",
         "(a) Post-Selection Hold-Out $R^2$", (0.55, 1.09)),
        (axes[1], (mp_90_d, mp_98_d, mp_98_p), "Post-Selection Hold-Out MAPE (%)",
         "(b) Post-Selection Hold-Out Error (MAPE %)", (0.0, 4.8)),
    ]:
        b1 = ax.bar(x - w, vals[0], width=w, color="#bdd7e7", edgecolor="k", lw=0.45, label="Direct GPR (N=90)")
        b2 = ax.bar(x,     vals[1], width=w, color="#6baed6", edgecolor="k", lw=0.45, label="Direct GPR (N=98 AL)")
        b3 = ax.bar(x + w, vals[2], width=w, color="#08519c", edgecolor="k", lw=0.45, label="Physics-Informed GPR (N=98 AL)")
        for bars in (b1, b2, b3):
            for b in bars:
                v = b.get_height()
                fmt = f"{v:.3f}" if "R^2" in ylab else f"{v:.2f}%"
                ax.text(b.get_x() + b.get_width() / 2, v + (0.008 if "R^2" in ylab else 0.08),
                        fmt, ha="center", va="bottom", fontsize=7.0, rotation=90)
        ax.set_xticks(x)
        ax.set_xticklabels([r"$P_{\mathrm{init}}$", "EA", "SEA", "CFE"])
        ax.set_ylim(*ylim)
        ax.set_ylabel(ylab)
        ax.set_title(title)
        ax.legend(frameon=True, fontsize=8.0, loc="lower left" if "R^2" in ylab else "upper left")

    plt.tight_layout()
    fig.savefig(FIG_DIR / "fig7_active_learning_gain.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved updated fig7_active_learning_gain.png (+ SVG)")


def rebuild_fig8_multimaterial():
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
    b1 = axes[0].bar(x - w / 2, vb, width=w, color="#636363", edgecolor="k", lw=0.45, label=r"Solid Cylinder ($H_0=20$ mm, 2.85 g)")
    b2 = axes[0].bar(x + w / 2, vk, width=w, color="#1b9e77", edgecolor="k", lw=0.45, label=r"Hollow Tapered ($H_0=19.7$ mm, 2.84 g)")
    for b, v in zip(b1, vb):
        axes[0].text(b.get_x() + b.get_width() / 2, v + 0.4, f"{v:.1f}", ha="center", va="bottom", fontsize=7.6)
    for b, v in zip(b2, vk):
        axes[0].text(b.get_x() + b.get_width() / 2, v + 0.4, f"{v:.1f}", ha="center", va="bottom", fontsize=7.6, fontweight="bold")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(mat_labels, rotation=18, ha="right")
    axes[0].set_ylim(0, 36.5)
    axes[0].set_ylabel("Specific Energy Absorption, SEA (kJ/kg)")
    axes[0].set_title("(a) Equal-Mass Geometry Transferability Across 6 Materials")
    axes[0].legend(frameon=True, fontsize=8.0, loc="upper right")

    idx_b, idx_k = [], []
    for m in mat_order:
        sig_y = MATERIALS[m]["plastic"][0][0]
        rho_g_cm3 = MATERIALS[m]["dens"] * 1e9
        mat_idx = sig_y / rho_g_cm3
        idx_b.append(float(sub_b.loc[m, "SEA_kJ_kg"]) / mat_idx)
        idx_k.append(float(sub_k.loc[m, "SEA_kJ_kg"]) / mat_idx)

    axes[1].bar(x - w / 2, idx_b, width=w, color="#636363", edgecolor="k", lw=0.45, label="Solid Cylinder")
    axes[1].bar(x + w / 2, idx_k, width=w, color="#1b9e77", edgecolor="k", lw=0.45, label="Hollow Tapered Pin")
    axes[1].axhline(0.568, color="#d62728", ls="--", lw=1.2, label=r"EPP Collapse ($0.55\text{–}0.58$)")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(mat_labels, rotation=18, ha="right")
    axes[1].set_ylim(0, 0.72)
    axes[1].set_ylabel(r"Normalized Efficiency $\mathrm{SEA} / (\sigma_y / \rho)$ (-)")
    axes[1].set_title("(b) Material-Index Collapse: EPP vs. Strain-Softening PLA")
    axes[1].legend(frameon=True, fontsize=8.0, loc="lower right")
    plt.tight_layout()
    fig.savefig(FIG_DIR / "fig8_multimaterial_synergy.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved updated fig8_multimaterial_synergy.png (+ SVG)")


def main():
    df_90 = load_clean_records(DATA_DIR / "doe_metrics.json")
    df_inf = load_clean_records(ROOT / "runs" / "infill" / "infill_metrics.json")
    df_98 = pd.concat([df_90, df_inf], ignore_index=True)

    rebuild_fig5_and_fig6(df_98)
    rebuild_fig9_all8_levels()
    rebuild_fig_p0_and_fig7(df_98)
    rebuild_fig8_multimaterial()
    print("\nALL STALE FIGURES REGENERATED CLEANLY IN TIMES NEW ROMAN (600 DPI + SVG)!")


if __name__ == "__main__":
    main()
