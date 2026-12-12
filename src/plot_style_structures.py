"""Unified Elsevier *Structures* / OriginPro Publication Figure Style:
- Times New Roman everywhere (text + STIX math matching Times New Roman)
- OriginPro-style boxed axes with inward major & minor ticks on all 4 sides
- 600 DPI PNG + automatic Adobe Illustrator-editable vector SVG in figures/svg/
"""
from __future__ import annotations

from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

STRUCTURES_RC = {
    "font.family": "serif",
    "font.serif": ["Times New Roman", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "font.size": 10.5,
    "axes.titlesize": 11.0,
    "axes.titleweight": "bold",
    "axes.labelsize": 10.5,
    "axes.labelweight": "normal",
    "xtick.labelsize": 9.5,
    "ytick.labelsize": 9.5,
    "legend.fontsize": 8.5,
    "legend.frameon": True,
    "legend.framealpha": 0.94,
    "legend.edgecolor": "#555555",
    "legend.fancybox": False,
    "axes.linewidth": 1.0,
    "xtick.direction": "in",
    "ytick.direction": "in",
    "xtick.top": True,
    "ytick.right": True,
    "xtick.major.size": 4.5,
    "ytick.major.size": 4.5,
    "xtick.minor.size": 2.4,
    "ytick.minor.size": 2.4,
    "xtick.minor.visible": True,
    "ytick.minor.visible": True,
    "xtick.major.width": 0.9,
    "ytick.major.width": 0.9,
    "axes.grid": True,
    "grid.alpha": 0.20,
    "grid.linestyle": "--",
    "grid.linewidth": 0.6,
    "figure.dpi": 300,
    "savefig.dpi": 600,
    "svg.fonttype": "none",  # Keep text editable as Times New Roman in Adobe Illustrator!
}

_ORIG_SAVEFIG = plt.savefig
_ORIG_FIG_SAVEFIG = matplotlib.figure.Figure.savefig
_ORIG_RC_UPDATE = plt.rcParams.update


def apply_structures_style(lock: bool = True, also_save_svg: bool = True):
    """Apply Times New Roman / OriginPro style and optionally lock against script overrides."""
    _ORIG_RC_UPDATE(STRUCTURES_RC)

    if lock:
        def _locked_update(d=None, **kwargs):
            if isinstance(d, dict):
                d = {k: v for k, v in d.items() if not k.startswith(("font.", "mathtext.", "xtick.", "ytick.", "axes.grid", "grid.", "savefig."))}
                _ORIG_RC_UPDATE(d)
            if kwargs:
                kwargs = {k: v for k, v in kwargs.items() if not k.startswith(("font.", "mathtext.", "xtick.", "ytick.", "axes.grid", "grid.", "savefig."))}
                _ORIG_RC_UPDATE(**kwargs)
            _ORIG_RC_UPDATE(STRUCTURES_RC)

        plt.rcParams.update = _locked_update

    if also_save_svg:
        def _wrapped_fig_savefig(self, fname, *args, **kwargs):
            kwargs["dpi"] = 600
            res = _ORIG_FIG_SAVEFIG(self, fname, *args, **kwargs)
            p = Path(str(fname))
            if p.suffix.lower() == ".png":
                svg_dir = p.parent / "svg"
                svg_dir.mkdir(parents=True, exist_ok=True)
                svg_kw = {k: v for k, v in kwargs.items() if k != "dpi"}
                _ORIG_FIG_SAVEFIG(self, svg_dir / (p.stem + ".svg"), *args, **svg_kw)
            return res

        matplotlib.figure.Figure.savefig = _wrapped_fig_savefig
