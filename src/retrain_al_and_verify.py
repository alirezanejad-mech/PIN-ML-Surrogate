"""Retrain Surrogates on the Active-Learning Enriched Dataset (N=104),
re-run Stability-Aware NSGA-II, verify the updated optima in Abaqus/Standard,
and generate fig7_active_learning_gain.png comparing Initial (N=90) vs. AL (N=104).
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

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import make_meta, run_batch
from train_surrogates import (
    FEATURES,
    TARGETS,
    TARGET_LABELS,
    evaluate_classifier,
    evaluate_regressors,
)
from optimize_nsga2 import (
    BucklingSafePinProblem,
    P_BUCK_MAX,
    P_INIT_MAX_KN,
    SLENDERNESS_MAX,
    SWAY_RATIO_MAX,
    fit_sway_gpr,
    run_nsga2,
)

DATA_DIR = ROOT / "data"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"
VER_AL_DIR = ROOT / "runs" / "verify_al"
VER_AL_DIR.mkdir(parents=True, exist_ok=True)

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


def main():
    df_al_raw = pd.read_csv(DATA_DIR / "doe_dataset_al.csv")
    df_al = df_al_raw[
        (df_al_raw["completion_ratio"] >= 0.98) & (df_al_raw["ALLSD_pct"] <= 10.0)
    ].copy().reset_index(drop=True)
    print(f"Active-Learning Dataset: {len(df_al_raw)} total -> {len(df_al)} valid FEA runs.")

    cv_al, oof_al, best_al, fitted_al = evaluate_regressors(df_al)
    cv_al.to_csv(RES_DIR / "cv_metrics_al.csv", index=False)
    clf_al = evaluate_classifier(df_al)

    bundle_al = {
        "features": FEATURES,
        "targets": TARGETS,
        "best_models": best_al,
        "all_fitted": fitted_al,
        "classifier_info": clf_al,
    }
    joblib.dump(bundle_al, RES_DIR / "models_al.joblib")

    # Compare Initial (N=90) vs. Active Learning (N=104) GPR CV metrics
    cv_init = pd.read_csv(RES_DIR / "cv_metrics.csv")
    gpr_init = cv_init[cv_init["Model"] == "GPR (Kriging)"].set_index("Target")
    gpr_al = cv_al[cv_al["Model"] == "GPR (Kriging)"].set_index("Target")

    print("\n=== Active-Learning Improvement (GPR Kriging 5-Fold CV) ===")
    for t in TARGETS:
        print(
            f"  {t:10s}: R2 {gpr_init.loc[t,'R2_mean']:.4f} -> {gpr_al.loc[t,'R2_mean']:.4f} | "
            f"MAPE {gpr_init.loc[t,'MAPE_pct']:.2f}% -> {gpr_al.loc[t,'MAPE_pct']:.2f}%"
        )

    # Re-run Stability-Aware NSGA-II with AL-enriched GPR models
    m_sea = fitted_al["SEA_kJ_kg"]["GPR (Kriging)"]
    m_cfe = fitted_al["CFE"]["GPR (Kriging)"]
    m_pinit = fitted_al["P_init_kN"]["GPR (Kriging)"]
    m_ea = fitted_al["EA_J"]["GPR (Kriging)"]
    m_sway = fit_sway_gpr(df_al)

    clf = clf_al["classifier"]
    le = clf_al["label_encoder"]
    buck_idx = list(le.classes_).index("Global_Buckling")

    prob = BucklingSafePinProblem(
        m_sea, m_cfe, m_pinit, m_sway, clf, buck_idx,
        p_init_max=P_INIT_MAX_KN,
        p_buck_max=P_BUCK_MAX,
        sway_max=SWAY_RATIO_MAX,
        slenderness_max=SLENDERNESS_MAX,
    )
    X_pf, sea_pf, cfe_pf = run_nsga2(prob, pop_size=140, n_gen=180, seed=42)
    pinit_pf = m_pinit.predict(X_pf)
    ea_pf = m_ea.predict(X_pf)

    pf_df = pd.DataFrame({
        "Db": X_pf[:, 0], "alpha": X_pf[:, 1], "H0": X_pf[:, 2], "beta": X_pf[:, 3],
        "SEA_pred": sea_pf, "CFE_pred": cfe_pf, "P_init_pred": pinit_pf, "EA_pred": ea_pf,
    })
    pf_df.to_csv(RES_DIR / "pareto_front_al.csv", index=False)

    sea_norm = (sea_pf - sea_pf.min()) / max(sea_pf.max() - sea_pf.min(), 1e-9)
    cfe_norm = (cfe_pf - cfe_pf.min()) / max(cfe_pf.max() - cfe_pf.min(), 1e-9)
    utopia_dist = np.hypot(1.0 - sea_norm, 1.0 - cfe_norm)

    selected = [
        ("al_max_sea", int(np.argmax(sea_pf))),
        ("al_knee",    int(np.argmin(utopia_dist))),
        ("al_max_cfe", int(np.argmax(cfe_pf))),
    ]

    manifest = []
    pred_lookup = {}
    for label, idx in selected:
        row = pf_df.iloc[idx]
        manifest.append(make_meta(label, Db=row["Db"], alpha=row["alpha"], H0=row["H0"], beta=row["beta"]))
        pred_lookup[label] = {
            "Db": round(float(row["Db"]), 4),
            "alpha": round(float(row["alpha"]), 4),
            "H0": round(float(row["H0"]), 4),
            "beta": round(float(row["beta"]), 4),
            "SEA_pred": round(float(row["SEA_pred"]), 4),
            "CFE_pred": round(float(row["CFE_pred"]), 5),
            "P_init_pred": round(float(row["P_init_pred"]), 4),
        }

    manifest_path = VER_AL_DIR / "verify_al_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("\n=== Verifying 3 Active-Learning Stability-Aware Pareto Designs in Abaqus ===", flush=True)
    run_batch(manifest, VER_AL_DIR, max_workers=3, cpus_per_job=2, do_datacheck=True)

    ver_json = VER_AL_DIR / "verify_al_metrics.json"
    cmd = f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{VER_AL_DIR}" "{manifest_path}" "{ver_json}"'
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
            "Db_mm": p["Db"], "alpha": p["alpha"], "H0_mm": p["H0"], "beta": p["beta"],
            "SEA_ML": p["SEA_pred"], "SEA_FEA": f["SEA_kJ_kg"],
            "SEA_err_pct": round(100.0 * abs(p["SEA_pred"] - f["SEA_kJ_kg"]) / max(f["SEA_kJ_kg"], 1e-9), 2),
            "CFE_ML": p["CFE_pred"], "CFE_FEA": f["CFE"],
            "CFE_err_pct": round(100.0 * abs(p["CFE_pred"] - f["CFE"]) / max(f["CFE"], 1e-9), 2),
            "Pinit_ML": p["P_init_pred"], "Pinit_FEA": f["P_init_kN"],
            "Pinit_err_pct": round(100.0 * abs(p["P_init_pred"] - f["P_init_kN"]) / max(f["P_init_kN"], 1e-9), 2),
            "EA_FEA_J": f["EA_J"], "sway_FEA_mm": f["max_sway_x_mm"],
            "ALLSD_pct": f["ALLSD_pct"], "Failure_Mode_FEA": f["failure_mode"],
        })
    comp_df = pd.DataFrame(comp_rows)
    comp_df.to_csv(RES_DIR / "verification_al.csv", index=False)
    print("\n=== Active-Learning Verified Optima (ML vs. Direct Abaqus FEA) ===")
    print(comp_df.to_string(index=False))

    # --- Figure 7: Active Learning Gain (CV R2 + Pareto Boundary Error Drop) ---
    prev_ver = pd.read_csv(RES_DIR / "verification_buckling_safe.csv")
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.7))

    # Left: GPR 5-Fold CV R2 before (N=90) vs after AL (N=104)
    x = np.arange(len(TARGETS))
    w = 0.35
    r2_0 = [gpr_init.loc[t, "R2_mean"] for t in TARGETS]
    r2_1 = [gpr_al.loc[t, "R2_mean"] for t in TARGETS]
    b1 = axes[0].bar(x - w / 2, r2_0, width=w, color="#9ecae1", edgecolor="k", lw=0.5, label="Initial LHS (N = 90)")
    b2 = axes[0].bar(x + w / 2, r2_1, width=w, color="#2171b5", edgecolor="k", lw=0.5, label=f"After Active Learning (N = {len(df_al)})")
    for b, v in zip(b1, r2_0):
        axes[0].text(b.get_x() + b.get_width() / 2, v + 0.012, f"{v:.3f}", ha="center", va="bottom", fontsize=8)
    for b, v in zip(b2, r2_1):
        axes[0].text(b.get_x() + b.get_width() / 2, v + 0.012, f"{v:.3f}", ha="center", va="bottom", fontsize=8, fontweight="bold")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels([TARGET_LABELS[t] for t in TARGETS])
    axes[0].set_ylim(0.50, 1.08)
    axes[0].set_ylabel("GPR 5-Fold CV $R^2$")
    axes[0].set_title("(a) Surrogate Accuracy Gain via Active Learning")
    axes[0].legend(frameon=True, fontsize=8.5, loc="lower right")

    # Right: Pareto Verification Error (SEA & CFE) before vs after AL
    cats = ["Max-SEA\n(SEA Err)", "Knee\n(SEA Err)", "Max-CFE\n(SEA Err)", "Max-CFE\n(CFE Err)"]
    err_before = [
        float(prev_ver.loc[prev_ver["Design"] == "safe_max_sea", "SEA_err_pct"].iloc[0]),
        float(prev_ver.loc[prev_ver["Design"] == "safe_knee", "SEA_err_pct"].iloc[0]),
        float(prev_ver.loc[prev_ver["Design"] == "safe_max_cfe", "SEA_err_pct"].iloc[0]),
        float(prev_ver.loc[prev_ver["Design"] == "safe_max_cfe", "CFE_err_pct"].iloc[0]),
    ]
    err_after = [
        float(comp_df.loc[comp_df["Design"] == "al_max_sea", "SEA_err_pct"].iloc[0]),
        float(comp_df.loc[comp_df["Design"] == "al_knee", "SEA_err_pct"].iloc[0]),
        float(comp_df.loc[comp_df["Design"] == "al_max_cfe", "SEA_err_pct"].iloc[0]),
        float(comp_df.loc[comp_df["Design"] == "al_max_cfe", "CFE_err_pct"].iloc[0]),
    ]
    x2 = np.arange(len(cats))
    b3 = axes[1].bar(x2 - w / 2, err_before, width=w, color="#fdae6b", edgecolor="k", lw=0.5, label="Before AL (N = 90)")
    b4 = axes[1].bar(x2 + w / 2, err_after, width=w, color="#2ca02c", edgecolor="k", lw=0.5, label=f"After AL (N = {len(df_al)})")
    for b, v in zip(b3, err_before):
        axes[1].text(b.get_x() + b.get_width() / 2, v + 0.25, f"{v:.2f}%", ha="center", va="bottom", fontsize=8)
    for b, v in zip(b4, err_after):
        axes[1].text(b.get_x() + b.get_width() / 2, v + 0.25, f"{v:.2f}%", ha="center", va="bottom", fontsize=8, fontweight="bold")
    axes[1].set_xticks(x2)
    axes[1].set_xticklabels(cats, fontsize=8.8)
    axes[1].set_ylim(0.0, max(max(err_before), max(err_after)) + 2.5)
    axes[1].set_ylabel("ML vs. Abaqus FEA Verification Error (%)")
    axes[1].set_title("(b) Pareto Verification Error Reduction")
    axes[1].legend(frameon=True, fontsize=8.5, loc="upper left")

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig7_active_learning_gain.png", bbox_inches="tight")
    plt.close(fig)
    print(f"Saved Active-Learning verification figure -> {FIG_DIR / 'fig7_active_learning_gain.png'}")


if __name__ == "__main__":
    main()
