"""Generate Maximin Latin Hypercube Sampling (LHS) DoE (90 points) and run batch Abaqus/Standard."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import qmc

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import make_meta, run_batch


# Continuous 4D design space bounds: (Db [mm], alpha [-], H0 [mm], beta [-])
BOUNDS = {
    "Db":    (10.0, 16.0),
    "alpha": (0.50, 1.00),
    "H0":    (16.0, 40.0),
    "beta":  (0.35, 1.00),
}
N_SAMPLES = 90
SEED = 42


def generate_lhs_manifest(n_samples: int = N_SAMPLES, seed: int = SEED) -> list[dict]:
    sampler = qmc.LatinHypercube(d=4, optimization="random-cd", seed=seed)
    unit_pts = sampler.random(n=n_samples)
    l_bounds = [BOUNDS["Db"][0], BOUNDS["alpha"][0], BOUNDS["H0"][0], BOUNDS["beta"][0]]
    u_bounds = [BOUNDS["Db"][1], BOUNDS["alpha"][1], BOUNDS["H0"][1], BOUNDS["beta"][1]]
    scaled = qmc.scale(unit_pts, l_bounds, u_bounds)

    manifest = []
    for idx, (Db, alpha, H0, beta) in enumerate(scaled, 1):
        manifest.append(make_meta(f"doe_{idx:03d}", Db=Db, alpha=alpha, H0=H0, beta=beta))
    return manifest


def main():
    data_dir = ROOT / "data"
    doe_dir = ROOT / "runs" / "doe"
    data_dir.mkdir(parents=True, exist_ok=True)
    doe_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = data_dir / "doe_manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        print(f"Loaded existing DoE manifest ({len(manifest)} samples) from {manifest_path}", flush=True)
    else:
        manifest = generate_lhs_manifest(N_SAMPLES, SEED)
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        pd.DataFrame(manifest).to_csv(data_dir / "doe_samples.csv", index=False)
        print(f"Generated {len(manifest)} LHS DoE samples -> {data_dir / 'doe_samples.csv'}", flush=True)

    max_workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    cpus_per_job = int(sys.argv[2]) if len(sys.argv) > 2 else 2

    print(f"=== Running {len(manifest)} DoE Abaqus/Standard jobs (workers={max_workers}, cpus={cpus_per_job}) ===", flush=True)
    run_res = run_batch(manifest, doe_dir, max_workers=max_workers, cpus_per_job=cpus_per_job, do_datacheck=False)
    (data_dir / "doe_run_log.json").write_text(json.dumps(run_res, indent=2), encoding="utf-8")

    completed = sum(1 for r in run_res if r["status"] in ("COMPLETED", "SKIPPED_DONE"))
    failed = [r["job_name"] for r in run_res if r["status"] not in ("COMPLETED", "SKIPPED_DONE")]
    print(f"\nBatch finished: {completed}/{len(manifest)} completed, {len(failed)} failed: {failed}", flush=True)

    out_json = data_dir / "doe_metrics.json"
    cmd = f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{doe_dir}" "{manifest_path}" "{out_json}"'
    print("\n=== Extracting All DoE ODB Metrics ===", flush=True)
    proc = subprocess.run(cmd, shell=True, text=True)
    if proc.returncode != 0:
        sys.exit(proc.returncode)

    # Build clean tabular CSV dataset (excluding curve arrays)
    raw = json.loads(out_json.read_text(encoding="utf-8"))
    rows = []
    for m in manifest:
        rec = raw.get(m["job_name"])
        if not rec or rec.get("status") != "OK":
            continue
        row = {k: v for k, v in rec.items() if not k.startswith("curve_")}
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(data_dir / "doe_dataset.csv", index=False)
    print(f"Saved clean tabular dataset ({len(df)} rows) -> {data_dir / 'doe_dataset.csv'}", flush=True)


if __name__ == "__main__":
    main()
