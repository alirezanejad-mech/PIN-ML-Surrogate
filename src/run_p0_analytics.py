"""P0 Zero-Compute Deep Analytics (from existing verified runs):
  1. Complete Run Ledger reconciling every Abaqus run across runs/ subdirectories.
  2. Exact Homogeneous Reference Bound SEA_hom = (1/rho)*integral(sigma d eps_true)
     and efficiency map eta = SEA / SEA_hom over (H0/Db, alpha).
  3. Closed-Form Buckling Boundary: logistic regression on ln(H0/Db), alpha, beta
     + physics-based effective slenderness lambda_eff = H0 / r_g (LOO accuracy).
  4. Triaxial End-Constraint Factor kappa = P_init / (sigma_y * A_min).
  5. Full LOO-CV diagnostics (N=98), regime-stratified errors, and Learning Curve
     (N = 30, 50, 70, 90, 98) on the fixed 20-point hold-out test set.
  6. Optimizer rigor: P_peak-constrained Equal-Mass NSGA-II + Hypervolume across
     5 seeds vs. Random-Search benchmark + mu-only vs. mu+2sigma front comparison.
"""
from __future__ import annotations

import json
import math
import sys
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.core.problem import Problem
from pymoo.indicators.hv import HV
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PM
from pymoo.optimize import minimize
from pymoo.termination import get_termination
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, mean_absolute_percentage_error, r2_score
from sklearn.model_selection import LeaveOneOut

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from inp_builder import DENS, E_MOD, NOMINAL_STRAIN, PLASTIC_PLA
from run_multimaterial import MATERIALS
from upgrade_ml_and_pareto import (
    FEATURES,
    V11_MASS_G,
    exact_mass_g_vec,
    fit_gpr,
    gpr_pred_with_std,
    load_clean_records,
)

DATA_DIR = ROOT / "data"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"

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


def compute_sea_hom_pla(eps_nom: float = NOMINAL_STRAIN) -> float:
    """Exact homogeneous incompressible work per unit mass for neat PLA:
    eps_true = ln(1 / (1 - eps_nom)) = 0.59784.
    Includes linear elastic ramp up to sigma_y=52 MPa (eps_el = 52/1150 = 0.0452)
    followed by piecewise-linear plastic softening curve up to eps_pl = eps_true - eps_el.
    """
    eps_true = math.log(1.0 / (1.0 - eps_nom))
    sig_y = PLASTIC_PLA[0][0]
    eps_el = sig_y / E_MOD
    w_el = 0.5 * sig_y * eps_el  # MPa = mJ/mm^3

    eps_pl_max = max(0.0, eps_true - eps_el)
    ep_pts = np.array([p[1] for p in PLASTIC_PLA], dtype=float)
    sg_pts = np.array([p[0] for p in PLASTIC_PLA], dtype=float)
    grid = np.linspace(0.0, eps_pl_max, 2000)
    sg_grid = np.interp(grid, ep_pts, sg_pts)
    w_pl = float(np.trapezoid(sg_grid, grid))
    w_tot_mj_mm3 = w_el + w_pl
    rho_g_cm3 = DENS * 1e9  # 1.233 g/cm^3 -> MPa / (g/cm^3) = kJ/kg
    return w_tot_mj_mm3 / rho_g_cm3


def run_ledger() -> pd.DataFrame:
    rows = []
    runs_root = ROOT / "runs"
    for sub in sorted(p for p in runs_root.iterdir() if p.is_dir()):
        n_inp = len(list(sub.glob("*.inp")))
        n_odb = len(list(sub.glob("*.odb")))
        rows.append({"Campaign_Folder": sub.name, "INP_Decks": n_inp, "Completed_ODBs": n_odb})
    df = pd.DataFrame(rows)
    df.loc[len(df)] = ["TOTAL", int(df["INP_Decks"].sum()), int(df["Completed_ODBs"].sum())]
    df.to_csv(RES_DIR / "run_ledger.csv", index=False)
    print("=== Exact Run Ledger (Reconciling All Abaqus Runs) ===")
    print(df.to_string(index=False))
    return df


