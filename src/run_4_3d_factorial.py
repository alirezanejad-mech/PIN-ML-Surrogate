"""Run 4 3D C3D8 factorial sway runs: Solid_Taper and Hollow_Cyl at s = 0.46 and s = 0.60
(equal mass 2.845 g, H0 = 22.7727 mm) to directly test 3D sway suppression by taper vs. bore!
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
from inp_builder import DENS, NOMINAL_STRAIN
from mesher import analytical_volume_mm3
from run_campaign_a_softening import make_plastic_curve
from run_final_r4_batch import TARGET_VOL, solve_db_for_vol
from run_round2_fixes import write_r2_inp

F3D_DIR = ROOT / "runs" / "round5_3d_factorial"
F3D_DIR.mkdir(parents=True, exist_ok=True)


def run_one(c: dict) -> dict:
    j = c["job_name"]
    t0 = time.time()
    if is_job_completed(F3D_DIR, j):
        return {"job_name": j, "status": "SKIPPED_DONE", "elapsed_s": 0.0}
    write_r2_inp(j, c["Db"], c["alpha"], c["H0"], c["beta"], F3D_DIR, fine_mesh=False, plastic_pts=make_plastic_curve(c["s"]))
    subprocess.run(f"abaqus job={j} cpus=2 ask_delete=OFF interactive", cwd=str(F3D_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(F3D_DIR, j)
    cleanup_scratch(F3D_DIR, j, keep_odb=True)
    return {"job_name": j, "status": "COMPLETED" if ok else "FAILED", "elapsed_s": round(time.time() - t0, 2)}


def main():
    H_eq = 22.7727
    Db_st = solve_db_for_vol(0.8882, H_eq, 1.0000, TARGET_VOL)
    Db_hc = solve_db_for_vol(1.0000, H_eq, 0.8083, TARGET_VOL)

    cases = []
    for s in (0.46, 0.60):
        st = f"p{int(s*100):02d}"
        for g, (Db, al, be) in [("Solid_Taper", (Db_st, 0.8882, 1.0)), ("Hollow_Cyl", (Db_hc, 1.0, 0.8083))]:
            cases.append({
                "job_name": f"fac3d_{g}_s{st}", "geometry": g, "s": s,
                "Db": round(Db, 4), "alpha": al, "H0": H_eq, "beta": be,
                "mass_g": round(analytical_volume_mm3(Db, al, H_eq, be) * DENS * 1e6, 5),
                "stroke_mm": round(NOMINAL_STRAIN * H_eq, 4),
            })

    mp = F3D_DIR / "f3d_manifest.json"
    mp.write_text(json.dumps(cases, indent=2), encoding="utf-8")
    print("=== Running 4 3D Factorial Sway Jobs (workers=4, cpus=2) ===", flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for r in [f.result() for f in [pool.submit(run_one, c) for c in cases]]:
            print(f"  {r['job_name']:24s} -> {r['status']} ({r['elapsed_s']:.1f}s)", flush=True)

    out_json = F3D_DIR / "f3d_metrics.json"
    subprocess.run(f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{F3D_DIR}" "{mp}" "{out_json}"', shell=True, check=True)
    raw = json.loads(out_json.read_text(encoding="utf-8"))
    print("\n=== 3D Factorial Sway Results (s = 0.46, 0.60, Equal Mass 2.845 g, H0 = 22.8 mm) ===")
    for c in cases:
        r = raw[c["job_name"]]
        print(f"  {c['job_name']:24s}: SEA={r['SEA_kJ_kg']:.2f} kJ/kg, CFE={r['CFE']:.3f}, sway={r['max_sway_x_mm']:.2f} mm, ALLSD={r['ALLSD_pct']:.2f}%")


if __name__ == "__main__":
    main()
