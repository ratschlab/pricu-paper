"""Distribution figures from results/aggregates/ (reads no data).

    out/distributions_<set>.pdf      one panel per concept, the set's datasets overlaid
                                     (KDE lines only: overlapping bars hide each other)
    out/distributions_figure1.pdf    Figure 1B: full databases (top row) and the open demo
                                     datasets (bottom row), one column per concept
    out/distributions_by_source.pdf  one panel per concept and dataset, all sets found
                                     (faint bars of the histogram cells plus the KDE line)

Faint bars: the published histogram cells. Line: a Gaussian KDE of the per-stay
values (fixed bandwidth per concept), computed by make_aggregates. The y axis is the
share of the dataset's stays with a value per bin of the finest partition; coarser
cells are scaled to that width, and open tail cells are drawn one cell wide.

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


def read_rows(path: Path) -> dict[str, list[dict]]:
    """{concept: rows} of one aggregate CSV."""
    out: dict[str, list[dict]] = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            out.setdefault(row["concept"], []).append(row)
    return out


def bars(rows: list[dict], per: float) -> tuple[list[float], list[float]]:
    """Edges and heights (share per *per* units) for ``ax.stairs``."""
    lo = [float(r["bin_lo"]) for r in rows]
    hi = [float(r["bin_hi"]) for r in rows]
    width = next(h - l for l, h in zip(lo, hi) if math.isfinite(h - l))
    edges = [lo[0] if math.isfinite(lo[0]) else hi[0] - width]
    edges += [h if math.isfinite(h) else lo[-1] + width for h in hi]
    heights = [float(r["share"]) * per / width for r in rows]
    return edges, heights


def curve(rows: list[dict]) -> tuple[list[float], list[float]]:
    """x and y of the KDE line; blank points become gaps."""
    x = [float(r["x"]) for r in rows]
    y = [float(r["share_per_bin"]) if r["share_per_bin"] else math.nan for r in rows]
    return x, y


def available(cfg: dict) -> dict[str, dict[str, dict]]:
    """{set: {source: {"hist": ..., "kde": ...}}} for the sources with aggregates."""
    found = {}
    for name, sources in cfg["sets"].items():
        hists = {}
        for source in sources:
            paths = {kind: settings.AGGREGATES / name / f"{source}_{kind}.csv"
                     for kind in ("hist", "kde")}
            if all(p.exists() for p in paths.values()):
                hists[source] = {kind: read_rows(p) for kind, p in paths.items()}
        if hists:
            found[name] = hists
            missing = [s for s in sources if s not in hists]
            if missing:
                print(f"{name}: no aggregates for {', '.join(missing)}")
    return found


def draw(ax, data: dict, concept: str, ccfg: dict, source: str, bars_too: bool = True) -> None:
    colour = style.line_style(source)["color"]
    if bars_too and data["hist"].get(concept):  # empty if no partition fits
        edges, heights = bars(data["hist"][concept], settings.bar_width(ccfg))
        ax.stairs(heights, edges, fill=True, color=colour, alpha=0.15, linewidth=0)
    if data["kde"].get(concept):
        ax.plot(*curve(data["kde"][concept]), label=style.LABELS[source],
                **style.line_style(source))


def axis_label(ccfg: dict) -> str:
    return f"{ccfg['label']} ({ccfg['unit']})"


def label_axes(ax, ccfg: dict, y: bool = True) -> None:
    """Call after drawing (sets the y limits)."""
    width = settings.bar_width(ccfg)
    ax.set_xlabel(axis_label(ccfg))
    if y:
        per = "" if width == 1 else f" per {width:g} {ccfg['unit']}"
        ax.set_ylabel(f"Share of stays{per}")
    ax.set_ylim(bottom=0)


def plot_overlay(hists: dict, cfg: dict, path: Path) -> None:
    concepts = cfg["concepts"]
    fig, axes = plt.subplots(1, len(concepts), figsize=(style.DOUBLE_COLUMN_IN, 2.7),
                             layout="constrained")
    for ax, (concept, ccfg) in zip(axes, concepts.items()):
        for source, data in hists.items():
            draw(ax, data, concept, ccfg, source, bars_too=False)
        label_axes(ax, ccfg)
    legend = {}  # from all panels: a source may have no curve in one of them
    for ax in axes:
        handles, labels = ax.get_legend_handles_labels()
        legend.update(zip(labels, handles))
    order = [style.LABELS[s] for s in hists if style.LABELS[s] in legend]
    if order:
        fig.legend([legend[label] for label in order], order, loc="outside upper center",
                   ncol=len(order), frameon=False)
    fig.savefig(path, metadata=style.metadata(path))
    plt.close(fig)


def plot_rows(found: dict, cfg: dict, path: Path) -> None:
    """Figure 1B: one row per set (full, demo), one column per concept, shared legend.

    A demo takes its parent's colour, so the legend names the database families."""
    concepts = cfg["concepts"]
    sets = [(name, title) for name, title in (("full", "Full databases"), ("demo", "Open demo datasets"))
            if name in found]
    with plt.rc_context(style.FIGURE1_RC):
        fig, axes = plt.subplots(len(sets), len(concepts), squeeze=False, sharex="col",
                                 figsize=(style.FIGURE1_SCALE_WIDTH_IN, 1.31 * len(sets) + 0.25),
                                 layout="constrained")
        _draw_rows(fig, axes, found, cfg, sets, path)


