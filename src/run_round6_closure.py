"""Round-6 Forensic Reviewer Closure:
1. Priority 1: 8 refined (3x) 2D CAX4 runs (Solid_H228 & Hollow_Taper with inner-bore
   self-contact + r=0 analytical rigid centerline stopper) at s in {0.30, 0.38, 0.46, 0.60}.
   Extracts SEA, EVOL-weighted PEEQ, min bore radius across stroke, and contact status.
2. Priority 2: 5-seed Random Search benchmark (12,000 evals/seed) vs 5-seed NSGA-II.
3. Priority 3: Complete LOO logistic regression stats (refitted per fold: sensitivity,
   specificity, confusion matrix, bootstrap 95% CIs on coefficients) + hold-out PI widths.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from pymoo.indicators.hv import HV
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import LeaveOneOut
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import cleanup_scratch, is_job_completed
from inp_builder import DENS, E_MOD, NOMINAL_STRAIN, NU
from mesher import analytical_volume_mm3
from run_campaign_a_softening import GEOMS, make_plastic_curve
from upgrade_ml_and_pareto import FEATURES, load_clean_records


def build_gpr(seed: int = 42):
    kernel = (
        ConstantKernel(1.0, (1e-3, 1e3))
        * Matern(length_scale=np.ones(len(FEATURES)), length_scale_bounds=(1e-2, 1e2), nu=2.5)
        + WhiteKernel(noise_level=1e-4, noise_level_bounds=(1e-8, 1e0))
    )
    return Pipeline([
        ("scaler", StandardScaler()),
        ("gpr", GaussianProcessRegressor(kernel=kernel, normalize_y=True, n_restarts_optimizer=8, random_state=seed)),
    ])

R6_DIR = ROOT / "runs" / "round6_selfcontact"
RES_DIR = ROOT / "results"
R6_DIR.mkdir(parents=True, exist_ok=True)


def write_cax4_selfcontact(
    job_name: str, Db: float, alpha: float, H0: float, beta: float,
    plastic_pts: list[tuple[float, float]], out_dir: Path, ref_mult: int = 3,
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
    bore_eids = []
    for iz in range(n_z):
        for ir in range(n_r):
            conn.append([int(grid[iz, ir]), int(grid[iz, ir+1]), int(grid[iz+1, ir+1]), int(grid[iz+1, ir])])
            if not is_solid and ir == 0:
                bore_eids.append(len(conn))

    n_pin = len(coords)
    bot_nids = [int(grid[0, ir]) for ir in range(n_r + 1)]
    top_nids = [int(grid[n_z, ir]) for ir in range(n_r + 1)]
    axis_nids = [int(grid[iz, 0]) for iz in range(n_z + 1)] if is_solid else []
    bore_nids = [int(grid[iz, 0]) for iz in range(1, n_z)] if not is_solid else []
    rp_top = n_pin + 1
    rp_axis = n_pin + 2
    stroke = NOMINAL_STRAIN * H0

    lines = [
        "*Heading", f"** 2D CAX4 Self-Contact R6: {job_name} (ref={ref_mult}x)",
        "*Preprint, echo=NO, model=NO, history=NO, contact=NO", "*Node",
    ]
    for i, (r, z) in enumerate(coords, 1):
        lines.append(f"{i}, {r:.8f}, {z:.8f}")
    lines.append(f"{rp_top}, 0.0, {H0:.6f}")
    if not is_solid:
        lines.append(f"{rp_axis}, 0.0, {0.5*H0:.6f}")

    lines.append("*Element, type=CAX4")
    for eid, e in enumerate(conn, 1):
        lines.append(f"{eid}, " + ", ".join(str(x) for x in e))

    lines += [
        "*Elset, elset=ALL_PIN, generate", f"1, {len(conn)}, 1",
        f"*Nset, nset=RP_TOP\n{rp_top}",
        "*Solid Section, elset=ALL_PIN, material=PLA_MAT", ",",
    ]

    def add_set(kw, name, ids):
        if not ids:
            return
        lines.append(f"*{kw}, {kw.lower()}={name}")
        for k in range(0, len(ids), 16):
            lines.append(", ".join(str(x) for x in ids[k:k+16]))

    add_set("Nset", "BOT_NODES", bot_nids)
    add_set("Nset", "TOP_NODES", top_nids)
    add_set("Nset", "AXIS_NODES", axis_nids)

    if not is_solid:
        lines.append(f"*Nset, nset=RP_AXIS\n{rp_axis}")
        add_set("Nset", "BORE_NODES", bore_nids)
        add_set("Elset", "BORE_ELEMS", bore_eids)
        # Analytical rigid centerline wall at r = 0.0 (normal pointing in +r direction: start top -> end bottom)
        lines += [
            "*Surface, type=SEGMENTS, name=SURF_AXIS",
            f"START, 0.0, {H0 + 2.0:.4f}",
            "LINE, 0.0, -2.0",
            "*Rigid Body, analytical surface=SURF_AXIS, ref node=RP_AXIS",
            "*Surface, type=NODE, name=SURF_BORE_N",
            "BORE_NODES,",
            "*Surface, type=ELEMENT, name=SURF_BORE_E",
            "BORE_ELEMS, S4",
            "*Surface Interaction, name=INT_BORE",
            "*Friction", "0.20,",
            "*Surface Behavior, pressure-overclosure=HARD",
            "*Contact Pair, interaction=INT_BORE, type=NODE TO SURFACE",
            "SURF_BORE_N, SURF_AXIS",
            "*Contact Pair, interaction=INT_BORE",
            "SURF_BORE_E, SURF_BORE_E",
        ]

    lines += [
        "*Rigid Body, tie nset=TOP_NODES, ref node=RP_TOP",
        "*Material, name=PLA_MAT", f"*Density\n{DENS:.6e},", f"*Elastic\n{E_MOD:.1f}, {NU:.2f}", "*Plastic",
    ]
    for sig, eps in plastic_pts:
        lines.append(f"{sig:.3f}, {eps:.4f}")

    lines += ["*Boundary", "BOT_NODES, 1, 2, 0.0", "RP_TOP, 1, 1, 0.0", "RP_TOP, 6, 6, 0.0"]
    if is_solid:
        lines.append("AXIS_NODES, 1, 1, 0.0")
    else:
        lines.append("RP_AXIS, ENCASTRE")

    lines += [
        "*Step, name=Step-1, nlgeom=YES, inc=600",
        "*Static, stabilize=1.5e-4, allsdtol=0.05",
        "0.015, 1.0, 1e-7, 0.025",
        "*Boundary", f"RP_TOP, 2, 2, {-stroke:.4f}",
        "*Output, field, frequency=5", "*Node Output\nU", "*Element Output, elset=ALL_PIN\nS, PEEQ, EVOL",
        "*Output, history, frequency=1", "*Energy Output\nALLIE, ALLPD, ALLSE, ALLSD, ALLWK, ALLAE, ALLFD",
        "*Node Output, nset=RP_TOP\nRF2, U2", "*End Step",
    ]
    p = out_dir / f"{job_name}.inp"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def run_job(c: dict) -> dict:
    j = c["job_name"]
    t0 = time.time()
    if is_job_completed(R6_DIR, j):
        return {"job_name": j, "status": "SKIPPED_DONE", "elapsed_s": 0.0}
    write_cax4_selfcontact(j, c["Db"], c["alpha"], c["H0"], c["beta"], make_plastic_curve(c["s"]), R6_DIR, ref_mult=3)
    subprocess.run(f"abaqus job={j} cpus=1 ask_delete=OFF interactive", cwd=str(R6_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(R6_DIR, j)
    cleanup_scratch(R6_DIR, j, keep_odb=True)
    return {"job_name": j, "status": "COMPLETED" if ok else "FAILED", "elapsed_s": round(time.time() - t0, 2)}


def extract_all_cax(cases: list[dict]) -> dict:
    meta = {c["job_name"]: c for c in cases}
    (R6_DIR / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    ext_code = r'''
import json, math, os
from odbAccess import openOdb

meta = json.load(open("meta.json"))
out = {}
for j, c in meta.items():
    if not os.path.exists(j + ".odb"):
        out[j] = {"status": "MISSING"}
        continue
    odb = openOdb(j + ".odb", readOnly=True)
    step = odb.steps["Step-1"]
    hr = step.historyRegions
    rf_k = next(k for k in hr.keys() if "RP_TOP" in k or "Node PART-1-1." in k)
    u2 = [abs(v[1]) for v in hr[rf_k].historyOutputs["U2"].data]
    rf2 = [abs(v[1]) / 1000.0 for v in hr[rf_k].historyOutputs["RF2"].data]
    asm_k = next(k for k in hr.keys() if "ALLIE" in hr[k].historyOutputs)
    asm = hr[asm_k]
    allie = asm.historyOutputs["ALLIE"].data[-1][1]
    allpd = asm.historyOutputs["ALLPD"].data[-1][1]
    allsd = asm.historyOutputs["ALLSD"].data[-1][1]
    ea_j = 0.0
    for i in range(1, len(u2)):
        ea_j += 0.5 * (rf2[i-1] + rf2[i]) * (u2[i] - u2[i-1])
    mass_g = c["mass_g"]
    sea = ea_j / mass_g

    # Track min inner bore radius across all saved frames
    inst = odb.rootAssembly.instances["PART-1-1"]
    r_init = {n.label: float(n.coordinates[0]) for n in inst.nodes}
    bore_labels = set()
    if "BORE_NODES" in inst.nodeSets:
        bore_labels = set(n.label for n in inst.nodeSets["BORE_NODES"].nodes)

    min_r_history = []
    for fr in step.frames:
        if bore_labels and "U" in fr.fieldOutputs:
            uvals = fr.fieldOutputs["U"].values
            rmin = 1e9
            for uv in uvals:
                if uv.nodeLabel in bore_labels:
                    rcur = r_init[uv.nodeLabel] + float(uv.data[0])
                    if rcur < rmin:
                        rmin = rcur
            min_r_history.append(round(rmin, 5))

    fr_end = step.frames[-1]
    peeq_map = {v.elementLabel: float(v.data) for v in fr_end.fieldOutputs["PEEQ"].values}
    evol_map = {v.elementLabel: float(v.data) for v in fr_end.fieldOutputs["EVOL"].values}
    tot_v = sum(evol_map.values())
    peeq_evol = sum(peeq_map[k] * evol_map[k] for k in peeq_map) / max(tot_v, 1e-12)
    s_val = float(c["s"])
    def W_func(ep):
        return 52.0 * ((1.0 - s_val) * ep + s_val * 0.25 * (1.0 - math.exp(-ep / 0.25)))
    w_tot = sum(W_func(peeq_map[k]) * evol_map[k] for k in peeq_map)
    closure = w_tot / max(allpd, 1e-9)
    jensen = (W_func(peeq_evol) - (w_tot / max(tot_v, 1e-12))) / max(W_func(peeq_evol), 1e-9) * 100.0

    odb.close()
    out[j] = {
        "status": "OK",
        "s": s_val,
        "geometry": c["geometry"],
        "max_u_mm": round(max(u2), 4),
        "completion": round(max(u2) / (0.45 * c["H0"]), 4),
        "SEA_kJ_kg": round(sea, 4),
        "PEEQ_evol": round(peeq_evol, 4),
        "ALLSD_pct": round(100.0 * allsd / max(allie, 1e-9), 4),
        "closure": round(closure, 4),
        "jensen_pct": round(jensen, 3),
        "r_i_min_final_mm": min_r_history[-1] if min_r_history else None,
        "r_i_min_stroke_mm": min(min_r_history) if min_r_history else None,
        "bore_contacted": (min(min_r_history) < 0.02) if min_r_history else False,
    }
json.dump(out, open("r6_cax4_metrics.json", "w"), indent=2)
print("Extracted", len(out), "jobs")
'''
    (R6_DIR / "_ext_r6.py").write_text(ext_code, encoding="utf-8")
    subprocess.run("abaqus python _ext_r6.py", cwd=str(R6_DIR), shell=True, check=True)
    return json.loads((R6_DIR / "r6_cax4_metrics.json").read_text(encoding="utf-8"))


def run_stats_checks() -> dict:
    """Priority 2 & 3: 5-seed random search + full LOO logistic regression + PI widths."""
    DATA_DIR = ROOT / "data"
    df_90 = load_clean_records(DATA_DIR / "doe_metrics.json")
    df_inf = load_clean_records(ROOT / "runs" / "infill" / "infill_metrics.json")
    df_tr = pd.concat([df_90, df_inf], ignore_index=True)
    df_te = load_clean_records(DATA_DIR / "holdout_test_metrics.json")
    X_tr = df_tr[FEATURES].to_numpy(float)
    X_te = df_te[FEATURES].to_numpy(float)

    # 1. Hold-out PI widths
    pi_stats = {}
    models = {}
    for t in ["SEA_kJ_kg", "CFE", "P_peak_kN", "sway_ratio", "P_init_kN", "EA_J"]:
        m = build_gpr(seed=42)
        m.fit(X_tr, df_tr[t].to_numpy(float))
        models[t] = m
        mu, sd = m.predict(X_te, return_std=True)
        y_te = df_te[t].to_numpy(float)
        cov = float(np.mean(np.abs(y_te - mu) <= 1.96 * sd))
        pi_stats[t] = {
            "mean_half_width_95": round(float(np.mean(1.96 * sd)), 4),
            "median_half_width_95": round(float(np.median(1.96 * sd)), 4),
            "cov_95": round(cov, 3),
        }

    # 2. 5-seed Random Search benchmark (12,000 evals/seed, same H0 in [16, 24] domain)
    lo = np.array([10.0, 0.50, 16.0, 0.35])
    hi = np.array([16.0, 1.00, 24.0, 1.00])
    hv_ind = HV(ref_point=np.array([-14.0, -0.65]))
    rs_hvs = []
    rs_feas_counts = []
    for seed in [11, 22, 33, 44, 55]:
        rng = np.random.default_rng(seed)
        Xr = rng.uniform(lo, hi, size=(12000, 4))
        vols = np.array([analytical_volume_mm3(*row) for row in Xr])
        masses = vols * DENS * 1e6
        mu_p, sd_p = models["P_peak_kN"].predict(Xr, return_std=True)
        mu_s, sd_s = models["sway_ratio"].predict(Xr, return_std=True)
        feas = (masses <= 2.84504) & ((mu_p + 2.0 * sd_p) <= 6.50) & ((mu_s + 2.0 * sd_s) <= 0.12)
        rs_feas_counts.append(int(np.sum(feas)))
        Xf = Xr[feas]
        F = np.column_stack([-models["SEA_kJ_kg"].predict(Xf), -models["CFE"].predict(Xf)])
        rs_hvs.append(float(hv_ind(F)))

    # 3. Full LOO Logistic Regression (refit in every fold + confusion matrix + bootstrap CIs)
    y_buck = (df_tr["failure_mode"] == "Global_Buckling").astype(int).to_numpy()
    Z = np.column_stack([
        np.log(df_tr["H0"].to_numpy(float) / df_tr["Db"].to_numpy(float)),
        df_tr["alpha"].to_numpy(float),
        df_tr["beta"].to_numpy(float),
    ])
    loo = LeaveOneOut()
    y_pred = np.zeros_like(y_buck)
    for tr_i, te_i in loo.split(Z):
        clf = LogisticRegression(C=10.0, max_iter=1000)
        clf.fit(Z[tr_i], y_buck[tr_i])
        y_pred[te_i] = clf.predict(Z[te_i])
    tn, fp, fn, tp = confusion_matrix(y_buck, y_pred).ravel()
    sens = tp / (tp + fn)
    spec = tn / (tn + fp)
    acc = (tp + tn) / len(y_buck)

    # Bootstrap 95% CIs on coefficients (1000 resamples)
    rng = np.random.default_rng(42)
    coefs = []
    for _ in range(1000):
        idx = rng.integers(0, len(Z), size=len(Z))
        if len(np.unique(y_buck[idx])) < 2:
            continue
        c_b = LogisticRegression(C=10.0, max_iter=1000).fit(Z[idx], y_buck[idx])
        coefs.append(np.concatenate([c_b.coef_[0], c_b.intercept_]))
    coefs = np.array(coefs)
    ci_lo = np.percentile(coefs, 2.5, axis=0).round(2).tolist()
    ci_hi = np.percentile(coefs, 97.5, axis=0).round(2).tolist()

    return {
        "holdout_pi_widths": pi_stats,
        "random_search_5seed": {
            "hvs": [round(v, 4) for v in rs_hvs],
            "hv_mean": round(float(np.mean(rs_hvs)), 4),
            "hv_std": round(float(np.std(rs_hvs)), 4),
            "feasible_counts": rs_feas_counts,
            "feasible_mean": round(float(np.mean(rs_feas_counts)), 1),
        },
        "loo_logistic": {
            "N": int(len(y_buck)),
            "TN": int(tn), "FP": int(fp), "FN": int(fn), "TP": int(tp),
            "accuracy": round(float(acc), 4),
            "sensitivity_buckling": round(float(sens), 4),
            "specificity_stable": round(float(spec), 4),
            "coef_ci95_lo": ci_lo,
            "coef_ci95_hi": ci_hi,
        },
    }


def main():
    cases = []
    for s in [0.30, 0.38, 0.46, 0.60]:
        tag = f"sp{int(round(s*100)):02d}"
        for gname in ["Solid_H228", "Hollow_Taper"]:
            Db, alpha, H0, beta = GEOMS[gname]
            m_g = analytical_volume_mm3(Db, alpha, H0, beta) * DENS * 1e6
            cases.append({
                "job_name": f"r6sc_{gname}_{tag}",
                "geometry": gname,
                "s": s, "Db": Db, "alpha": alpha, "H0": H0, "beta": beta,
                "mass_g": round(m_g, 5),
            })

    print(f"Launching {len(cases)} refined 2D CAX4 self-contact runs (4 workers)...")
    with ThreadPoolExecutor(max_workers=4) as ex:
        res = list(ex.map(run_job, cases))
    for r in res:
        print(" ", r)

    cax_metrics = extract_all_cax(cases)
    print("\n=== 2D CAX4 3x Self-Contact Results ===")
    for s in [0.30, 0.38, 0.46, 0.60]:
        tag = f"sp{int(round(s*100)):02d}"
        ms = cax_metrics.get(f"r6sc_Solid_H228_{tag}", {})
        mh = cax_metrics.get(f"r6sc_Hollow_Taper_{tag}", {})
        if ms.get("status") == "OK" and mh.get("status") == "OK":
            dsea = (mh["SEA_kJ_kg"] - ms["SEA_kJ_kg"]) / ms["SEA_kJ_kg"] * 100.0
            print(
                f"  s={s:.2f}: Solid={ms['SEA_kJ_kg']:.2f} (PEEQ={ms['PEEQ_evol']:.3f}) | "
                f"Hollow_SC={mh['SEA_kJ_kg']:.2f} (PEEQ={mh['PEEQ_evol']:.3f}) | "
                f"dSEA={dsea:+.2f}% | r_i_min={mh['r_i_min_stroke_mm']} mm | contacted={mh['bore_contacted']} | comp={mh['completion']}"
            )
        else:
            print(f"  s={s:.2f}: Solid={ms.get('status')} | Hollow={mh.get('status')}")

    stats = run_stats_checks()
    print("\n=== Statistical & Random-Search Checks ===")
    print(json.dumps(stats, indent=2))

    summary = {"cax4_selfcontact": cax_metrics, "stats": stats}
    (RES_DIR / "round6_forensic_closure.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("Saved -> results/round6_forensic_closure.json")


if __name__ == "__main__":
    main()
