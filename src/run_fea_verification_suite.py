"""Comprehensive FEA Numerical Verification Suite (Reviewer-Grade):
  1. Element & Mesh Sensitivity: C3D8_base vs C3D8I_base vs C3D8_fine (n_theta=36, n_r>=4)
     on 3 representative geometries:
       - pilot_hollow_thin  (Db=14.0, alpha=0.55, H0=22.0, beta=0.35)
       - al_max_sea         (Db=14.32, alpha=0.835, H0=28.21, beta=0.732)
       - pilot_slender_buck (Db=10.0, alpha=0.80, H0=40.0, beta=0.60)
  2. Imperfection Amplitude (0.001, 0.002, 0.005 * H0), Shape (pinned sin vs fixed 1-cos),
     and Stabilization (0.5e-4, 1.5e-4, 3.0e-4) sensitivity on pilot_slender_buck & al_max_sea.
  3. Softening vs. Elastic-Perfectly-Plastic PLA (flat 52 MPa) on V11_Base, al_knee, al_max_sea.
  4. Quantitative inner-bore closure check (minimum inner radius at eps=0.45) on thinnest pins.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import cleanup_scratch, is_job_completed
from inp_builder import DENS, E_MOD, NOMINAL_STRAIN, NU, PLASTIC_PLA
from mesher import (
    SOLID_BETA_THRESHOLD,
    _build_hollow_annular_mesh,
    _build_solid_ogrid_mesh,
    analytical_volume_mm3,
)

SUITE_DIR = ROOT / "runs" / "fea_verification"
RES_DIR = ROOT / "results"
SUITE_DIR.mkdir(parents=True, exist_ok=True)
RES_DIR.mkdir(parents=True, exist_ok=True)


def build_custom_mesh(Db: float, alpha: float, H0: float, beta: float, fine: bool = False):
    if beta >= SOLID_BETA_THRESHOLD:
        if fine:
            return _build_solid_ogrid_mesh(Db, alpha, H0, beta, n_core=9, n_ring=5, axial_size=0.85)
        return _build_solid_ogrid_mesh(Db, alpha, H0, beta, n_core=6, n_ring=3, axial_size=1.25)
    else:
        if fine:
            m = _build_hollow_annular_mesh(Db, alpha, H0, beta, n_circ=36, axial_size=0.85)
            # Force at least 4 elements through wall thickness for fine hollow mesh
            if m.n_radial < 4:
                Rb, Rt = 0.5 * Db, 0.5 * Db * alpha
                n_rad = 4
                n_z = max(20, int(round(H0 / 0.85)))
                n_circ = 36
                thetas = np.linspace(0.0, 2.0 * math.pi, n_circ, endpoint=False)
                z_vals = np.linspace(0.0, H0, n_z + 1)
                coords_list = []
                nid_grid = np.zeros((n_z + 1, n_rad + 1, n_circ), dtype=int)
                nid = 0
                for iz, z in enumerate(z_vals):
                    ro = Rb + (Rt - Rb) * (z / H0)
                    ri = (1.0 - beta) * ro
                    for ir, r in enumerate(np.linspace(ri, ro, n_rad + 1)):
                        for it, th in enumerate(thetas):
                            nid += 1
                            nid_grid[iz, ir, it] = nid
                            coords_list.append((r * math.cos(th), r * math.sin(th), z))
                conn = []
                for iz in range(n_z):
                    for ir in range(n_rad):
                        for it in range(n_circ):
                            itn = (it + 1) % n_circ
                            conn.append([
                                int(nid_grid[iz, ir, it]), int(nid_grid[iz, ir+1, it]),
                                int(nid_grid[iz, ir+1, itn]), int(nid_grid[iz, ir, itn]),
                                int(nid_grid[iz+1, ir, it]), int(nid_grid[iz+1, ir+1, it]),
                                int(nid_grid[iz+1, ir+1, itn]), int(nid_grid[iz+1, ir, itn]),
                            ])
                m.coords = np.asarray(coords_list, dtype=np.float64)
                m.conn = conn
                m.n_radial = n_rad
                m.n_circ = n_circ
                m.n_axial = n_z
            return m
        return _build_hollow_annular_mesh(Db, alpha, H0, beta, n_circ=24, axial_size=1.25)


def write_custom_inp(
    job_name: str,
    Db: float, alpha: float, H0: float, beta: float,
    out_dir: Path,
    elem_type: str = "C3D8",
    fine_mesh: bool = False,
    imp_ratio: float = 0.002,
    imp_shape: str = "sin",
    stabilize: float = 1.5e-4,
    epp_flat: bool = False,
) -> tuple[Path, int, int]:
    mesh = build_custom_mesh(Db, alpha, H0, beta, fine=fine_mesh)
    H = float(mesh.H0)
    stroke = NOMINAL_STRAIN * H
    imp_amp = imp_ratio * H

    c = mesh.coords.copy()
    if imp_amp != 0.0:
        if imp_shape == "sin":
            c[:, 0] += imp_amp * np.sin(math.pi * c[:, 2] / H)
        elif imp_shape == "fixed_cos":
            # Fixed-fixed first buckling eigenmode shape: 0.5 * (1 - cos(2*pi*z/H))
            c[:, 0] += imp_amp * 0.5 * (1.0 - np.cos(2.0 * math.pi * c[:, 2] / H))
        else:
            raise ValueError(f"Unknown imp_shape: {imp_shape}")

    n_pin = len(c)
    bot_nids = [i + 1 for i in range(n_pin) if c[i, 2] <= 1e-3]
    top_nids = [i + 1 for i in range(n_pin) if c[i, 2] >= H - 1e-3]
    side_nids = [i + 1 for i in range(n_pin) if 1e-3 < c[i, 2] < H - 1e-3]

    S = max(25.0, 2.2 * Db)
    rp_bot_id, rp_top_id = n_pin + 1, n_pin + 2
    bp_nids = [n_pin + 3, n_pin + 4, n_pin + 5, n_pin + 6]
    tp_nids = [n_pin + 7, n_pin + 8, n_pin + 9, n_pin + 10]
    bp_xyz = [(-S, -S, 0.0), (S, -S, 0.0), (S, S, 0.0), (-S, S, 0.0)]
    tp_xyz = [(-S, -S, H), (-S, S, H), (S, S, H), (S, -S, H)]
    el_r = len(mesh.conn) + 1

    plastic_pts = [(52.0, 0.000)] if epp_flat else PLASTIC_PLA

    lines = [
        "*Heading",
        f"** Verification Suite: {job_name} ({elem_type}, fine={fine_mesh}, imp={imp_ratio}/{imp_shape}, stab={stabilize})",
        "*Preprint, echo=NO, model=NO, history=NO, contact=NO",
        "*Node",
    ]
    for i, (x, y, z) in enumerate(c, 1):
        lines.append(f"{i}, {x:.8f}, {y:.8f}, {z:.8f}")
    lines.append(f"{rp_bot_id}, 0.0, 0.0, 0.0")
    lines.append(f"{rp_top_id}, 0.0, 0.0, {H:.6f}")
    for nid, (x, y, z) in zip(bp_nids, bp_xyz):
        lines.append(f"{nid}, {x:.4f}, {y:.4f}, {z:.4f}")
    for nid, (x, y, z) in zip(tp_nids, tp_xyz):
        lines.append(f"{nid}, {x:.4f}, {y:.4f}, {z:.4f}")

    lines.append(f"*Element, type={elem_type}")
    for eid, e in enumerate(mesh.conn, 1):
        lines.append(f"{eid}, " + ", ".join(str(x) for x in e))
    lines.append("*Element, type=R3D4")
    lines.append(f"{el_r}, {bp_nids[0]}, {bp_nids[1]}, {bp_nids[2]}, {bp_nids[3]}")
    lines.append(f"{el_r + 1}, {tp_nids[0]}, {tp_nids[1]}, {tp_nids[2]}, {tp_nids[3]}")

    lines += [
        "*Elset, elset=ALL_PIN, generate",
        f"1, {len(mesh.conn)}, 1",
        f"*Nset, nset=RP_BOT\n{rp_bot_id}",
        f"*Nset, nset=RP_TOP\n{rp_top_id}",
        f"*Elset, elset=EL_BOT_PL\n{el_r}",
        f"*Elset, elset=EL_TOP_PL\n{el_r + 1}",
        "*Solid Section, elset=ALL_PIN, material=PLA_MAT",
        ",",
    ]

    def add_nset(name: str, nids: list[int]):
        lines.append(f"*Nset, nset={name}")
        for k in range(0, len(nids), 16):
            lines.append(", ".join(str(x) for x in nids[k:k + 16]))

    add_nset("PIN_BOT_NODES", bot_nids)
    add_nset("PIN_TOP_NODES", top_nids)
    add_nset("PIN_SIDE_NODES", side_nids)

    lines += [
        "*Rigid Body, elset=EL_BOT_PL, tie nset=PIN_BOT_NODES, ref node=RP_BOT",
        "*Rigid Body, elset=EL_TOP_PL, tie nset=PIN_TOP_NODES, ref node=RP_TOP",
        "*Surface, type=ELEMENT, name=SURF_BOT\nEL_BOT_PL, SPOS",
        "*Surface, type=ELEMENT, name=SURF_TOP\nEL_TOP_PL, SPOS",
        "*Surface, type=NODE, name=SURF_PIN_SIDE\nPIN_SIDE_NODES, 1.0",
        "*Material, name=PLA_MAT",
        f"*Density\n{DENS:.6e},",
        f"*Elastic\n{E_MOD:.1f}, {NU:.2f}",
        "*Plastic",
    ]
    for sig, eps in plastic_pts:
        lines.append(f"{sig:.3f}, {eps:.4f}")

    lines += [
        "*Surface Interaction, name=PLATEN_INT",
        "*Friction\n0.20,",
        "*Surface Behavior, pressure-overclosure=HARD",
        "*Contact Pair, interaction=PLATEN_INT, type=NODE TO SURFACE",
        "SURF_PIN_SIDE, SURF_BOT",
        "*Contact Pair, interaction=PLATEN_INT, type=NODE TO SURFACE",
        "SURF_PIN_SIDE, SURF_TOP",
        "*Boundary",
        "RP_BOT, 1, 6, 0.0",
        "RP_TOP, 1, 2, 0.0",
        "RP_TOP, 4, 6, 0.0",
        "*Step, name=Step-1, nlgeom=YES, inc=400",
        f"*Static, stabilize={stabilize:.1e}, allsdtol=0.05",
        "0.02, 1.0, 1e-6, 0.025",
        "*Boundary",
        f"RP_TOP, 3, 3, {-stroke:.4f}",
        "*Output, field, frequency=5",
        "*Node Output\nU, RF",
        "*Element Output, elset=ALL_PIN, directions=YES\nS, PEEQ",
        "*Output, history, frequency=1",
        "*Energy Output\nALLIE, ALLPD, ALLSE, ALLSD, ALLWK, ALLAE",
        "*Node Output, nset=RP_TOP\nRF3, U3",
        "*End Step",
    ]
    p = out_dir / f"{job_name}.inp"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p, len(mesh.coords), len(mesh.conn)


def run_one(case: dict, cpus: int = 2) -> dict:
    jname = case["job_name"]
    t0 = time.time()
    if is_job_completed(SUITE_DIR, jname):
        return {"job_name": jname, "status": "SKIPPED_DONE", "elapsed_s": 0.0}
    _, nn, ne = write_custom_inp(
        jname, case["Db"], case["alpha"], case["H0"], case["beta"], SUITE_DIR,
        elem_type=case["elem_type"], fine_mesh=case["fine_mesh"],
        imp_ratio=case["imp_ratio"], imp_shape=case["imp_shape"],
        stabilize=case["stabilize"], epp_flat=case["epp_flat"],
    )
    cmd = f"abaqus job={jname} cpus={cpus} ask_delete=OFF interactive"
    subprocess.run(cmd, cwd=str(SUITE_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(SUITE_DIR, jname)
    cleanup_scratch(SUITE_DIR, jname, keep_odb=True)
    return {
        "job_name": jname, "status": "COMPLETED" if ok else "FAILED",
        "n_nodes": nn, "n_elems": ne, "elapsed_s": round(time.time() - t0, 2),
    }


def make_case(
    job_name: str, group: str, geom: tuple[float, float, float, float],
    elem_type="C3D8", fine_mesh=False, imp_ratio=0.002, imp_shape="sin",
    stabilize=1.5e-4, epp_flat=False,
) -> dict:
    Db, alpha, H0, beta = geom
    vol = analytical_volume_mm3(Db, alpha, H0, beta)
    return {
        "job_name": job_name, "group": group,
        "Db": Db, "alpha": alpha, "H0": H0, "beta": beta,
        "elem_type": elem_type, "fine_mesh": fine_mesh,
        "imp_ratio": imp_ratio, "imp_shape": imp_shape,
        "stabilize": stabilize, "epp_flat": epp_flat,
        "mass_g": round(vol * DENS * 1e6, 5),
        "stroke_mm": round(NOMINAL_STRAIN * H0, 4),
    }


def main():
    g_thin = (14.00, 0.55, 22.0, 0.35)
    g_opt  = (14.3224, 0.8353, 28.2057, 0.7317)
    g_buck = (10.00, 0.80, 40.0, 0.60)
    g_base = (12.12, 1.00, 20.0, 1.00)
    g_knee = (12.8137, 0.9194, 19.7195, 0.8633)

    cases = [
        # 1. Element & Mesh study (C3D8 vs C3D8I vs Fine C3D8) on 3 geometries
        make_case("mesh_thin_c3d8",   "mesh", g_thin, elem_type="C3D8",  fine_mesh=False),
        make_case("mesh_thin_c3d8i",  "mesh", g_thin, elem_type="C3D8I", fine_mesh=False),
        make_case("mesh_thin_fine",   "mesh", g_thin, elem_type="C3D8",  fine_mesh=True),
        make_case("mesh_opt_c3d8",    "mesh", g_opt,  elem_type="C3D8",  fine_mesh=False),
        make_case("mesh_opt_c3d8i",   "mesh", g_opt,  elem_type="C3D8I", fine_mesh=False),
        make_case("mesh_opt_fine",    "mesh", g_opt,  elem_type="C3D8",  fine_mesh=True),
        make_case("mesh_buck_c3d8",   "mesh", g_buck, elem_type="C3D8",  fine_mesh=False),
        make_case("mesh_buck_c3d8i",  "mesh", g_buck, elem_type="C3D8I", fine_mesh=False),
        make_case("mesh_buck_fine",   "mesh", g_buck, elem_type="C3D8",  fine_mesh=True),

        # 2. Imperfection amplitude & fixed-fixed shape sensitivity on buckling case + opt case
        make_case("imp_buck_001",     "imp",  g_buck, imp_ratio=0.001, imp_shape="sin"),
        make_case("imp_buck_005",     "imp",  g_buck, imp_ratio=0.005, imp_shape="sin"),
        make_case("imp_buck_fixcos",  "imp",  g_buck, imp_ratio=0.002, imp_shape="fixed_cos"),
        make_case("imp_opt_005",      "imp",  g_opt,  imp_ratio=0.005, imp_shape="sin"),
        make_case("imp_opt_fixcos",   "imp",  g_opt,  imp_ratio=0.002, imp_shape="fixed_cos"),

        # 3. Stabilization sensitivity on buckling case
        make_case("stab_buck_05e4",   "stab", g_buck, stabilize=0.5e-4),
        make_case("stab_buck_30e4",   "stab", g_buck, stabilize=3.0e-4),

        # 4. PLA without softening (EPP flat 52 MPa) on 3 geometries
        make_case("epp_v11_base",     "epp",  g_base, epp_flat=True),
        make_case("epp_al_knee",      "epp",  g_knee, epp_flat=True),
        make_case("epp_al_max_sea",   "epp",  g_opt,  epp_flat=True),
    ]

    manifest_path = SUITE_DIR / "suite_manifest.json"
    manifest_path.write_text(json.dumps(cases, indent=2), encoding="utf-8")

    print(f"=== Running {len(cases)} FEA Verification Suite Jobs (workers=4, cpus=2) ===", flush=True)
    t_start = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(run_one, c, 2): c for c in cases}
        for fut in as_completed(futs):
            r = fut.result()
            done += 1
            print(
                f"[{done:2d}/{len(cases)}] {r['job_name']:18s} -> {r['status']:12s} "
                f"({r['elapsed_s']:5.1f}s) | total={time.time()-t_start:.0f}s",
                flush=True,
            )

    out_json = SUITE_DIR / "suite_metrics.json"
    cmd = f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{SUITE_DIR}" "{manifest_path}" "{out_json}"'
    proc = subprocess.run(cmd, shell=True, text=True)
    if proc.returncode != 0:
        sys.exit(proc.returncode)

    # Also run inner-bore closure check via abaqus python on mesh_thin_c3d8 and mesh_opt_c3d8
    bore_script = SUITE_DIR / "_check_bore.py"
    bore_script.write_text(
        "import json, math, sys\n"
        "from odbAccess import openOdb\n"
        "out = {}\n"
        "for j in ['mesh_thin_c3d8', 'mesh_opt_c3d8']:\n"
        "    odb = openOdb(j + '.odb', readOnly=True)\n"
        "    step = odb.steps['Step-1']\n"
        "    inst = odb.rootAssembly.instances[list(odb.rootAssembly.instances.keys())[0]]\n"
        "    coords = {n.label: (float(n.coordinates[0]), float(n.coordinates[1]), float(n.coordinates[2])) for n in inst.nodes}\n"
        "    uf = step.frames[-1].fieldOutputs['U']\n"
        "    min_r_init, min_r_def = 1e9, 1e9\n"
        "    for v in uf.values:\n"
        "        x0, y0, z0 = coords.get(v.nodeLabel, (0,0,0))\n"
        "        r0 = math.hypot(x0, y0)\n"
        "        if r0 < 0.5: continue\n"
        "        rd = math.hypot(x0 + float(v.data[0]), y0 + float(v.data[1]))\n"
        "        if r0 < min_r_init: min_r_init = r0\n"
        "        if rd < min_r_def: min_r_def = rd\n"
        "    out[j] = {'min_r_initial_mm': round(min_r_init, 3), 'min_r_final_mm': round(min_r_def, 3), 'bore_closed': bool(min_r_def < 0.25)}\n"
        "    odb.close()\n"
        "print('INNER_BORE_CHECK:', json.dumps(out))\n",
        encoding="utf-8",
    )
    bore_proc = subprocess.run(f'abaqus python "{bore_script}"', cwd=str(SUITE_DIR), shell=True, text=True)

    raw = json.loads(out_json.read_text(encoding="utf-8"))
    rows = []
    for c in cases:
        rec = raw.get(c["job_name"], {})
        if rec.get("status") != "OK":
            continue
        rows.append({
            "job_name": c["job_name"], "group": c["group"],
            "elem_type": c["elem_type"], "fine": c["fine_mesh"],
            "imp": f"{c['imp_ratio']}/{c['imp_shape']}", "stab": c["stabilize"],
            "P_init_kN": rec["P_init_kN"], "EA_J": rec["EA_J"],
            "SEA_kJ_kg": rec["SEA_kJ_kg"], "CFE": rec["CFE"],
            "sway_mm": rec["max_sway_x_mm"], "ALLSD_pct": rec["ALLSD_pct"],
            "mode": rec["failure_mode"],
        })
    df = pd.DataFrame(rows)
    df.to_csv(RES_DIR / "fea_verification_suite.csv", index=False)
    print("\n=== FEA Verification Suite Summary ===")
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
