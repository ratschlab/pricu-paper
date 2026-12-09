"""Figure 1, panel (a): the pricu pipeline, from raw files to analysis-ready outputs.

    out/pipeline.pdf

A schematic without data or numbers. Counts go in the caption, so the panel does not change
with a validation run. Function names are pricu's public API.

    python -m figures.plot_pipeline [--out-dir out] [--fmt pdf]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

from figures import style  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

BOX_FILL, BOX_EDGE = "#f5f5f5", style.RULE
MONO = "DejaVu Sans Mono"

# (x, width) of the stage columns in axes units (0..100). Boxes share y and height.
STAGES = [
    ("raw", 0.0, 17.0),
    ("parquet", 25.0, 13.0),
    ("source", 46.0, 14.5),
    ("concepts", 66.5, 16.0),
    ("outputs", 87.0, 13.0),
]
Y0, H = 21.0, 57.0  # box bottom and height, the axes run to Y_TOP
Y_TOP = 79.0
ARROW_Y = Y0 + H / 2


def _box(ax, x: float, w: float, y: float = Y0, h: float = H) -> None:
    ax.add_patch(FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0,rounding_size=1.6",
        facecolor=BOX_FILL, edgecolor=BOX_EDGE, linewidth=0.6))


def _title(ax, x: float, w: float, text: str) -> None:
    ax.text(x + w / 2, Y0 + H - 5, text, ha="center", va="top", fontsize=7,
            fontweight="bold", color=style.INK)


def _lines(ax, x: float, y: float, lines: list[str], *, size: float = 6.0,
           color: str = style.INK, step: float = 6.2, ha: str = "left") -> None:
    for i, line in enumerate(lines):
        ax.text(x, y - i * step, line, ha=ha, va="top", fontsize=size, color=color)


def _arrow(ax, x0: float, x1: float, label: str) -> None:
    ax.add_patch(FancyArrowPatch((x0 + 0.6, ARROW_Y), (x1 - 0.6, ARROW_Y),
                                 arrowstyle="-|>", mutation_scale=7, linewidth=0.8,
                                 color=style.INK, shrinkA=0, shrinkB=0))
    ax.text((x0 + x1) / 2, ARROW_Y + 2.2, label, ha="center", va="bottom", fontsize=5.6,
            family=MONO, color=style.INK)


def draw(ax) -> None:
    ax.set_xlim(0, 100)
    ax.set_ylim(0, Y_TOP)
    ax.axis("off")
    for _, x, w in STAGES:
        _box(ax, x, w)
    (_, x_raw, w_raw), (_, x_pq, w_pq), (_, x_src, w_src), (_, x_cc, w_cc), (_, x_out, w_out) = STAGES

    # Raw data: one coloured chip per dataset family, demos named with their parent.
    _title(ax, x_raw, w_raw, "Raw data")
    rows = [("mimic", "MIMIC-III (+ demo)"), ("miiv", "MIMIC-IV (+ demo)"),
            ("eicu", "eICU (+ demo)"), ("hirid", "HiRID"), ("aumc", "AmsterdamUMCdb")]
    for i, (fam, label) in enumerate(rows):
        y = Y0 + H - 15 - i * 7.2
        ax.add_patch(FancyBboxPatch((x_raw + 1.6, y - 2.4), 1.6, 3.6,
                                    boxstyle="round,pad=0,rounding_size=0.3",
                                    facecolor=style.FAMILY_COLOURS[fam], edgecolor="none"))
        ax.text(x_raw + 4.2, y, label, ha="left", va="center", fontsize=6, color=style.INK)
    ax.text(x_raw + w_raw / 2, Y0 + 3.2, "CSV / Parquet as distributed", ha="center",
            va="bottom", fontsize=5.4, color=style.MUTED)

    _title(ax, x_pq, w_pq, "Parquet tables")
    _lines(ax, x_pq + 1.8, Y0 + H - 15, ["one file per table;", "large tables", "partitioned", "and streamed"])
    ax.text(x_pq + w_pq / 2, Y0 + 3.2, "imported once", ha="center", va="bottom",
            fontsize=5.4, color=style.MUTED)

    _title(ax, x_src, w_src, "Source config")
    _lines(ax, x_src + 1.8, Y0 + H - 15, ["tables, id columns", "(patient, hospital,", "ICU stay), time", "columns"])
    ax.text(x_src + w_src / 2, Y0 + 3.2, "one JSON per dataset", ha="center", va="bottom",
            fontsize=5.4, color=style.MUTED)

    _title(ax, x_cc, w_cc, "Concepts")
    _lines(ax, x_cc + 1.8, Y0 + H - 15, ["per-source data items", r"$\rightarrow$ one concept, in", "one unit; callbacks,", "recursive scores", "(e.g. SOFA)"])
    ax.text(x_cc + w_cc / 2, Y0 + 3.2, "ricu's dictionary", ha="center", va="bottom",
            fontsize=5.4, color=style.MUTED)

    _title(ax, x_out, w_out, "Outputs")
    outs = [("load_concepts", "tables"), ("extract_ts", "per-stay grid"), ("export_meds", "MEDS events")]
    for i, (fn, what) in enumerate(outs):
        y = Y0 + H - 15 - i * 11.5
        ax.text(x_out + 1.8, y, fn, ha="left", va="top", fontsize=5.6, family=MONO, color=style.INK)
        ax.text(x_out + 1.8, y - 5.0, what, ha="left", va="top", fontsize=6, color=style.MUTED)

    _arrow(ax, x_raw + w_raw, x_pq, "import_src")
    _arrow(ax, x_pq + w_pq, x_src, "attach_src")
    _arrow(ax, x_src + w_src, x_cc, "")
    _arrow(ax, x_cc + w_cc, x_out, "")

    # Validation band under the concept stages: the same dictionary, checked against ricu.
    band_x0, band_x1 = x_src, x_out + w_out
    ax.add_patch(FancyBboxPatch((band_x0, 3.0), band_x1 - band_x0, 12.5,
                                boxstyle="round,pad=0,rounding_size=1.6",
                                facecolor="white", edgecolor=style.TOOL_COLOURS["ricu"],
                                linewidth=0.6, linestyle=(0, (3, 2))))
    ax.text((band_x0 + band_x1) / 2, 9.25,
            "validated concept by concept against R ricu 0.6.3 (loading and per-stay grids)",
            ha="center", va="center", fontsize=6, color=style.INK)
    for x in (x_cc + w_cc / 2, x_out + w_out / 2):
        ax.plot([x, x], [15.5, Y0], color=style.TOOL_COLOURS["ricu"], linewidth=0.6,
                linestyle=(0, (2, 2)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", type=Path, default=ROOT / "out")
    parser.add_argument("--fmt", default="pdf")
    args = parser.parse_args(argv)
    style.apply()
    fig, ax = plt.subplots(figsize=(style.DOUBLE_COLUMN_IN, 1.75))
    fig.subplots_adjust(left=0.005, right=0.995, top=0.99, bottom=0.01)
    draw(ax)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    path = args.out_dir / f"pipeline.{args.fmt}"
    fig.savefig(path, metadata=style.metadata(path))
    plt.close(fig)
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
