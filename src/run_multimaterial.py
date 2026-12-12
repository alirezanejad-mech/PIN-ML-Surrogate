"""Multi-Material Geometry Synergy Study across all 6 Polymer/Composite Grades
from PIN-V2/03_Abaqus_Models/materials_corrected.inp:
  1. PLA       (V11 validated card: E=1150 MPa, nu=0.30, rho=1.233e-9 t/mm^3, softening)
  2. PLA/CF    (E=1530 MPa, nu=0.33, rho=1.300e-9, sigma_y=73.4 MPa)
  3. PLA/GF    (E=1039 MPa, nu=0.33, rho=1.256e-9, sigma_y=42.5 MPa)
  4. PP        (E=770 MPa,  nu=0.45, rho=0.946e-9, sigma_y=30.0 MPa)
  5. PP/CF     (E=3456 MPa, nu=0.35, rho=0.947e-9, sigma_y=34.5 MPa)
  6. PP/GF     (E=2400 MPa, nu=0.35, rho=1.040e-9, sigma_y=45.0 MPa)

Evaluates 3 key geometries x 6 materials = 18 Abaqus/Standard jobs:
  - V11_Baseline : Solid cylinder (Db=12.12, alpha=1.00, H0=20.0, beta=1.00)
  - Opt_Knee     : Active-Learning Stability-Aware Knee Optimum
  - Opt_Max_SEA  : Active-Learning Stability-Aware Max-SEA Hollow Tapered Optimum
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
from mesher import analytical_volume_mm3, build_pin_mesh

RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"
MM_DIR = ROOT / "runs" / "multimaterial"
MM_DIR.mkdir(parents=True, exist_ok=True)

NOMINAL_STRAIN = 0.45

MATERIALS = {
    "PLA": {
        "label": "PLA (Neat)",
        "E": 1150.0, "nu": 0.30, "dens": 1.233e-9,
        "plastic": [(52.0, 0.000), (43.0, 0.163), (35.5, 0.357), (28.0, 0.598)],
    },
    "PLA_CF": {
        "label": "PLA / Carbon",
        "E": 1530.0, "nu": 0.33, "dens": 1.300e-9,
        "plastic": [(73.4, 0.000)],
    },
    "PLA_GF": {
        "label": "PLA / Glass",
        "E": 1039.0, "nu": 0.33, "dens": 1.256e-9,
        "plastic": [(42.5, 0.000)],
    },
    "PP": {
        "label": "PP (Neat)",
        "E": 770.0, "nu": 0.45, "dens": 9.46e-10,
        "plastic": [(30.0, 0.000)],
    },
    "PP_CF": {
        "label": "PP / Carbon",
        "E": 3456.0, "nu": 0.35, "dens": 9.47e-10,
        "plastic": [(34.5, 0.000)],
    },
    "PP_GF": {
        "label": "PP / Glass",
        "E": 2400.0, "nu": 0.35, "dens": 1.040e-9,
        "plastic": [(45.0, 0.000)],
    },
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


def write_material_pin_inp(
    job_name: str,
    Db: float, alpha: float, H0: float, beta: float,
    mat_key: str,
    out_dir: Path,
    stabilize: float = 1.5e-4,
    max_inc: float = 0.025,
) -> Path:
    mesh = build_pin_mesh(Db, alpha, H0, beta)
    mat = MATERIALS[mat_key]
    H = float(mesh.H0)
    stroke = NOMINAL_STRAIN * H
    imp_x = 0.002 * H

    c = mesh.coords.copy()
    c[:, 0] += imp_x * np.sin(math.pi * c[:, 2] / H)

    n_pin = len(c)
    bot_nids = [i + 1 for i in range(n_pin) if c[i, 2] <= 1e-3]
    top_nids = [i + 1 for i in range(n_pin) if c[i, 2] >= H - 1e-3]
    side_nids = [i + 1 for i in range(n_pin) if 1e-3 < c[i, 2] < H - 1e-3]

    S = max(25.0, 2.2 * mesh.Db)
    rp_bot_id, rp_top_id = n_pin + 1, n_pin + 2
    bp_nids = [n_pin + 3, n_pin + 4, n_pin + 5, n_pin + 6]
    tp_nids = [n_pin + 7, n_pin + 8, n_pin + 9, n_pin + 10]
    bp_xyz = [(-S, -S, 0.0), (S, -S, 0.0), (S, S, 0.0), (-S, S, 0.0)]
    tp_xyz = [(-S, -S, H), (-S, S, H), (S, S, H), (S, -S, H)]
    el_r = len(mesh.conn) + 1

    lines = [
        "*Heading",
        f"** Multi-Material Pin Implicit C3D8: {job_name} ({mat_key})",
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
        f"*Solid Section, elset=ALL_PIN, material={mat_key}",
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
        f"*Material, name={mat_key}",
        f"*Density\n{mat['dens']:.6e},",
        f"*Elastic\n{mat['E']:.1f}, {mat['nu']:.2f}",
        "*Plastic",
    ]
    for sig, eps in mat["plastic"]:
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
        f"0.02, 1.0, 1e-6, {max_inc:.4f}",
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


def run_one_mm(meta: dict, cpus: int = 2) -> dict:
    jname = meta["job_name"]
    t0 = time.time()
    if is_job_completed(MM_DIR, jname):
        return {"job_name": jname, "status": "SKIPPED_DONE", "elapsed_s": 0.0}

    write_material_pin_inp(
        jname, meta["Db"], meta["alpha"], meta["H0"], meta["beta"],
        meta["material"], MM_DIR, stabilize=1.5e-4,
    )
    cmd = f"abaqus job={jname} cpus={cpus} ask_delete=OFF interactive"
    subprocess.run(cmd, cwd=str(MM_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(MM_DIR, jname)
    retried = False
    if not ok:
        retried = True
        write_material_pin_inp(
            jname, meta["Db"], meta["alpha"], meta["H0"], meta["beta"],
            meta["material"], MM_DIR, stabilize=3.5e-4, max_inc=0.015,
        )
        subprocess.run(cmd, cwd=str(MM_DIR), shell=True, capture_output=True, text=True)
        ok = is_job_completed(MM_DIR, jname)

    cleanup_scratch(MM_DIR, jname, keep_odb=True)
    return {
        "job_name": jname,
        "status": "COMPLETED" if ok else "FAILED",
        "retried": retried,
        "elapsed_s": round(time.time() - t0, 2),
    }


def main():
    # Load the Active-Learning verified optimal geometries (fallback to safe_* if needed)
    al_csv = RES_DIR / "verification_al.csv"
    if al_csv.exists():
        vdf = pd.read_csv(al_csv).set_index("Design")
        knee_row = vdf.loc["al_knee"]
        sea_row = vdf.loc["al_max_sea"]
    else:
        vdf = pd.read_csv(RES_DIR / "verification_buckling_safe.csv").set_index("Design")
        knee_row = vdf.loc["safe_knee"]
        sea_row = vdf.loc["safe_max_sea"]

    geometries = {
        "V11_Base":    (12.12, 1.00, 20.0, 1.00),
        "Opt_Knee":    (float(knee_row["Db_mm"]), float(knee_row["alpha"]), float(knee_row["H0_mm"]), float(knee_row["beta"])),
        "Opt_Max_SEA": (float(sea_row["Db_mm"]),  float(sea_row["alpha"]),  float(sea_row["H0_mm"]),  float(sea_row["beta"])),
    }

    manifest = []
    for mat_key, mat in MATERIALS.items():
        for gname, (Db, alpha, H0, beta) in geometries.items():
            vol = analytical_volume_mm3(Db, alpha, H0, beta)
            mass_g = vol * mat["dens"] * 1e6
            manifest.append({
                "job_name": f"mm_{mat_key}_{gname}",
                "material": mat_key,
                "material_label": mat["label"],
                "geometry": gname,
                "Db": round(Db, 4),
                "alpha": round(alpha, 4),
                "H0": round(H0, 4),
                "beta": round(beta, 4),
                "volume_mm3": round(vol, 3),
                "mass_g": round(mass_g, 5),
                "stroke_mm": round(NOMINAL_STRAIN * H0, 4),
            })

    manifest_path = MM_DIR / "mm_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print(f"=== Running {len(manifest)} Multi-Material Abaqus/Standard Jobs (6 Materials x 3 Geometries) ===", flush=True)
    t_start = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(run_one_mm, m, 2): m for m in manifest}
        for fut in as_completed(futs):
            r = fut.result()
            done += 1
            print(
                f"[{done:2d}/{len(manifest)}] {r['job_name']:24s} -> {r['status']:12s} "
                f"({r['elapsed_s']:5.1f}s) | total={time.time()-t_start:.0f}s",
                flush=True,
            )

    out_json = MM_DIR / "mm_metrics.json"
    cmd = f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{MM_DIR}" "{manifest_path}" "{out_json}"'
    proc = subprocess.run(cmd, shell=True, text=True)
    if proc.returncode != 0:
        sys.exit(proc.returncode)

    raw = json.loads(out_json.read_text(encoding="utf-8"))
    rows = []
    for m in manifest:
        rec = raw.get(m["job_name"])
        if not rec or rec.get("status") != "OK":
            continue
        rows.append({
            "Material": m["material"],
            "Material_Label": m["material_label"],
            "Geometry": m["geometry"],
            "mass_g": rec["mass_g"],
            "P_init_kN": rec["P_init_kN"],
            "EA_J": rec["EA_J"],
            "SEA_kJ_kg": rec["SEA_kJ_kg"],
            "CFE": rec["CFE"],
            "sway_mm": rec["max_sway_x_mm"],
            "ALLSD_pct": rec["ALLSD_pct"],
            "Failure_Mode": rec["failure_mode"],
        })
    df = pd.DataFrame(rows)
    df.to_csv(RES_DIR / "multimaterial_results.csv", index=False)
    print("\n=== Multi-Material x Geometry Synergy Results ===")
    print(df.to_string(index=False))

    # --- Figure 8: Multi-Material x Geometry Synergy (SEA + CFE + Force-Strain) ---
    mat_order = ["PLA_CF", "PP_GF", "PP_CF", "PLA", "PLA_GF", "PP"]
    mat_labels = [MATERIALS[k]["label"] for k in mat_order]
    geom_order = ["V11_Base", "Opt_Knee", "Opt_Max_SEA"]
    geom_labels = ["V11 Baseline (Solid Cyl.)", "Opt. Knee (AL-Verified)", "Opt. Max-SEA (Hollow Tapered)"]
    geom_colors = ["#636363", "#7570b3", "#1b9e77"]

    fig, axes = plt.subplots(1, 2, figsize=(13.2, 5.0))
    x = np.arange(len(mat_order))
    w = 0.25

    for gi, (g, gl, col) in enumerate(zip(geom_order, geom_labels, geom_colors)):
        sub = df[df["Geometry"] == g].set_index("Material")
        vals = [float(sub.loc[m, "SEA_kJ_kg"]) for m in mat_order]
        bars = axes[0].bar(x + (gi - 1) * w, vals, width=w, color=col, edgecolor="k", lw=0.45, label=gl)
        for b, v in zip(bars, vals):
            axes[0].text(b.get_x() + b.get_width() / 2, v + 0.5, f"{v:.1f}",
                         ha="center", va="bottom", fontsize=7.2, rotation=90)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(mat_labels, rotation=18, ha="right")
    axes[0].set_ylim(0, float(df["SEA_kJ_kg"].max()) * 1.18)
    axes[0].set_ylabel("Specific Energy Absorption, SEA (kJ/kg)")
    axes[0].set_title("(a) SEA Across 6 Polymer/Composite Grades × 3 Geometries")
    axes[0].legend(frameon=True, fontsize=8.2, loc="upper right")

    # Right: Force-strain curves for Opt_Max_SEA across all 6 materials
    mat_palette = {
        "PLA_CF": "#d62728", "PP_GF": "#ff7f0e", "PP_CF": "#2ca02c",
        "PLA": "#1f77b4", "PLA_GF": "#9467bd", "PP": "#8c564b",
    }
    for m in mat_order:
        rec = raw[f"mm_{m}_Opt_Max_SEA"]
        u_norm = np.array(rec["curve_u_mm"]) / float(rec["H0"])
        axes[1].plot(
            u_norm, rec["curve_f_kN"], lw=2.0, color=mat_palette[m],
            label=f"{MATERIALS[m]['label']} (SEA={rec['SEA_kJ_kg']:.1f} kJ/kg, CFE={rec['CFE']:.2f})",
        )
    axes[1].set_xlabel(r"Nominal Compressive Strain $\varepsilon = u / H_0$ (-)")
    axes[1].set_ylabel("Axial Crushing Force (kN)")
    axes[1].set_title("(b) Opt. Max-SEA Hollow Tapered Pin Across 6 Materials")
    axes[1].legend(frameon=True, fontsize=8.0, loc="upper left")

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig8_multimaterial_synergy.png", bbox_inches="tight")
    plt.close(fig)
    print(f"Saved multi-material synergy figure -> {FIG_DIR / 'fig8_multimaterial_synergy.png'}")


if __name__ == "__main__":
    main()