def _draw_rows(fig, axes, found: dict, cfg: dict, sets: list, path: Path) -> None:
    concepts = cfg["concepts"]
    legend = {}
    for row, (name, title) in zip(axes, sets):
        for ax, (concept, ccfg) in zip(row, concepts.items()):
            for source, data in found[name].items():
                draw(ax, data, concept, ccfg, source, bars_too=False)
            label_axes(ax, ccfg, y=False)
            # narrow panels: two-line x label, one shared y label (bin widths go in the caption)
            ax.set_xlabel(f"{ccfg['label'].replace(' first', chr(10) + 'first')} ({ccfg['unit']})")
            for handle, source in zip(ax.get_lines(), found[name]):
                legend.setdefault(source.removesuffix("_demo"), handle)
        row[0].set_title(title, loc="left")
    for ax in axes[:-1].flat:
        ax.set_xlabel("")
    fig.supylabel("Share of stays per bin", fontsize=plt.rcParams["axes.labelsize"])
    order = [s for s in style.FAMILY_COLOURS if s in legend]
    leg = fig.legend([legend[s] for s in order], [style.LABELS[s] for s in order], loc="outside lower center",
                     ncol=len(order), frameon=False, borderpad=0.97)  # below, as in Figure 1C
    for line in leg.get_lines():  # thicker colour bars than the curves, so the colours read at small size
        line.set_linewidth(3)
    fig.savefig(path, metadata=style.metadata(path))
    plt.close(fig)


def plot_by_source(found: dict, cfg: dict, path: Path) -> None:
    """One row per concept, one column per dataset; axis labels as in Figure 1B.

    A concept's x label is wider than one of these narrow panels, so each row gets a
    single x label, carried by a frameless strip under the row that spans all columns
    (constrained layout then keeps room for it). One shared y label, per bin as in
    Figure 1B; the bin widths are in that caption."""
    concepts = cfg["concepts"]
    sources = [(s, d) for hists in found.values() for s, d in hists.items()]
    # printed no taller than the earlier layout, so the supplement float keeps its page
    fig = plt.figure(figsize=(style.DOUBLE_COLUMN_IN, 1.3 * len(concepts)), layout="constrained")
    grid = fig.add_gridspec(2 * len(concepts), len(sources), height_ratios=[1, 0.01] * len(concepts))
    for i, (concept, ccfg) in enumerate(concepts.items()):
        row = []
        for j, (source, data) in enumerate(sources):
            ax = fig.add_subplot(grid[2 * i, j], sharex=row[0] if row else None,
                                 sharey=row[0] if row else None)
            row.append(ax)
            draw(ax, data, concept, ccfg, source)
            if i == 0:
                ax.set_title(style.LABELS[source])
            if j:
                ax.tick_params(labelleft=False)
        row[0].set_ylim(bottom=0)  # after drawing; shared by the row
        strip = fig.add_subplot(grid[2 * i + 1, :])
        strip.set_frame_on(False)
        strip.set_xticks([])
        strip.set_yticks([])
        strip.set_xlabel(axis_label(ccfg), labelpad=0)  # the row's tick labels already sit above it
    fig.supylabel("Share of stays per bin", fontsize=plt.rcParams["axes.labelsize"])
    fig.savefig(path, metadata=style.metadata(path))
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
    written.append(args.out_dir / f"distributions_figure1.{args.fmt}")
    plot_rows(found, cfg, written[-1])
    written.append(args.out_dir / f"distributions_by_source.{args.fmt}")
    plot_by_source(found, cfg, written[-1])
    for path in written:
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
