"""Campaign C & D: Robustness (Platen Tilt + Friction) & Numerical Credibility (C3D8R Enhanced Hourglass)
15 Fast Abaqus/Standard Runs:
  Campaign C (12 runs):
    3 equal-mass geometries (Solid_H20, Solid_H228, Hollow_Taper) x 4 perturbations:
      - Oblique platen tilt theta = 2 deg (top platen rotated 2 deg about Y-axis)
      - Oblique platen tilt theta = 5 deg (top platen rotated 5 deg about Y-axis)
      - Low friction mu = 0.10
      - High friction mu = 0.30
  Campaign D (3 runs):
    C3D8R with *Section Controls, hourglass=ENHANCED on 3 regimes:
      - pilot_hollow_thin, eqm_max_sea, pilot_slender_buck
    (Checks shear-locking sensitivity against fully integrated C3D8.)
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
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import cleanup_scratch, is_job_completed
from inp_builder import DENS, E_MOD, NOMINAL_STRAIN, NU, PLASTIC_PLA
from mesher import analytical_volume_mm3, build_pin_mesh

CD_DIR = ROOT / "runs" / "campaign_cd_robustness"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"
CD_DIR.mkdir(parents=True, exist_ok=True)

GEOMS = {
    "Solid_H20":    (12.1200, 1.0000, 20.0000, 1.0000),
    "Solid_H228":   (11.3581, 1.0000, 22.7727, 1.0000),
    "Hollow_Taper": (12.2487, 0.8882, 22.7727, 0.8083),
}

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


def write_cd_inp(
    job_name: str,
    Db: float, alpha: float, H0: float, beta: float,
    out_dir: Path,
    tilt_deg: float = 0.0,
    friction: float = 0.20,
    elem_type: str = "C3D8",
    stabilize: float = 1.5e-4,
) -> Path:
    mesh = build_pin_mesh(Db, alpha, H0, beta)
    H = float(mesh.H0)
    stroke = NOMINAL_STRAIN * H
    c = mesh.coords.copy()
    c[:, 0] += (0.002 * H) * np.sin(math.pi * c[:, 2] / H)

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

    lines = [
        "*Heading",
        f"** Campaign C/D: {job_name} (tilt={tilt_deg}deg, mu={friction}, elem={elem_type})",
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
    ]
    if elem_type == "C3D8R":
        lines += [
            "*Section Controls, name=EC-1, hourglass=ENHANCED",
            "*Solid Section, elset=ALL_PIN, material=PLA_MAT, controls=EC-1",
            ",",
        ]
    else:
        lines += [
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
    for sig, eps in PLASTIC_PLA:
        lines.append(f"{sig:.3f}, {eps:.4f}")

    tilt_rad = math.radians(tilt_deg)
    lines += [
        "*Surface Interaction, name=PLATEN_INT",
        f"*Friction\n{friction:.2f},",
        "*Surface Behavior, pressure-overclosure=HARD",
        "*Contact Pair, interaction=PLATEN_INT, type=NODE TO SURFACE",
        "SURF_PIN_SIDE, SURF_BOT",
        "*Contact Pair, interaction=PLATEN_INT, type=NODE TO SURFACE",
        "SURF_PIN_SIDE, SURF_TOP",
        "*Boundary",
        "RP_BOT, 1, 6, 0.0",
        "RP_TOP, 1, 2, 0.0",
        "RP_TOP, 4, 4, 0.0",
        "RP_TOP, 6, 6, 0.0",
        "*Step, name=Step-1, nlgeom=YES, inc=400",
        f"*Static, stabilize={stabilize:.1e}, allsdtol=0.05",
        "0.02, 1.0, 1e-6, 0.025",
        "*Boundary",
        f"RP_TOP, 3, 3, {-stroke:.4f}",
        f"RP_TOP, 5, 5, {tilt_rad:.6f}",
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


def run_one_cd(case: dict, cpus: int = 2) -> dict:
    jname = case["job_name"]
    t0 = time.time()
    if is_job_completed(CD_DIR, jname):
        return {"job_name": jname, "status": "SKIPPED_DONE", "elapsed_s": 0.0}
    write_cd_inp(
        jname, case["Db"], case["alpha"], case["H0"], case["beta"], CD_DIR,
        tilt_deg=case["tilt_deg"], friction=case["friction"], elem_type=case["elem_type"],
    )
    cmd = f"abaqus job={jname} cpus={cpus} ask_delete=OFF interactive"
    subprocess.run(cmd, cwd=str(CD_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(CD_DIR, jname)
    if not ok:
        write_cd_inp(
            jname, case["Db"], case["alpha"], case["H0"], case["beta"], CD_DIR,
            tilt_deg=case["tilt_deg"], friction=case["friction"], elem_type=case["elem_type"],
            stabilize=3.5e-4,
        )
        subprocess.run(cmd, cwd=str(CD_DIR), shell=True, capture_output=True, text=True)
        ok = is_job_completed(CD_DIR, jname)
    cleanup_scratch(CD_DIR, jname, keep_odb=True)
    return {"job_name": jname, "status": "COMPLETED" if ok else "FAILED", "elapsed_s": round(time.time() - t0, 2)}


def make_cd_case(job_name: str, group: str, geom: tuple, tilt_deg=0.0, friction=0.20, elem_type="C3D8") -> dict:
    Db, alpha, H0, beta = geom
    vol = analytical_volume_mm3(Db, alpha, H0, beta)
    return {
        "job_name": job_name, "group": group,
        "Db": Db, "alpha": alpha, "H0": H0, "beta": beta,
        "tilt_deg": tilt_deg, "friction": friction, "elem_type": elem_type,
        "mass_g": round(vol * DENS * 1e6, 5),
        "stroke_mm": round(NOMINAL_STRAIN * H0, 4),
    }


def main():
    cases = []
    # Campaign C: Oblique tilt (2 deg, 5 deg) + Friction (0.10, 0.30) on 3 equal-mass geometries
    for gname, geom in GEOMS.items():
        cases.append(make_cd_case(f"rob_{gname}_tilt2", "tilt", geom, tilt_deg=2.0))
        cases.append(make_cd_case(f"rob_{gname}_tilt5", "tilt", geom, tilt_deg=5.0))
        cases.append(make_cd_case(f"rob_{gname}_mu10",  "fric", geom, friction=0.10))
        cases.append(make_cd_case(f"rob_{gname}_mu30",  "fric", geom, friction=0.30))

    # Campaign D: C3D8R Enhanced Hourglass check on 3 regimes
    cases.append(make_cd_case("c3d8r_hollow_thin",  "c3d8r", (14.00, 0.55, 22.0, 0.35), elem_type="C3D8R"))
    cases.append(make_cd_case("c3d8r_hollow_taper", "c3d8r", GEOMS["Hollow_Taper"],     elem_type="C3D8R"))
    cases.append(make_cd_case("c3d8r_slender_buck", "c3d8r", (10.00, 0.80, 40.0, 0.60), elem_type="C3D8R"))

    mp = CD_DIR / "cd_manifest.json"
    mp.write_text(json.dumps(cases, indent=2), encoding="utf-8")

    print(f"=== Running Campaign C & D: {len(cases)} Robustness & C3D8R Jobs (workers=4, cpus=2) ===", flush=True)
    t_start = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(run_one_cd, c, 2): c for c in cases}
        for fut in as_completed(futs):
            r = fut.result()
            done += 1
            print(f"[{done:2d}/{len(cases)}] {r['job_name']:22s} -> {r['status']:12s} ({r['elapsed_s']:5.1f}s) | total={time.time()-t_start:.0f}s", flush=True)

    out_json = CD_DIR / "cd_metrics.json"
    subprocess.run(f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{CD_DIR}" "{mp}" "{out_json}"', shell=True, check=True)

    raw = json.loads(out_json.read_text(encoding="utf-8"))
    rows = []
    for c in cases:
        rec = raw.get(c["job_name"], {})
        if rec.get("status") != "OK":
            continue
        rows.append({
            "job_name": c["job_name"], "group": c["group"],
            "tilt_deg": c["tilt_deg"], "friction": c["friction"], "elem_type": c["elem_type"],
            "P_init_kN": rec["P_init_kN"], "P_peak_kN": rec["P_peak_kN"],
            "SEA_kJ_kg": rec["SEA_kJ_kg"], "CFE": rec["CFE"],
            "sway_mm": rec["max_sway_x_mm"], "ALLSD_pct": rec["ALLSD_pct"],
            "ALLAE_pct": rec["ALLAE_pct"], "mode": rec["failure_mode"],
        })
    df = pd.DataFrame(rows)
    df.to_csv(RES_DIR / "campaign_cd_results.csv", index=False)
    print("\n=== Campaign C (Oblique Tilt & Friction Robustness) + Campaign D (C3D8R Check) ===")
    print(df.to_string(index=False))

    # --- Figure 11: Robustness Under Oblique Platen Tilt & Friction ---
    # Include baseline 0 deg / mu=0.20 values from verified runs
    base_sea = {"Solid_H20": 17.00, "Solid_H228": 17.42, "Hollow_Taper": 17.99}
    base_sway = {"Solid_H20": 0.69, "Solid_H228": 2.26, "Hollow_Taper": 0.09}

    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.7))
    g_styles = {
        "Solid_H20":    ("o--", "#636363", "Solid Cyl. (H0=20 mm)"),
        "Solid_H228":   ("s-.", "#8c564b", "Solid Control (H0=22.8 mm)"),
        "Hollow_Taper": ("^-",  "#1b9e77", "Hollow Tapered (H0=22.8 mm)"),
    }
    tilts = [0.0, 2.0, 5.0]
    for g, (st, col, lbl) in g_styles.items():
        s_vals = [
            base_sea[g],
            float(df.loc[df["job_name"] == f"rob_{g}_tilt2", "SEA_kJ_kg"].iloc[0]),
            float(df.loc[df["job_name"] == f"rob_{g}_tilt5", "SEA_kJ_kg"].iloc[0]),
        ]
        sw_vals = [
            base_sway[g],
            float(df.loc[df["job_name"] == f"rob_{g}_tilt2", "sway_mm"].iloc[0]),
            float(df.loc[df["job_name"] == f"rob_{g}_tilt5", "sway_mm"].iloc[0]),
        ]
        axes[0].plot(tilts, s_vals, st, lw=2.2, ms=7, color=col, label=lbl)
        axes[1].plot(tilts, sw_vals, st, lw=2.2, ms=7, color=col, label=lbl)

    axes[0].set_xlabel("Top Platen Oblique Tilt Angle (deg)")
    axes[0].set_ylabel("Specific Energy Absorption, SEA (kJ/kg)")
    axes[0].set_xticks(tilts)
    axes[0].set_title("(a) SEA Retention Under Oblique Loading (Equal Mass)")
    axes[0].legend(frameon=True, fontsize=8.2, loc="lower left")

    axes[1].set_xlabel("Top Platen Oblique Tilt Angle (deg)")
    axes[1].set_ylabel("Max Centroidal Lateral Sway (mm)")
    axes[1].set_xticks(tilts)
    axes[1].set_title("(b) Lateral Sway Suppression Under Oblique Tilt")
    axes[1].legend(frameon=True, fontsize=8.2, loc="upper left")

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig11_oblique_robustness.png", bbox_inches="tight")
    plt.close(fig)
    print(f"Saved Campaign C robustness figure -> {FIG_DIR / 'fig11_oblique_robustness.png'}")


if __name__ == "__main__":
    main()
