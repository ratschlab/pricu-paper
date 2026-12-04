"""Shared plot style: seaborn whitegrid with one journal palette for all figures.

Colours were checked with a colour-vision-deficiency validator (adjacent pairs
>= 8 dE under protan/deutan/tritan simulation, >= 15 dE with normal vision,
>= 3:1 contrast on white).
"""

from __future__ import annotations

from pathlib import Path

import seaborn as sns

def metadata(path: Path) -> dict | None:
    """savefig metadata: PDFs without a creation date, so that a rerun gives the same file."""
    return {"CreationDate": None} if Path(path).suffix.lower() == ".pdf" else None


# One colour per dataset family (a demo takes its parent's), in this fixed order.
FAMILY_COLOURS = {
    "mimic": "#3B6FB6",  # blue
    "miiv": "#C8741E",  # orange
    "eicu": "#3A9E78",  # green
    "hirid": "#A0559B",  # plum
    "aumc": "#A4850A",  # ochre
}

# Tools are neutral (pricu dark, ricu grey) so they never read as a dataset colour in a
# figure that also has dataset panels; marker shapes and the legend carry identity too.
TOOL_COLOURS = {"pricu": "#262626", "ricu": "#9a9a9a"}

# Parity outcomes (no dataset colours in that figure); fail and "no data" also carry a
# glyph or hatch.
STATE_COLOURS = {
    "pass": "#3A9E78", "fail": "#B0413E", "no_source_data": "#A4850A",
    "skipped": "#C8741E", "not_defined": "#e6e6e6",
}

INK, MUTED, RULE = "#1a1a1a", "#666666", "#c8c8c8"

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
    """Seaborn whitegrid at journal sizes (7 pt text, embedded TrueType fonts)."""
    sns.set_theme(
        context="paper",
        style="whitegrid",
        palette=list(FAMILY_COLOURS.values()),
        font="sans-serif",
        rc={
            "font.sans-serif": ["Helvetica", "Arial", "DejaVu Sans"],
            "font.size": 7, "axes.titlesize": 7, "axes.labelsize": 7,
            "xtick.labelsize": 6, "ytick.labelsize": 6, "legend.fontsize": 6,
            "axes.edgecolor": RULE, "axes.linewidth": 0.6,
            "axes.labelcolor": INK, "text.color": INK,
            "xtick.color": MUTED, "ytick.color": MUTED,
            "grid.color": "#e6e6e6", "grid.linewidth": 0.5,
            "legend.frameon": False,
            "pdf.fonttype": 42, "ps.fonttype": 42,
            "savefig.bbox": "tight", "savefig.dpi": 300,
        },
    )
