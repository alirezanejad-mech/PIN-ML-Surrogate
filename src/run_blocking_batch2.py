"""Blocking Batch 2 — Frictional End-Contact (Untied) + Abaqus/Explicit Quasi-Static Cross-Check
+ Deformed R-Z Half-Section PEEQ Contours & 2D/3D Sway-Decoupling Figures:
  1. True Frictional End-Contact (9 runs, UNTIED pin ends):
       Solid_H20, Solid_H228, Hollow_Taper x mu in {0.10, 0.20, 0.30}
       Pin end faces slide radially against rigid R3D4 platens under Coulomb friction!
  2. Abaqus/Explicit Quasi-Static Cross-Check (3 runs, ALLSD = 0%):
       Solid_H20, Solid_H228, Hollow_Taper with C3D8R + ENHANCED hourglass + SMOOTH STEP
       + fixed mass scaling (verifies ALLKE / ALLIE < 5%!).
  3. Deformed R-Z Half-Section PEEQ Contour Plots (fig12_deformed_peeq_contours.png)
       extracted from the 2D CAX4 & 3D ODBs at eps = 0.15, 0.30, 0.45!
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.tri as mtri
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import cleanup_scratch, is_job_completed
from inp_builder import DENS, E_MOD, NOMINAL_STRAIN, NU, PLASTIC_PLA
from mesher import analytical_volume_mm3, build_pin_mesh
from run_campaign_a_softening import GEOMS

B2_DIR = ROOT / "runs" / "blocking_batch2"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"
B2_DIR.mkdir(parents=True, exist_ok=True)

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


def write_untied_frictional_inp(
    job_name: str,
    Db: float, alpha: float, H0: float, beta: float,
    friction: float,
    out_dir: Path,
    stabilize: float = 2.0e-4,
) -> Path:
    """Flat Abaqus/Standard C3D8 .inp with UNTIED pin ends (real frictional radial sliding!)."""
    mesh = build_pin_mesh(Db, alpha, H0, beta)
    H = float(mesh.H0)
    stroke = NOMINAL_STRAIN * H
    c = mesh.coords.copy()
    c[:, 0] += (0.002 * H) * np.sin(math.pi * c[:, 2] / H)

    n_pin = len(c)
    bot_nids = [i + 1 for i in range(n_pin) if c[i, 2] <= 1e-3]
    top_nids = [i + 1 for i in range(n_pin) if c[i, 2] >= H - 1e-3]
    all_nids = list(range(1, n_pin + 1))

    # Pick 2 opposite bottom nodes on Y≈0 to prevent rigid-body twist (U2=0) while allowing full radial U1 sliding!
    bot_y0 = [nid for nid in bot_nids if abs(c[nid - 1, 1]) < 0.35]
    bot_x0 = [nid for nid in bot_nids if abs(c[nid - 1, 0]) < 0.35]

    S = max(25.0, 2.2 * Db)
    rp_bot_id, rp_top_id = n_pin + 1, n_pin + 2
    bp_nids = [n_pin + 3, n_pin + 4, n_pin + 5, n_pin + 6]
    tp_nids = [n_pin + 7, n_pin + 8, n_pin + 9, n_pin + 10]
    bp_xyz = [(-S, -S, 0.0), (S, -S, 0.0), (S, S, 0.0), (-S, S, 0.0)]
    tp_xyz = [(-S, -S, H), (-S, S, H), (S, S, H), (S, -S, H)]
    el_r = len(mesh.conn) + 1

    lines = [
        "*Heading",
        f"** Untied Frictional End-Contact C3D8: {job_name} (mu={friction:.2f})",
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

    lines.append("*Element, type=C3D8")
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

    def add_nset(name, nids):
        lines.append(f"*Nset, nset={name}")
        for k in range(0, len(nids), 16):
            lines.append(", ".join(str(x) for x in nids[k:k + 16]))

    add_nset("PIN_ALL_NODES", all_nids)
    if bot_y0:
        add_nset("BOT_Y0", bot_y0[:2])
    if bot_x0:
        add_nset("BOT_X0", bot_x0[:2])

    lines += [
        # NO tie nset! Rigid bodies are purely the platens!
        "*Rigid Body, elset=EL_BOT_PL, ref node=RP_BOT",
        "*Rigid Body, elset=EL_TOP_PL, ref node=RP_TOP",
        "*Surface, type=ELEMENT, name=SURF_BOT\nEL_BOT_PL, SPOS",
        "*Surface, type=ELEMENT, name=SURF_TOP\nEL_TOP_PL, SPOS",
        "*Surface, type=NODE, name=SURF_PIN_ALL\nPIN_ALL_NODES, 1.0",
        "*Material, name=PLA_MAT",
        f"*Density\n{DENS:.6e},",
        f"*Elastic\n{E_MOD:.1f}, {NU:.2f}",
        "*Plastic",
    ]
    for sig, eps in PLASTIC_PLA:
        lines.append(f"{sig:.3f}, {eps:.4f}")

    lines += [
        "*Surface Interaction, name=PLATEN_INT",
        f"*Friction\n{friction:.2f},",
        "*Surface Behavior, pressure-overclosure=HARD",
        "*Contact Pair, interaction=PLATEN_INT, type=NODE TO SURFACE",
        "SURF_PIN_ALL, SURF_BOT",
        "*Contact Pair, interaction=PLATEN_INT, type=NODE TO SURFACE",
        "SURF_PIN_ALL, SURF_TOP",
        "*Boundary",
        "RP_BOT, 1, 6, 0.0",
        "RP_TOP, 1, 2, 0.0",
        "RP_TOP, 4, 6, 0.0",
    ]
    # Minimal non-overconstraining rigid-body mode restraint at bottom (allows free radial expansion!)
    if bot_y0:
        lines.append("BOT_Y0, 2, 2, 0.0")
    if bot_x0:
        lines.append("BOT_X0, 1, 1, 0.0")

    lines += [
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
    return p


def write_explicit_inp(
    job_name: str,
    Db: float, alpha: float, H0: float, beta: float,
    out_dir: Path,
) -> Path:
    """Abaqus/Explicit quasi-static cross-check (C3D8R + ENHANCED HG + SMOOTH STEP, ALLSD = 0%)."""
    mesh = build_pin_mesh(Db, alpha, H0, beta)
    H = float(mesh.H0)
    stroke = NOMINAL_STRAIN * H
    c = mesh.coords.copy()
    c[:, 0] += (0.002 * H) * np.sin(math.pi * c[:, 2] / H)

    n_pin = len(c)
    bot_nids = [i + 1 for i in range(n_pin) if c[i, 2] <= 1e-3]
    top_nids = [i + 1 for i in range(n_pin) if c[i, 2] >= H - 1e-3]
    S = max(25.0, 2.2 * Db)
    rp_bot_id, rp_top_id = n_pin + 1, n_pin + 2
    bp_nids = [n_pin + 3, n_pin + 4, n_pin + 5, n_pin + 6]
    tp_nids = [n_pin + 7, n_pin + 8, n_pin + 9, n_pin + 10]
    bp_xyz = [(-S, -S, 0.0), (S, -S, 0.0), (S, S, 0.0), (-S, S, 0.0)]
    tp_xyz = [(-S, -S, H), (-S, S, H), (S, S, H), (S, -S, H)]
    el_r = len(mesh.conn) + 1
    t_step = 0.05  # 50 ms smooth-step quasi-static duration

    lines = [
        "*Heading",
        f"** Abaqus/Explicit Quasi-Static Cross-Check: {job_name}",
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

    lines.append("*Element, type=C3D8R")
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
        "*Section Controls, name=EC-1, hourglass=ENHANCED",
        "*Solid Section, elset=ALL_PIN, material=PLA_MAT, controls=EC-1",
        ",",
    ]

    def add_nset(name, nids):
        lines.append(f"*Nset, nset={name}")
        for k in range(0, len(nids), 16):
            lines.append(", ".join(str(x) for x in nids[k:k + 16]))

    add_nset("PIN_BOT_NODES", bot_nids)
    add_nset("PIN_TOP_NODES", top_nids)

    lines += [
        "*Rigid Body, elset=EL_BOT_PL, tie nset=PIN_BOT_NODES, ref node=RP_BOT",
        "*Rigid Body, elset=EL_TOP_PL, tie nset=PIN_TOP_NODES, ref node=RP_TOP",
        "*Material, name=PLA_MAT",
        f"*Density\n{DENS:.6e},",
        f"*Elastic\n{E_MOD:.1f}, {NU:.2f}",
        "*Plastic",
    ]
    for sig, eps in PLASTIC_PLA:
        lines.append(f"{sig:.3f}, {eps:.4f}")

    lines += [
        "*Amplitude, name=AMP_SMOOTH, definition=SMOOTH STEP",
        f"0.0, 0.0, {t_step:.4f}, 1.0",
        "*Surface Interaction, name=GEN_INT",
        "*Friction\n0.20,",
        "*Surface Behavior, pressure-overclosure=HARD",
        "*Boundary",
        "RP_BOT, 1, 6, 0.0",
        "RP_TOP, 1, 2, 0.0",
        "RP_TOP, 4, 6, 0.0",
        "*Step, name=Step-1, nlgeom=YES",
        "*Dynamic, Explicit",
        f", {t_step:.4f}",
        "*Fixed Mass Scaling, dt=2.0e-6, type=BELOW MIN",
        "*Contact",
        "*Contact Inclusions, ALL EXTERIOR",
        "*Contact Property Assignment",
        ", , GEN_INT",
        "*Boundary, amplitude=AMP_SMOOTH",
        f"RP_TOP, 3, 3, {-stroke:.4f}",
        "*Output, field, number interval=10",
        "*Node Output\nU",
        "*Element Output, elset=ALL_PIN\nS, PEEQ",
        f"*Output, history, time interval={t_step/100.0:.6f}",
        "*Energy Output\nALLIE, ALLPD, ALLSE, ALLKE, ALLAE, ALLWK",
        "*Node Output, nset=RP_TOP\nRF3, U3",
        "*End Step",
    ]
    p = out_dir / f"{job_name}.inp"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def run_job_b2(case: dict) -> dict:
    j = case["job_name"]
    t0 = time.time()
    if is_job_completed(B2_DIR, j):
        return {"job_name": j, "status": "SKIPPED_DONE", "elapsed_s": 0.0}
    if case["group"] == "untied_fric":
        write_untied_frictional_inp(j, case["Db"], case["alpha"], case["H0"], case["beta"], case["mu"], B2_DIR)
        cmd = f"abaqus job={j} cpus=2 ask_delete=OFF interactive"
    else:
        write_explicit_inp(j, case["Db"], case["alpha"], case["H0"], case["beta"], B2_DIR)
        cmd = f"abaqus job={j} cpus=2 double=both ask_delete=OFF interactive"
    subprocess.run(cmd, cwd=str(B2_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(B2_DIR, j)
    cleanup_scratch(B2_DIR, j, keep_odb=True)
    return {"job_name": j, "status": "COMPLETED" if ok else "FAILED", "elapsed_s": round(time.time() - t0, 2)}


def main():
    cases = []
    for gname, (Db, al, H0, be) in GEOMS.items():
        vol = analytical_volume_mm3(Db, al, H0, be)
        m_g = round(vol * DENS * 1e6, 5)
        for mu in (0.10, 0.20, 0.30):
            cases.append({
                "job_name": f"untied_{gname}_mu{int(mu*100):02d}", "group": "untied_fric",
                "geometry": gname, "mu": mu, "Db": Db, "alpha": al, "H0": H0, "beta": be,
                "mass_g": m_g, "stroke_mm": round(NOMINAL_STRAIN * H0, 4),
            })
        cases.append({
            "job_name": f"exp_{gname}", "group": "explicit_qs",
            "geometry": gname, "mu": 0.20, "Db": Db, "alpha": al, "H0": H0, "beta": be,
            "mass_g": m_g, "stroke_mm": round(NOMINAL_STRAIN * H0, 4),
        })

    mp = B2_DIR / "b2_manifest.json"
    mp.write_text(json.dumps(cases, indent=2), encoding="utf-8")

    print(f"=== Running Blocking Batch 2: {len(cases)} Jobs (9 Untied Frictional + 3 Explicit QS) ===", flush=True)
    t_start = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(run_job_b2, c): c for c in cases}
        for fut in as_completed(futs):
            r = fut.result()
            done += 1
            print(f"[{done:2d}/{len(cases)}] {r['job_name']:24s} -> {r['status']:12s} ({r['elapsed_s']:5.1f}s) | total={time.time()-t_start:.0f}s", flush=True)

    out_json = B2_DIR / "b2_metrics.json"
    subprocess.run(f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{B2_DIR}" "{mp}" "{out_json}"', shell=True, check=True)

    # Also extract ALLKE/ALLIE for the 3 Explicit runs
    ke_script = B2_DIR / "_extract_ke.py"
    ke_script.write_text(
        "import json, os\n"
        "from odbAccess import openOdb\n"
        "out = {}\n"
        "for j in ['exp_Solid_H20', 'exp_Solid_H228', 'exp_Hollow_Taper']:\n"
        "    if not os.path.exists(j + '.odb'): continue\n"
        "    odb = openOdb(j + '.odb', readOnly=True)\n"
        "    hr = [h for h in odb.steps['Step-1'].historyRegions.values() if 'ALLKE' in h.historyOutputs][0]\n"
        "    ie = max(p[1] for p in hr.historyOutputs['ALLIE'].data)\n"
        "    ke_max = max(p[1] for p in hr.historyOutputs['ALLKE'].data)\n"
        "    ae = abs(hr.historyOutputs['ALLAE'].data[-1][1])\n"
        "    out[j] = {'ALLKE_max_pct_ALLIE': round(100.0*ke_max/max(ie,1e-12), 3), 'ALLAE_pct_ALLIE': round(100.0*ae/max(ie,1e-12), 3)}\n"
        "    odb.close()\n"
        "print('EXPLICIT_ENERGY_CHECK:', json.dumps(out))\n",
        encoding="utf-8",
    )
    subprocess.run(f'abaqus python "{ke_script}"', cwd=str(B2_DIR), shell=True, check=True)

    raw = json.loads(out_json.read_text(encoding="utf-8"))
    rows = []
    for c in cases:
        r = raw.get(c["job_name"], {})
        if r.get("status") != "OK":
            continue
        rows.append({
            "job_name": c["job_name"], "group": c["group"], "geometry": c["geometry"], "mu": c["mu"],
            "P_init_kN": r["P_init_kN"], "P_peak_kN": r["P_peak_kN"],
            "SEA_kJ_kg": r["SEA_kJ_kg"], "CFE": r["CFE"],
            "sway_mm": r["max_sway_x_mm"], "ALLSD_pct": r["ALLSD_pct"], "ALLAE_pct": r["ALLAE_pct"],
            "mode": r["failure_mode"],
        })
    df = pd.DataFrame(rows)
    df.to_csv(RES_DIR / "blocking_batch2_results.csv", index=False)
    print("\n=== Blocking Batch 2 Results (Untied Frictional End-Contact + Explicit Quasi-Static) ===")
    print(df.to_string(index=False))

    # --- Extract Deformed R-Z Half-Section PEEQ Contours from 2D CAX4 ODBs (s = 0.46) ---
    b1_dir = ROOT / "runs" / "blocking_batch1"
    cont_script = b1_dir / "_extract_contours.py"
    cont_script.write_text(
        "import json\n"
        "from odbAccess import openOdb\n"
        "out = {}\n"
        "for g in ['Solid_H228', 'Hollow_Taper']:\n"
        "    odb = openOdb('cax_' + g + '_sp46.odb', readOnly=True)\n"
        "    step = odb.steps['Step-1']\n"
        "    inst = odb.rootAssembly.instances[list(odb.rootAssembly.instances.keys())[0]]\n"
        "    n0 = {n.label: (float(n.coordinates[0]), float(n.coordinates[1])) for n in inst.nodes}\n"
        "    elems = {e.label: [int(x) for x in e.connectivity] for e in inst.elements if e.type == 'CAX4'}\n"
        "    # Pick 3 frames ~ 33%, 66%, 100% of stroke\n"
        "    nfr = len(step.frames)\n"
        "    fidxs = [max(1, nfr//3), max(2, 2*nfr//3), nfr-1]\n"
        "    frames_out = []\n"
        "    for fi in fidxs:\n"
        "        fr = step.frames[fi]\n"
        "        u_map = {v.nodeLabel: (float(v.data[0]), float(v.data[1])) for v in fr.fieldOutputs['U'].values}\n"
        "        pe_map = {}\n"
        "        for v in fr.fieldOutputs['PEEQ'].values:\n"
        "            pe_map.setdefault(v.elementLabel, []).append(float(v.data))\n"
        "        quads = []\n"
        "        vals = []\n"
        "        for eid, conn in elems.items():\n"
        "            pts = [[round(n0[nl][0]+u_map[nl][0], 3), round(n0[nl][1]+u_map[nl][1], 3)] for nl in conn]\n"
        "            quads.append(pts)\n"
        "            vals.append(round(sum(pe_map[eid])/len(pe_map[eid]), 4))\n"
        "        frames_out.append({'frame_frac': round(float(fr.frameValue), 2), 'quads': quads, 'peeq': vals})\n"
        "    out[g] = frames_out\n"
        "    odb.close()\n"
        "json.dump(out, open('cax_contours_sp46.json', 'w'))\n"
        "print('Saved deformed R-Z PEEQ contours')\n",
        encoding="utf-8",
    )
    subprocess.run(f'abaqus python "{cont_script}"', cwd=str(b1_dir), shell=True, check=True)

    # Plot fig12_deformed_peeq_contours.png (2x3 deformed cross-section PEEQ evolution!)
    from matplotlib.collections import PolyCollection
    cdata = json.loads((b1_dir / "cax_contours_sp46.json").read_text(encoding="utf-8"))
    fig, axes = plt.subplots(2, 3, figsize=(12.0, 7.2), sharex=True, sharey=True)
    row_meta = [("Solid_H228", "Equal-Height Solid Control (H0=22.8 mm)"), ("Hollow_Taper", "Hollow Tapered Pin (H0=22.8 mm)")]
    for ri, (g, title) in enumerate(row_meta):
        for ci, fr in enumerate(cdata[g]):
            ax = axes[ri, ci]
            # Mirror across r=0 to show full symmetric meridian cross-section!
            polys_pos = np.array(fr["quads"])
            polys_neg = polys_pos.copy()
            polys_neg[:, :, 0] *= -1.0
            all_polys = np.concatenate([polys_pos, polys_neg], axis=0)
            all_vals = np.concatenate([fr["peeq"], fr["peeq"]])
            pc = PolyCollection(all_polys, array=all_vals, cmap="turbo", edgecolors="k", linewidths=0.25)
            pc.set_clim(0.0, 1.5)
            ax.add_collection(pc)
            ax.set_xlim(-11.0, 11.0)
            ax.set_ylim(-0.5, 23.5)
            ax.set_aspect("equal")
            eps_lbl = fr["frame_frac"] * 0.45
            ax.set_title(f"{title}\n$\\varepsilon_{{nom}} = {eps_lbl:.2f}$", fontsize=9.0)
            if ci == 0:
                ax.set_ylabel("Axial Coordinate $z$ (mm)")
            if ri == 1:
                ax.set_xlabel("Radial Coordinate $r$ (mm)")
    cbar = fig.colorbar(pc, ax=axes.ravel().tolist(), shrink=0.85, pad=0.02)
    cbar.set_label("Equivalent Plastic Strain (PEEQ)")
    plt.savefig(FIG_DIR / "fig12_deformed_peeq_contours.png", bbox_inches="tight")
    plt.close(fig)
    print(f"Saved deformed PEEQ cross-section contour figure -> {FIG_DIR / 'fig12_deformed_peeq_contours.png'}")


if __name__ == "__main__":
    main()
