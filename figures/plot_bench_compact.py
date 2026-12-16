"""Compact benchmark figure for the main text (reads result files only, never data).

    out/bench_compact.pdf         speedup (ricu wall time / pricu wall time) and memory ratio
                                  (ricu peak / pricu peak) per workload, one bar per machine
    out/bench_compact_column.pdf  the same, panels stacked for one figure column (Figure 1C)

Each bar is the median over the datasets of the per-dataset ratio, drawn from 1
(no difference) on a log axis. Dots are the datasets, whiskers the quartiles across
them, all in one faint grey. Each per-dataset value is the mean over the repeats, as in
the benchmark tables and bench_summary.csv. On the Mac these are the three repeats of
the run. On Linux they are the first repeat of each of the three runs
(bench_results.load_run). Both tools run at 8 threads with one worker. The ricu variants
are those of the other figures: stock import (SICdb patched), patched load and grid.
Above each bar is pricu's median wall time or peak memory over the datasets.

    python -m figures.plot_bench_compact [--mac <run dir>...] [--linux <run dir>...]
"""

from __future__ import annotations

import argparse
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.ticker import FixedLocator, NullLocator  # noqa: E402

from figures import bench_results as br  # noqa: E402
from figures import style  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WORKLOADS = ["import", "load_hr", "load_leaf20", "load_sofa", "grid"]
XLABELS = {"import": "Import", "load_hr": "Load\nHeart Rate", "load_leaf20": "Load 20\nconcepts",
           "load_sofa": "Load SOFA", "grid": "Per-stay\ngrid"}
MACHINES = [("mac", "Mac workstation", "#bdbdbd"), ("linux", "Linux server", "#6e6e6e")]
METRICS = [("wall_s", r"Speed-up ($\times$)"), ("peak_rss_bytes", r"Memory ratio ($\times$)")]
BETTER = {"wall_s": "faster", "peak_rss_bytes": "less memory"}  # pricu, above 1
DOT = "#202020"  # faint dataset dots (alpha below), one colour for all datasets
SETTING = "default"  # 8 threads, one worker, both tools
TICKS = [0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500]


def ratios(run: br.Run, wl: str, metric: str) -> dict:
    """Per-dataset ratio ricu/pricu and pricu's own values."""
    out = {"ratio": {}, "pricu": {}, "lower": set()}
    for src in run.sources:
        ricu = run.cell(src, "ricu", wl, SETTING)
        pc = run.cell(src, "pricu", wl, SETTING)
        if ricu is None or pc is None:
            continue
        rv, pv = ricu.value(metric), pc.value(metric)
        if rv is None or pv is None:
            continue
        if pv.lower_bound:
            raise SystemExit(f"pricu {src}/{wl} hit a limit; the ratio is undefined")
        out["ratio"][src] = rv.mean / pv.mean
        out["pricu"][src] = pv.mean
        if rv.lower_bound:
            out["lower"].add(src)  # ricu stopped at a limit: the ratio is at least this
    return out


def fmt_value(metric: str, v: float) -> str:
    """Always one decimal (s, min or h; GB), so the labels read alike."""
    if metric != "wall_s":
        return f"{v / 1e9:.1f} GB"
    if round(v, 1) < 60:
        return f"{v:.1f} s"
    if round(v / 60, 1) < 60:
        return f"{v / 60:.1f} min"
    return f"{v / 3600:.1f} h"


def draw(ax, runs: dict[str, br.Run], metric: str, ylabel: str, label_size: float = 5.5) -> None:
    width, gap = 0.36, 0.04
    x0 = np.arange(len(WORKLOADS))
    rng = np.random.default_rng(0)
    for k, (mid, _, colour) in enumerate(MACHINES):
        run = runs.get(mid)
        if run is None:
            continue
        off = (k - 0.5) * (width + gap)
        for i, wl in enumerate(WORKLOADS):
            r = ratios(run, wl, metric)
            vals = list(r["ratio"].values())
            if not vals:
                continue
            x = x0[i] + off
            med = statistics.median(vals)
            q1, q3 = np.percentile(vals, [25, 75])
            ax.bar(x, med - 1, bottom=1, width=width, color=colour, edgecolor="white",
                   linewidth=0.8, zorder=2)
            jit = rng.uniform(-0.09, 0.09, len(vals))
            for (src, v), j in zip(r["ratio"].items(), jit):
                open_ = src in r["lower"]  # ricu stopped at a limit: hollow dot
                ax.scatter(x + j, v, s=7, zorder=3, linewidths=0.5, edgecolors=DOT,
                           facecolors="none" if open_ else DOT, alpha=0.45)
            ax.vlines(x, q1, q3, color=style.INK, linewidth=1.4, zorder=4)
            ax.hlines([q1, q3], x - 0.08, x + 0.08, color=style.INK, linewidth=1.4, zorder=4)
            label = fmt_value(metric, statistics.median(r["pricu"].values()))
            ax.text(x, 0.97, label, transform=ax.get_xaxis_transform(), ha="center", va="top",
                    fontsize=label_size, color=style.MUTED, rotation=90)
    ax.axhline(1, color=style.INK, linewidth=0.7, zorder=2.5)
    ax.set_yscale("log")
    lo, hi = ax.get_ylim()
    lo = min(lo, 0.7)
    # the data take the lower 60 % of the panel, the labels the rest
    ax.set_ylim(lo, lo * (hi / lo) ** (1 / 0.6))
    lo, hi = ax.get_ylim()
    t = [v for v in TICKS if lo <= v <= hi]
    ax.yaxis.set_major_locator(FixedLocator(t))
    ax.set_yticklabels([f"{v:g}" for v in t])
    ax.yaxis.set_minor_locator(NullLocator())
    ax.set_xticks(x0, [XLABELS[w] for w in WORKLOADS])
    ax.tick_params(axis="x", length=0)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel(ylabel)


