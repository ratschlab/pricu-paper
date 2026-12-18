"""Supplement tables (LaTeX) from results/ (reads result files only, never data).

    out/bench_time.tex      ricu vs pricu wall time by source, workload and setting
    out/bench_memory.tex    peak memory in the same layout
    out/bench_machine.tex   machine and software record
    out/bench_summary.csv   benchmark cells in long form
    out/parity_summary.tex  parity outcomes by source from results/parity/parity_matrix.csv
    out/concept_coverage*.tex, datasets.tex, residuals.tex
                           supplement outputs from tables/supplement.py

Each cell shows mean ± SD over the repeats selected by bench_results.load_run. Mark n when it
differs from the table default. Values shown as "> value" and their ratios are bounds.

    python -m tables.make_tables [--run results/bench/<id>/<run> ...] [--suffix _linux]
    python -m tables.supplement           (only the concept, dataset and residual tables)
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

from figures import bench_results as br
from figures.plot_bench import fmt_gb, fmt_time
from tables import supplement
from tables.make_comparison_tables import word

COLUMNS = [  # (tool, setting, variant), using br.headline_variant for "headline"
    ("ricu", "default", "headline"),
    ("pricu", "default", "headline"),
    ("ratio", "default", None),
    ("ricu", "single", "headline"),
    ("pricu", "single", "headline"),
    ("ratio", "single", None),
    ("pricu", "pricu_w4", "headline"),
]
PARITY_FILE = br.ROOT / "results" / "parity" / "parity_matrix.csv"
RELEASE_COMMITS = {"0.1.0": "b11e45e"}  # the tagged release of each benchmarked pricu version
PARITY_OUTCOMES = ["pass", "fail", "no_source_data", "skipped", "not_defined"]
PARITY_LABELS = {"pass": "pass", "fail": "fail", "no_source_data": "no data available",
                 "skipped": "skipped", "not_defined": "not defined"}
# miiv is MIMIC-IV 2.2 in the benchmark (source_versions in config/bench.json) and in the parity results.
SOURCE_LABELS = {"mimic": "MIMIC-III", "miiv": "MIMIC-IV 2.2", "eicu": "eICU", "hirid": "HiRID",
                 "aumc": "AUMCdb", "sic": "SICdb", "mimic_demo": "MIMIC-III demo",
                 "miiv_demo": "MIMIC-IV demo", "eicu_demo": "eICU demo"}
# The parity results also hold MIMIC-IV 3.1.
PARITY_SOURCE_LABELS = SOURCE_LABELS | {"miiv@3.1": "MIMIC-IV 3.1"}
PARITY_SOURCE_ORDER = ["mimic", "miiv", "miiv@3.1", "eicu", "hirid", "aumc", "sic", "mimic_demo",
                       "miiv_demo", "eicu_demo"]


def tex(s: str) -> str:
    for a, b in (("\\", r"\textbackslash{}"), ("_", r"\_"), ("%", r"\%"), ("&", r"\&"),
                 ("#", r"\#"), ("$", r"\$")):
        s = s.replace(a, b)
    return s


def unit_of(metric: str, v: float) -> tuple[float, str]:
    if metric == "peak_rss_bytes":
        return 1e9, "GB"
    if v < 60:
        return 1.0, "s"
    if v < 3600:
        return 60.0, "min"
    return 3600.0, "h"


def decimals(x: float) -> int:
    """Decimals for about three significant digits of *x*, used for its whole range."""
    return 2 if x < 10 else 1 if x < 100 else 0


def num(x: float, d: int | None = None) -> str:
    return f"{x:.{decimals(x) if d is None else d}f}"


def other_n(cell: br.Cell, metric: str, common_n: int) -> bool:
    """Whether the cell shows a mean over a number of runs other than the table's *common_n*."""
    v = cell.value(metric)
    return v is not None and not v.lower_bound and len(cell.ok) != common_n


def fmt_value(cell: br.Cell, metric: str, common_n: int) -> str:
    """Format a cell's mean and SD, lower bound or error. Add n and flags when needed."""
    v = cell.value(metric)
    if v is None:
        return "error"
    if v.lower_bound:
        bound = fmt_time(v.median) if metric == "wall_s" else fmt_gb(v.median)
        text = f"$>$ {bound}"
        if cell.n_limit < cell.n:
            text += f" ({cell.n_limit}/{cell.n})"
    else:
        mean = v.mean if v.mean is not None else v.median
        div, unit = unit_of(metric, mean)
        d = decimals(mean / div)
        text = num(mean / div, d)
        if v.sd is not None:
            text += rf" $\pm$ {num(v.sd / div, d)}"
        text += f" {unit}"
        if cell.status == "partial":
            text += f" ({len(cell.ok)}/{cell.n} ok)"
    if other_n(cell, metric, common_n) and cell.status != "partial":
        text += f"$^{{n={len(cell.ok)}}}$"
    return text


