"""Regenerate ALL 15 publication figures with unified Elsevier *Structures* / OriginPro styling:
- Times New Roman everywhere (text + STIX math)
- OriginPro boxed inward major/minor ticks on all 4 axes
- 600 DPI PNG + Illustrator-editable SVG in figures/svg/
All Abaqus simulations are already completed and skipped automatically.
"""
from __future__ import annotations

import runpy
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from plot_style_structures import apply_structures_style

apply_structures_style(lock=True, also_save_svg=True)

SCRIPTS_IN_ORDER = [
    "upgrade_ml_and_pareto.py",      # fig3_shap, fig4_cm, fig7_al_gain
    "regenerate_all_figures.py",     # fig1_doe, fig2_surr, fig5_pareto, fig6_verif, fig8_multimat
    "run_p0_analytics.py",           # fig_p0_eta_and_lc
    "run_campaign_a_softening.py",   # fig9_softening, fig10_peeq
    "run_campaign_cd_robustness.py", # fig11_oblique
    "run_blocking_batch2.py",        # fig12_deformed_peeq_contours
    "plot_fig13_sway_decoupling.py", # fig13_sway_decoupling (+ 3x self-contact overlay!)
    "run_final_r4_batch.py",         # fig14_taper_bore_factorial
]

t0 = time.time()
for s in SCRIPTS_IN_ORDER:
    ts = time.time()
    print(f"\n>>> Running {s} (Times New Roman 600 DPI + SVG)...")
    runpy.run_path(str(ROOT / "src" / s), run_name="__main__")
    print(f"    Done {s} in {time.time() - ts:.1f}s")

pngs = sorted((ROOT / "figures").glob("*.png"))
svgs = sorted((ROOT / "figures" / "svg").glob("*.svg"))
print(f"\nALL DONE in {time.time() - t0:.1f}s! Generated {len(pngs)} PNGs (600 DPI) and {len(svgs)} Illustrator SVGs.")
