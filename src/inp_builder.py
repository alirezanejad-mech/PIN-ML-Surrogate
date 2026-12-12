"""Flat Abaqus/Standard C3D8 .inp builder for parametric tapered pins.

Matches the validated PIN-V2 V11 implicit constitutive model and contact/BC setup:
- Material: PLA (E=1150 MPa, nu=0.30, rho=1.233e-9 t/mm^3, softening plasticity)
- Flat .inp structure (no *Part / *Assembly) per abaqus-windows-headless
- Constant nominal compressive strain eps_nom = 0.45 (stroke = 0.45 * H0)
- Mild first-mode sinusoidal imperfection delta_x(z) = 0.002 * H0 * sin(pi * z / H0)
"""
from __future__ import annotations

import math
from pathlib import Path
import numpy as np

from mesher import PinMesh


# V11 validated PLA material card (mm-t-s units)
E_MOD = 1150.0
NU = 0.30
DENS = 1.233e-9  # t/mm^3 (1.233 g/cm^3)
PLASTIC_PLA = [
    (52.0, 0.000),
    (43.0, 0.163),
    (35.5, 0.357),
    (28.0, 0.598),
]

NOMINAL_STRAIN = 0.45


def write_pin_inp(
    job_name: str,
    mesh: PinMesh,
    out_dir: Path,
    nominal_strain: float = NOMINAL_STRAIN,
    imperfection_ratio: float = 0.002,
    stabilize: float = 1.5e-4,
    max_inc: float = 0.025,
    friction: float = 0.20,
) -> Path:
    """Write a flat Abaqus/Standard C3D8 .inp file and return its Path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    H = float(mesh.H0)
    stroke = nominal_strain * H
    imp_x = imperfection_ratio * H

    c = mesh.coords.copy()
    if imp_x != 0.0:
        c[:, 0] += imp_x * np.sin(math.pi * c[:, 2] / H)

    n_pin = len(c)
    bot_nids = [i + 1 for i in range(n_pin) if c[i, 2] <= 1e-3]
    top_nids = [i + 1 for i in range(n_pin) if c[i, 2] >= H - 1e-3]
    side_nids = [i + 1 for i in range(n_pin) if 1e-3 < c[i, 2] < H - 1e-3]

    # Rigid platens sized generously beyond max deformed radius
    S = max(25.0, 2.2 * mesh.Db)
    rp_bot_id = n_pin + 1
    rp_top_id = n_pin + 2
    bp_nids = [n_pin + 3, n_pin + 4, n_pin + 5, n_pin + 6]
    tp_nids = [n_pin + 7, n_pin + 8, n_pin + 9, n_pin + 10]

    # Bottom platen CCW looking down +Z -> +Z normal into pin
    bp_xyz = [(-S, -S, 0.0), (S, -S, 0.0), (S, S, 0.0), (-S, S, 0.0)]
    # Top platen CW looking down +Z -> -Z normal into pin
    tp_xyz = [(-S, -S, H), (-S, S, H), (S, S, H), (S, -S, H)]

    el_rigid_start = len(mesh.conn) + 1

    lines = [
        "*Heading",
        f"** Parametric Tapered Pin C3D8 Implicit: {job_name}",
        f"** Db={mesh.Db:.4f} mm, alpha={mesh.alpha:.4f}, H0={mesh.H0:.4f} mm, beta={mesh.beta:.4f}, solid={mesh.is_solid}",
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
    lines.append(f"{el_rigid_start}, {bp_nids[0]}, {bp_nids[1]}, {bp_nids[2]}, {bp_nids[3]}")
    lines.append(f"{el_rigid_start + 1}, {tp_nids[0]}, {tp_nids[1]}, {tp_nids[2]}, {tp_nids[3]}")

    lines += [
        "*Elset, elset=ALL_PIN, generate",
        f"1, {len(mesh.conn)}, 1",
        f"*Nset, nset=RP_BOT\n{rp_bot_id}",
        f"*Nset, nset=RP_TOP\n{rp_top_id}",
        f"*Elset, elset=EL_BOT_PL\n{el_rigid_start}",
        f"*Elset, elset=EL_TOP_PL\n{el_rigid_start + 1}",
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
        "RP_TOP, 4, 6, 0.0",
        "** ----------------------------------------------------------------",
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

    inp_path = out_dir / f"{job_name}.inp"
    inp_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return inp_path