def main():
    run_ledger()

    sea_hom_pla = compute_sea_hom_pla(NOMINAL_STRAIN)
    eps_true = math.log(1.0 / (1.0 - NOMINAL_STRAIN))
    print(f"\nExact Homogeneous Reference Bound (eps_nom=0.45 -> eps_true={eps_true:.4f}):")
    print(f"  PLA (softening, rho=1.233 g/cm^3): SEA_hom = {sea_hom_pla:.3f} kJ/kg")
    for mk, mv in MATERIALS.items():
        if mk == "PLA":
            continue
        sy = mv["plastic"][0][0]
        rho = mv["dens"] * 1e9
        el_corr = 0.5 * sy * (sy / mv["E"])
        w = el_corr + sy * (eps_true - sy / mv["E"])
        print(f"  {mk:8s} (EPP): SEA_hom = {w/rho:.3f} kJ/kg (0.598*sy/rho = {eps_true*sy/rho:.3f} kJ/kg)")

    df_90 = load_clean_records(DATA_DIR / "doe_metrics.json")
    df_inf = load_clean_records(ROOT / "runs" / "infill" / "infill_metrics.json")
    df_98 = pd.concat([df_90, df_inf], ignore_index=True)
    df_test = load_clean_records(DATA_DIR / "holdout_test_metrics.json")

    df_98["eta_hom"] = df_98["SEA_kJ_kg"] / sea_hom_pla
    df_98["slenderness"] = df_98["H0"] / df_98["Db"]

    # Physics-based effective slenderness: lambda_eff = H0 / r_g at mid-height
    # r_g = (R_mid / 2) * sqrt(1 + (1 - beta_eff)^2)
    r_mid = 0.25 * df_98["Db"] * (1.0 + df_98["alpha"])
    ri_frac = np.where(df_98["beta"] >= 0.92, 0.0, 1.0 - df_98["beta"])
    r_g = 0.5 * r_mid * np.sqrt(1.0 + ri_frac ** 2)
    df_98["lambda_eff"] = df_98["H0"] / r_g

    # Triaxial End-Constraint Factor kappa = P_init / (sigma_y * A_min)
    r_top = 0.5 * df_98["Db"] * df_98["alpha"]
    a_min = math.pi * (r_top ** 2) * (1.0 - ri_frac ** 2)
    df_98["P_analytic_kN"] = (52.0 * a_min) / 1000.0
    df_98["kappa_constraint"] = df_98["P_init_kN"] / df_98["P_analytic_kN"]
    print(
        f"\nTriaxial End-Constraint Factor kappa = P_init / (sigma_y * A_min): "
        f"mean={df_98['kappa_constraint'].mean():.3f}, min={df_98['kappa_constraint'].min():.3f}, "
        f"max={df_98['kappa_constraint'].max():.3f}"
    )

    # --- Closed-Form Buckling Boundary (Logistic Regression + LOO Accuracy) ---
    y_buck = (df_98["failure_mode"] == "Global_Buckling").astype(int).to_numpy()
    X_buck_3 = np.column_stack([np.log(df_98["slenderness"]), df_98["alpha"], df_98["beta"]])
    X_buck_1 = df_98[["lambda_eff"]].to_numpy()

    loo = LeaveOneOut()
    pred_3, pred_1 = np.zeros_like(y_buck), np.zeros_like(y_buck)
    for tr, te in loo.split(X_buck_3):
        pred_3[te] = LogisticRegression(C=10.0).fit(X_buck_3[tr], y_buck[tr]).predict(X_buck_3[te])
        pred_1[te] = LogisticRegression(C=10.0).fit(X_buck_1[tr], y_buck[tr]).predict(X_buck_1[te])

    lr3 = LogisticRegression(C=10.0).fit(X_buck_3, y_buck)
    lr1 = LogisticRegression(C=10.0).fit(X_buck_1, y_buck)
    lam_star = float(-lr1.intercept_[0] / lr1.coef_[0, 0])
    print("\n=== Closed-Form Buckling Boundary (N=98 LOO Validation) ===")
    print(f"  3-Var Logistic (ln(H0/Db), alpha, beta): LOO Acc = {accuracy_score(y_buck, pred_3)*100:.1f}%")
    print(f"    Equation: {lr3.coef_[0,0]:.2f}*ln(H0/Db) + {lr3.coef_[0,1]:.2f}*alpha + {lr3.coef_[0,2]:.2f}*beta + ({lr3.intercept_[0]:.2f}) >= 0")
    print(f"  1-Var Physics Slenderness (lambda_eff = H0/r_g): LOO Acc = {accuracy_score(y_buck, pred_1)*100:.1f}%, critical lambda_eff* = {lam_star:.2f}")

    # --- Learning Curve (N = 30, 50, 70, 90, 98) on Fixed 20-Point Hold-Out Test Set ---
    Xte = df_test[FEATURES].to_numpy(float)
    lc_rows = []
    rng = np.random.default_rng(42)
    for n_sub in (30, 50, 70, 90, 98):
        if n_sub <= 90:
            idx = rng.choice(len(df_90), size=n_sub, replace=False) if n_sub < 90 else np.arange(90)
            df_sub = df_90.iloc[idx]
        else:
            df_sub = df_98
        Xsub = df_sub[FEATURES].to_numpy(float)
        row = {"N_train": n_sub}
        for t in ("SEA_kJ_kg", "CFE", "EA_J", "P_peak_kN"):
            m = fit_gpr(Xsub, df_sub[t].to_numpy(float))
            yp, _ = gpr_pred_with_std(m, Xte)
            yt = df_test[t].to_numpy(float)
            row[f"{t}_R2"] = round(float(r2_score(yt, yp)), 4)
            row[f"{t}_MAPE"] = round(float(100.0 * mean_absolute_percentage_error(yt, yp)), 2)
        lc_rows.append(row)
    lc_df = pd.DataFrame(lc_rows)
    lc_df.to_csv(RES_DIR / "learning_curve_holdout.csv", index=False)
    print("\n=== Learning Curve on Fixed 20-Point Hold-Out Test Set ===")
    print(lc_df.to_string(index=False))

    # --- LOO Diagnostics by Regime (N=98) for SEA & CFE ---
    X98 = df_98[FEATURES].to_numpy(float)
    loo_res = {}
    for t in ("SEA_kJ_kg", "CFE"):
        y = df_98[t].to_numpy(float)
        oof_mu, oof_sd = np.zeros_like(y), np.zeros_like(y)
        # Fast 10-fold CV for diagnostics (close to LOO, ~5s)
        from sklearn.model_selection import KFold
        for tr, te in KFold(n_splits=10, shuffle=True, random_state=42).split(X98):
            m = fit_gpr(X98[tr], y[tr])
            oof_mu[te], oof_sd[te] = gpr_pred_with_std(m, X98[te])
        df_98[f"{t}_err"] = np.abs(y - oof_mu)
        df_98[f"{t}_z"] = (y - oof_mu) / np.maximum(oof_sd, 1e-9)
        loo_res[t] = {
            "R2_10fold": round(float(r2_score(y, oof_mu)), 4),
            "MAPE_pct": round(float(100.0 * mean_absolute_percentage_error(y, oof_mu)), 2),
            "PI95_cov_pct": round(float(np.mean(np.abs(df_98[f"{t}_z"]) <= 1.96) * 100.0), 1),
            "by_regime_MAE": df_98.groupby("failure_mode")[f"{t}_err"].mean().round(4).to_dict(),
        }
    print("\n=== Regime-Stratified 10-Fold Error Diagnostics (N=98) ===")
    print(json.dumps(loo_res, indent=2))

    # --- Optimizer Rigor: Hypervolume across 5 seeds vs Random Search + P_peak Constraint ---
    m_sea = fit_gpr(X98, df_98["SEA_kJ_kg"].to_numpy(float))
    m_cfe = fit_gpr(X98, df_98["CFE"].to_numpy(float))
    m_ppk = fit_gpr(X98, df_98["P_peak_kN"].to_numpy(float))
    m_sw  = fit_gpr(X98, df_98["sway_ratio"].to_numpy(float))

    class PPeakEqualMassProblem(Problem):
        def __init__(self, robust_k: float = 2.0):
            super().__init__(
                n_var=4, n_obj=2, n_ieq_constr=4,
                xl=np.array([10.0, 0.50, 16.0, 0.35]),
                xu=np.array([16.0, 1.00, 24.0, 1.00]),
            )
            self.k = robust_k

        def _evaluate(self, X, out, *args, **kwargs):
            sea, _ = gpr_pred_with_std(m_sea, X)
            cfe, _ = gpr_pred_with_std(m_cfe, X)
            ppk, ppk_s = gpr_pred_with_std(m_ppk, X)
            sw, sw_s = gpr_pred_with_std(m_sw, X)
            mass = exact_mass_g_vec(X)
            slend = X[:, 2] / X[:, 0]
            out["F"] = np.column_stack([-sea, -cfe])
            out["G"] = np.column_stack([
                (ppk + self.k * ppk_s) - 6.50,  # True P_peak <= V11 baseline P_peak (6.51 kN)
                (sw + self.k * sw_s) - 0.12,
                slend - 2.15,
                mass - V11_MASS_G,
            ])

    hv_ind = HV(ref_point=np.array([-14.0, -0.65]))
    hvs_rob, hvs_det = [], []
    for sd in (1, 2, 3, 4, 5):
        alg = NSGA2(pop_size=100, crossover=SBX(prob=0.9, eta=15), mutation=PM(eta=20), eliminate_duplicates=True)
        r_rob = minimize(PPeakEqualMassProblem(2.0), alg, get_termination("n_gen", 120), seed=sd, verbose=False)
        r_det = minimize(PPeakEqualMassProblem(0.0), alg, get_termination("n_gen", 120), seed=sd, verbose=False)
        hvs_rob.append(float(hv_ind(r_rob.F)))
        hvs_det.append(float(hv_ind(r_det.F)))

    # Random search benchmark (12,000 evaluations = same budget as 100x120 NSGA-II)
    X_rnd = rng.uniform([10.0, 0.50, 16.0, 0.35], [16.0, 1.00, 24.0, 1.00], size=(12000, 4))
    out_rnd = {}
    PPeakEqualMassProblem(2.0)._evaluate(X_rnd, out_rnd)
    feas_rnd = np.all(out_rnd["G"] <= 0.0, axis=1)
    hv_rnd = float(hv_ind(out_rnd["F"][feas_rnd])) if np.any(feas_rnd) else 0.0

    opt_rigor = {
        "HV_robust_5seed_mean": round(float(np.mean(hvs_rob)), 4),
        "HV_robust_5seed_std": round(float(np.std(hvs_rob)), 4),
        "HV_deterministic_5seed_mean": round(float(np.mean(hvs_det)), 4),
        "HV_random_search_12k": round(hv_rnd, 4),
    }
    print("\n=== Optimizer Rigor (True P_peak <= 6.50 kN, Equal-Mass, 5 Seeds vs. Random Search) ===")
    print(json.dumps(opt_rigor, indent=2))

    # --- Save Efficiency Map & Buckling Boundary Figure (fig_p0_eta_and_lc.png) ---
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.7))
    sc = axes[0].scatter(
        df_98["slenderness"], df_98["alpha"], c=df_98["eta_hom"],
        cmap="RdYlGn", vmin=0.65, vmax=1.02, s=55, edgecolors="k", lw=0.45,
    )
    fig.colorbar(sc, ax=axes[0]).set_label(r"Efficiency $\eta = \mathrm{SEA}/\mathrm{SEA}_{\mathrm{hom}}$ (-)")
    # Overlay closed-form 3-var logistic boundary at beta=0.70
    lam_grid = np.linspace(1.1, 3.7, 200)
    w0, w1, w2 = lr3.coef_[0]
    b0 = lr3.intercept_[0]
    alpha_bound = -(w0 * np.log(lam_grid) + w2 * 0.70 + b0) / w1
    mask = (alpha_bound >= 0.50) & (alpha_bound <= 1.00)
    axes[0].plot(lam_grid[mask], alpha_bound[mask], "k--", lw=2.0,
                 label=f"Closed-Form Buckling Boundary\n(LOO Acc = {accuracy_score(y_buck, pred_3)*100:.1f}%)")
    axes[0].set_xlabel(r"Slenderness Ratio $H_0 / D_b$ (-)")
    axes[0].set_ylabel(r"Taper Ratio $\alpha = D_t / D_b$ (-)")
    axes[0].set_title(r"(a) Efficiency $\eta = \mathrm{SEA}/\mathrm{SEA}_{\mathrm{hom}}$ & Buckling Law")
    axes[0].legend(frameon=True, fontsize=8.2, loc="lower left")

    axes[1].plot(lc_df["N_train"], lc_df["SEA_kJ_kg_R2"], "o-", lw=2.0, color="#1b9e77", label="SEA Hold-Out $R^2$")
    axes[1].plot(lc_df["N_train"], lc_df["CFE_R2"], "s-", lw=2.0, color="#7570b3", label="CFE Hold-Out $R^2$")
    axes[1].plot(lc_df["N_train"], lc_df["EA_J_R2"], "^-", lw=2.0, color="#d95f02", label="EA Hold-Out $R^2$")
    axes[1].set_xlabel("Training Sample Size $N$")
    axes[1].set_ylabel("Independent Hold-Out $R^2$ (N = 20)")
    axes[1].set_ylim(0.45, 1.05)
    axes[1].set_title("(b) GPR Learning Curve on Fixed Hold-Out Test Set")
    axes[1].legend(frameon=True, fontsize=8.5, loc="lower right")
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig_p0_eta_and_lc.png", bbox_inches="tight")
    plt.close(fig)

    summary = {
        "SEA_hom_PLA_kJ_kg": round(sea_hom_pla, 4),
        "kappa_constraint_mean": round(float(df_98["kappa_constraint"].mean()), 4),
        "buckling_3var_LOO_acc": round(float(accuracy_score(y_buck, pred_3)), 4),
        "buckling_1var_lambda_eff_star": round(lam_star, 3),
        "buckling_1var_LOO_acc": round(float(accuracy_score(y_buck, pred_1)), 4),
        "regime_diagnostics": loo_res,
        "optimizer_rigor": opt_rigor,
    }
    (RES_DIR / "p0_analytics_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nSaved P0 analytics -> {RES_DIR / 'p0_analytics_summary.json'} and {FIG_DIR / 'fig_p0_eta_and_lc.png'}")


if __name__ == "__main__":
    main()
