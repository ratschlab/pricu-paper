"""Distribution figures from results/aggregates/ (reads no data).

    out/distributions_<set>.pdf      one panel per concept, the set's datasets overlaid
    out/distributions_by_source.pdf  one panel per concept and dataset, all sets found

The y axis is the share of the dataset's stays with a value. A cell that was merged
over several bins is spread evenly over them, so heights stay comparable; open
tail bins are drawn one bin wide.

    python -m figures.plot_distributions
"""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from figures import settings, style  # noqa: E402


def read_hist(path: Path) -> dict[str, list[dict]]:
    """{concept: rows} of one ``<source>_hist.csv``."""
    out: dict[str, list[dict]] = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            out.setdefault(row["concept"], []).append(row)
    return out


def stairs(rows: list[dict], width: float) -> tuple[list[float], list[float]]:
    """Edges and heights for ``ax.stairs``."""
    edges, heights = [], []
    for row in rows:
        lo, hi, k = float(row["bin_lo"]), float(row["bin_hi"]), int(row["merged_bins"])
        if math.isinf(lo):
            lo = hi - k * width
        if math.isinf(hi):
            hi = lo + k * width
        if not edges:
            edges.append(lo)
        edges.append(hi)
        heights.append(float(row["share"]) / k)
    return edges, heights


def available(cfg: dict) -> dict[str, dict[str, dict]]:
    """{set: {source: hist}} for the sources with an aggregate file, in config order."""
    found = {}
    for name, sources in cfg["sets"].items():
        hists = {}
        for source in sources:
            path = settings.AGGREGATES / name / f"{source}_hist.csv"
            if path.exists():
                hists[source] = read_hist(path)
        if hists:
            found[name] = hists
            missing = [s for s in sources if s not in hists]
            if missing:
                print(f"{name}: no aggregates for {', '.join(missing)}")
    return found


def label_axes(ax, ccfg: dict, y: bool = True) -> None:
    """Call after drawing (sets the y limits)."""
    width = ccfg["bins"]["width"]
    ax.set_xlabel(f"{ccfg['label']} ({ccfg['unit']})")
    if y:
        per = "" if width == 1 else f" per {width:g} {ccfg['unit']}"
        ax.set_ylabel(f"Share of stays{per}")
    ax.set_ylim(bottom=0)


def draw(ax, hist: dict, concept: str, ccfg: dict, source: str) -> None:
    rows = hist.get(concept)
    if rows:  # empty if fewer than min_cell stays had a value
        edges, heights = stairs(rows, ccfg["bins"]["width"])
        ax.stairs(heights, edges, label=style.LABELS[source], **style.line_style(source))


def plot_overlay(hists: dict, cfg: dict, path: Path) -> None:
    concepts = cfg["concepts"]
    fig, axes = plt.subplots(1, len(concepts), figsize=(style.DOUBLE_COLUMN_IN, 2.0),
                             layout="constrained")
    for ax, (concept, ccfg) in zip(axes, concepts.items()):
        for source, hist in hists.items():
            draw(ax, hist, concept, ccfg, source)
        label_axes(ax, ccfg)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside upper center", ncol=len(labels), frameon=False)
    fig.savefig(path)
    plt.close(fig)


def plot_by_source(found: dict, cfg: dict, path: Path) -> None:
    concepts = cfg["concepts"]
    sources = [(s, h) for hists in found.values() for s, h in hists.items()]
    fig, axes = plt.subplots(len(concepts), len(sources), squeeze=False, sharex="row",
                             sharey="row", layout="constrained",
                             figsize=(style.DOUBLE_COLUMN_IN, 1.3 * len(concepts) + 0.3))
    for i, (concept, ccfg) in enumerate(concepts.items()):
        for j, (source, hist) in enumerate(sources):
            ax = axes[i, j]
            draw(ax, hist, concept, ccfg, source)
            if i == 0:
                ax.set_title(style.LABELS[source])
            if j:
                ax.tick_params(labelleft=False)
    for i, ccfg in enumerate(concepts.values()):
        for j in range(len(sources)):
            label_axes(axes[i, j], ccfg, y=j == 0)
    fig.savefig(path)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out-dir", type=Path, default=settings.ROOT / "out")
    parser.add_argument("--fmt", default="pdf")
    args = parser.parse_args()

    cfg = settings.load()
    style.apply()
    found = available(cfg)
    if not found:
        raise SystemExit("no aggregates in results/aggregates/; run `make aggregates` first")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, hists in found.items():
        written.append(args.out_dir / f"distributions_{name}.{args.fmt}")
        plot_overlay(hists, cfg, written[-1])
    written.append(args.out_dir / f"distributions_by_source.{args.fmt}")
    plot_by_source(found, cfg, written[-1])
    for path in written:
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
