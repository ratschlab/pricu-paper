"""Benchmark figures from results/bench/ (reads result files only, never data).

    out/bench_main.pdf     main figure panel: import, load_sofa and grid at 8 threads,
                           wall time and peak memory, ricu vs pricu per dataset
    out/bench_detail.pdf   supplement: every workload, both thread settings and pricu's
                           8 threads + 4 workers

Markers are means, whiskers +- one SD over the repeats (none when n = 1). With
several run directories, they are over the first repeat of each run (bench_results.load_run).
A job that hit its time or memory limit is drawn as an open marker at the value it
reached with an arrow up, since the true value is higher. ricu import is stock ricu,
except SICdb, which stock ricu cannot import and which runs patched. ricu load and grid
are the patched (validated) ricu. Stock load and grid are not shown.

    python -m figures.plot_bench [--run results/bench/<id>/<run> ...] [--suffix _linux]
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.ticker import FixedLocator, NullLocator  # noqa: E402

from figures import bench_results as br  # noqa: E402
from figures import style  # noqa: E402

TOOL_COLOURS = style.TOOL_COLOURS
TOOL_LABELS = {"ricu": "ricu", "pricu": "pricu"}
SETTING_MARKERS = {"default": "o", "single": "s", "pricu_w4": "D"}
SHORT = {"mimic": "MIMIC-III", "miiv": "MIMIC-IV", "eicu": "eICU", "hirid": "HiRID", "aumc": "AUMCdb", "sic": "SICdb"}
INK, MUTED = style.INK, style.MUTED

MAIN_WORKLOADS = ["import", "load_sofa", "grid"]
MAIN_SERIES = [("ricu", "default"), ("pricu", "default")]
DETAIL_SERIES = [
    ("ricu", "default"),
    ("ricu", "single"),
    ("pricu", "default"),
    ("pricu", "single"),
    ("pricu", "pricu_w4"),
]

TIME_TICKS = [(0.1, "0.1 s"), (1, "1 s"), (10, "10 s"), (60, "1 min"), (600, "10 min"),
              (3600, "1 h"), (36000, "10 h"), (360000, "100 h")]
MEM_TICKS = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]
METRICS = {"wall_s": "Wall time", "peak_rss_bytes": "Peak memory (GB)"}


def fmt_time(s: float) -> str:
    if s < 60:
        return f"{s:.3g} s"
    if s < 3600:
        return f"{s / 60:.3g} min"
    return f"{s / 3600:.3g} h"


def fmt_gb(b: float) -> str:
    return f"{b / 1e9:.3g} GB"


def scale(metric: str, v: float) -> float:
    return v / 1e9 if metric == "peak_rss_bytes" else v


def set_log_ticks(ax, metric: str) -> None:
    ax.set_yscale("log")
    lo, hi = ax.get_ylim()
    if metric == "wall_s":
        ticks = [(v, s) for v, s in TIME_TICKS if lo <= v <= hi]
    else:
        ticks = [(v, f"{v:g}") for v in MEM_TICKS if lo <= v <= hi]
    ax.yaxis.set_major_locator(FixedLocator([v for v, _ in ticks]))
    ax.set_yticklabels([s for _, s in ticks])
    ax.yaxis.set_minor_locator(NullLocator())


def draw(ax, run: br.Run, workload: str, metric: str, series: list[tuple[str, str]],
         notes: dict) -> None:
    """Dot and whisker per source and series. Limits are open markers with an arrow."""
    k = len(series)
    width = 0.7 if k > 2 else 0.4
    offsets = [width * (i / (k - 1) - 0.5) if k > 1 else 0.0 for i in range(k)]
    limits = set()
    for x, src in enumerate(run.sources):
        if k == 2:  # join the two tools of a source
            vals = [run.cell(src, t, workload, st) for t, st in series]
            vals = [c.value(metric) if c else None for c in vals]
            if all(vals):
                ax.plot([x + o for o in offsets], [scale(metric, v.mean) for v in vals],
                        color=style.RULE, lw=0.6, zorder=2)
        for off, (tool, setting) in zip(offsets, series):
            if not run.planned(src, tool, workload, setting):
                continue
            colour = TOOL_COLOURS[tool]
            marker = SETTING_MARKERS[setting]
            xi = x + off
            cell = run.cell(src, tool, workload, setting)
            if cell is None:
                ax.text(xi, 0.02, "not run", transform=ax.get_xaxis_transform(), rotation=90,
                        ha="center", va="bottom", fontsize=4.5, color=MUTED)
                notes["not_run"] = True
                continue
            value = cell.value(metric)
            if value is None:  # no ok run and no limit: error
                ax.text(xi, 0.02, "error", transform=ax.get_xaxis_transform(), rotation=90,
                        ha="center", va="bottom", fontsize=4.5, color=INK)
                notes["error"] = True
                continue
            y = scale(metric, value.mean)
            if value.lower_bound:
                ax.plot(xi, y, marker=marker, ms=4, mfc="white", mec=colour, mew=1.0,
                        linestyle="none", zorder=3)
                ax.annotate("", xy=(xi, y * 2.2), xytext=(xi, y * 1.15),
                            arrowprops={"arrowstyle": "-|>", "color": colour, "lw": 0.8,
                                        "mutation_scale": 5})
                bound = fmt_time(value.median) if metric == "wall_s" else fmt_gb(value.median)
                ax.annotate(f"> {bound}", (xi, y), xytext=(3, -1), textcoords="offset points",
                            ha="left", va="top", fontsize=4.5, color=INK)
                notes["limit"] = True
                if (metric == "wall_s" and "timeout" in cell.limit_kind()) or (
                    metric == "peak_rss_bytes" and "killed_memory" in cell.limit_kind()
                ):
                    limits.add(y)
                continue
            err = None
            if value.sd:  # mean +- SD, the lower end kept above zero for the log axis
                lo = max(value.mean - value.sd, value.mean * 0.01)
                err = [[y - scale(metric, lo)], [scale(metric, value.mean + value.sd) - y]]
            ax.errorbar(xi, y, yerr=err, fmt=marker, ms=3.5,
                        color=colour, mec="white", mew=0.4, elinewidth=0.8, capsize=0,
                        zorder=3)
            notes["n"][(tool, workload, setting)].add(len(cell.ok))
            if cell.status == "partial":
                ax.annotate(f"{len(cell.ok)}/{cell.n} ok", (xi, y), xytext=(2, 2),
                            textcoords="offset points", fontsize=4.5, color=INK)
                notes["partial"] = True
    for y in limits:
        ax.axhline(y, color=MUTED, lw=0.5, ls=(0, (3, 2)), zorder=1)
    ax.set_xticks(range(len(run.sources)), [SHORT.get(s, s) for s in run.sources])
    ax.grid(False, axis="x")  # categorical x: no vertical grid
    ax.set_xlim(-0.6, len(run.sources) - 0.4)
    ax.grid(axis="y", which="major")


def pad_log(axes_row, metric: str) -> None:
    """Common log range for a row/column of axes, padded so arrows fit."""
    with_data = [a for a in axes_row if a.has_data()]
    if not with_data:  # nothing drawn (all errors or not run)
        return
    lo = min(a.dataLim.y0 for a in with_data)
    hi = max(a.dataLim.y1 for a in with_data)
    for a in axes_row:
        a.set_yscale("log")
        a.set_ylim(lo / 1.8, hi * 3.0)
        set_log_ticks(a, metric)


def n_note(notes: dict) -> str:
    """Repeat counts as drawn, e.g. "n = 3; n = 1: ricu import (no whisker)"."""
    counts = notes["n"]
    if not counts:
        return ""
    by_n = defaultdict(list)
    for (tool, workload, setting), ns in counts.items():
        for n in ns:
            by_n[n].append((tool, workload, setting))
    common = max(by_n, key=lambda n: len(by_n[n]))
    parts = [f"mean of n = {common} runs, whiskers ± SD"]
    for n in sorted(by_n):
        if n == common:
            continue
        names = sorted({f"{t} {w}" for t, w, _ in by_n[n]})
        parts.append(f"n = {n}: {', '.join(names)}" + (" (no whisker)" if n == 1 else ""))
    return "; ".join(parts)


def legend(fig, series: list[tuple[str, str]], notes: dict) -> None:
    handles, labels = [], []
    settings = {s for _, s in series}
    for tool, setting in series:
        handles.append(Line2D([], [], marker=SETTING_MARKERS[setting], ls="none", ms=4,
                              color=TOOL_COLOURS[tool], mec="white", mew=0.4))
        lab = TOOL_LABELS[tool] + (f", {br.SETTING_LABELS[setting]}" if len(settings) > 1 else "")
        labels.append(lab)
    if notes.get("limit"):
        handles.append(Line2D([], [], marker="o", ls="none", ms=4, mfc="white", mec=MUTED))
        labels.append("stopped at a limit (true value higher)")
    fig.legend(handles, labels, loc="outside upper center", ncol=len(handles), frameon=False,
               handletextpad=0.3, columnspacing=1.2)


def footer(fig, run: br.Run, headline: str, notes: dict) -> None:
    lines = [f"{br.machine_short(run.machine)} · {headline}"]
    extra = [n_note(notes)]
    if notes.get("limit"):
        extra.append("dashed line: the limit")
    if notes.get("not_run"):
        extra.append("not run: job planned but not in the results")
    if notes.get("partial"):
        extra.append("k/n ok: mean of the runs that finished")
    lines.append("; ".join(e for e in extra if e))
    fig.text(0.0, 0.0, "\n".join(lines), ha="left", va="top", fontsize=5, color=MUTED,
             transform=fig.transFigure)


def new_notes() -> dict:
    return {"n": defaultdict(set)}


def plot_main(run: br.Run, path: Path) -> bool:
    notes = new_notes()
    workloads = [w for w in MAIN_WORKLOADS if any(
        run.cell(s, t, w, st) for s in run.sources for t, st in MAIN_SERIES)]
    if not workloads:
        return False
    fig, axes = plt.subplots(2, len(workloads), squeeze=False, layout="constrained",
                             figsize=(style.DOUBLE_COLUMN_IN, 3.0))
    for i, metric in enumerate(METRICS):
        for j, wl in enumerate(workloads):
            draw(axes[i, j], run, wl, metric, MAIN_SERIES, notes)
            if i == 0:
                axes[i, j].set_title(br.WORKLOAD_LABELS[wl])
                axes[i, j].tick_params(labelbottom=False)
        pad_log(axes[i], metric)
        axes[i, 0].set_ylabel(METRICS[metric])
        for a in axes[i, 1:]:
            a.tick_params(labelleft=False)
    legend(fig, MAIN_SERIES, notes)
    footer(fig, run, "8 threads, pricu n_workers = 1; ricu import stock (SICdb patched), load and grid patched",
           notes)
    fig.savefig(path, dpi=200, metadata=style.metadata(path))
    plt.close(fig)
    return True


def plot_detail(run: br.Run, path: Path) -> bool:
    notes = new_notes()
    workloads = [w for w in br.WORKLOAD_LABELS if any(
        run.cell(s, t, w, st) for s in run.sources for t, st in DETAIL_SERIES)]
    if not workloads:
        return False
    fig, axes = plt.subplots(len(workloads), 2, squeeze=False, layout="constrained",
                             figsize=(style.DOUBLE_COLUMN_IN, 1.45 * len(workloads) + 0.5))
    for j, metric in enumerate(METRICS):
        for i, wl in enumerate(workloads):
            draw(axes[i, j], run, wl, metric, DETAIL_SERIES, notes)
            axes[i, j].set_title(f"{br.WORKLOAD_LABELS[wl]}: {METRICS[metric].split(' (')[0].lower()}",
                                 loc="left")
            if i < len(workloads) - 1:
                axes[i, j].tick_params(labelbottom=False)
        pad_log(axes[:, j], metric)
        for a in axes[:, j]:
            a.set_ylabel(METRICS[metric])
    legend(fig, DETAIL_SERIES, notes)
    footer(fig, run, "threads = POLARS_MAX_THREADS (pricu), data.table/fst/readr threads (ricu); "
           "ricu import stock (SICdb patched), load and grid patched", notes)
    fig.savefig(path, dpi=200, metadata=style.metadata(path))
    plt.close(fig)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run", type=Path, nargs="+",
                        help="results/bench/<id>/<run> (default: the only one); with several runs "
                             "of one machine, the first repeat of each run is used")
    parser.add_argument("--suffix", default="", help="appended to the output names, e.g. _linux")
    parser.add_argument("--out-dir", type=Path, default=br.ROOT / "out")
    parser.add_argument("--fmt", default="pdf")
    args = parser.parse_args()

    path = br.find_run(args.run)
    if path is None:
        print("plot_bench: no results in results/bench/, nothing to plot")
        return
    run = br.load_run(path)
    style.apply()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, fn in (("bench_main", plot_main), ("bench_detail", plot_detail)):
        out = args.out_dir / f"{name}{args.suffix}.{args.fmt}"
        if fn(run, out):
            print(f"wrote {out}")


if __name__ == "__main__":
    main()
