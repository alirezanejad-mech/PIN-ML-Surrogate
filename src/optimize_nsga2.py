"""Multi-Objective Optimization (NSGA-II) with Stability-Aware Anti-Buckling Constraint:
  Maximize SEA and CFE
  Subject to:
    1) P_init <= 6.0 kN  (peak load safety limit, matching V11 baseline)
    2) P_RF(Global_Buckling | x) <= 0.15  (classifier-based buckling avoidance)
    3) sway_ratio_GPR(x) <= 0.15          (lateral sway <= 15% of Db)

Also computes the P_init-only Pareto front for direct comparison, and performs
closed-loop Abaqus/Standard verification on 3 stability-aware Pareto designs:
  - safe_max_sea
  - safe_knee (TOPSIS balanced optimum)
  - safe_max_cfe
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
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.core.problem import Problem
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PM
from pymoo.optimize import minimize
from pymoo.termination import get_termination
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
from sklearn.metrics import r2_score
from sklearn.model_selection import KFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import make_meta, run_batch

DATA_CSV = ROOT / "data" / "doe_dataset.csv"
PILOT_JSON = ROOT / "runs" / "pilot" / "pilot_metrics.json"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"
VER_DIR = ROOT / "runs" / "verify"
VER_DIR.mkdir(parents=True, exist_ok=True)

P_INIT_MAX_KN = 6.00
P_BUCK_MAX = 0.08
SWAY_RATIO_MAX = 0.08
SLENDERNESS_MAX = 2.15

XL = np.array([10.0, 0.50, 16.0, 0.35], dtype=float)
XU = np.array([16.0, 1.00, 40.0, 1.00], dtype=float)
FEATURES = ["Db", "alpha", "H0", "beta"]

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


class TaperedPinProblem(Problem):
    """P_init-only constrained NSGA-II problem (for baseline Pareto comparison)."""
    def __init__(self, m_sea, m_cfe, m_pinit, p_init_max: float = P_INIT_MAX_KN):
        super().__init__(n_var=4, n_obj=2, n_ieq_constr=1, xl=XL, xu=XU)
        self.m_sea = m_sea
        self.m_cfe = m_cfe
        self.m_pinit = m_pinit
        self.p_init_max = p_init_max

    def _evaluate(self, X, out, *args, **kwargs):
        sea = self.m_sea.predict(X)
        cfe = self.m_cfe.predict(X)
        pinit = self.m_pinit.predict(X)
        out["F"] = np.column_stack([-sea, -cfe])
        out["G"] = np.column_stack([pinit - self.p_init_max])


class BucklingSafePinProblem(Problem):
    """Stability-aware NSGA-II: P_init <= 6.0 kN AND Global_Buckling avoidance."""
    def __init__(
        self,
        m_sea,
        m_cfe,
        m_pinit,
        m_sway,
        clf,
        buck_class_idx: int,
        p_init_max: float = P_INIT_MAX_KN,
        p_buck_max: float = P_BUCK_MAX,
        sway_max: float = SWAY_RATIO_MAX,
        slenderness_max: float = SLENDERNESS_MAX,
    ):
        super().__init__(n_var=4, n_obj=2, n_ieq_constr=4, xl=XL, xu=XU)
        self.m_sea = m_sea
        self.m_cfe = m_cfe
        self.m_pinit = m_pinit
        self.m_sway = m_sway
        self.clf = clf
        self.buck_idx = buck_class_idx
        self.p_init_max = p_init_max
        self.p_buck_max = p_buck_max
        self.sway_max = sway_max
        self.slenderness_max = slenderness_max

    def _evaluate(self, X, out, *args, **kwargs):
        sea = self.m_sea.predict(X)
        cfe = self.m_cfe.predict(X)
        pinit = self.m_pinit.predict(X)
        p_buck = self.clf.predict_proba(X)[:, self.buck_idx]
        sway_r = self.m_sway.predict(X)
        slenderness = X[:, 2] / X[:, 0]  # H0 / Db
        out["F"] = np.column_stack([-sea, -cfe])
        out["G"] = np.column_stack([
            pinit - self.p_init_max,
            p_buck - self.p_buck_max,
            sway_r - self.sway_max,
            slenderness - self.slenderness_max,
        ])


def fit_sway_gpr(df: pd.DataFrame):
    """Fit a GPR surrogate for normalized lateral sway (max_sway_x_mm / Db)."""
    X = df[FEATURES].to_numpy(dtype=float)
    y = (df["max_sway_x_mm"] / df["Db"]).to_numpy(dtype=float)

    def make_gpr():
        kernel = (
            ConstantKernel(1.0, (1e-3, 1e3))
            * Matern(length_scale=np.ones(4), length_scale_bounds=(1e-2, 1e2), nu=2.5)
            + WhiteKernel(noise_level=1e-4, noise_level_bounds=(1e-8, 1e0))
        )
        return Pipeline([
            ("scaler", StandardScaler()),
            ("gpr", GaussianProcessRegressor(
                kernel=kernel, normalize_y=True, n_restarts_optimizer=6, random_state=42
            )),
        ])

    kf = KFold(n_splits=5, shuffle=True, random_state=42)
    oof = np.zeros_like(y)
    for tr, te in kf.split(X):
        m = make_gpr()
        m.fit(X[tr], y[tr])
        oof[te] = m.predict(X[te])
    r2 = float(r2_score(y, oof))
    final_m = make_gpr()
    final_m.fit(X, y)
    print(f"Sway-Ratio (max_sway_x / Db) GPR 5-Fold CV R2 = {r2:.4f}")
    return final_m


def select_surrogate(bundle: dict, target: str):
    cv_df = pd.read_csv(RES_DIR / "cv_metrics.csv")
    sub = cv_df[cv_df["Target"] == target].set_index("Model")
    best_name = bundle["best_models"][target][0]
    best_r2 = float(sub.loc[best_name, "R2_mean"])
    gpr_r2 = float(sub.loc["GPR (Kriging)", "R2_mean"])
    if gpr_r2 >= best_r2 - 0.015:
        return "GPR (Kriging)", bundle["all_fitted"][target]["GPR (Kriging)"]
    return best_name, bundle["best_models"][target][1]


def run_nsga2(problem: Problem, pop_size: int = 140, n_gen: int = 180, seed: int = 42):
    alg = NSGA2(
        pop_size=pop_size,
        crossover=SBX(prob=0.9, eta=15),
        mutation=PM(eta=20),
        eliminate_duplicates=True,
    )
    res = minimize(problem, alg, get_termination("n_gen", n_gen), seed=seed, verbose=False)
    X_pf = np.atleast_2d(res.X)
    F_pf = np.atleast_2d(res.F)
    sea_pf = -F_pf[:, 0]
    cfe_pf = -F_pf[:, 1]
    order = np.argsort(sea_pf)
    return X_pf[order], sea_pf[order], cfe_pf[order]


def main():
    bundle = joblib.load(RES_DIR / "models.joblib")
    doe_df = pd.read_csv(DATA_CSV)
    pilot_data = json.loads(PILOT_JSON.read_text(encoding="utf-8"))
    v11_base = pilot_data["pilot_v11_base"]

    name_sea, m_sea = select_surrogate(bundle, "SEA_kJ_kg")
    name_cfe, m_cfe = select_surrogate(bundle, "CFE")
    name_pinit, m_pinit = select_surrogate(bundle, "P_init_kN")
    _, m_ea = select_surrogate(bundle, "EA_J")

    clf_info = bundle["classifier_info"]
    clf = clf_info["classifier"]
    le = clf_info["label_encoder"]
    buck_idx = list(le.classes_).index("Global_Buckling")
    m_sway = fit_sway_gpr(doe_df)

    print(f"NSGA-II Surrogates: SEA={name_sea}, CFE={name_cfe}, P_init={name_pinit}")

    # 1. Baseline P_init-only Pareto (for comparison overlay)
    X_unc, sea_unc, cfe_unc = run_nsga2(TaperedPinProblem(m_sea, m_cfe, m_pinit))

    # 2. Stability-Aware (Buckling-Safe) Pareto
    safe_prob = BucklingSafePinProblem(m_sea, m_cfe, m_pinit, m_sway, clf, buck_idx)
    X_safe, sea_safe, cfe_safe = run_nsga2(safe_prob)

    pinit_safe = m_pinit.predict(X_safe)
    ea_safe = m_ea.predict(X_safe)
    pbuck_safe = clf.predict_proba(X_safe)[:, buck_idx]
    sway_safe = m_sway.predict(X_safe)
    mode_safe = le.inverse_transform(clf.predict(X_safe))

    pf_safe_df = pd.DataFrame({
        "Db": X_safe[:, 0],
        "alpha": X_safe[:, 1],
        "H0": X_safe[:, 2],
        "beta": X_safe[:, 3],
        "SEA_pred": sea_safe,
        "CFE_pred": cfe_safe,
        "P_init_pred": pinit_safe,
        "EA_pred": ea_safe,
        "P_buckling_pred": pbuck_safe,
        "sway_ratio_pred": sway_safe,
        "mode_pred": mode_safe,
    })
    pf_safe_df.to_csv(RES_DIR / "pareto_front_buckling_safe.csv", index=False)
    print(
        f"Found {len(pf_safe_df)} Buckling-Safe Pareto designs "
        f"(SEA=[{sea_safe.min():.2f}, {sea_safe.max():.2f}] kJ/kg, "
        f"CFE=[{cfe_safe.min():.3f}, {cfe_safe.max():.3f}], "
        f"max P_buck={pbuck_safe.max():.3f})."
    )

    # Select 3 representative buckling-safe designs: Max-SEA, Knee (TOPSIS), Max-CFE
    sea_norm = (sea_safe - sea_safe.min()) / max(sea_safe.max() - sea_safe.min(), 1e-9)
    cfe_norm = (cfe_safe - cfe_safe.min()) / max(cfe_safe.max() - cfe_safe.min(), 1e-9)
    utopia_dist = np.hypot(1.0 - sea_norm, 1.0 - cfe_norm)

    idx_max_sea = int(np.argmax(sea_safe))
    idx_max_cfe = int(np.argmax(cfe_safe))
    idx_knee = int(np.argmin(utopia_dist))

    selected = [
        ("safe_max_sea", idx_max_sea),
        ("safe_knee",    idx_knee),
        ("safe_max_cfe", idx_max_cfe),
    ]

    manifest = []
    pred_lookup = {}
    for label, idx in selected:
        row = pf_safe_df.iloc[idx]
        m = make_meta(label, Db=row["Db"], alpha=row["alpha"], H0=row["H0"], beta=row["beta"])
        manifest.append(m)
        pred_lookup[label] = {
            "Db": round(float(row["Db"]), 4),
            "alpha": round(float(row["alpha"]), 4),
            "H0": round(float(row["H0"]), 4),
            "beta": round(float(row["beta"]), 4),
            "SEA_pred": round(float(row["SEA_pred"]), 4),
            "CFE_pred": round(float(row["CFE_pred"]), 5),
            "P_init_pred": round(float(row["P_init_pred"]), 4),
            "EA_pred": round(float(row["EA_pred"]), 4),
            "P_buckling_pred": round(float(row["P_buckling_pred"]), 4),
            "sway_ratio_pred": round(float(row["sway_ratio_pred"]), 4),
        }

    manifest_path = VER_DIR / "verify_safe_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("\n=== Running Direct Abaqus/Standard Verification for 3 Buckling-Safe Pareto Designs ===", flush=True)
    run_batch(manifest, VER_DIR, max_workers=3, cpus_per_job=2, do_datacheck=True)

    ver_json = VER_DIR / "verify_safe_metrics.json"
    cmd = f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{VER_DIR}" "{manifest_path}" "{ver_json}"'
    proc = subprocess.run(cmd, shell=True, text=True)
    if proc.returncode != 0:
        sys.exit(proc.returncode)

    ver_data = json.loads(ver_json.read_text(encoding="utf-8"))

    comp_rows = []
    for label, _ in selected:
        p = pred_lookup[label]
        f = ver_data[label]
        comp_rows.append({
            "Design": label,
            "Db_mm": p["Db"],
            "alpha": p["alpha"],
            "H0_mm": p["H0"],
            "beta": p["beta"],
            "SEA_ML": p["SEA_pred"],
            "SEA_FEA": f["SEA_kJ_kg"],
            "SEA_err_pct": round(100.0 * abs(p["SEA_pred"] - f["SEA_kJ_kg"]) / max(f["SEA_kJ_kg"], 1e-9), 2),
            "CFE_ML": p["CFE_pred"],
            "CFE_FEA": f["CFE"],
            "CFE_err_pct": round(100.0 * abs(p["CFE_pred"] - f["CFE"]) / max(f["CFE"], 1e-9), 2),
            "Pinit_ML": p["P_init_pred"],
            "Pinit_FEA": f["P_init_kN"],
            "Pinit_err_pct": round(100.0 * abs(p["P_init_pred"] - f["P_init_kN"]) / max(f["P_init_kN"], 1e-9), 2),
            "EA_FEA_J": f["EA_J"],
            "sway_FEA_mm": f["max_sway_x_mm"],
            "ALLSD_pct": f["ALLSD_pct"],
            "Failure_Mode_FEA": f["failure_mode"],
        })
    comp_df = pd.DataFrame(comp_rows)
    comp_df.to_csv(RES_DIR / "verification_buckling_safe.csv", index=False)
    print("\n=== Buckling-Safe ML Prediction vs. Direct Abaqus/Standard FEA Verification ===")
    print(comp_df.to_string(index=False))

    # --- Figure 5: Comparison of Unconstrained-Mode vs. Buckling-Safe Pareto Front ---
    fig, ax = plt.subplots(figsize=(8.0, 5.6))
    is_buck = doe_df["failure_mode"] == "Global_Buckling"
    is_p_ok = doe_df["P_init_kN"] <= P_INIT_MAX_KN

    ax.scatter(doe_df.loc[is_buck, "CFE"], doe_df.loc[is_buck, "SEA_kJ_kg"],
               c="#f4a582", s=34, alpha=0.75, marker="x", linewidths=1.2,
               label="DoE: Global Buckling (excluded)")
    ax.scatter(doe_df.loc[(~is_buck) & (~is_p_ok), "CFE"], doe_df.loc[(~is_buck) & (~is_p_ok), "SEA_kJ_kg"],
               c="#cccccc", s=32, alpha=0.65,
               label=f"DoE: Stable but $P_{{init}} > {P_INIT_MAX_KN:.1f}$ kN")
    ax.scatter(doe_df.loc[(~is_buck) & is_p_ok, "CFE"], doe_df.loc[(~is_buck) & is_p_ok, "SEA_kJ_kg"],
               c="#6baed6", s=44, alpha=0.85, edgecolors="k", linewidths=0.35,
               label=f"DoE: Feasible & Buckling-Safe")

    ax.plot(cfe_unc, sea_unc, color="#888888", lw=1.6, ls="--",
            label="NSGA-II Pareto ($P_{init}$ only, allows buckling)")
    ax.plot(cfe_safe, sea_safe, color="#d62728", lw=2.5,
            label="NSGA-II Buckling-Safe Pareto Front")

    ax.scatter([v11_base["CFE"]], [v11_base["SEA_kJ_kg"]],
               marker="*", s=230, color="#ff7f0e", edgecolors="k", linewidths=0.8, zorder=7,
               label=f"V11 Baseline (SEA={v11_base['SEA_kJ_kg']:.2f}, CFE={v11_base['CFE']:.3f})")

    ver_styles = {
        "safe_max_sea": ("^", "#2ca02c", "Safe Max-SEA"),
        "safe_knee":    ("D", "#9467bd", "Safe Knee (TOPSIS)"),
        "safe_max_cfe": ("s", "#1f77b4", "Safe Max-CFE"),
    }
    for label, _ in selected:
        mk, col, short = ver_styles[label]
        p = pred_lookup[label]
        f = ver_data[label]
        ax.scatter([p["CFE_pred"]], [p["SEA_pred"]], marker=mk, s=90, facecolors="none",
                   edgecolors=col, linewidths=1.8, zorder=8)
        ax.scatter([f["CFE"]], [f["SEA_kJ_kg"]], marker=mk, s=95, color=col,
                   edgecolors="k", linewidths=0.7, zorder=9,
                   label=f"{short} FEA (SEA={f['SEA_kJ_kg']:.2f}, CFE={f['CFE']:.3f})")
        ax.annotate("", xy=(f["CFE"], f["SEA_kJ_kg"]), xytext=(p["CFE_pred"], p["SEA_pred"]),
                    arrowprops=dict(arrowstyle="->", color=col, lw=1.2))

    ax.set_xlabel("Crush Force Efficiency, CFE (-)")
    ax.set_ylabel("Specific Energy Absorption, SEA (kJ/kg)")
    ax.set_title(
        f"Stability-Aware NSGA-II Pareto Front & Abaqus Verification\n"
        f"($P_{{init}} \\leq {P_INIT_MAX_KN:.1f}$ kN, $P(\\mathrm{{Buck}}) \\leq {P_BUCK_MAX:.2f}$, sway/$D_b \\leq {SWAY_RATIO_MAX:.2f}$, $H_0/D_b \\leq {SLENDERNESS_MAX:.2f}$)"
    )
    ax.legend(frameon=True, fontsize=7.6, loc="lower left")
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig5_pareto_front.png", bbox_inches="tight")
    plt.close(fig)

    # --- Figure 6: Load-Displacement Verification Curves & Performance Gain ---
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.8))

    u_b = np.array(v11_base["curve_u_mm"]) / float(v11_base["H0"])
    axes[0].plot(u_b, v11_base["curve_f_kN"], "k--", lw=2.0, label="V11 Baseline (Solid Cyl.)")
    for label, (mk, col, short) in ver_styles.items():
        f = ver_data[label]
        u_norm = np.array(f["curve_u_mm"]) / float(f["H0"])
        axes[0].plot(u_norm, f["curve_f_kN"], color=col, lw=2.0,
                     label=f"{short} ({f['failure_mode'].replace('_', ' ')})")
    axes[0].axhline(P_INIT_MAX_KN, color="#d62728", ls=":", lw=1.3, label=f"$P_{{init}}$ Limit ({P_INIT_MAX_KN:.1f} kN)")
    axes[0].set_xlabel(r"Nominal Compressive Strain $\varepsilon = u / H_0$ (-)")
    axes[0].set_ylabel("Axial Crushing Force (kN)")
    axes[0].set_title("(a) Abaqus/Standard Force-Strain Curves (Buckling-Safe)")
    axes[0].legend(frameon=True, fontsize=8.0, loc="lower right")

    names = ["V11\nBaseline", "Safe\nMax-SEA", "Safe\nKnee", "Safe\nMax-CFE"]
    seas = [v11_base["SEA_kJ_kg"]] + [ver_data[k]["SEA_kJ_kg"] for k in ("safe_max_sea", "safe_knee", "safe_max_cfe")]
    cfes = [v11_base["CFE"] * 20.0] + [ver_data[k]["CFE"] * 20.0 for k in ("safe_max_sea", "safe_knee", "safe_max_cfe")]
    x_pos = np.arange(len(names))
    w = 0.36
    b1 = axes[1].bar(x_pos - w / 2, seas, width=w, color="#1b9e77", edgecolor="k", lw=0.5, label="SEA (kJ/kg)")
    b2 = axes[1].bar(x_pos + w / 2, cfes, width=w, color="#7570b3", edgecolor="k", lw=0.5, label="CFE × 20 (-)")
    for b, v in zip(b1, seas):
        axes[1].text(b.get_x() + b.get_width() / 2, v + 0.3, f"{v:.2f}", ha="center", va="bottom", fontsize=8.5)
    for b, v in zip(b2, cfes):
        axes[1].text(b.get_x() + b.get_width() / 2, v + 0.3, f"{v/20.0:.3f}", ha="center", va="bottom", fontsize=8.5)
    axes[1].set_xticks(x_pos)
    axes[1].set_xticklabels(names)
    axes[1].set_ylim(0.0, 22.0)
    axes[1].set_ylabel("SEA (kJ/kg)  |  Scaled CFE")
    axes[1].set_title("(b) Verified Buckling-Safe Optima vs. V11 Baseline")
    axes[1].legend(frameon=True, fontsize=8.5, loc="upper center", ncol=2)

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig6_verification_curves.png", bbox_inches="tight")
    plt.close(fig)
    print(f"Saved stability-aware Pareto & figures -> {RES_DIR}, {FIG_DIR}")


if __name__ == "__main__":
    main()