def _g(x: float | None, div: float = 1.0) -> str:
    """4 significant digits, or empty."""
    return "" if x is None else f"{x / div:.4g}"


def ratio(a: br.Cell | None, b: br.Cell | None, metric: str) -> str:
    """ricu / pricu, a bound if one side hit a limit."""
    if a is None or b is None:
        return ""
    va, vb = a.value(metric), b.value(metric)
    if va is None or vb is None or (va.lower_bound and vb.lower_bound):
        return "--"
    r = (va.mean or va.median) / (vb.mean or vb.median)
    text = f"{r:.1f}" if r < 100 else f"{r:.0f}"
    if va.lower_bound:
        text = "$>$ " + text
    elif vb.lower_bound:
        text = "$<$ " + text
    if a.rows is not None and b.rows is not None and a.rows != b.rows:
        text += r"$^\ddagger$"
    return text


def common_n(run: br.Run) -> int:
    counts = Counter(len(c.ok) for c in run.cells.values() if c.status in ("ok",))
    return counts.most_common(1)[0][0] if counts else 0


def bench_table(run: br.Run, metric: str) -> str:
    n0 = common_n(run)
    memory = metric == "peak_rss_bytes"
    what = "Peak memory (resident set size)" if memory else "Wall time"
    marked = False  # some cell shown averages a different number of runs
    body = []
    for si, src in enumerate(run.sources):
        if si:
            body.append(r"\addlinespace")
        for wl in br.WORKLOAD_LABELS:
            cells = []
            for tool, setting, variant in COLUMNS:
                if tool == "ratio":
                    cells.append(ratio(run.cell(src, "ricu", wl, setting),
                                       run.cell(src, "pricu", wl, setting), metric))
                    continue
                if not run.planned(src, tool, wl, setting, variant):
                    cells.append("")
                    continue
                cell = run.cell(src, tool, wl, setting, variant)
                cells.append("not run" if cell is None else fmt_value(cell, metric, n0))
                marked = marked or (cell is not None and other_n(cell, metric, n0))
            if not any(c for c in cells):
                continue
            label = tex(SOURCE_LABELS.get(src, src)) if wl == "import" else ""
            body.append(f"{label} & {tex(br.WORKLOAD_LABELS[wl])} & " + " & ".join(cells) + r" \\")
    unless = " unless marked" if marked else ""
    if n0 == 1:
        reps = f"One run per cell{unless}."
    elif run.first_repeat_per_run:
        reps = (f"Mean $\\pm$ SD of $n = {n0}$ runs{unless}, one on each of "
                f"{word(len(run.paths))} virtual machines of the same type.")
    else:
        reps = f"Mean $\\pm$ SD of $n = {n0}$ runs{unless}."
    head = [
        r"\begin{table*}[p]",
        r"\centering\footnotesize",
        rf"\caption{{{br.caption_title(run.machine, what)} per stage, ricu vs pricu. "
        rf"{tex(br.machine_short(run.machine))}. "
        rf"{reps}}}",
        rf"\label{{tab:bench-{'memory' if memory else 'time'}}}",
        r"\begin{tabular}{llllrllrl}",
        r"\toprule",
        # The four-worker column is pricu only: its setting takes two lines above the tool.
        r" & & & & & & & & 8 threads, \\",
        r" & & \multicolumn{3}{c}{8 threads} & \multicolumn{3}{c}{1 thread} & 4 workers \\",
        r"\cmidrule(lr){3-5}\cmidrule(lr){6-8}\cmidrule(l){9-9}",
        r"Dataset & Workload & ricu & pricu & ratio & ricu & pricu & ratio & pricu \\",
        r"\midrule",
    ]
    notes = [
        r"\bottomrule",
        r"\end{tabular}",
        r"\par\smallskip\parbox{\linewidth}{\scriptsize "
        r"Threads: \texttt{POLARS\_MAX\_THREADS} (pricu); data.table, fst and readr threads (ricu). "
        r"pricu \texttt{n\_workers} = 1 except in the 4-workers column. "
        r"ricu import is stock ricu (SICdb: patched, stock ricu cannot import it); "
        r"ricu load and grid are the patched ricu used in the validation. "
        r"Ratio: ricu / pricu mean. "
        # Explain the limit and row-count marks only where a cell carries one.
        + (r"$>$: the job hit its limit (12\,h import, 4\,h load, 8\,h grid; 180\,GB), "
           r"the value is what it reached; (k/n): k of n runs hit it. "
           if any("$>$" in row for row in body) else "")
        + (r"$^\ddagger$: ricu and pricu row counts differ. "
           if any(r"$^\ddagger$" in row for row in body) else "")
        + r"Empty: not part of the benchmark."
        + (r" Memory in GB ($10^9$ bytes)." if memory else "") + "}",
        r"\end{table*}",
        "",
    ]
    return "\n".join(head + body + notes)


