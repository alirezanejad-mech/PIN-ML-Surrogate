"""Run 4 pilot Abaqus/Standard verification cases (datacheck + full solve + ODB extract)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import make_meta, run_batch


def main():
    pilot_dir = ROOT / "runs" / "pilot"
    pilot_dir.mkdir(parents=True, exist_ok=True)

    manifest = [
        # 1. Exact V11 baseline cylinder (D=12.12 mm -> A=115.4 mm^2, H0=20 mm, solid)
        make_meta("pilot_v11_base",     Db=12.12, alpha=1.00, H0=20.0, beta=1.00),
        # 2. Thin-walled sharply tapered hollow pin
        make_meta("pilot_hollow_thin",  Db=14.00, alpha=0.55, H0=22.0, beta=0.35),
        # 3. Tall slender hollow tapered pin (buckling regime)
        make_meta("pilot_slender_buck", Db=10.00, alpha=0.80, H0=40.0, beta=0.60),
        # 4. Short thick hollow frustum near beta=0.92 boundary
        make_meta("pilot_short_thick",  Db=16.00, alpha=0.70, H0=16.0, beta=0.90),
    ]

    manifest_path = pilot_dir / "pilot_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("=== Running 4 Pilot Cases (with datacheck + parallel=4, cpus=2) ===", flush=True)
    run_res = run_batch(manifest, pilot_dir, max_workers=4, cpus_per_job=2, do_datacheck=True)
    (pilot_dir / "pilot_run_log.json").write_text(json.dumps(run_res, indent=2), encoding="utf-8")

    out_json = pilot_dir / "pilot_metrics.json"
    cmd = f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{pilot_dir}" "{manifest_path}" "{out_json}"'
    print("\n=== Extracting Pilot ODB Metrics ===", flush=True)
    proc = subprocess.run(cmd, shell=True, text=True)
    if proc.returncode != 0:
        sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
