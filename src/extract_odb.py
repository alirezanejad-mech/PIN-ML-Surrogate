"""Extract crashworthiness metrics and failure mode from Abaqus/Standard ODBs.

Run via:
    abaqus python src/extract_odb.py <run_dir> <manifest_json> <output_json>
"""
import json
import math
import os
import sys
from odbAccess import openOdb


def find_rp_region(step):
    for key, hr in step.historyRegions.items():
        if "RF3" in hr.historyOutputs and "U3" in hr.historyOutputs:
            return key, hr
    raise RuntimeError("No RP_TOP historyRegion with RF3/U3 found")


def trapz(x, y):
    total = 0.0
    for i in range(1, len(x)):
        total += 0.5 * (y[i] + y[i - 1]) * (x[i] - x[i - 1])
    return total


def classify_failure_mode(max_ux, Db, alpha, p_init, p_min_post, p_peak, u_init, stroke):
    """Quantitative failure/deformation mode classifier from FEA kinematics & F-u curve.

    Classes:
      - Global_Buckling      : Large lateral sway (max_ux / Db >= 0.30) OR severe post-peak
                               load drop (p_min_post / p_init < 0.72) with lateral sway >= 0.20*Db
      - Local_Taper_Collapse : Tapered pin (alpha < 0.80) with progressive rising/plateau
                               response where p_peak > 1.15 * p_init without global sway
      - Axial_Barreling      : Stable axisymmetric crushing / barreling
    """
    sway_ratio = max_ux / max(Db, 1e-6)
    drop_ratio = (p_min_post / p_init) if p_init > 1e-6 else 1.0
    rise_ratio = (p_peak / p_init) if p_init > 1e-6 else 1.0

    if sway_ratio >= 0.30 or (drop_ratio < 0.72 and sway_ratio >= 0.18):
        return "Global_Buckling"
    if alpha < 0.80 and rise_ratio >= 1.15:
        return "Local_Taper_Collapse"
    return "Axial_Barreling"