def _fmt_bytes_gib(n) -> str:
    return "" if n is None else f"{n / 2**30:.0f} GiB"


def _count_cpus(spec: str) -> int:
    """Number of CPUs in a list such as "0-5,38-41"."""
    n = 0
    for part in spec.split(","):
        lo, _, hi = part.partition("-")
        n += int(hi or lo) - int(lo) + 1
    return n


def _kernel_version(res: dict) -> str | None:
    """The kernel version without the distribution suffix ("6.8.0" for "6.8.0-155-generic")."""
    kernel = (res["machine"].get("os") or {}).get("kernel")
    return kernel.split("-")[0] if kernel else None


def machine_rows(run: br.Run) -> list[tuple[str, str]]:
    m = run.machine
    hw, os_ = m.get("hardware", {}), m.get("os", {})
    cores = str(hw.get("physical_cores", ""))
    if hw.get("core_types"):
        cores += " (" + " + ".join(f"{c['cores']} {c['name']}" for c in hw["core_types"]) + ")"
    rows = [
        ("Machine id", m.get("id")),
        ("Model", hw.get("model")),
        ("CPU", hw.get("cpu_model")),
        ("Sockets / NUMA nodes", f"{hw.get('sockets')} / {hw.get('numa_nodes')}"),
        ("Physical cores", cores),
        ("Logical CPUs / SMT", f"{hw.get('logical_cpus')} / {'on' if hw.get('smt') else 'off'}"),
        ("Max clock", f"{hw['max_mhz']:.0f} MHz" if hw.get("max_mhz") else None),
        ("L3 cache", _fmt_bytes_gib(hw.get("l3_cache_bytes")) if hw.get("l3_cache_bytes") else None),
        ("RAM", br.ram_label(hw.get("ram_bytes")) if hw.get("ram_bytes") else ""),
        ("Firmware", hw.get("firmware")),
        ("OS", br.os_label(os_) + (f" ({os_['build']})" if os_.get("build") else "")),
        ("Kernel / architecture",
         f"{', '.join(run.distinct(_kernel_version))} / {os_.get('arch')}"),
    ]
    # Combine distinct descriptions of data, raw and scratch storage.
    stated = br.machine_notes(m.get("id")).get("storage")
    descs: list[str] = []
    for st in (m.get("storage") or {}).values():
        desc = ", ".join(str(x) for x in (
            st.get("device_model"), st.get("fs_type"),
            stated or ("SSD" if st.get("ssd") else ("not reported as SSD" if st.get("ssd") is False else None)),
            "network" if st.get("network") else None) if x)
        if desc and desc not in descs:
            descs.append(desc)
    if descs:
        rows.append(("Storage", "; ".join(descs)))
    p = run.result("pricu")
    if p:
        d = p.get("deps", {})
        versions = run.distinct(lambda r: (r.get("pricu") or {}).get("version"))
        versions = versions or [str(p["pricu"].get("version"))]
        rows += [
            ("pricu", ", ".join(f"{v} ({RELEASE_COMMITS[v]})" if v in RELEASE_COMMITS else v
                                for v in versions)),
            ("Python / Polars / PyArrow", f"{d.get('python')} / {d.get('polars')} / {d.get('pyarrow')}"),
        ]
        if d.get("polars_runtime"):
            rows.append(("Polars runtime", d["polars_runtime"]))
    r = run.result("ricu")
    if r:
        d = r.get("deps", {})
        rows += [
            ("R / ricu", f"{d.get('r')} / {d.get('ricu')}"),
            ("data.table / fst / readr", f"{d.get('data.table')} / {d.get('fst')} / {d.get('readr')}"),
            ("BLAS", d.get("blas")),
        ]
        omp = (r.get("r") or {}).get("openmp")
        if omp:
            rows.append(("OpenMP (data.table / fst)", " / ".join(
                "yes" if omp.get(k) else "no" for k in ("datatable", "fst"))))
    res = p or r
    s = res.get("settings", {})
    if s.get("page_cache"):
        rows.append(("Page cache", s["page_cache"]))
    if "low_power_mode" in s:
        rows.append(("Low power mode", "on" if s["low_power_mode"] else "off"))
    for key, label in (("cpu_governor", "CPU governor"), ("binding", "CPU/memory binding")):
        if s.get(key):
            rows.append((label, str(s[key])))
    if s.get("cpus_allowed_list"):
        rows.append(("CPUs available to the jobs", str(_count_cpus(s["cpus_allowed_list"]))))
    if len(run.paths) > 1:
        rows.append(("Machines", f"{len(run.paths)} virtual machines of the same type"
                     + (", one run each" if run.first_repeat_per_run else "")))
    runs = [x for c in run.cells.values() for x in c.runs]
    finished = sorted(x["finished"][:10] for x in runs if x.get("finished"))
    if finished:
        used = (f"{len(runs)} of {run.n_measured}" if run.n_measured > len(runs) else f"{len(runs)}")
        rows.append(("Runs", f"{used}, {finished[0]} to {finished[-1]}"))
    if run.replaced:
        rows.append(("Rerun", rerun_note(run)))
    return [(k, str(v)) for k, v in rows if v not in (None, "", "None")]