def mark_better(ax, metric: str) -> None:
    """Small upward arrow right of the panel, from the line at 1: the direction in which pricu is better."""
    lo, hi = ax.get_ylim()
    top = 1 * (hi / 1) ** 0.55  # a bit more than half way up the log axis above 1
    tr = ax.get_yaxis_transform()  # x in axes units, y in data units
    ax.annotate("", xy=(1.03, top), xytext=(1.03, 1.15), xycoords=tr, textcoords=tr,
                arrowprops={"arrowstyle": "-|>", "color": style.MUTED, "linewidth": 0.7,
                            "mutation_scale": 5, "shrinkA": 0, "shrinkB": 0}, annotation_clip=False)
    ax.text(1.06, (1.15 * top) ** 0.5, BETTER[metric], transform=tr, rotation=90, ha="left", va="center",
            fontsize=plt.rcParams["xtick.labelsize"] - 0.5, color=style.MUTED, clip_on=False)


def plot(runs: dict[str, br.Run], path: Path, column: bool) -> None:
    """Two panels side by side at full width, or stacked (*column*) for one figure column."""
    with plt.rc_context(style.FIGURE1_RC if column else {}):
        _plot(runs, path, column)


def _plot(runs: dict[str, br.Run], path: Path, column: bool) -> None:
    if column:
        fig, axes = plt.subplots(2, 1, figsize=(3.4, 2.95), sharex=True)
    else:
        fig, axes = plt.subplots(1, 2, figsize=(style.DOUBLE_COLUMN_IN, 2.4))
    for ax, (metric, ylabel) in zip(axes, METRICS):
        draw(ax, runs, metric, ylabel, style.FIGURE1_BAR_LABEL_SIZE if column else 5.5)
        mark_better(ax, metric)
    if not column:
        axes[0].set_title("Wall time (label: pricu median)", loc="left")
        axes[1].set_title("Peak memory (label: pricu median)", loc="left")
    handles = [Patch(color=c, label=lab) for _, lab, c in MACHINES]
    handles += [Line2D([], [], marker="o", linestyle="", markersize=2.8, markerfacecolor=DOT,
                       markeredgecolor=DOT, alpha=0.45, label="databases"),
                Line2D([], [], color=style.INK, linewidth=1.4, label="quartiles")]
    ncol = len(handles)
    fig.legend(handles=handles, loc="lower center", ncol=ncol, bbox_to_anchor=(0.5, 0.0),
               columnspacing=1.0, handletextpad=0.4)
    if column:
        axes[0].tick_params(axis="x", labelbottom=False)
    fig.tight_layout(rect=(0, 0.07 if column else 0.07, 1, 1), h_pad=0.3)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, metadata=style.metadata(path))
    plt.close(fig)
    print(f"wrote {path}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mac", nargs="+", type=Path, default=[ROOT / "results/bench/m3ultra-256g/final"])
    p.add_argument("--linux", nargs="+", type=Path,
                   default=sorted((ROOT / "results/bench/epycmilan-62v-1t").glob("prerelease-full-r*")))
    p.add_argument("--out-dir", type=Path, default=ROOT / "out")
    a = p.parse_args()
    style.apply()
    runs = {"mac": br.load_run(a.mac), "linux": br.load_run(a.linux)}
    plot(runs, a.out_dir / "bench_compact.pdf", column=False)
    plot(runs, a.out_dir / "bench_compact_column.pdf", column=True)

if __name__ == "__main__":
    main()
