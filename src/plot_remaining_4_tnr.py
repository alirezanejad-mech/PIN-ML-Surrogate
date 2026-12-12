"""Plot the remaining 4 figures (fig11, fig12, fig13, fig14) directly from saved CSV/JSON
data in unified Elsevier *Structures* / OriginPro Times New Roman style (600 DPI PNG + SVG).
"""
from __future__ import annotations

import json
import runpy
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from plot_style_structures import apply_structures_style

apply_structures_style(lock=True, also_save_svg=True)

FIG_DIR = ROOT / "figures"
RES_DIR = ROOT / "results"


def plot_fig11():
    df = pd.read_csv(RES_DIR / "campaign_cd_results.csv")
    base_sea = {"Solid_H20": 17.00, "Solid_H228": 17.42, "Hollow_Taper": 17.99}
    base_sway = {"Solid_H20": 0.69, "Solid_H228": 2.26, "Hollow_Taper": 0.09}

    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.7))
    g_styles = {
        "Solid_H20":    ("o--", "#636363", r"Solid Cyl. ($H_0 = 20$ mm)"),
        "Solid_H228":   ("s-.", "#8c564b", r"Solid Control ($H_0 = 22.8$ mm)"),
        "Hollow_Taper": ("^-",  "#1b9e77", r"Hollow Tapered ($H_0 = 22.8$ mm)"),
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
    axes[0].legend(frameon=True, fontsize=8.4, loc="lower left")

    axes[1].set_xlabel("Top Platen Oblique Tilt Angle (deg)")
    axes[1].set_ylabel("Max Centroidal Lateral Sway (mm)")
    axes[1].set_xticks(tilts)
    axes[1].set_title("(b) Centroidal Lateral Sway Under Oblique Tilt")
    axes[1].legend(frameon=True, fontsize=8.4, loc="upper left")

    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig11_oblique_robustness.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig11_oblique_robustness.png (+ SVG)")


def plot_fig12():
    b1_dir = ROOT / "runs" / "blocking_batch1"
    cdata = json.loads((b1_dir / "cax_contours_sp46.json").read_text(encoding="utf-8"))
    fig, axes = plt.subplots(2, 3, figsize=(12.0, 7.2), sharex=True, sharey=True)
    row_meta = [
        ("Solid_H228", r"Equal-Height Solid Control ($H_0 = 22.8$ mm)"),
        ("Hollow_Taper", r"Hollow Tapered Pin ($H_0 = 22.8$ mm)"),
    ]
    for ri, (g, title) in enumerate(row_meta):
        for ci, fr in enumerate(cdata[g]):
            ax = axes[ri, ci]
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
            ax.set_title(f"{title}\n$\\varepsilon_{{\\mathrm{{nom}}}} = {eps_lbl:.2f}$", fontsize=9.5)
            if ci == 0:
                ax.set_ylabel("Axial Coordinate $z$ (mm)")
            if ri == 1:
                ax.set_xlabel("Radial Coordinate $r$ (mm)")
    cbar = fig.colorbar(pc, ax=axes.ravel().tolist(), shrink=0.85, pad=0.02)
    cbar.set_label("Equivalent Plastic Strain (PEEQ)")
    plt.savefig(FIG_DIR / "fig12_deformed_peeq_contours.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig12_deformed_peeq_contours.png (+ SVG)")


def plot_fig13():
    runpy.run_path(str(ROOT / "src" / "plot_fig13_sway_decoupling.py"), run_name="__main__")


def plot_fig14():
    r4 = pd.read_csv(RES_DIR / "round4_cax4_closure.csv")
    cax = pd.read_csv(RES_DIR / "cax4_sway_decoupling.csv")
    cax_sub = cax[cax["s"].isin([0.00, 0.30, 0.46, 0.60])].rename(columns={"SEA_2D_kJ_kg": "SEA_2D"})
    fac = r4[r4["group"] == "factorial"]
    fac_all = pd.concat([cax_sub[["geometry", "s", "SEA_2D"]], fac[["geometry", "s", "SEA_2D"]]], ignore_index=True)
    piv = fac_all.pivot(index="s", columns="geometry", values="SEA_2D")
    base_col = piv["Solid_H228"]

    fig, ax = plt.subplots(figsize=(7.6, 4.6))
    for g, st, col, lbl in [
        ("Solid_Taper",  "o--", "#d95f02", r"Pure Taper (Solid Taper, $\alpha=0.888, \beta=1.0$)"),
        ("Hollow_Cyl",   "s-.", "#7570b3", r"Pure Bore (Hollow Cyl., $\alpha=1.0, \beta=0.808$)"),
        ("Hollow_Taper", "^-",  "#1b9e77", r"Combined Hollow Taper ($\alpha=0.888, \beta=0.808$)"),
    ]:
        delta = 100.0 * (piv[g] - base_col) / base_col
        ax.plot(piv.index, delta, st, lw=2.2, ms=7, color=col, label=lbl)
    ax.axhline(0.0, color="k", lw=0.9)
    ax.axvline(0.28, color="#d62728", ls=":", lw=1.2, label=r"Model Crossover $s_c \approx 0.28$")
    ax.set_xlabel(r"Constitutive Softening Index $s$ (-)")
    ax.set_ylabel(r"2D Axisymmetric $\Delta$SEA vs. Equal-Mass Solid Cyl. (%)")
    ax.set_title(r"2×2 Factorial Decomposition: Taper vs. Bore (Equal Mass 2.845 g, $H_0=22.8$ mm)")
    ax.legend(frameon=True, fontsize=8.4, loc="upper left")
    plt.tight_layout()
    plt.savefig(FIG_DIR / "fig14_taper_bore_factorial.png", bbox_inches="tight")
    plt.close(fig)
    print("Saved fig14_taper_bore_factorial.png (+ SVG)")


if __name__ == "__main__":
    plot_fig11()
    plot_fig12()
    plot_fig13()
    plot_fig14()
    print("ALL 15 FIGURES NOW IN TIMES NEW ROMAN (600 DPI PNG + ILLUSTRATOR SVG)!")