def rerun_note(run: br.Run) -> str:
    """The workloads and dates of the cells taken from a rerun, e.g. "Load SOFA and
    per-stay grid, 2026-12-17"."""
    order = list(br.WORKLOAD_LABELS)
    workloads = sorted({k[2] for k in run.replaced}, key=lambda w: order.index(w) if w in order else len(order))
    labels = [br.WORKLOAD_LABELS.get(w, w) for w in workloads]
    labels = [labels[0]] + [x[0].lower() + x[1:] for x in labels[1:]]
    days = sorted({r["finished"][:10] for k in run.replaced for r in run.cells[k].runs if r.get("finished")})
    when = (days[0] if len(days) == 1 else f"{days[0]} to {days[-1]}") if days else None
    return ", ".join(x for x in (" and ".join(labels), when) if x)


def machine_table(run: br.Run) -> str:
    lines = [
        r"\begin{table*}[!tp]",
        r"\centering\footnotesize",
        rf"\caption{{{br.caption_title(run.machine, 'Machine and software of the benchmark run')} "
        rf"({tex(br.machine_short(run.machine))}).}}",
        r"\label{tab:bench-machine}",
        r"\begin{tabular}{ll}",
        r"\toprule",
    ]
    lines += [f"{tex(k)} & {tex(v)} \\\\" for k, v in machine_rows(run)]
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}", ""]
    return "\n".join(lines)


def machine_pair_table(left: br.Run, right: br.Run, right_suffix: str = "_linux") -> str:
    """Put both machine tables side by side in one float with wrapping value columns.

    Use the rows and captions of `machine_table` and the labels tab:bench-machine and,
    with the default suffix, tab:bench-linux-machine.
    """
    def half(run: br.Run, label: str) -> list[str]:
        return [
            r"\begin{minipage}[t]{0.485\textwidth}",
            r"\centering\footnotesize",
            rf"\caption{{{br.caption_title(run.machine, 'Machine and software of the benchmark run')} "
            rf"({tex(br.machine_short(run.machine))}).}}",
            rf"\label{{{label}}}",
            r"\begin{tabular}{@{}l>{\raggedright\arraybackslash}p{0.49\linewidth}@{}}",
            r"\toprule",
            *[f"{tex(k)} & {tex(v)} \\\\" for k, v in machine_rows(run)],
            r"\bottomrule",
            r"\end{tabular}",
            r"\end{minipage}",
        ]
    sfx = right_suffix.replace("_", "-")
    lines = [r"\begin{table*}[!tp]", r"\centering"]
    lines += half(left, "tab:bench-machine")
    lines += [r"\hfill"]
    lines += half(right, f"tab:bench{sfx}-machine")
    lines += [r"\end{table*}", ""]
    return "\n".join(lines)