def extract_one(odb_path, meta):
    odb = openOdb(odb_path, readOnly=True)
    step = odb.steps["Step-1"]
    rp_key, hr_rp = find_rp_region(step)

    rf3 = hr_rp.historyOutputs["RF3"].data
    u3 = hr_rp.historyOutputs["U3"].data

    u_mm = [float(-pt[1]) for pt in u3]
    f_n = [float(-pt[1]) for pt in rf3]
    f_kN = [fv / 1000.0 for fv in f_n]

    hr_assem = None
    for key, hr in step.historyRegions.items():
        if "ALLIE" in hr.historyOutputs:
            hr_assem = hr
            break

    energies = {}
    if hr_assem is not None:
        for ek in ("ALLIE", "ALLPD", "ALLSE", "ALLSD", "ALLAE", "ALLWK"):
            if ek in hr_assem.historyOutputs and hr_assem.historyOutputs[ek].data:
                energies[ek] = float(hr_assem.historyOutputs[ek].data[-1][1])

    H0 = float(meta["H0"])
    Db = float(meta["Db"])
    alpha = float(meta["alpha"])
    beta = float(meta["beta"])
    mass_g = float(meta["mass_g"])
    target_stroke = float(meta["stroke_mm"])

    max_u = max(u_mm) if u_mm else 0.0
    completion_ratio = max_u / max(target_stroke, 1e-6)

    # Energy absorbed (J) = integral(F [N] * du [mm]) / 1000
    ea_J = trapz(u_mm, f_n) / 1000.0
    # Specific Energy Absorption (kJ/kg == J/g)
    sea_kJ_kg = ea_J / max(mass_g, 1e-9)

    # Initial peak within first 22% of stroke (or <= 0.10*H0)
    u_early_lim = max(2.5, 0.22 * target_stroke)
    early = [(u, f) for u, f in zip(u_mm, f_kN) if 0.05 <= u <= u_early_lim]
    if early:
        u_init, p_init_kN = max(early, key=lambda p: p[1])
    else:
        u_init, p_init_kN = (u_mm[0] if u_mm else 0.0), (f_kN[0] if f_kN else 0.0)

    p_peak_kN = max(f_kN) if f_kN else 0.0
    u_peak = u_mm[f_kN.index(p_peak_kN)] if f_kN else 0.0

    # Mean crushing force (kN) = EA [J] / max_u [mm]
    p_mean_kN = (ea_J / max_u) if max_u > 1e-6 else 0.0
    # Crush Force Efficiency (CFE = P_mean / P_peak)
    cfe = (p_mean_kN / p_peak_kN) if p_peak_kN > 1e-6 else 0.0

    # Post-initial-peak minimum force
    post = [(u, f) for u, f in zip(u_mm, f_kN) if u >= max(u_init, 0.12 * target_stroke)]
    if post:
        u_min_post, p_min_post_kN = min(post, key=lambda p: p[1])
    else:
        u_min_post, p_min_post_kN = u_init, p_init_kN

    allie = energies.get("ALLIE", 0.0)
    allsd_pct = (100.0 * energies.get("ALLSD", 0.0) / allie) if allie > 1e-12 else 0.0
    allae_pct = (100.0 * energies.get("ALLAE", 0.0) / allie) if allie > 1e-12 else 0.0

    # Lateral deflection (max |U1| or |U2| across all pin nodes at final frame)
    last_frame = step.frames[-1]
    u_field = last_frame.fieldOutputs["U"]
    max_ux = 0.0
    max_ur = 0.0
    for v in u_field.values:
        ux = abs(float(v.data[0]))
        uy = abs(float(v.data[1]))
        ur = math.hypot(ux, uy)
        if ux > max_ux:
            max_ux = ux
        if ur > max_ur:
            max_ur = ur

    # Also compute net lateral sway (centroid shift at mid-height) by subtracting axisymmetric radial expansion
    # Using max |Ux| on pin nodes directly, which captures both sway and barreling;
    # better yet, compute max centroidal X-shift across Z-slices!
    inst = odb.rootAssembly.instances[list(odb.rootAssembly.instances.keys())[0]]
    node_z = {}
    for nd in inst.nodes:
        node_z[nd.label] = float(nd.coordinates[2])
    slice_ux = {}
    for v in u_field.values:
        z = node_z.get(v.nodeLabel, None)
        if z is None or z <= 1e-3 or z >= H0 - 1e-3:
            continue
        z_bin = int(round(z * 2.0))  # 0.5 mm bins
        slice_ux.setdefault(z_bin, []).append(float(v.data[0]))
    max_centroid_sway_x = 0.0
    for vals in slice_ux.values():
        mean_x = abs(sum(vals) / float(len(vals)))
        if mean_x > max_centroid_sway_x:
            max_centroid_sway_x = mean_x

    mode = classify_failure_mode(
        max_centroid_sway_x, Db, alpha, p_init_kN, p_min_post_kN, p_peak_kN, u_init, target_stroke
    )

    odb.close()
    return {
        "job_name": meta["job_name"],
        "Db": round(Db, 4),
        "alpha": round(alpha, 4),
        "H0": round(H0, 4),
        "beta": round(beta, 4),
        "mass_g": round(mass_g, 5),
        "target_stroke_mm": round(target_stroke, 4),
        "max_u_mm": round(max_u, 4),
        "completion_ratio": round(completion_ratio, 5),
        "P_init_kN": round(p_init_kN, 4),
        "u_init_mm": round(u_init, 4),
        "P_peak_kN": round(p_peak_kN, 4),
        "u_peak_mm": round(u_peak, 4),
        "P_mean_kN": round(p_mean_kN, 4),
        "P_min_post_kN": round(p_min_post_kN, 4),
        "EA_J": round(ea_J, 4),
        "SEA_kJ_kg": round(sea_kJ_kg, 4),
        "CFE": round(cfe, 5),
        "max_ux_mm": round(max_ux, 4),
        "max_sway_x_mm": round(max_centroid_sway_x, 4),
        "ALLIE_mJ": round(allie, 2),
        "ALLSD_pct": round(allsd_pct, 4),
        "ALLAE_pct": round(allae_pct, 4),
        "failure_mode": mode,
        "curve_u_mm": [round(u, 4) for u in u_mm],
        "curve_f_kN": [round(f, 4) for f in f_kN],
    }


def main():
    if len(sys.argv) < 4:
        print("Usage: abaqus python extract_odb.py <run_dir> <manifest_json> <output_json>")
        sys.exit(1)

    run_dir = sys.argv[1]
    manifest_path = sys.argv[2]
    out_json = sys.argv[3]

    with open(manifest_path, "r") as f:
        manifest = json.load(f)

    results = {}
    if os.path.exists(out_json):
        try:
            with open(out_json, "r") as f:
                results = json.load(f)
        except Exception:
            results = {}

    for meta in manifest:
        jname = meta["job_name"]
        if jname in results and results[jname].get("status") == "OK":
            continue
        odb_path = os.path.join(run_dir, jname + ".odb")
        if not os.path.exists(odb_path):
            continue
        try:
            rec = extract_one(odb_path, meta)
            rec["status"] = "OK"
            results[jname] = rec
            print(
                "%s: comp=%.3f P_init=%.3fkN EA=%.2fJ SEA=%.2fkJ/kg CFE=%.3f sway=%.2fmm ALLSD=%.2f%% mode=%s"
                % (
                    jname, rec["completion_ratio"], rec["P_init_kN"], rec["EA_J"],
                    rec["SEA_kJ_kg"], rec["CFE"], rec["max_sway_x_mm"],
                    rec["ALLSD_pct"], rec["failure_mode"],
                )
            )
        except Exception as exc:
            results[jname] = {"job_name": jname, "status": "EXTRACT_ERROR", "error": str(exc)}
            print("%s: EXTRACT_ERROR (%s)" % (jname, exc))

    with open(out_json, "w") as f:
        json.dump(results, f, indent=2)
    print("Saved %d records to %s" % (len(results), out_json))


if __name__ == "__main__":
    main()
