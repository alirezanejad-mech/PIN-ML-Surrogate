"""Round-2 Publication-Readiness Verification & Fixes (8 Abaqus Runs + Diagnostics):
  1. Causal attribution control: Solid cylinder at exact equal mass (2.845 g) & H0 = 22.7727 mm
  2. Matched fine-mesh check on BOTH V11 baseline AND eqm_max_sea
  3. Re-hardening PLA (rehard_395 from V11) on BOTH V11 baseline AND eqm_max_sea
  4. Equal-Mass NSGA-II using Direct GPR (instead of Physics-Informed GPR) + 3 Abaqus runs
  5. C3D8 vs C3D8I early-strain (0..30%) force-curve diagnostic on pilot_hollow_thin
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.core.problem import Problem
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PM
from pymoo.optimize import minimize
from pymoo.termination import get_termination

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from batch_runner import cleanup_scratch, is_job_completed
from inp_builder import DENS, E_MOD, NOMINAL_STRAIN, NU, PLASTIC_PLA
from mesher import analytical_volume_mm3
from run_fea_verification_suite import build_custom_mesh
from upgrade_ml_and_pareto import (
    FEATURES,
    P_INIT_MAX_KN,
    V11_MASS_G,
    compute_robust_metrics,
    exact_mass_g_vec,
    fit_gpr,
    gpr_pred_with_std,
    load_clean_records,
)

DATA_DIR = ROOT / "data"
RES_DIR = ROOT / "results"
R2_DIR = ROOT / "runs" / "round2_checks"
R2_DIR.mkdir(parents=True, exist_ok=True)

PLASTIC_REHARD_395 = [
    (52.0, 0.000),
    (43.0, 0.163),
    (35.5, 0.357),
    (39.5, 0.598),
]


def write_r2_inp(
    job_name: str,
    Db: float, alpha: float, H0: float, beta: float,
    out_dir: Path,
    fine_mesh: bool = False,
    plastic_pts: list[tuple[float, float]] = PLASTIC_PLA,
    stabilize: float = 1.5e-4,
) -> Path:
    mesh = build_custom_mesh(Db, alpha, H0, beta, fine=fine_mesh)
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
        f"** Round-2 Verification: {job_name} (fine={fine_mesh})",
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
    return p


class EqualMassDirectGPRProblem(Problem):
    """Equal-Mass Uncertainty-Aware NSGA-II using DIRECT GPR for SEA & CFE."""
    def __init__(self, models: dict, max_mass_g: float = V11_MASS_G):
        xl = np.array([10.0, 0.50, 16.0, 0.35], dtype=float)
        xu = np.array([16.0, 1.00, 24.0, 1.00], dtype=float)
        super().__init__(n_var=4, n_obj=2, n_ieq_constr=4, xl=xl, xu=xu)
        self.models = models
        self.max_mass_g = max_mass_g

    def _evaluate(self, X, out, *args, **kwargs):
        sea_mu, _ = gpr_pred_with_std(self.models["SEA_kJ_kg"], X)
        cfe_mu, _ = gpr_pred_with_std(self.models["CFE"], X)
        pi_mu, pi_sd = gpr_pred_with_std(self.models["P_init_kN"], X)
        sw_mu, sw_sd = gpr_pred_with_std(self.models["sway_ratio"], X)
        mass = exact_mass_g_vec(X)
        slend = X[:, 2] / X[:, 0]

        out["F"] = np.column_stack([-sea_mu, -cfe_mu])
        out["G"] = np.column_stack([
            (pi_mu + 2.0 * pi_sd) - P_INIT_MAX_KN,
            (sw_mu + 2.0 * sw_sd) - 0.12,
            slend - 2.15,
            mass - self.max_mass_g,
        ])


def run_job(case: dict, cpus: int = 2) -> dict:
    jname = case["job_name"]
    t0 = time.time()
    if is_job_completed(R2_DIR, jname):
        return {"job_name": jname, "status": "SKIPPED_DONE", "elapsed_s": 0.0}
    plastic = PLASTIC_REHARD_395 if case["rehard"] else PLASTIC_PLA
    write_r2_inp(
        jname, case["Db"], case["alpha"], case["H0"], case["beta"],
        R2_DIR, fine_mesh=case["fine"], plastic_pts=plastic,
    )
    cmd = f"abaqus job={jname} cpus={cpus} ask_delete=OFF interactive"
    subprocess.run(cmd, cwd=str(R2_DIR), shell=True, capture_output=True, text=True)
    ok = is_job_completed(R2_DIR, jname)
    cleanup_scratch(R2_DIR, jname, keep_odb=True)
    return {"job_name": jname, "status": "COMPLETED" if ok else "FAILED", "elapsed_s": round(time.time() - t0, 2)}


def make_r2_case(job_name: str, group: str, geom: tuple[float, float, float, float], fine=False, rehard=False) -> dict:
    Db, alpha, H0, beta = geom
    vol = analytical_volume_mm3(Db, alpha, H0, beta)
    return {
        "job_name": job_name, "group": group,
        "Db": round(float(Db), 4), "alpha": round(float(alpha), 4),
        "H0": round(float(H0), 4), "beta": round(float(beta), 4),
        "fine": fine, "rehard": rehard,
        "mass_g": round(vol * DENS * 1e6, 5),
        "stroke_mm": round(NOMINAL_STRAIN * H0, 4),
    }


def main():
    # 1. Fit Direct GPR on N=98 (zero leakage) and run Equal-Mass Direct-GPR NSGA-II
    df_90 = load_clean_records(DATA_DIR / "doe_metrics.json")
    df_inf = load_clean_records(ROOT / "runs" / "infill" / "infill_metrics.json")
    df_98 = pd.concat([df_90, df_inf], ignore_index=True)
    X98 = df_98[FEATURES].to_numpy(float)

    m98 = {t: fit_gpr(X98, df_98[t].to_numpy(float)) for t in ("P_init_kN", "SEA_kJ_kg", "CFE", "sway_ratio")}

    prob = EqualMassDirectGPRProblem(m98, max_mass_g=V11_MASS_G)
    alg = NSGA2(pop_size=140, crossover=SBX(prob=0.9, eta=15), mutation=PM(eta=20), eliminate_duplicates=True)
    res = minimize(prob, alg, get_termination("n_gen", 180), seed=42, verbose=False)

    X_pf = np.atleast_2d(res.X)
    sea_mu, sea_sd = gpr_pred_with_std(m98["SEA_kJ_kg"], X_pf)
    cfe_mu, cfe_sd = gpr_pred_with_std(m98["CFE"], X_pf)
    pi_mu, pi_sd = gpr_pred_with_std(m98["P_init_kN"], X_pf)
    mass_pf = exact_mass_g_vec(X_pf)

    order = np.argsort(sea_mu)
    X_pf = X_pf[order]
    sea_mu, sea_sd = sea_mu[order], sea_sd[order]
    cfe_mu, cfe_sd = cfe_mu[order], cfe_sd[order]
    pi_mu, pi_sd = pi_mu[order], pi_sd[order]
    mass_pf = mass_pf[order]

    pf_df = pd.DataFrame({
        "Db": X_pf[:, 0], "alpha": X_pf[:, 1], "H0": X_pf[:, 2], "beta": X_pf[:, 3],
        "mass_g": mass_pf,
        "SEA_mu": sea_mu, "SEA_sd": sea_sd,
        "CFE_mu": cfe_mu, "CFE_sd": cfe_sd,
        "Pinit_mu": pi_mu, "Pinit_sd": pi_sd,
    })
    pf_df.to_csv(RES_DIR / "pareto_equal_mass_direct_gpr.csv", index=False)

    sea_n = (sea_mu - sea_mu.min()) / max(sea_mu.max() - sea_mu.min(), 1e-9)
    cfe_n = (cfe_mu - cfe_mu.min()) / max(cfe_mu.max() - cfe_mu.min(), 1e-9)
    idx_knee = int(np.argmin(np.hypot(1.0 - sea_n, 1.0 - cfe_n)))

    sel_idx = {
        "eqm_dir_max_sea": int(np.argmax(sea_mu)),
        "eqm_dir_knee":    idx_knee,
        "eqm_dir_max_cfe": int(np.argmax(cfe_mu)),
    }

    # Build all 8 Round-2 Abaqus verification jobs
    g_base = (12.12, 1.00, 20.0, 1.00)
    g_eqm  = (12.2487, 0.8882, 22.7727, 0.8083)
    # Exact equal-mass solid cylinder at H0 = 22.7727 mm: D = 12.12 * sqrt(20.0 / 22.7727) = 11.3581 mm
    g_ctrl_solid = (12.12 * math.sqrt(20.0 / 22.7727), 1.00, 22.7727, 1.00)

    cases = [
        # Task 1: Causal attribution control (solid cylinder, same mass & same H0=22.77 mm)
        make_r2_case("ctrl_solid_H2277",   "causal_ctrl", g_ctrl_solid, fine=False, rehard=False),
        # Task 2: Matched fine-mesh check on BOTH V11 baseline and eqm_max_sea
        make_r2_case("fine_v11_base",      "fine_mesh",   g_base,       fine=True,  rehard=False),
        make_r2_case("fine_eqm_max_sea",   "fine_mesh",   g_eqm,        fine=True,  rehard=False),
        # Task 3: V11 re-hardening PLA curve on BOTH V11 baseline and eqm_max_sea
        make_r2_case("rehard_v11_base",    "rehard",      g_base,       fine=False, rehard=True),
        make_r2_case("rehard_eqm_max_sea", "rehard",      g_eqm,        fine=False, rehard=True),
    ]
    pred_lookup = {}
    for label, idx in sel_idx.items():
        r = pf_df.iloc[idx]
        cases.append(make_r2_case(label, "eqm_direct_gpr", (r["Db"], r["alpha"], r["H0"], r["beta"]), fine=False, rehard=False))
        pred_lookup[label] = r.to_dict()

    mp = R2_DIR / "r2_manifest.json"
    mp.write_text(json.dumps(cases, indent=2), encoding="utf-8")

    print(f"=== Running {len(cases)} Round-2 Abaqus/Standard Verification Jobs (workers=4, cpus=2) ===", flush=True)
    t_start = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(run_job, c, 2): c for c in cases}
        for fut in as_completed(futs):
            r = fut.result()
            done += 1
            print(f"[{done}/{len(cases)}] {r['job_name']:20s} -> {r['status']:12s} ({r['elapsed_s']:5.1f}s) | total={time.time()-t_start:.0f}s", flush=True)

    out_json = R2_DIR / "r2_metrics.json"
    proc = subprocess.run(
        f'abaqus python "{ROOT / "src" / "extract_odb.py"}" "{R2_DIR}" "{mp}" "{out_json}"',
        shell=True, text=True,
    )
    if proc.returncode != 0:
        sys.exit(proc.returncode)

    raw = json.loads(out_json.read_text(encoding="utf-8"))
    rows = []
    for c in cases:
        rec = compute_robust_metrics(raw[c["job_name"]])
        rec["group"] = c["group"]
        rec["fine"] = c["fine"]
        rec["rehard"] = c["rehard"]
        rows.append(rec)
    res_df = pd.DataFrame(rows)
    res_df.to_csv(RES_DIR / "round2_checks_summary.csv", index=False)

    print("\n=== Round-2 Causal Control, Fine-Mesh, Re-Hardening & Direct-GPR Equal-Mass Results ===")
    cols = ["job_name", "group", "mass_g", "P_init_kN", "EA_J", "SEA_kJ_kg", "CFE", "max_sway_x_mm", "ALLSD_pct", "failure_mode"]
    print(res_df[cols].to_string(index=False))

    # Direct-GPR Equal-Mass verification table with 95% CIs
    ver_rows = []
    for label in ("eqm_dir_max_sea", "eqm_dir_knee", "eqm_dir_max_cfe"):
        p = pred_lookup[label]
        f = compute_robust_metrics(raw[label])
        ver_rows.append({
            "Design": label,
            "Db": round(p["Db"], 4), "alpha": round(p["alpha"], 4),
            "H0": round(p["H0"], 4), "beta": round(p["beta"], 4), "mass_g": round(p["mass_g"], 4),
            "SEA_ML": round(p["SEA_mu"], 3), "SEA_95CI": round(1.96 * p["SEA_sd"], 3), "SEA_FEA": f["SEA_kJ_kg"],
            "SEA_err_pct": round(100.0 * abs(p["SEA_mu"] - f["SEA_kJ_kg"]) / f["SEA_kJ_kg"], 2),
            "CFE_ML": round(p["CFE_mu"], 4), "CFE_95CI": round(1.96 * p["CFE_sd"], 4), "CFE_FEA": f["CFE"],
            "CFE_err_pct": round(100.0 * abs(p["CFE_mu"] - f["CFE"]) / f["CFE"], 2),
            "Pinit_ML": round(p["Pinit_mu"], 4), "Pinit_FEA": f["P_init_kN"],
            "Pinit_err_pct": round(100.0 * abs(p["Pinit_mu"] - f["P_init_kN"]) / f["P_init_kN"], 2),
            "EA_FEA_J": f["EA_J"], "sway_mm": f["max_sway_x_mm"], "Mode_FEA": f["failure_mode"],
        })
    vdf = pd.DataFrame(ver_rows)
    vdf.to_csv(RES_DIR / "verification_equal_mass_direct_gpr.csv", index=False)
    print("\n=== Direct-GPR Equal-Mass Optima Verification (ML vs. Abaqus FEA) ===")
    print(vdf.to_string(index=False))

    # Diagnostic E: Compare C3D8 vs C3D8I early-strain force curve on pilot_hollow_thin
    suite_raw = json.loads((ROOT / "runs" / "fea_verification" / "suite_metrics.json").read_text(encoding="utf-8"))
    c8 = suite_raw["mesh_thin_c3d8"]
    c8i = suite_raw["mesh_thin_c3d8i"]
    eps8 = np.array(c8["curve_u_mm"]) / float(c8["H0"])
    eps8i = np.array(c8i["curve_u_mm"]) / float(c8i["H0"])
    f8 = np.array(c8["curve_f_kN"])
    f8i = np.array(c8i["curve_f_kN"])
    print("\n=== C3D8 vs C3D8I Early-Strain Curve Check (pilot_hollow_thin) ===")
    for e_pt in (0.04, 0.06, 0.08, 0.10, 0.15, 0.20):
        v8 = float(np.interp(e_pt, eps8, f8))
        v8i = float(np.interp(e_pt, eps8i, f8i))
        print(f"  eps={e_pt:.2f}: C3D8={v8:.3f} kN | C3D8I={v8i:.3f} kN | diff={100*(v8i-v8)/v8:+.2f}%")


if __name__ == "__main__":
    main()