def summary_csv(run: br.Run, path: Path) -> None:
    fields = ["source", "tool", "workload", "setting", "variant", "n", "n_ok", "status",
              "wall_s_mean", "wall_s_sd", "wall_s_median", "wall_s_min", "wall_s_max",
              "peak_rss_gb_mean", "peak_rss_gb_sd", "peak_rss_gb_median", "peak_rss_gb_min",
              "peak_rss_gb_max", "lower_bound", "rows"]
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for key in sorted(run.cells, key=lambda k: tuple(str(x) for x in k)):
            c = run.cells[key]
            t, m = c.value("wall_s"), c.value("peak_rss_bytes")
            w.writerow([
                c.source, c.tool, c.workload, c.setting, c.variant or "", c.n, len(c.ok), c.status,
                *(("",) * 5 if t is None else (
                    _g(t.mean), _g(t.sd), f"{t.median:.4g}", f"{t.lo:.4g}", f"{t.hi:.4g}")),
                *(("",) * 5 if m is None else (
                    _g(m.mean, 1e9), _g(m.sd, 1e9), f"{m.median / 1e9:.4g}",
                    f"{m.lo / 1e9:.4g}", f"{m.hi / 1e9:.4g}")),
                int(c.status == "limit"), c.rows if c.rows is not None else "",
            ])


def parity_table(path: Path = PARITY_FILE) -> str | None:
    if not path.exists():
        return None
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    found = list(dict.fromkeys(r["source"] for r in rows))
    sources = ([s for s in PARITY_SOURCE_ORDER if s in found]
               + [s for s in found if s not in PARITY_SOURCE_ORDER])
    counts = Counter((r["source"], r["outcome"]) for r in rows)
    outcomes = [o for o in PARITY_OUTCOMES if any(counts[(s, o)] for s in sources)]
    lines = [
        r"\begin{table*}[!tp]",
        r"\centering\footnotesize",
        r"\caption{ricu vs pricu parity: concepts per dataset by outcome.}",
        r"\label{tab:parity}",
        r"\begin{tabular}{l" + "r" * len(outcomes) + "}",
        r"\toprule",
        "Dataset & " + " & ".join(PARITY_LABELS[o] for o in outcomes) + r" \\",
        r"\midrule",
    ]
    for s in sources:
        lines.append(tex(PARITY_SOURCE_LABELS.get(s, s)) + " & "
                     + " & ".join(str(counts[(s, o)]) for o in outcomes) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run", type=Path, nargs="+",
                        help="results/bench/<id>/<run> (default: the only one); with several runs of one "
                             "machine, the first repeat of each run is used")
    parser.add_argument("--suffix", default="",
                        help="appended to the benchmark output names and labels (e.g. _linux); "
                             "with a suffix only the benchmark tables are written")
    parser.add_argument("--rerun", type=Path, nargs="+",
                        help="a later run of the same machine whose cells replace those of --run")
    parser.add_argument("--linux", type=Path, nargs="+",
                        help="runs of the second machine: also write bench_machines.tex, both machine "
                             "tables side by side")
    parser.add_argument("--linux-rerun", type=Path, nargs="+",
                        help="a later run of the second machine whose cells replace those of --linux")
    parser.add_argument("--parity", type=Path, default=PARITY_FILE)
    parser.add_argument("--out-dir", type=Path, default=br.ROOT / "out")
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    path = br.find_run(args.run)
    if path is None:
        print("make_tables: no results in results/bench/, no benchmark tables")
    else:
        run = br.load_run(path, rerun=args.rerun)
        sfx = args.suffix
        for name, text in (("bench_time", bench_table(run, "wall_s")),
                           ("bench_memory", bench_table(run, "peak_rss_bytes")),
                           ("bench_machine", machine_table(run))):
            if sfx:  # distinct labels for a second machine's tables, e.g. tab:bench-linux-time
                text = text.replace(r"\label{tab:bench-", r"\label{tab:bench" + sfx.replace("_", "-") + "-")
            written.append(args.out_dir / f"{name}{sfx}.tex")
            written[-1].write_text(text)
        written.append(args.out_dir / f"bench_summary{sfx}.csv")
        summary_csv(run, written[-1])
        if args.linux and not sfx:
            linux = br.load_run(br.find_run(args.linux), rerun=args.linux_rerun)
            written.append(args.out_dir / "bench_machines.tex")
            written[-1].write_text(machine_pair_table(run, linux))
    if args.suffix:
        for p in written:
            print(f"wrote {p}")
        return
    parity = parity_table(args.parity)
    if parity is None:
        print(f"make_tables: no {args.parity.name}, no parity table")
    else:
        written.append(args.out_dir / "parity_summary.tex")
        written[-1].write_text(parity)
    written += supplement.write_all(args.out_dir)
    for p in written:
        print(f"wrote {p}")


if __name__ == "__main__":
    main()
