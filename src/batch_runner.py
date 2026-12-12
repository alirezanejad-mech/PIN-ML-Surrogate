"""Parallel headless Abaqus/Standard batch runner with resume & auto-retry support."""
from __future__ import annotations

import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from mesher import build_pin_mesh
from inp_builder import write_pin_inp, DENS, NOMINAL_STRAIN


SCRATCH_EXTS = (".com", ".prt", ".sim", ".stt", ".mdl", ".ipm", ".lck", ".odb_f", ".res")


def cleanup_scratch(run_dir: Path, job_name: str, keep_odb: bool = True):
    """Remove bulky Abaqus intermediate files after completion."""
    for ext in SCRATCH_EXTS:
        p = run_dir / f"{job_name}{ext}"
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass
    if not keep_odb:
        p = run_dir / f"{job_name}.odb"
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass


def is_job_completed(run_dir: Path, job_name: str) -> bool:
    sta = run_dir / f"{job_name}.sta"
    odb = run_dir / f"{job_name}.odb"
    if not sta.exists() or not odb.exists():
        return False
    txt = sta.read_text(encoding="utf-8", errors="ignore")
    return "THE ANALYSIS HAS COMPLETED SUCCESSFULLY" in txt


def run_single_job(
    meta: dict,
    run_dir: Path,
    cpus_per_job: int = 2,
    do_datacheck: bool = False,
    retry_stabilize: float = 3.5e-4,
) -> dict:
    job_name = meta["job_name"]
    t0 = time.time()

    if is_job_completed(run_dir, job_name):
        return {"job_name": job_name, "status": "SKIPPED_DONE", "elapsed_s": 0.0}

    mesh = build_pin_mesh(meta["Db"], meta["alpha"], meta["H0"], meta["beta"])
    inp_path = write_pin_inp(job_name, mesh, run_dir, stabilize=1.5e-4)

    if do_datacheck:
        dc_cmd = f"abaqus job={job_name} datacheck ask_delete=OFF interactive"
        dc = subprocess.run(dc_cmd, cwd=str(run_dir), shell=True, capture_output=True, text=True)
        dat_path = run_dir / f"{job_name}.dat"
        dat_txt = dat_path.read_text(encoding="utf-8", errors="ignore") if dat_path.exists() else ""
        if "***ERROR" in dat_txt or dc.returncode != 0:
            return {
                "job_name": job_name,
                "status": "DATACHECK_FAILED",
                "elapsed_s": round(time.time() - t0, 2),
                "returncode": dc.returncode,
            }

    cmd = f"abaqus job={job_name} cpus={cpus_per_job} ask_delete=OFF interactive"
    proc = subprocess.run(cmd, cwd=str(run_dir), shell=True, capture_output=True, text=True)
    ok = is_job_completed(run_dir, job_name)

    retried = False
    if not ok and retry_stabilize is not None:
        # Retry once with higher stabilization and smaller max_inc for severe buckling/thin-wall collapse
        retried = True
        write_pin_inp(job_name, mesh, run_dir, stabilize=retry_stabilize, max_inc=0.015)
        proc = subprocess.run(cmd, cwd=str(run_dir), shell=True, capture_output=True, text=True)
        ok = is_job_completed(run_dir, job_name)

    elapsed = round(time.time() - t0, 2)
    cleanup_scratch(run_dir, job_name, keep_odb=True)
    return {
        "job_name": job_name,
        "status": "COMPLETED" if ok else "FAILED",
        "retried": retried,
        "elapsed_s": elapsed,
        "returncode": proc.returncode,
        "n_nodes": len(mesh.coords),
        "n_elems": len(mesh.conn),
        "mass_g": round(mesh.volume_mm3 * DENS * 1e6, 5),
    }


def make_meta(job_name: str, Db: float, alpha: float, H0: float, beta: float) -> dict:
    from mesher import analytical_volume_mm3
    vol = analytical_volume_mm3(Db, alpha, H0, beta)
    mass_g = vol * DENS * 1e6  # (mm^3) * (t/mm^3) * (1e6 g/t) = g
    return {
        "job_name": job_name,
        "Db": round(float(Db), 4),
        "alpha": round(float(alpha), 4),
        "H0": round(float(H0), 4),
        "beta": round(float(beta), 4),
        "volume_mm3": round(float(vol), 3),
        "mass_g": round(float(mass_g), 5),
        "stroke_mm": round(float(NOMINAL_STRAIN * H0), 4),
    }


def run_batch(
    manifest: list[dict],
    run_dir: Path,
    max_workers: int = 4,
    cpus_per_job: int = 2,
    do_datacheck: bool = False,
) -> list[dict]:
    run_dir.mkdir(parents=True, exist_ok=True)
    results = []
    done_count = 0
    total = len(manifest)
    t_start = time.time()

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        fut_map = {
            pool.submit(run_single_job, m, run_dir, cpus_per_job, do_datacheck): m
            for m in manifest
        }
        for fut in as_completed(fut_map):
            res = fut.result()
            results.append(res)
            done_count += 1
            elapsed_tot = time.time() - t_start
            print(
                f"[{done_count:3d}/{total}] {res['job_name']:14s} -> {res['status']:12s} "
                f"({res['elapsed_s']:5.1f}s, retried={res.get('retried', False)}) | total={elapsed_tot:.0f}s",
                flush=True,
            )
    return results
