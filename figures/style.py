"""Shared plot style: one colour per dataset family (a demo takes its parent's)."""

from __future__ import annotations

import matplotlib as mpl

# Colour-blind-checked categorical order (adjacent CVD separation >= 8 dE).
FAMILY_COLOURS = {
    "mimic": "#2a78d6",
    "miiv": "#eb6834",
    "eicu": "#1baf7a",
    "hirid": "#eda100",
    "aumc": "#e87ba4",
}

LABELS = {
    "mimic": "MIMIC-III", "miiv": "MIMIC-IV", "eicu": "eICU", "hirid": "HiRID",
    "aumc": "AmsterdamUMCdb", "mimic_demo": "MIMIC-III demo",
    "miiv_demo": "MIMIC-IV demo", "eicu_demo": "eICU demo",
}

DOUBLE_COLUMN_IN = 7.0  # OUP double column, about 17.8 cm


def line_style(source: str) -> dict:
    family = source.removesuffix("_demo")
    return {"color": FAMILY_COLOURS[family], "linewidth": 1.2}


def apply() -> None:
    mpl.rcParams.update({
        "font.size": 7, "axes.titlesize": 7, "axes.labelsize": 7,
        "xtick.labelsize": 6, "ytick.labelsize": 6, "legend.fontsize": 6,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
        "axes.grid": True, "axes.grid.axis": "y", "grid.linewidth": 0.4,
        "grid.color": "#dddddd", "pdf.fonttype": 42, "savefig.bbox": "tight",
    })
