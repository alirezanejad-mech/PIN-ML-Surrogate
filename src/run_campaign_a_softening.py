"""Campaign A: Parametric Softening Dose-Response & Full-Field PEEQ/Mises Mechanics (18 Abaqus Runs).

Parametric constitutive law:
    sigma(eps_p) = sigma_y * [1 - s * (1 - exp(-eps_p / eps_0))]
    with sigma_y = 52.0 MPa, eps_0 = 0.25, and 6 softening indices:
        s in {-0.20 (hardening), 0.00 (EPP), +0.15, +0.30, +0.46 (~PLA), +0.60 (strong softening)}

Evaluates 3 STRICTLY EQUAL-MASS (2.845 g) geometries x 6 softening levels = 18 runs:
    1. Solid_H20    : V11 solid cylinder (Db=12.12, alpha=1.00, H0=20.00, beta=1.00)
    2. Solid_H228   : Equal-mass/equal-height solid control (Db=11.358, alpha=1.00, H0=22.773, beta=1.00)
    3. Hollow_Taper : Equal-mass hollow tapered optimum (Db=12.249, alpha=0.888, H0=22.773, beta=0.808)

Extracts SEA, exact homogeneous bound SEA_hom(s), eta = SEA/SEA_hom(s), P_peak, CFE, sway,
AND full-field element PEEQ distribution (mean, std, CV, axial z-profile) to directly test
the Jensen-inequality strain-localization mechanism!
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
from inp_builder import DENS, E_MOD, NOMINAL_STRAIN, NU
from mesher import analytical_volume_mm3
from run_round2_fixes import write_r2_inp

CAMP_A_DIR = ROOT / "runs" / "campaign_a_softening"
RES_DIR = ROOT / "results"
FIG_DIR = ROOT / "figures"
CAMP_A_DIR.mkdir(parents=True, exist_ok=True)

SIGMA_Y = 52.0
EPS_0 = 0.25
S_LEVELS = [-0.20, 0.00, 0.15, 0.30, 0.46, 0.60]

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


def make_plastic_curve(s: float) -> list[tuple[float, float]]:
    eps_pts = [0.000, 0.050, 0.120, 0.220, 0.350, 0.500, 0.700, 1.000]
    pts = []
    for ep in eps_pts:
        sig = SIGMA_Y * (1.0 - s * (1.0 - math.exp(-ep / EPS_0)))
        pts.append((round(max(sig, 8.0), 3), ep))
    return pts


def sea_hom_parametric(s: float) -> float:
    eps_true = math.log(1.0 / (1.0 - NOMINAL_STRAIN))
    eps_el = SIGMA_Y / E_MOD
    w_el = 0.5 * SIGMA_Y * eps_el
    grid = np.linspace(0.0, max(0.0, eps_true - eps_el), 2000)
    sg = np.maximum(SIGMA_Y * (1.0 - s * (1.0 - np.exp(-grid / EPS_0))), 8.0)
    w_pl = float(np.trapezoid(sg, grid))
    return (w_el + w_pl) / (DENS * 1e9)


def run_one_a(case: dict, cpus: int = 2) -> dict:
    jname = case["job_name"]
    t0 = time.time()
    if is_job_completed(CAMP_A_DIR, jname):
        return {"job_name": jname, "status": "SKIPPED_DONE", "elapsed_s": 0.0}
    pts = make_plastic_curve(case["s"])
    write_r2_inp(jname, case["Db"], case["alpha"], case["H0"], case["beta"], CAMP_A_DIR, fine_mesh=False, plastic_pts=pts)
    cmd = f"abaqus job={jname} cpus={cpus} ask_delete=OFF interactive"
    subprocess.run(cmd, cwd=str(CAMP_A_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(CAMP_A_DIR, jname)
    if not ok:
        write_r2_inp(jname, case["Db"], case["alpha"], case["H0"], case["beta"], CAMP_A_DIR, fine_mesh=False, plastic_pts=pts, stabilize=3.5e-4)
        subprocess.run(cmd, cwd=str(CAMP_A_DIR), shell=True, capture_output=True, text=True)
        ok = is_job_completed(CAMP_A_DIR, jname)
    cleanup_scratch(CAMP_A_DIR, jname, keep_odb=True)
    return {"job_name": jname, "status": "COMPLETED" if ok else "FAILED", "elapsed_s": round(time.time() - t0, 2)}


def main():
    cases = []
    for s in S_LEVELS:
        s_tag = f"m{int(abs(s)*100):02d}" if s < 0 else f"p{int(s*100):02d}"
        for gname, (Db, alpha, H0, beta) in GEOMS.items():
            vol = analytical_volume_mm3(Db, alpha, H0, beta)
            cases.append({
                "job_name": f"ca_{gname}_s{s_tag}",
                "geometry": gname,
                "s": s,
                "Db": Db, "alpha": alpha, "H0": H0, "beta": beta,
                "mass_g": round(vol * DENS * 1e6, 5),
                "stroke_mm": round(NOMINAL_STRAIN * H0, 4),
            })

    mp = CAMP_A_DIR / "ca_manifest.json"
    mp.write_text(json.dumps(cases, indent=2), encoding="utf-8")

    print(f"=== Running Campaign A: {len(cases)} Softening Dose-Response Jobs (workers=4, cpus=2) ===", flush=True)
    t_start = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(run_one_a, c, 2): c for c in cases}
        for fut in as_completed(futs):
            r = fut.result()
            done += 1
            print(f"[{done:2d}/{len(cases)}] {r['job_name']:24s} -> {r['status']:12s} ({r['elapsed_s']:5.1f}s) | total={time.time()-t_start:.0f}s", flush=True)

    # Extract standard metrics
    out_json = CAMP_A_DIR / "ca_metrics.json"
    subprocess.run(f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{CAMP_A_DIR}" "{mp}" "{out_json}"', shell=True, check=True)

    # Extract full-field PEEQ, MISES, and axial PEEQ(z/H0) profiles via abaqus python
    field_script = CAMP_A_DIR / "_extract_fields.py"
    field_script.write_text(
        "import json, math, os\n"
        "from odbAccess import openOdb\n"
        "manifest = json.load(open('ca_manifest.json'))\n"
        "out = {}\n"
        "for m in manifest:\n"
        "    j = m['job_name']\n"
        "    if not os.path.exists(j + '.odb'): continue\n"
        "    odb = openOdb(j + '.odb', readOnly=True)\n"
        "    step = odb.steps['Step-1']\n"
        "    inst = odb.rootAssembly.instances[list(odb.rootAssembly.instances.keys())[0]]\n"
        "    # Element centroids (initial Z)\n"
        "    ncoords = {n.label: float(n.coordinates[2]) for n in inst.nodes}\n"
        "    ez = {}\n"
        "    for el in inst.elements:\n"
        "        if el.type.startswith('C3D8'):\n"
        "            ez[el.label] = sum(ncoords[n] for n in el.connectivity) / float(len(el.connectivity))\n"
        "    fr = step.frames[-1]\n"
        "    peeq_f = fr.fieldOutputs['PEEQ']\n"
        "    s_f = fr.fieldOutputs['S']\n"
        "    el_peeq = {}\n"
        "    for v in peeq_f.values:\n"
        "        if v.elementLabel in ez:\n"
        "            el_peeq.setdefault(v.elementLabel, []).append(float(v.data))\n"
        "    el_mises = {}\n"
        "    for v in s_f.values:\n"
        "        if v.elementLabel in ez:\n"
        "            el_mises.setdefault(v.elementLabel, []).append(float(v.mises))\n"
        "    pvals = [sum(v)/len(v) for v in el_peeq.values()]\n"
        "    mvals = [sum(v)/len(v) for v in el_mises.values()]\n"
        "    mean_p = sum(pvals)/len(pvals)\n"
        "    std_p = math.sqrt(sum((x - mean_p)**2 for x in pvals)/len(pvals))\n"
        "    max_p = max(pvals)\n"
        "    # 12 axial bins along z/H0\n"
        "    H0 = float(m['H0'])\n"
        "    bins = [[] for _ in range(12)]\n"
        "    for eid, vals in el_peeq.items():\n"
        "        b = min(11, max(0, int((ez[eid] / H0) * 12.0)))\n"
        "        bins[b].append(sum(vals)/len(vals))\n"
        "    z_prof = [round(sum(b)/len(b), 4) if b else 0.0 for b in bins]\n"
        "    out[j] = {\n"
        "        'peeq_mean': round(mean_p, 4), 'peeq_std': round(std_p, 4),\n"
        "        'peeq_cv': round(std_p / max(mean_p, 1e-9), 4), 'peeq_max': round(max_p, 4),\n"
        "        'mises_mean': round(sum(mvals)/len(mvals), 2),\n"
        "        'peeq_z_profile': z_prof,\n"
        "        'peeq_hist_vals': [round(x, 4) for x in pvals],\n"
        "    }\n"
        "    odb.close()\n"
        "json.dump(out, open('ca_fields.json', 'w'), indent=2)\n"
        "print('Extracted fields for', len(out), 'jobs')\n",
        encoding="utf-8",
    )
    subprocess.run(f'abaqus python "{field_script}"', cwd=str(CAMP_A_DIR), shell=True, check=True)

    raw_m = json.loads(out_json.read_text(encoding="utf-8"))
    raw_f = json.loads((CAMP_A_DIR / "ca_fields.json").read_text(encoding="utf-8"))

    rows = []
    for c in cases:
        j = c["job_name"]
        m, f = raw_m[j], raw_f[j]
        shom = sea_hom_parametric(c["s"])
        rows.append({
            "job_name": j, "geometry": c["geometry"], "s": c["s"],
            "mass_g": c["mass_g"],
            "SEA_kJ_kg": m["SEA_kJ_kg"], "SEA_hom_kJ_kg": round(shom, 3),
            "eta_hom": round(m["SEA_kJ_kg"] / shom, 4),
            "P_init_kN": m["P_init_kN"], "P_peak_kN": m["P_peak_kN"],
            "CFE": m["CFE"], "sway_mm": m["max_sway_x_mm"],
            "ALLSD_pct": m["ALLSD_pct"],
            "peeq_mean": f["peeq_mean"], "peeq_std": f["peeq_std"],
            "peeq_cv": f["peeq_cv"], "peeq_max": f["peeq_max"],
        })
    df = pd.DataFrame(rows)
    df.to_csv(RES_DIR / "campaign_a_softening_results.csv", index=False)
    print("\n=== Campaign A: Softening Dose-Response & PEEQ Localization Results ===")
    print(df[["geometry", "s", "SEA_kJ_kg", "eta_hom", "sway_mm", "peeq_mean", "peeq_std", "peeq_cv"]].to_string(index=False))

    # --- Figure 9: Softening Dose-Response (Headline Mechanism Figure!) ---
    fig, axes = plt.subplots(1, 2, figsize=(12.6, 4.9))
    g_styles = {
        "Solid_H20":    ("o--", "#636363", "Solid Cyl. (H0=20 mm, 2.85 g)"),
        "Solid_H228":   ("s-.", "#8c564b", "Solid Control (H0=22.8 mm, 2.85 g)"),
        "Hollow_Taper": ("^-",  "#1b9e77", "Hollow Tapered (H0=22.8 mm, 2.84 g)"),
    }
    for g, (st, col, lbl) in g_styles.items():
        sub = df[df["geometry"] == g].sort_values("s")
        axes[0].plot(sub["s"], sub["eta_hom"], st, lw=2.2, ms=7, color=col, label=lbl)
    axes[0].axvline(0.0, color="k", ls=":", lw=1.0, alpha=0.6)
    axes[0].axhline(1.0, color="#d62728", ls="--", lw=1.1, alpha=0.7, label=r"Homogeneous Bound ($\eta = 1.0$)")
    axes[0].set_xlabel(r"Constitutive Softening Index $s$  ($s<0$: hardening, $s=0$: EPP, $s>0$: softening)")
    axes[0].set_ylabel(r"Normalized Efficiency $\eta = \mathrm{SEA} / \mathrm{SEA}_{\mathrm{hom}}(s)$ (-)")
    axes[0].set_title("(a) Softening Dose–Response: Efficiency Relative to Homogeneous Bound")
    axes[0].legend(frameon=True, fontsize=8.0, loc="lower left")

    # Right: % SEA gain of Hollow_Taper vs Solid_H20 & Solid_H228 AND PEEQ_std reduction vs s
    piv_sea = df.pivot(index="s", columns="geometry", values="SEA_kJ_kg")
    piv_cv  = df.pivot(index="s", columns="geometry", values="peeq_cv")
    gain_vs_h20 = 100.0 * (piv_sea["Hollow_Taper"] - piv_sea["Solid_H20"]) / piv_sea["Solid_H20"]
    gain_vs_h228 = 100.0 * (piv_sea["Hollow_Taper"] - piv_sea["Solid_H228"]) / piv_sea["Solid_H228"]
    cv_drop = 100.0 * (piv_cv["Solid_H20"] - piv_cv["Hollow_Taper"]) / piv_cv["Solid_H20"]

    ax2 = axes[1]
    ax2.plot(piv_sea.index, gain_vs_h20, "^-", lw=2.2, ms=7, color="#1b9e77", label=r"$\Delta$SEA vs. Solid (H0=20 mm)")
    ax2.plot(piv_sea.index, gain_vs_h228, "s--", lw=2.0, ms=6.5, color="#2171b5", label=r"$\Delta$SEA vs. Equal-Height Solid (H0=22.8 mm)")
    ax2.axhline(0.0, color="k", lw=0.8)
    ax2.axvline(0.0, color="k", ls=":", lw=1.0, alpha=0.6)
    ax2.set_xlabel(r"Constitutive Softening Index $s$ (-)")
    ax2.set_ylabel("Equal-Mass SEA Gain of Hollow Taper (%)")
    ax2.set_title("(b) Hollow-Taper SEA Gain Scales Monotonically with Softening $s$")
    ax2.legend(frameon=True, fontsize=8.2, loc="upper left")
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig9_softening_dose_response.png", bbox_inches="tight")
    plt.close(fig)

    # --- Figure 10: Full-Field PEEQ Profiles & Histograms at s = 0.46 (~PLA) ---
    fig, axes = plt.subplots(1, 2, figsize=(12.4, 4.7))
    z_bins = np.linspace(0.5 / 12.0, 11.5 / 12.0, 12)
    for g, (st, col, lbl) in g_styles.items():
        j = f"ca_{g}_sp46"
        prof = raw_f[j]["peeq_z_profile"]
        axes[0].plot(z_bins, prof, st, lw=2.2, ms=6, color=col, label=f"{lbl} (CV={raw_f[j]['peeq_cv']:.2f})")
    axes[0].set_xlabel(r"Normalized Axial Position $z / H_0$ (-)")
    axes[0].set_ylabel("Slice-Averaged Equivalent Plastic Strain (PEEQ)")
    axes[0].set_title(r"(a) Axial Plastic-Strain Profile at $s = 0.46$ ($\varepsilon_{\mathrm{nom}} = 0.45$)")
    axes[0].legend(frameon=True, fontsize=8.0, loc="best")

    for g, (st, col, lbl) in g_styles.items():
        j = f"ca_{g}_sp46"
        vals = raw_f[j]["peeq_hist_vals"]
        axes[1].hist(vals, bins=22, density=True, alpha=0.45, color=col, edgecolor=col, lw=1.2,
                     label=f"{lbl}\n(mean={raw_f[j]['peeq_mean']:.2f}, SD={raw_f[j]['peeq_std']:.2f})")
    axes[1].set_xlabel("Element Equivalent Plastic Strain (PEEQ)")
    axes[1].set_ylabel("Probability Density")
    axes[1].set_title(r"(b) Element PEEQ Distribution at $s = 0.46$ (Jensen Localization Test)")
    axes[1].legend(frameon=True, fontsize=7.8, loc="upper right")
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig10_peeq_field_mechanics.png", bbox_inches="tight")
    plt.close(fig)
    print(f"Saved Campaign A figures -> fig9_softening_dose_response.png, fig10_peeq_field_mechanics.png")


if __name__ == "__main__":
    main()
