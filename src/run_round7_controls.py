"""Step 1 of Round-7 Closure: 5 Essential Equal-Height Matched-Control Abaqus/Standard Jobs
  1. r7_fine_solid_h228      : Fine-mesh Solid_H228 control (H0=22.7727 mm, m=2.845 g)
  2. r7_rehard_solid_h228    : Base-mesh Solid_H228 with PLASTIC_REHARD_395
  3. r7_epp_solid_h228       : Base-mesh Solid_H228 with flat EPP PLA [(52.0, 0.000)]
  4. r7_tilt_neg5_solid_h228 : Reverse -5.0 deg top-platen tilt on Solid_H228
  5. r7_tilt_neg5_hollow     : Reverse -5.0 deg top-platen tilt on Hollow_Taper (H0=22.7727 mm)
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import cleanup_scratch, is_job_completed
from inp_builder import DENS, NOMINAL_STRAIN, PLASTIC_PLA
from mesher import analytical_volume_mm3
from run_campaign_cd_robustness import GEOMS, write_cd_inp
from run_round2_fixes import PLASTIC_REHARD_395, write_r2_inp
from upgrade_ml_and_pareto import compute_robust_metrics

R7_DIR = ROOT / "runs" / "round7_controls"
RES_DIR = ROOT / "results"
R7_DIR.mkdir(parents=True, exist_ok=True)


def make_specs() -> list[dict]:
    s_db, s_al, s_h, s_be = GEOMS["Solid_H228"]
    h_db, h_al, h_h, h_be = GEOMS["Hollow_Taper"]
    specs = [
        {"job_name": "r7_fine_solid_h228",      "Db": s_db, "alpha": s_al, "H0": s_h, "beta": s_be, "kind": "fine"},
        {"job_name": "r7_rehard_solid_h228",    "Db": s_db, "alpha": s_al, "H0": s_h, "beta": s_be, "kind": "rehard"},
        {"job_name": "r7_epp_solid_h228",       "Db": s_db, "alpha": s_al, "H0": s_h, "beta": s_be, "kind": "epp"},
        {"job_name": "r7_tilt_neg5_solid_h228", "Db": s_db, "alpha": s_al, "H0": s_h, "beta": s_be, "kind": "tilt_neg5"},
        {"job_name": "r7_tilt_neg5_hollow",     "Db": h_db, "alpha": h_al, "H0": h_h, "beta": h_be, "kind": "tilt_neg5"},
    ]
    for sp in specs:
        vol = analytical_volume_mm3(sp["Db"], sp["alpha"], sp["H0"], sp["beta"])
        sp["vol_mm3"] = round(vol, 4)
        sp["mass_g"] = round(vol * DENS * 1e6, 5)
        sp["stroke_mm"] = round(NOMINAL_STRAIN * sp["H0"], 4)
    return specs


def build_inp(sp: dict, stabilize: float = 1.5e-4) -> Path:
    j = sp["job_name"]
    k = sp["kind"]
    if k == "fine":
        return write_r2_inp(j, sp["Db"], sp["alpha"], sp["H0"], sp["beta"], R7_DIR, fine_mesh=True, plastic_pts=PLASTIC_PLA, stabilize=stabilize)
    if k == "rehard":
        return write_r2_inp(j, sp["Db"], sp["alpha"], sp["H0"], sp["beta"], R7_DIR, fine_mesh=False, plastic_pts=PLASTIC_REHARD_395, stabilize=stabilize)
    if k == "epp":
        return write_r2_inp(j, sp["Db"], sp["alpha"], sp["H0"], sp["beta"], R7_DIR, fine_mesh=False, plastic_pts=[(52.0, 0.000)], stabilize=stabilize)
    if k == "tilt_neg5":
        return write_cd_inp(j, sp["Db"], sp["alpha"], sp["H0"], sp["beta"], R7_DIR, tilt_deg=-5.0, friction=0.20, elem_type="C3D8", stabilize=stabilize)
    raise ValueError(k)


def run_one(sp: dict) -> dict:
    j = sp["job_name"]
    t0 = time.time()
    if is_job_completed(R7_DIR, j):
        return {"job_name": j, "status": "SKIPPED_DONE", "elapsed_s": 0.0}
    build_inp(sp, stabilize=1.5e-4)
    cmd = f"abaqus job={j} cpus=2 ask_delete=OFF interactive"
    subprocess.run(cmd, cwd=str(R7_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(R7_DIR, j)
    if not ok:
        build_inp(sp, stabilize=3.5e-4)
        subprocess.run(cmd, cwd=str(R7_DIR), shell=True, capture_output=True, text=True)
        ok = is_job_completed(R7_DIR, j)
    cleanup_scratch(R7_DIR, j, keep_odb=True)
    return {"job_name": j, "status": "COMPLETED" if ok else "FAILED", "elapsed_s": round(time.time() - t0, 2)}


def main():
    specs = make_specs()
    manifest_p = R7_DIR / "manifest.json"
    manifest_p.write_text(json.dumps(specs, indent=2), encoding="utf-8")

    print(f"Launching {len(specs)} Round-7 matched-control Abaqus/Standard jobs...")
    with ThreadPoolExecutor(max_workers=4) as ex:
        statuses = list(ex.map(run_one, specs))
    for st in statuses:
        print(" ", st)
    if any(st["status"] == "FAILED" for st in statuses):
        raise RuntimeError(f"Some jobs failed: {statuses}")

    out_json = R7_DIR / "r7_metrics.json"
    ext_cmd = f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{R7_DIR}" "{manifest_p}" "{out_json}"'
    subprocess.run(ext_cmd, cwd=str(ROOT), shell=True, check=True)

    metrics = json.loads(out_json.read_text(encoding="utf-8"))
    for j, m in metrics.items():
        if m.get("curve_u_mm") and m.get("curve_f_kN"):
            rm = compute_robust_metrics(m)
            m["P_init_robust_kN"] = rm["P_init_kN"]
            m["P_peak_kN"] = rm["P_peak_kN"]
            m["failure_mode"] = rm["failure_mode"]
    (RES_DIR / "round7_controls.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    print("\n=== Round-7 Matched Equal-Height (H0=22.8 mm) Controls ===")
    for j, m in metrics.items():
        print(
            f"  {j:26s} | comp={m['completion_ratio']:.3f} | P_init={m.get('P_init_robust_kN', m['P_init_kN']):.3f} | "
            f"P_peak={m['P_peak_kN']:.3f} | SEA={m['SEA_kJ_kg']:.2f} | CFE={m['CFE']:.3f} | "
            f"sway={m['max_sway_x_mm']:.2f} | ALLSD={m['ALLSD_pct']:.2f}%"
        )


if __name__ == "__main__":
    main()
