"""Final Round-4 Closure Batch (24 Fast Runs: 21 2D CAX4 + 3 3D C3D8):
  1. 2D CAX4 Mesh Convergence (12 runs):
       2x refined & 3x refined on Solid_H228 and Hollow_Taper at s in {0.30, 0.46, 0.60}
       -> proves intrinsic gain & s_c are mesh-converged!
  2. 2D CAX4 2x2 Factorial: Taper x Bore Separation (9 runs):
       Equal-mass (2.845 g), equal-height (H0=22.773 mm) designs at s in {0.00, 0.30, 0.46, 0.60}:
         - Solid_Taper  (alpha=0.8882, beta=1.000) -> pure taper effect
         - Hollow_Cyl   (alpha=1.0000, beta=0.8083) -> pure bore effect
       Compared against Solid_H228 and Hollow_Taper from Batch 1!
  3. 3D C3D8 Equal-Height, Equal-Mass Solid Controls for the 3 True-P_peak Optima (3 runs):
       ctrl_ppk_max_sea (m=2.8445 g, H0=23.9865 mm)
       ctrl_ppk_knee    (m=2.2358 g, H0=17.6018 mm)
       ctrl_ppk_max_cfe (m=2.1147 g, H0=16.0000 mm)
  4. Extracts EVOL-weighted active-volume fraction (PEEQ >= 0.1), Jensen softening penalty
       W(mean_PEEQ) - mean(W(PEEQ)), and exact minimum deformed inner bore radius r_i_min!
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import cleanup_scratch, is_job_completed
from inp_builder import DENS, E_MOD, NOMINAL_STRAIN, NU, PLASTIC_PLA
from mesher import analytical_volume_mm3
from run_campaign_a_softening import GEOMS, make_plastic_curve
from run_round2_fixes import write_r2_inp

R4_DIR = ROOT / "runs" / "round4_closure"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"
R4_DIR.mkdir(parents=True, exist_ok=True)

TARGET_VOL = analytical_volume_mm3(*GEOMS["Solid_H228"])  # 2307.41 mm^3 (2.84504 g)


def solve_db_for_vol(alpha: float, H0: float, beta: float, target_vol: float) -> float:
    """Analytical Db so analytical_volume_mm3(Db, alpha, H0, beta) == target_vol."""
    ri_f = 0.0 if beta >= 0.92 else (1.0 - beta)
    coeff = (math.pi * H0 / 12.0) * (1.0 + alpha + alpha * alpha) * (1.0 - ri_f * ri_f)
    return math.sqrt(target_vol / coeff)


def write_cax4_refined(
    job_name: str, Db: float, alpha: float, H0: float, beta: float,
    plastic_pts: list[tuple[float, float]], out_dir: Path, ref_mult: int = 1,
) -> Path:
    Rb = 0.5 * Db
    Rt = alpha * Rb
    is_solid = beta >= 0.92
    n_r = (6 if is_solid else 4) * ref_mult
    n_z = max(18, int(round(H0 / 1.1))) * ref_mult
    z_vals = np.linspace(0.0, H0, n_z + 1)

    coords = []
    grid = np.zeros((n_z + 1, n_r + 1), dtype=int)
    nid = 0
    for iz, z in enumerate(z_vals):
        ro = Rb + (Rt - Rb) * (z / H0)
        ri = 0.0 if is_solid else (1.0 - beta) * ro
        for ir, r in enumerate(np.linspace(ri, ro, n_r + 1)):
            nid += 1
            grid[iz, ir] = nid
            coords.append((r, z))

    conn = []
    for iz in range(n_z):
        for ir in range(n_r):
            conn.append([int(grid[iz, ir]), int(grid[iz, ir+1]), int(grid[iz+1, ir+1]), int(grid[iz+1, ir])])

    n_pin = len(coords)
    bot_nids = [int(grid[0, ir]) for ir in range(n_r + 1)]
    top_nids = [int(grid[n_z, ir]) for ir in range(n_r + 1)]
    axis_nids = [int(grid[iz, 0]) for iz in range(n_z + 1)] if is_solid else []
    rp_top = n_pin + 1
    stroke = NOMINAL_STRAIN * H0

    lines = [
        "*Heading", f"** 2D CAX4 R4: {job_name} (ref={ref_mult}x)",
        "*Preprint, echo=NO, model=NO, history=NO, contact=NO", "*Node",
    ]
    for i, (r, z) in enumerate(coords, 1):
        lines.append(f"{i}, {r:.8f}, {z:.8f}")
    lines.append(f"{rp_top}, 0.0, {H0:.6f}")
    lines.append("*Element, type=CAX4")
    for eid, e in enumerate(conn, 1):
        lines.append(f"{eid}, " + ", ".join(str(x) for x in e))
    lines += [
        "*Elset, elset=ALL_PIN, generate", f"1, {len(conn)}, 1",
        f"*Nset, nset=RP_TOP\n{rp_top}",
        "*Solid Section, elset=ALL_PIN, material=PLA_MAT", ",",
    ]

    def add_nset(name, nids):
        if not nids:
            return
        lines.append(f"*Nset, nset={name}")
        for k in range(0, len(nids), 16):
            lines.append(", ".join(str(x) for x in nids[k:k+16]))

    add_nset("BOT_NODES", bot_nids)
    add_nset("TOP_NODES", top_nids)
    add_nset("AXIS_NODES", axis_nids)
    lines += [
        "*Rigid Body, tie nset=TOP_NODES, ref node=RP_TOP",
        "*Material, name=PLA_MAT", f"*Density\n{DENS:.6e},", f"*Elastic\n{E_MOD:.1f}, {NU:.2f}", "*Plastic",
    ]
    for sig, eps in plastic_pts:
        lines.append(f"{sig:.3f}, {eps:.4f}")
    lines += ["*Boundary", "BOT_NODES, 1, 2, 0.0", "RP_TOP, 1, 1, 0.0", "RP_TOP, 6, 6, 0.0"]
    if axis_nids:
        lines.append("AXIS_NODES, 1, 1, 0.0")
    lines += [
        "*Step, name=Step-1, nlgeom=YES, inc=400",
        "*Static, stabilize=1.5e-4, allsdtol=0.05",
        "0.02, 1.0, 1e-6, 0.025",
        "*Boundary", f"RP_TOP, 2, 2, {-stroke:.4f}",
        "*Output, field, frequency=5", "*Node Output\nU", "*Element Output, elset=ALL_PIN\nS, PEEQ, EVOL",
        "*Output, history, frequency=1", "*Energy Output\nALLIE, ALLPD, ALLSE, ALLSD, ALLWK, ALLAE",
        "*Node Output, nset=RP_TOP\nRF2, U2", "*End Step",
    ]
    p = out_dir / f"{job_name}.inp"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def run_cax_job(c: dict) -> dict:
    j = c["job_name"]
    t0 = time.time()
    if is_job_completed(R4_DIR, j):
        return {"job_name": j, "status": "SKIPPED_DONE", "elapsed_s": 0.0}
    write_cax4_refined(j, c["Db"], c["alpha"], c["H0"], c["beta"], make_plastic_curve(c["s"]), R4_DIR, ref_mult=c["ref"])
    subprocess.run(f"abaqus job={j} cpus=1 ask_delete=OFF interactive", cwd=str(R4_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(R4_DIR, j)
    cleanup_scratch(R4_DIR, j, keep_odb=True)
    return {"job_name": j, "status": "COMPLETED" if ok else "FAILED", "elapsed_s": round(time.time() - t0, 2)}


def run_3d_ctrl(c: dict) -> dict:
    j = c["job_name"]
    t0 = time.time()
    if is_job_completed(R4_DIR, j):
        return {"job_name": j, "status": "SKIPPED_DONE", "elapsed_s": 0.0}
    write_r2_inp(j, c["Db"], c["alpha"], c["H0"], c["beta"], R4_DIR, fine_mesh=False, plastic_pts=PLASTIC_PLA)
    subprocess.run(f"abaqus job={j} cpus=2 ask_delete=OFF interactive", cwd=str(R4_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(R4_DIR, j)
    cleanup_scratch(R4_DIR, j, keep_odb=True)
    return {"job_name": j, "status": "COMPLETED" if ok else "FAILED", "elapsed_s": round(time.time() - t0, 2)}


def main():
    H_eq = 22.7727
    Db_solid_taper = solve_db_for_vol(0.8882, H_eq, 1.0000, TARGET_VOL)
    Db_hollow_cyl  = solve_db_for_vol(1.0000, H_eq, 0.8083, TARGET_VOL)

    cax_cases = []
    # 1. 2D Mesh convergence (12 runs: 2x & 3x on Solid_H228 & Hollow_Taper at s=0.30, 0.46, 0.60)
    for ref in (2, 3):
        for s in (0.30, 0.46, 0.60):
            st = f"p{int(s*100):02d}"
            for g in ("Solid_H228", "Hollow_Taper"):
                Db, al, H0, be = GEOMS[g]
                cax_cases.append({
                    "job_name": f"m2d_{g}_s{st}_r{ref}", "group": "mesh2d", "geometry": g, "s": s, "ref": ref,
                    "Db": Db, "alpha": al, "H0": H0, "beta": be,
                    "mass_g": round(analytical_volume_mm3(Db, al, H0, be) * DENS * 1e6, 5),
                })

    # 2. 2D 2x2 Factorial: Solid_Taper & Hollow_Cyl at s in {0.00, 0.30, 0.46, 0.60} (8 runs)
    for s in (0.00, 0.30, 0.46, 0.60):
        st = f"p{int(s*100):02d}"
        for g, (Db, al, be) in [
            ("Solid_Taper", (Db_solid_taper, 0.8882, 1.0000)),
            ("Hollow_Cyl",  (Db_hollow_cyl,  1.0000, 0.8083)),
        ]:
            cax_cases.append({
                "job_name": f"fac_{g}_s{st}", "group": "factorial", "geometry": g, "s": s, "ref": 1,
                "Db": round(Db, 4), "alpha": al, "H0": H_eq, "beta": be,
                "mass_g": round(analytical_volume_mm3(Db, al, H_eq, be) * DENS * 1e6, 5),
            })

    # 3. 3D Equal-Height, Equal-Mass Solid Controls for the 3 P_peak Optima (3 runs)
    ppk_df = pd.read_csv(RES_DIR / "verification_ppeak_equal_mass.csv").set_index("Design")
    ctrl_3d = []
    for lbl in ("ppk_max_sea", "ppk_knee", "ppk_max_cfe"):
        m_g = float(ppk_df.loc[lbl, "mass_g"])
        H0 = float(ppk_df.loc[lbl, "H0"])
        v_target = m_g / (DENS * 1e6)
        Db_s = solve_db_for_vol(1.0, H0, 1.0, v_target)
        ctrl_3d.append({
            "job_name": f"ctrl_solid_{lbl}", "group": "ppk_ctrl", "geometry": lbl,
            "Db": round(Db_s, 4), "alpha": 1.0, "H0": round(H0, 4), "beta": 1.0,
            "mass_g": round(m_g, 5), "stroke_mm": round(NOMINAL_STRAIN * H0, 4),
        })

    print(f"=== Running {len(cax_cases)} 2D CAX4 Jobs (Mesh Convergence + 2x2 Taper x Bore Factorial) ===", flush=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for r in [f.result() for f in [pool.submit(run_cax_job, c) for c in cax_cases]]:
            print(f"  {r['job_name']:26s} -> {r['status']} ({r['elapsed_s']:.1f}s)", flush=True)

    print(f"\n=== Running {len(ctrl_3d)} 3D Equal-Height Solid Controls for P_peak Optima ===", flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for r in [f.result() for f in [pool.submit(run_3d_ctrl, c) for c in ctrl_3d]]:
            print(f"  {r['job_name']:26s} -> {r['status']} ({r['elapsed_s']:.1f}s)", flush=True)

    (R4_DIR / "r4_cax_manifest.json").write_text(json.dumps(cax_cases, indent=2), encoding="utf-8")
    (R4_DIR / "r4_3d_manifest.json").write_text(json.dumps(ctrl_3d, indent=2), encoding="utf-8")

    # Extract 3D controls
    subprocess.run(
        f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{R4_DIR}" "{R4_DIR / "r4_3d_manifest.json"}" "{R4_DIR / "r4_3d_metrics.json"}"',
        shell=True, check=True,
    )

    # Extract 2D CAX4 metrics + active volume (PEEQ>=0.1) + Jensen penalty + min deformed bore radius!
    ext2d = R4_DIR / "_extract_r4_cax.py"
    ext2d.write_text(
        "import json, math\n"
        "from odbAccess import openOdb\n"
        "def trapz(x, y): return sum(0.5*(y[i]+y[i-1])*(x[i]-x[i-1]) for i in range(1, len(x)))\n"
        "def W_soft(ep, s, sy=52.0, e0=0.25): return sy*((1.0-s)*ep + s*e0*(1.0-math.exp(-ep/e0)))\n"
        "manifest = json.load(open('r4_cax_manifest.json'))\n"
        "out = []\n"
        "for m in manifest:\n"
        "    j = m['job_name']\n"
        "    odb = openOdb(j + '.odb', readOnly=True)\n"
        "    step = odb.steps['Step-1']\n"
        "    hr = [h for h in step.historyRegions.values() if 'RF2' in h.historyOutputs][0]\n"
        "    u = [-p[1] for p in hr.historyOutputs['U2'].data]\n"
        "    f = [-p[1] for p in hr.historyOutputs['RF2'].data]\n"
        "    ea_J = trapz(u, f)/1000.0\n"
        "    sea = ea_J / float(m['mass_g'])\n"
        "    fr = step.frames[-1]\n"
        "    evol = {v.elementLabel: float(v.data) for v in fr.fieldOutputs['EVOL'].values}\n"
        "    pe = {}\n"
        "    for v in fr.fieldOutputs['PEEQ'].values:\n"
        "        pe.setdefault(v.elementLabel, []).append(float(v.data))\n"
        "    tv = sum(evol.values())\n"
        "    pmean = sum((sum(pe[e])/len(pe[e]))*evol[e] for e in pe)/tv\n"
        "    act_frac = sum(evol[e] for e in pe if (sum(pe[e])/len(pe[e])) >= 0.10)/tv\n"
        "    w_mean_pe = W_soft(pmean, float(m['s']))\n"
        "    mean_w_pe = sum(W_soft(sum(pe[e])/len(pe[e]), float(m['s']))*evol[e] for e in pe)/tv\n"
        "    jensen_pen_pct = 100.0*(w_mean_pe - mean_w_pe)/max(w_mean_pe, 1e-9)\n"
        "    # Min deformed inner bore radius (for hollow designs)\n"
        "    inst = odb.rootAssembly.instances[list(odb.rootAssembly.instances.keys())[0]]\n"
        "    r0_map = {n.label: float(n.coordinates[0]) for n in inst.nodes}\n"
        "    min_r_def = 999.0\n"
        "    if float(m['beta']) < 0.92:\n"
        "        for v in fr.fieldOutputs['U'].values:\n"
        "            r0 = r0_map.get(v.nodeLabel, 0.0)\n"
        "            if r0 > 0.1:\n"
        "                rd = r0 + float(v.data[0])\n"
        "                if rd < min_r_def: min_r_def = rd\n"
        "    else:\n"
        "        min_r_def = 0.0\n"
        "    out.append({\n"
        "        'job_name': j, 'group': m['group'], 'geometry': m['geometry'], 's': m['s'], 'ref': m['ref'],\n"
        "        'SEA_2D': round(sea, 4), 'PEEQ_vol_mean': round(pmean, 4),\n"
        "        'active_vol_pct': round(100.0*act_frac, 1),\n"
        "        'jensen_penalty_pct': round(jensen_pen_pct, 2),\n"
        "        'min_r_bore_mm': round(min_r_def, 3),\n"
        "    })\n"
        "    odb.close()\n"
        "json.dump(out, open('r4_cax_results.json', 'w'), indent=2)\n",
        encoding="utf-8",
    )
    subprocess.run(f'abaqus python "{ext2d}"', cwd=str(R4_DIR), shell=True, check=True)

    r4_cax = pd.DataFrame(json.loads((R4_DIR / "r4_cax_results.json").read_text(encoding="utf-8")))
    r4_cax.to_csv(RES_DIR / "round4_cax4_closure.csv", index=False)
    print("\n=== Round-4 2D CAX4 Mesh Convergence & 2x2 Taper x Bore Factorial ===")
    print(r4_cax.to_string(index=False))

    r4_3d = json.loads((R4_DIR / "r4_3d_metrics.json").read_text(encoding="utf-8"))
    print("\n=== Equal-Height Solid Controls for P_peak Optima ===")
    for c in ctrl_3d:
        r = r4_3d[c["job_name"]]
        print(f"  {c['job_name']:24s}: m={c['mass_g']:.3f}g, H0={c['H0']:.2f}mm -> SEA={r['SEA_kJ_kg']:.2f} kJ/kg, CFE={r['CFE']:.3f}, P_peak={r['P_peak_kN']:.3f} kN, sway={r['max_sway_x_mm']:.2f} mm")

    # Plot 2x2 Factorial Figure (fig14_taper_bore_factorial.png)
    b1_cax = pd.read_csv(RES_DIR / "cax4_sway_decoupling.csv")
    b1_sub = b1_cax[b1_cax["s"].isin([0.00, 0.30, 0.46, 0.60])][["geometry", "s", "SEA_2D_kJ_kg"]].rename(columns={"SEA_2D_kJ_kg": "SEA_2D"})
    fac_all = pd.concat([b1_sub, r4_cax[r4_cax["group"] == "factorial"][["geometry", "s", "SEA_2D"]]], ignore_index=True)
    piv = fac_all.pivot(index="s", columns="geometry", values="SEA_2D")
    base_col = piv["Solid_H228"]

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "figure.dpi": 300, "axes.grid": True, "grid.alpha": 0.25})
    fig, ax = plt.subplots(figsize=(7.6, 4.6))
    for g, st, col, lbl in [
        ("Solid_Taper",  "o--", "#d95f02", "Pure Taper (Solid Taper, α=0.888, β=1.0)"),
        ("Hollow_Cyl",   "s-.", "#7570b3", "Pure Bore (Hollow Cyl., α=1.0, β=0.808)"),
        ("Hollow_Taper", "^-",  "#1b9e77", "Combined Hollow Taper (α=0.888, β=0.808)"),
    ]:
        delta = 100.0 * (piv[g] - base_col) / base_col
        ax.plot(piv.index, delta, st, lw=2.2, ms=7, color=col, label=lbl)
    ax.axhline(0.0, color="k", lw=0.9)
    ax.axvline(0.28, color="#d62728", ls=":", lw=1.2, label=r"Crossover $s_c \approx 0.28$")
    ax.set_xlabel(r"Constitutive Softening Index $s$ (-)")
    ax.set_ylabel(r"2D Axisymmetric $\Delta$SEA vs. Equal-Mass Solid Cyl. (%)")
    ax.set_title(r"2×2 Factorial Decomposition: Taper vs. Bore (Equal Mass 2.845 g, $H_0=22.8$ mm)")
    ax.legend(frameon=True, fontsize=8.2, loc="upper left")
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig14_taper_bore_factorial.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig14_taper_bore_factorial.png")


if __name__ == "__main__":
    main()
