"""Pure-Python parametric C3D8 hexahedral mesher for hollow & solid tapered pins.

Design variables (4 continuous geometric parameters):
    Db    : Base outer diameter [mm], e.g. [10.0, 16.0]
    alpha : Taper ratio Dt / Db [-], e.g. [0.50, 1.00]
    H0    : Initial pin height [mm], e.g. [16.0, 40.0]
    beta  : Relative wall thickness t(z) / Ro(z) = 1 - Ri(z)/Ro(z) [-], e.g. [0.35, 1.00]
            For beta >= 0.92, a conformal 5-block solid O-grid mesh is generated
            (cross-sectional area difference at beta=0.92 is <= 0.64%).

Units: mm-t-s (coordinates in mm, volume in mm^3).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
import numpy as np


SOLID_BETA_THRESHOLD = 0.92


@dataclass
class PinMesh:
    coords: np.ndarray          # (N, 3) float64
    conn: list[list[int]]       # 1-based C3D8 connectivity
    Db: float
    alpha: float
    H0: float
    beta: float
    is_solid: bool
    volume_mm3: float
    n_radial: int
    n_circ: int
    n_axial: int


def analytical_volume_mm3(Db: float, alpha: float, H0: float, beta: float) -> float:
    """Exact frustum volume in mm^3 (solid if beta >= SOLID_BETA_THRESHOLD)."""
    Rb = 0.5 * Db
    Rt = alpha * Rb
    v_outer = (math.pi * H0 / 3.0) * (Rb * Rb + Rb * Rt + Rt * Rt)
    if beta >= SOLID_BETA_THRESHOLD:
        return v_outer
    ri_frac = 1.0 - beta
    return v_outer * (1.0 - ri_frac * ri_frac)


def _signed_hex_volume(c8: np.ndarray) -> float:
    """Quick Jacobian-sign check using corner tetrahedron at node 0."""
    v1 = c8[1] - c8[0]
    v2 = c8[3] - c8[0]
    v3 = c8[4] - c8[0]
    return float(np.dot(np.cross(v1, v2), v3))


def _build_hollow_annular_mesh(
    Db: float,
    alpha: float,
    H0: float,
    beta: float,
    n_circ: int = 24,
    axial_size: float = 1.25,
) -> PinMesh:
    Rb = 0.5 * Db
    Rt = alpha * Rb
    t_avg = beta * 0.5 * (Rb + Rt)
    n_rad = int(np.clip(round(t_avg / 1.15), 2, 5))
    n_z = max(14, int(round(H0 / axial_size)))

    thetas = np.linspace(0.0, 2.0 * math.pi, n_circ, endpoint=False)
    z_vals = np.linspace(0.0, H0, n_z + 1)

    # Node grid: (iz, ir, it) -> 1-based node id
    coords_list = []
    nid_grid = np.zeros((n_z + 1, n_rad + 1, n_circ), dtype=int)
    nid = 0
    for iz, z in enumerate(z_vals):
        frac_z = z / H0
        ro = Rb + (Rt - Rb) * frac_z
        ri = (1.0 - beta) * ro
        r_vals = np.linspace(ri, ro, n_rad + 1)
        for ir, r in enumerate(r_vals):
            for it, th in enumerate(thetas):
                nid += 1
                nid_grid[iz, ir, it] = nid
                coords_list.append((r * math.cos(th), r * math.sin(th), z))

    coords = np.asarray(coords_list, dtype=np.float64)
    conn: list[list[int]] = []
    for iz in range(n_z):
        for ir in range(n_rad):
            for it in range(n_circ):
                it_next = (it + 1) % n_circ
                n0 = int(nid_grid[iz,     ir,     it])
                n1 = int(nid_grid[iz,     ir + 1, it])
                n2 = int(nid_grid[iz,     ir + 1, it_next])
                n3 = int(nid_grid[iz,     ir,     it_next])
                n4 = int(nid_grid[iz + 1, ir,     it])
                n5 = int(nid_grid[iz + 1, ir + 1, it])
                n6 = int(nid_grid[iz + 1, ir + 1, it_next])
                n7 = int(nid_grid[iz + 1, ir,     it_next])
                conn.append([n0, n1, n2, n3, n4, n5, n6, n7])

    return PinMesh(
        coords=coords,
        conn=conn,
        Db=Db,
        alpha=alpha,
        H0=H0,
        beta=beta,
        is_solid=False,
        volume_mm3=analytical_volume_mm3(Db, alpha, H0, beta),
        n_radial=n_rad,
        n_circ=n_circ,
        n_axial=n_z,
    )


def _unit_disk_ogrid_2d(n_core: int = 6, n_ring: int = 3, core_half: float = 0.45):
    """Build a 2D 5-block O-grid on the unit disk (radius = 1).

    Returns:
        pts_2d : (M, 2) float64 array of (u, v) coordinates in unit disk
        quads  : list of 4-tuples (0-based indices) oriented CCW
    """
    pts: list[tuple[float, float]] = []
    cache: dict[tuple[int, int], int] = {}

    def get_pt(u: float, v: float) -> int:
        key = (int(round(u * 1e6)), int(round(v * 1e6)))
        idx = cache.get(key)
        if idx is None:
            idx = len(pts)
            pts.append((float(u), float(v)))
            cache[key] = idx
        return idx

    quads: list[tuple[int, int, int, int]] = []

    def add_quad_ccw(a: int, b: int, c: int, d: int):
        pa, pb, pd = pts[a], pts[b], pts[d]
        cross = (pb[0] - pa[0]) * (pd[1] - pa[1]) - (pb[1] - pa[1]) * (pd[0] - pa[0])
        if cross < 0.0:
            quads.append((a, d, c, b))
        else:
            quads.append((a, b, c, d))

    # 1. Center square block [-core_half, +core_half]^2
    s_vals = np.linspace(-core_half, core_half, n_core + 1)
    core_grid = np.zeros((n_core + 1, n_core + 1), dtype=int)
    for i, u in enumerate(s_vals):
        for j, v in enumerate(s_vals):
            core_grid[i, j] = get_pt(u, v)
    for i in range(n_core):
        for j in range(n_core):
            add_quad_ccw(
                int(core_grid[i, j]),
                int(core_grid[i + 1, j]),
                int(core_grid[i + 1, j + 1]),
                int(core_grid[i, j + 1]),
            )

    # 2. Four outer curved blocks connecting square sides to unit circle arcs
    # Side k in {0: +X, 1: +Y, 2: -X, 3: -Y}
    t_vals = np.linspace(-1.0, 1.0, n_core + 1)
    r_fracs = np.linspace(0.0, 1.0, n_ring + 1)

    for side in range(4):
        grid = np.zeros((n_ring + 1, n_core + 1), dtype=int)
        for j, t in enumerate(t_vals):
            if side == 0:  # +X: (-45 deg to +45 deg)
                p_in = (core_half, t * core_half)
                ang = t * (math.pi / 4.0)
            elif side == 1:  # +Y: (+45 deg to +135 deg)
                p_in = (-t * core_half, core_half)
                ang = (math.pi / 2.0) + t * (math.pi / 4.0)
            elif side == 2:  # -X: (+135 deg to +225 deg)
                p_in = (-core_half, -t * core_half)
                ang = math.pi + t * (math.pi / 4.0)
            else:  # -Y: (+225 deg to +315 deg)
                p_in = (t * core_half, -core_half)
                ang = (1.5 * math.pi) + t * (math.pi / 4.0)
            p_out = (math.cos(ang), math.sin(ang))
            for i, rf in enumerate(r_fracs):
                u = p_in[0] + rf * (p_out[0] - p_in[0])
                v = p_in[1] + rf * (p_out[1] - p_in[1])
                grid[i, j] = get_pt(u, v)

        for i in range(n_ring):
            for j in range(n_core):
                add_quad_ccw(
                    int(grid[i, j]),
                    int(grid[i + 1, j]),
                    int(grid[i + 1, j + 1]),
                    int(grid[i, j + 1]),
                )

    return np.asarray(pts, dtype=np.float64), quads


def _build_solid_ogrid_mesh(
    Db: float,
    alpha: float,
    H0: float,
    beta: float,
    n_core: int = 6,
    n_ring: int = 3,
    axial_size: float = 1.25,
) -> PinMesh:
    Rb = 0.5 * Db
    Rt = alpha * Rb
    n_z = max(14, int(round(H0 / axial_size)))
    z_vals = np.linspace(0.0, H0, n_z + 1)

    pts_2d, quads = _unit_disk_ogrid_2d(n_core=n_core, n_ring=n_ring)
    n_layer = len(pts_2d)

    coords_list = []
    for z in z_vals:
        ro = Rb + (Rt - Rb) * (z / H0)
        for u, v in pts_2d:
            coords_list.append((u * ro, v * ro, z))
    coords = np.asarray(coords_list, dtype=np.float64)

    conn: list[list[int]] = []
    for iz in range(n_z):
        off0 = iz * n_layer + 1
        off1 = (iz + 1) * n_layer + 1
        for a, b, c, d in quads:
            conn.append([
                off0 + a, off0 + b, off0 + c, off0 + d,
                off1 + a, off1 + b, off1 + c, off1 + d,
            ])

    return PinMesh(
        coords=coords,
        conn=conn,
        Db=Db,
        alpha=alpha,
        H0=H0,
        beta=beta,
        is_solid=True,
        volume_mm3=analytical_volume_mm3(Db, alpha, H0, beta),
        n_radial=n_ring,
        n_circ=4 * n_core,
        n_axial=n_z,
    )


def build_pin_mesh(Db: float, alpha: float, H0: float, beta: float) -> PinMesh:
    """Build a verified C3D8 hexahedral mesh for a tapered hollow/solid pin."""
    if beta >= SOLID_BETA_THRESHOLD:
        mesh = _build_solid_ogrid_mesh(Db, alpha, H0, beta)
    else:
        mesh = _build_hollow_annular_mesh(Db, alpha, H0, beta)

    # Sanity-check Jacobian sign on all elements
    for eid, e in enumerate(mesh.conn, 1):
        c8 = mesh.coords[[idx - 1 for idx in e]]
        if _signed_hex_volume(c8) <= 0.0:
            raise ValueError(f"Negative Jacobian detected at element {eid} for (Db={Db}, alpha={alpha}, H0={H0}, beta={beta})")
    return mesh
