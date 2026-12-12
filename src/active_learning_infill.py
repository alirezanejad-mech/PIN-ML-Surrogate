"""Active-Learning (Infill) Refinement:
1. Merges the 90 initial LHS runs + 6 previously verified Pareto points (96 FEA points).
2. Uses GPR predictive standard deviation (sigma_SEA + sigma_CFE) over a Sobol pool
   to select 8 diverse max-uncertainty infill points in the feasible/stability-critical region.
3. Runs the 8 infill points in Abaqus/Standard (headless parallel) and extracts ODB metrics.
4. Builds the enriched Active-Learning dataset: data/doe_dataset_al.csv (104 FEA runs).
"""
from __future__ import annotations

import json
import subprocess
import sys
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.stats import qmc

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import make_meta, run_batch

DATA_DIR = ROOT / "data"
RES_DIR = ROOT / "results"
VER_DIR = ROOT / "runs" / "verify"
INFILL_DIR = ROOT / "runs" / "infill"
INFILL_DIR.mkdir(parents=True, exist_ok=True)

FEATURES = ["Db", "alpha", "H0", "beta"]
XL = np.array([10.0, 0.50, 16.0, 0.35], dtype=float)
XU = np.array([16.0, 1.00, 40.0, 1.00], dtype=float)
N_INFILL = 8


def gpr_predict_std(pipe, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    scaler = pipe.named_steps["scaler"]
    gpr = pipe.named_steps["model"]
    Xs = scaler.transform(X)
    mean, std = gpr.predict(Xs, return_std=True)
    return mean, std


def select_infill_points(bundle: dict, existing_X: np.ndarray, n_infill: int = N_INFILL) -> np.ndarray:
    """Select n_infill diverse points maximizing combined GPR uncertainty in the
    P_init-feasible and boundary/thin-wall design region."""
    sampler = qmc.Sobol(d=4, scramble=True, seed=123)
    pool = qmc.scale(sampler.random(n=16384), XL, XU)

    gpr_sea = bundle["all_fitted"]["SEA_kJ_kg"]["GPR (Kriging)"]
    gpr_cfe = bundle["all_fitted"]["CFE"]["GPR (Kriging)"]
    gpr_pinit = bundle["all_fitted"]["P_init_kN"]["GPR (Kriging)"]

    _, std_sea = gpr_predict_std(gpr_sea, pool)
    _, std_cfe = gpr_predict_std(gpr_cfe, pool)
    pinit_mean, _ = gpr_predict_std(gpr_pinit, pool)

    # Normalize uncertainties and focus on P_init <= 6.8 kN (feasible + near-boundary)
    score = (std_sea / max(std_sea.max(), 1e-9)) + (std_cfe / max(std_cfe.max(), 1e-9))
    score = np.where(pinit_mean <= 6.8, score, score * 0.25)

    # Normalize coordinates to [0, 1] for Euclidean diversity check
    norm_pool = (pool - XL) / (XU - XL)
    norm_exist = (existing_X - XL) / (XU - XL)

    selected = []
    selected_norm = list(norm_exist)

    for _ in range(n_infill):
        # Compute minimum distance from each pool point to all existing + already-picked points
        ref = np.asarray(selected_norm)
        # Fast chunked min-distance
        dmin = np.full(len(norm_pool), np.inf)
        for pt in ref:
            d = np.linalg.norm(norm_pool - pt, axis=1)
            dmin = np.minimum(dmin, d)
        # Require separation >= 0.14 in normalized 4D space
        masked_score = np.where(dmin >= 0.14, score * (0.5 + dmin), -1.0)
        best_idx = int(np.argmax(masked_score))
        selected.append(pool[best_idx])
        selected_norm.append(norm_pool[best_idx])

    return np.asarray(selected, dtype=float)


def main():
    doe_df = pd.read_csv(DATA_DIR / "doe_dataset.csv")
    bundle = joblib.load(RES_DIR / "models.joblib")

    # Collect already-verified points from runs/verify/
    ver_rows = []
    for jf in ("verify_metrics.json", "verify_safe_metrics.json"):
        jp = VER_DIR / jf
        if jp.exists():
            raw = json.loads(jp.read_text(encoding="utf-8"))
            for k, rec in raw.items():
                if rec.get("status") == "OK":
                    ver_rows.append({kk: vv for kk, vv in rec.items() if not kk.startswith("curve_")})
    ver_df = pd.DataFrame(ver_rows).drop_duplicates(subset=["job_name"])
    print(f"Base DoE: {len(doe_df)} rows | Prior verified points: {len(ver_df)} rows")

    existing_X = pd.concat([doe_df[FEATURES], ver_df[FEATURES]], ignore_index=True).to_numpy(dtype=float)

    infill_manifest_path = INFILL_DIR / "infill_manifest.json"
    if infill_manifest_path.exists():
        manifest = json.loads(infill_manifest_path.read_text(encoding="utf-8"))
        print(f"Loaded existing infill manifest ({len(manifest)} points).")
    else:
        infill_X = select_infill_points(bundle, existing_X, n_infill=N_INFILL)
        manifest = []
        for idx, (Db, alpha, H0, beta) in enumerate(infill_X, 1):
            manifest.append(make_meta(f"infill_{idx:03d}", Db=Db, alpha=alpha, H0=H0, beta=beta))
        infill_manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Selected {len(manifest)} Active-Learning max-uncertainty infill points:")
        for m in manifest:
            print(f"  {m['job_name']}: Db={m['Db']:.2f}, alpha={m['alpha']:.3f}, H0={m['H0']:.2f}, beta={m['beta']:.3f}")

    print("\n=== Running 8 Active-Learning Infill Abaqus/Standard Jobs (workers=4, cpus=2) ===", flush=True)
    run_batch(manifest, INFILL_DIR, max_workers=4, cpus_per_job=2, do_datacheck=False)

    infill_json = INFILL_DIR / "infill_metrics.json"
    cmd = f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{INFILL_DIR}" "{infill_manifest_path}" "{infill_json}"'
    proc = subprocess.run(cmd, shell=True, text=True)
    if proc.returncode != 0:
        sys.exit(proc.returncode)

    raw_inf = json.loads(infill_json.read_text(encoding="utf-8"))
    inf_rows = [
        {k: v for k, v in rec.items() if not k.startswith("curve_")}
        for rec in raw_inf.values()
        if rec.get("status") == "OK"
    ]
    inf_df = pd.DataFrame(inf_rows)

    # Combine into enriched Active-Learning dataset
    doe_df["source"] = "LHS_Initial"
    ver_df["source"] = "Pareto_Verify"
    inf_df["source"] = "AL_Infill"
    al_df = pd.concat([doe_df, ver_df, inf_df], ignore_index=True)
    al_df.to_csv(DATA_DIR / "doe_dataset_al.csv", index=False)
    print(f"\nSaved enriched Active-Learning dataset ({len(al_df)} total FEA runs) -> {DATA_DIR / 'doe_dataset_al.csv'}")


if __name__ == "__main__":
    main()
