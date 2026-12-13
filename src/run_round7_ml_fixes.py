"""Step 2 of Round-7 Closure (Zero Abaqus Runs):
1. Fixes B3: Recompute Global Sobol Indices (S1, ST, n_base=2048) AND KernelSHAP
   directly on Direct Matern-5/2 GPR for P_init, EA, SEA, and CFE (NOT SEA_PI/CFE_PI!),
   saving results/sobol_direct_gpr_indices.csv and regenerating fig3_shap_analysis.png + SVG.
2. Fixes B8: Benchmark ALL 4 models (Direct GPR, RBF-SVR, XGBoost, Random Forest)
   trained on N=98 against the 20-point post-selection hold-out set (P_init, EA, SEA, CFE),
   AND validate the two Direct-GPR constraint surrogates (P_peak_kN and sway_ratio)
   on the 20-point hold-out set (R2, RMSE, MAPE, 95% PI coverage & mean half-width).
3. Fixes Section 3 Random Search: Equal-budget 5-seed Random Search (25,200 evals/seed =
   140 pop x 180 gen) matching NSGA-II evaluation budget, saving results/round7_ml_audit.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import shap
from pymoo.indicators.hv import HV
from sklearn.metrics import (
    mean_absolute_percentage_error,
    r2_score,
    root_mean_squared_error,
)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from plot_style_structures import apply_structures_style
apply_structures_style(lock=True, also_save_svg=True)

from inp_builder import DENS
from mesher import analytical_volume_mm3
from train_surrogates import make_regressors
from upgrade_ml_and_pareto import (
    FEATURE_LABELS, FEATURES, compute_sobol_indices, fit_gpr, gpr_pred_with_std,
    load_clean_records,
)

DATA_DIR = ROOT / "data"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"


def main():
    df_90 = load_clean_records(DATA_DIR / "doe_metrics.json")
    df_inf = load_clean_records(ROOT / "runs" / "infill" / "infill_metrics.json")
    df_tr = pd.concat([df_90, df_inf], ignore_index=True)
    df_te = load_clean_records(DATA_DIR / "holdout_test_metrics.json")

    X98 = df_tr[FEATURES].to_numpy(float)
    Xte = df_te[FEATURES].to_numpy(float)

    # 1. Fit Direct Matern-5/2 GPR for all 6 targets (4 primary + 2 constraint targets)
    gpr_models = {
        t: fit_gpr(X98, df_tr[t].to_numpy(float))
        for t in ("P_init_kN", "EA_J", "SEA_kJ_kg", "CFE", "P_peak_kN", "sway_ratio")
    }

    # --- Recompute Sobol & KernelSHAP strictly on Direct GPR ---
    sobol_fns = {
        "P_init_kN": lambda X: gpr_pred_with_std(gpr_models["P_init_kN"], X)[0],
        "EA_J":      lambda X: gpr_pred_with_std(gpr_models["EA_J"], X)[0],
        "SEA_kJ_kg": lambda X: gpr_pred_with_std(gpr_models["SEA_kJ_kg"], X)[0],
        "CFE":       lambda X: gpr_pred_with_std(gpr_models["CFE"], X)[0],
    }
    sobol_rows = []
    sobol_dict = {}
    for t, fn in sobol_fns.items():
        s1, st = compute_sobol_indices(fn, n_base=2048, seed=42)
        sobol_dict[t] = (s1, st)
        for f, v1, vt in zip(FEATURES, s1, st):
            sobol_rows.append({"Target": t, "Feature": f, "S1": round(float(v1), 4), "ST": round(float(vt), 4)})
    sobol_df = pd.DataFrame(sobol_rows)
    sobol_df.to_csv(RES_DIR / "sobol_direct_gpr_indices.csv", index=False)
    print("\n=== Direct-GPR Global Sobol Indices (No _PI) ===")
    print(sobol_df.to_string(index=False))

    # Regenerate fig3_shap_analysis.png strictly with Direct GPR
    bg = shap.kmeans(X98, 25)
    fig, axes = plt.subplots(2, 4, figsize=(15.5, 7.8))
    t_labels = {
        "P_init_kN": r"$P_{\mathrm{init}}$ (kN)",
        "EA_J":      r"EA (J)",
        "SEA_kJ_kg": r"SEA (kJ/kg)",
        "CFE":       r"CFE (-)",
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
            ax_top.scatter(vals, pos + jitter, c=fnorm, cmap="coolwarm", s=16, alpha=0.85, edgecolors="none")
        ax_top.axvline(0.0, color="k", lw=0.8, ls="--")
        ax_top.set_yticks(range(4))
        ax_top.set_yticklabels([FEATURE_LABELS[i] for i in order], fontsize=8.8)
        ax_top.set_xlabel("Direct-GPR KernelSHAP")
        ax_top.set_title(f"({chr(97+idx)}) {t_labels[t]}")

        ax_bot = axes[1, idx]
        s1, st = sobol_dict[t]
        y_pos = np.arange(4)
        w = 0.35
        ax_bot.barh(y_pos - w / 2, s1[order], height=w, color="#2171b5", edgecolor="k", lw=0.45, label=r"First-Order $S_1$")
        ax_bot.barh(y_pos + w / 2, st[order], height=w, color="#6baed6", edgecolor="k", lw=0.45, label=r"Total-Effect $S_T$")
        ax_bot.set_yticks(y_pos)
        ax_bot.set_yticklabels([FEATURE_LABELS[i] for i in order], fontsize=8.8)
        ax_bot.set_xlim(0.0, 1.05)
        ax_bot.set_xlabel("Direct-GPR Sobol Index")
        if idx == 3:
            ax_bot.legend(frameon=True, fontsize=8.0, loc="lower right")
    plt.tight_layout()
    fig.savefig(FIG_DIR / "fig3_shap_analysis.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved Direct-GPR fig3_shap_analysis.png (+ SVG)")

    # 2. All-4-Model Post-Selection Hold-Out Benchmark
    all4_rows = []
    for t in ("P_init_kN", "EA_J", "SEA_kJ_kg", "CFE"):
        yt = df_te[t].to_numpy(float)
        ytr = df_tr[t].to_numpy(float)
        regs = make_regressors(random_state=42)
        for mname, mdl in regs.items():
            mdl.fit(X98, ytr)
            yp = mdl.predict(Xte)
            all4_rows.append({
                "Target": t,
                "Model": mname,
                "Holdout_R2": round(float(r2_score(yt, yp)), 4),
                "Holdout_RMSE": round(float(root_mean_squared_error(yt, yp)), 4),
                "Holdout_MAPE_pct": round(float(100.0 * mean_absolute_percentage_error(yt, yp)), 2),
            })
    all4_df = pd.DataFrame(all4_rows)
    all4_df.to_csv(RES_DIR / "holdout_all4_models.csv", index=False)
    print("\n=== All 4 Surrogates on 20-Point Hold-Out Set (Trained on N=98) ===")
    print(all4_df.to_string(index=False))

    # Constraint surrogates validation (P_peak_kN and sway_ratio)
    constr_rows = []
    for t in ("P_peak_kN", "sway_ratio"):
        yt = df_te[t].to_numpy(float)
        yd, sd = gpr_pred_with_std(gpr_models[t], Xte)
        cov = float(np.mean(np.abs(yt - yd) <= 1.96 * sd) * 100.0)
        hw = float(np.mean(1.96 * sd))
        mape = float(100.0 * mean_absolute_percentage_error(yt, np.maximum(yd, 1e-6))) if t == "P_peak_kN" else None
        constr_rows.append({
            "Target": t,
            "Holdout_R2": round(float(r2_score(yt, yd)), 4),
            "Holdout_RMSE": round(float(root_mean_squared_error(yt, yd)), 4),
            "Holdout_MAPE_pct": round(mape, 2) if mape is not None else None,
            "PI95_Coverage_pct": round(cov, 1),
            "Mean_PI95_HalfWidth": round(hw, 4),
        })
    print("\n=== Constraint Surrogates on 20-Point Hold-Out Set (Direct GPR) ===")
    print(pd.DataFrame(constr_rows).to_string(index=False))

    # 3. Equal-Budget 5-Seed Random Search vs NSGA-II (25,200 evals/seed = 140 pop x 180 gen, exact TruePPeakProblem)
    from pymoo.algorithms.moo.nsga2 import NSGA2
    from pymoo.core.problem import Problem
    from pymoo.operators.crossover.sbx import SBX
    from pymoo.operators.mutation.pm import PM
    from pymoo.optimize import minimize
    from pymoo.termination import get_termination

    lo = np.array([10.0, 0.50, 16.0, 0.35], dtype=float)
    hi = np.array([16.0, 1.00, 24.0, 1.00], dtype=float)
    hv_ind = HV(ref_point=np.array([-14.0, -0.65]))

    class TruePPeakProblem(Problem):
        def __init__(self, k_std: float = 2.0):
            super().__init__(n_var=4, n_obj=2, n_ieq_constr=4, xl=lo, xu=hi)
            self.k_std = k_std

        def _evaluate(self, X, out, *args, **kwargs):
            sea_m, _ = gpr_pred_with_std(gpr_models["SEA_kJ_kg"], X)
            cfe_m, _ = gpr_pred_with_std(gpr_models["CFE"], X)
            ppk_m, ppk_s = gpr_pred_with_std(gpr_models["P_peak_kN"], X)
            sw_m, sw_s = gpr_pred_with_std(gpr_models["sway_ratio"], X)
            masses = np.array([analytical_volume_mm3(*r) * DENS * 1e6 for r in X])
            slend = X[:, 2] / X[:, 0]
            out["F"] = np.column_stack([-sea_m, -cfe_m])
            out["G"] = np.column_stack([
                (ppk_m + self.k_std * ppk_s) - 6.50,
                (sw_m + self.k_std * sw_s) - 0.12,
                slend - 2.15,
                masses - 2.84504,
            ])

    nsga_rob_hvs, nsga_det_hvs = [], []
    for sd in [1, 2, 3, 4, 5]:
        alg = NSGA2(pop_size=140, crossover=SBX(prob=0.9, eta=15), mutation=PM(eta=20), eliminate_duplicates=True)
        r_rob = minimize(TruePPeakProblem(2.0), alg, get_termination("n_gen", 180), seed=sd, verbose=False)
        r_det = minimize(TruePPeakProblem(0.0), alg, get_termination("n_gen", 180), seed=sd, verbose=False)
        nsga_rob_hvs.append(float(hv_ind(r_rob.F)))
        nsga_det_hvs.append(float(hv_ind(r_det.F)))

    rs_hvs, rs_feas = [], []
    for seed in [11, 22, 33, 44, 55]:
        rng = np.random.default_rng(seed)
        Xr = rng.uniform(lo, hi, size=(25200, 4))
        out_r = {}
        TruePPeakProblem(2.0)._evaluate(Xr, out_r)
        feas = np.all(out_r["G"] <= 0.0, axis=1)
        rs_feas.append(int(np.sum(feas)))
        rs_hvs.append(float(hv_ind(out_r["F"][feas])))

    audit = {
        "sobol_direct_gpr": sobol_rows,
        "holdout_all4_models": all4_rows,
        "constraint_surrogates_holdout": constr_rows,
        "nsga2_25200_5seed": {
            "evals_per_seed": 25200,
            "rob_hvs": [round(v, 4) for v in nsga_rob_hvs],
            "rob_hv_mean": round(float(np.mean(nsga_rob_hvs)), 4),
            "rob_hv_std": round(float(np.std(nsga_rob_hvs)), 4),
            "det_hv_mean": round(float(np.mean(nsga_det_hvs)), 4),
        },
        "random_search_25200_5seed": {
            "evals_per_seed": 25200,
            "hvs": [round(v, 4) for v in rs_hvs],
            "hv_mean": round(float(np.mean(rs_hvs)), 4),
            "hv_std": round(float(np.std(rs_hvs)), 4),
            "feasible_mean": round(float(np.mean(rs_feas)), 1),
        },
    }
    (RES_DIR / "round7_ml_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print("\n=== Equal-Budget (25,200 evals) 5-Seed Random Search ===")
    print(json.dumps(audit["random_search_25200_5seed"], indent=2))
    print("Saved -> results/round7_ml_audit.json")


if __name__ == "__main__":
    main()
