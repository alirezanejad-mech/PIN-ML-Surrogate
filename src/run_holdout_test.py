"""Generate & run a strictly independent 20-point hold-out LHS test set (seed=999).
NEVER used for training, CV, hyperparameter tuning, or Active-Learning infill.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
from scipy.stats import qmc

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import make_meta, run_batch

DATA_DIR = ROOT / "data"
TEST_DIR = ROOT / "runs" / "holdout_test"
TEST_DIR.mkdir(parents=True, exist_ok=True)

BOUNDS = {
    "Db":    (10.0, 16.0),
    "alpha": (0.50, 1.00),
    "H0":    (16.0, 40.0),
    "beta":  (0.35, 1.00),
}
N_TEST = 20
TEST_SEED = 999


def main():
    manifest_path = DATA_DIR / "holdout_test_manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        sampler = qmc.LatinHypercube(d=4, optimization="random-cd", seed=TEST_SEED)
        scaled = qmc.scale(
            sampler.random(n=N_TEST),
            [BOUNDS["Db"][0], BOUNDS["alpha"][0], BOUNDS["H0"][0], BOUNDS["beta"][0]],
            [BOUNDS["Db"][1], BOUNDS["alpha"][1], BOUNDS["H0"][1], BOUNDS["beta"][1]],
        )
        manifest = [
            make_meta(f"test_{i:02d}", Db=Db, alpha=alpha, H0=H0, beta=beta)
            for i, (Db, alpha, H0, beta) in enumerate(scaled, 1)
        ]
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print(f"=== Running {len(manifest)} Independent Hold-Out Test Abaqus Jobs (workers=4, cpus=2) ===", flush=True)
    run_batch(manifest, TEST_DIR, max_workers=4, cpus_per_job=2, do_datacheck=False)

    out_json = DATA_DIR / "holdout_test_metrics.json"
    cmd = f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{TEST_DIR}" "{manifest_path}" "{out_json}"'
    proc = subprocess.run(cmd, shell=True, text=True)
    if proc.returncode != 0:
        sys.exit(proc.returncode)

    raw = json.loads(out_json.read_text(encoding="utf-8"))
    rows = [
        {k: v for k, v in rec.items() if not k.startswith("curve_")}
        for m in manifest
        for rec in [raw.get(m["job_name"])]
        if rec and rec.get("status") == "OK"
    ]
    df = pd.DataFrame(rows)
    df.to_csv(DATA_DIR / "holdout_test_dataset.csv", index=False)
    print(f"Saved independent hold-out test dataset ({len(df)} rows) -> {DATA_DIR / 'holdout_test_dataset.csv'}")


if __name__ == "__main__":
    main()
