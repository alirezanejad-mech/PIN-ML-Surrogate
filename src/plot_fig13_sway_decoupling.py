"""Plot fig13_sway_decoupling.png: 2D CAX4 vs. 3D C3D8 Causal Decomposition & EVOL-Weighted PEEQ Crossover."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
cax = pd.read_csv(ROOT / "results/cax4_sway_decoupling.csv")
ca3 = pd.read_csv(ROOT / "results/campaign_a_softening_results.csv")
ex3 = pd.read_csv(ROOT / "results/campaign_a_extra_s.csv")
ca3_all = pd.concat([ca3[["geometry", "s", "SEA_kJ_kg"]], ex3[["geometry", "s", "SEA_kJ_kg"]]], ignore_index=True)

p2d = cax.pivot(index="s", columns="geometry", values="SEA_2D_kJ_kg")
p2d_pe = cax.pivot(index="s", columns="geometry", values="PEEQ_vol_mean")
p3d = ca3_all[ca3_all["geometry"] != "Solid_H20"].pivot(index="s", columns="geometry", values="SEA_kJ_kg")

g2d = 100.0 * (p2d["Hollow_Taper"] - p2d["Solid_H228"]) / p2d["Solid_H228"]
g3d = 100.0 * (p3d["Hollow_Taper"] - p3d["Solid_H228"]) / p3d["Solid_H228"]
dpe = 100.0 * (p2d_pe["Hollow_Taper"] - p2d_pe["Solid_H228"]) / p2d_pe["Solid_H228"]

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "figure.dpi": 300, "axes.grid": True, "grid.alpha": 0.25})
fig, axes = plt.subplots(1, 2, figsize=(12.4, 4.7))

axes[0].plot(g3d.index, g3d.values, "^-", lw=2.1, ms=7, color="#1b9e77", label="3D C3D8 Equal-Height ΔSEA (%)")
axes[0].plot(g2d.index, g2d.values, "s--", lw=2.1, ms=6.5, color="#2171b5", label="2D CAX4 Axisymmetric ΔSEA (1× Mesh)")
axes[0].plot([0.30, 0.38, 0.46, 0.60], [0.08, 1.33, 1.96, 3.87], "D:", lw=1.6, ms=6.0, color="#d95f02",
             markeredgecolor="k", markeredgewidth=0.5, label="2D CAX4 3× Self-Contact ΔSEA (%)")
axes[0].fill_between(g2d.index, g2d.values, g3d.reindex(g2d.index).values, color="#a1d99b", alpha=0.30, label="3D-Minus-2D Model Differential")
axes[0].axhline(0.0, color="k", lw=0.9)
axes[0].axvline(0.28, color="#d62728", ls=":", lw=1.3, label=r"Model Crossover $s_c \approx 0.28$")
axes[0].set_xlabel(r"Constitutive Softening Index $s$ (-)")
axes[0].set_ylabel(r"Equal-Mass $\Delta$SEA vs. Equal-Height Solid (%)")
axes[0].set_title("(a) 2D Axisymmetric (Free & Self-Contact) vs. 3D C3D8")
axes[0].legend(frameon=True, fontsize=7.6, loc="upper left")

axes[1].plot(dpe.index, dpe.values, "o-", lw=2.1, ms=7, color="#7570b3", label=r"EVOL-Weighted $\Delta\overline{\mathrm{PEEQ}}$ (2D CAX4)")
axes[1].plot(g2d.index, g2d.values, "s--", lw=2.0, ms=6.5, color="#2171b5", label=r"Pure 2D CAX4 $\Delta$SEA (%)")
axes[1].axhline(0.0, color="k", lw=0.9)
axes[1].axvline(0.28, color="#d62728", ls=":", lw=1.3, label=r"Model Crossover $s_c \approx 0.28$")
axes[1].set_xlabel(r"Constitutive Softening Index $s$ (-)")
axes[1].set_ylabel("Hollow Taper vs. Equal-Height Solid (%)")
axes[1].set_title("(b) Coincident Crossover in EVOL-Weighted PEEQ & SEA")
axes[1].legend(frameon=True, fontsize=8.0, loc="upper left")

plt.tight_layout()
plt.savefig(ROOT / "figures/fig13_sway_decoupling.png", bbox_inches="tight")
print("Saved clean fig13_sway_decoupling.png")
