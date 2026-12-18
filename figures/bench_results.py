"""Read results/bench/<id>/<run>/*.json into cells for plots and tables.

A cell groups repeats by source, tool, workload, setting and variant. See load_run
for combining run directories from identical machines.
"""

from __future__ import annotations

import json
import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bench import run_bench as rc

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "results" / "bench"
LIMIT_STATUSES = {"timeout", "killed_memory"}
TOOLS = ("ricu", "pricu")
WORKLOAD_LABELS = {
    "import": "Import",
    "load_hr": "Load Heart Rate",
    "load_leaf20": "Load 20 concepts",
    "load_sofa": "Load SOFA",
    "grid": "Per-stay grid",
}
SETTING_LABELS = {
    "default": "8 threads",
    "single": "1 thread",
    "pricu_w4": "8 threads, 4 workers",
}


def bench_config() -> dict[str, Any]:
    return json.loads((ROOT / "config" / "bench.json").read_text())


def machine_notes(machine_id: str | None) -> dict[str, str]:
    """Read machine overrides from config/machine_notes.json."""
    p = ROOT / "config" / "machine_notes.json"
    notes = json.loads(p.read_text()) if p.exists() else {}
    return notes.get(machine_id or "", {})


def caption_title(machine: dict, text: str) -> str:
    """Prefix *text* with the machine's setting if present."""
    setting = machine_notes(machine.get("id")).get("setting")
    return f"{setting}: {text[0].lower()}{text[1:]}" if setting else text


def headline_variant(tool: str, workload: str, source: str | None = None,
                     import_patched: frozenset[str] = frozenset()) -> str | None:
    """Use patched ricu for load/grid and imports listed under ``ricu_import_patched``.

    Other ricu imports use stock. See config/bench.json for exceptions such as sic.
    """
    if tool == "pricu":
        return None
    if workload == "import":
        return "patched" if source in import_patched else "stock"
    return "patched"


@dataclass
class Bound:
    """A value, or a lower bound when the job hit a limit."""

    median: float
    lo: float
    hi: float
    lower_bound: bool = False
    mean: float | None = None
    sd: float | None = None  # sample standard deviation, None for one run or a limit


@dataclass
class Cell:
    source: str
    tool: str
    workload: str
    setting: str
    variant: str | None
    runs: list[dict] = field(default_factory=list)

    @property
    def n(self) -> int:
        return len(self.runs)

    @property
    def ok(self) -> list[dict]:
        return [r for r in self.runs if r["status"] == "ok"]

    @property
    def n_limit(self) -> int:
        return sum(r["status"] in LIMIT_STATUSES for r in self.runs)

    @property
    def status(self) -> str:
        """``ok`` (all runs ok), ``limit`` (any run hit a limit), ``partial`` (some
        runs failed, the rest ok) or ``error`` (no run ok)."""
        if self.n_limit:
            return "limit"
        if len(self.ok) == self.n:
            return "ok"
        return "partial" if self.ok else "error"

    @property
    def noisy(self) -> bool:
        return any(r.get("noisy") for r in self.runs)

    @property
    def rows(self) -> int | None:
        rows = {r.get("rows") for r in self.ok}
        return rows.pop() if len(rows) == 1 else None

    def value(self, metric: str) -> Bound | None:
        """Summarize ok runs with mean, sample SD, median and range.

        For a limit cell, use the largest lower bound from stopped runs. A bound is
        the limit for the metric that stopped the job, or the value reached for the other metric.
        """
        if self.status == "limit":
            hits = [r for r in self.runs if r["status"] in LIMIT_STATUSES]
            if metric == "wall_s":
                vals = [
                    r["limit"]["timeout_s"] if r["status"] == "timeout" else r["wall_s"]
                    for r in hits
                ]
            else:
                vals = [
                    r["limit"]["mem_bytes"]
                    if r["status"] == "killed_memory"
                    else max(r.get("peak_rss_bytes") or 0, r.get("peak_rss_sampled_bytes") or 0)
                    for r in hits
                ]
            v = max(vals)
            return Bound(v, v, v, lower_bound=True, mean=v)
        vals = [r[metric] for r in self.ok if r.get(metric) is not None]
        if not vals:
            return None
        return Bound(
            statistics.median(vals),
            min(vals),
            max(vals),
            mean=statistics.fmean(vals),
            sd=statistics.stdev(vals) if len(vals) > 1 else None,
        )

    def limit_kind(self) -> str | None:
        """``timeout``, ``killed_memory`` or both (``timeout+killed_memory``)."""
        kinds = sorted({r["status"] for r in self.runs if r["status"] in LIMIT_STATUSES})
        return "+".join(kinds) if kinds else None


@dataclass
class Run:
    paths: list[Path]  # one or more run directories of the same machine
    files: dict[str, list[dict]]  # tool -> result files (one source each)
    cells: dict[tuple, Cell]
    machine: dict
    sources: list[str]  # with results, in config order
    planned_cells: set[tuple]  # cells the benchmark (config/bench.json) runs
    first_repeat_per_run: bool = False  # cells hold only the first repeat of each run directory
    n_measured: int = 0  # run records in the result files, before any selection
    import_patched: frozenset[str] = frozenset()  # sources whose ricu import runs patched

    def cell(self, source, tool, workload, setting, variant="headline") -> Cell | None:
        if variant == "headline":
            variant = headline_variant(tool, workload, source, self.import_patched)
        return self.cells.get((source, tool, workload, setting, variant))

    def planned(self, source, tool, workload, setting, variant="headline") -> bool:
        """Whether the benchmark (config/bench.json) runs this cell."""
        if variant == "headline":
            variant = headline_variant(tool, workload, source, self.import_patched)
        return (source, tool, workload, setting, variant) in self.planned_cells

    def result(self, tool: str) -> dict | None:
        """Any result file of *tool* (for the version and software records)."""
        return next(iter(self.files.get(tool, [])), None)

    def distinct(self, get) -> list:
        """The distinct values of *get(result file)* over all result files, in first-seen order."""
        seen: list = []
        for results in self.files.values():
            for res in results:
                v = get(res)
                if v is not None and v not in seen:
                    seen.append(v)
        return seen


def find_run(run: Path | list[Path] | None = None, base: Path = BENCH) -> list[Path] | None:
    """Use *run* or the sole run under results/bench/. Return None when none exist."""
    if run:
        return list(run) if isinstance(run, list) else [run]
    dirs = sorted({p.parent for p in base.glob("*/*/*.json")})
    if len(dirs) > 1:
        names = ", ".join(str(d.relative_to(base)) for d in dirs)
        raise SystemExit(f"several benchmark runs ({names}); choose one or more with --run")
    return dirs[:1] or None


def _hardware_key(machine: dict) -> tuple:
    hw = dict(machine.get("hardware") or {})
    if hw.get("ram_bytes"):  # identical virtual machines can report slightly different RAM
        hw["ram_bytes"] = round(hw["ram_bytes"] / 2**30)
    os_ = {k: v for k, v in (machine.get("os") or {}).items() if k != "kernel"}  # kernel updates allowed
    return (
        machine.get("id"),
        json.dumps(hw, sort_keys=True),
        json.dumps(os_, sort_keys=True),
    )


def first_repeats(runs: list[dict], name: str = "") -> list[dict]:
    """Keep the lowest ``repeat`` index in each cell, regardless of status.

    Each result file from bench/run_bench.py holds a single tool and source.
    """
    first: dict[tuple, dict] = {}
    for r in runs:
        if r.get("repeat") is None:
            raise SystemExit(f"{name}: a run without a repeat index")
        key = (r["source"], r["workload"], r["setting"], r.get("variant"))
        if key in first and first[key]["repeat"] == r["repeat"]:
            raise SystemExit(f"{name}: repeat {r['repeat']} of {'/'.join(map(str, key))} twice")
        if key not in first or r["repeat"] < first[key]["repeat"]:
            first[key] = r
    chosen = {id(r) for r in first.values()}
    return [r for r in runs if id(r) in chosen]


def load_run(
    path: Path | list[Path],
    cfg: dict[str, Any] | None = None,
    first_repeat_per_run: bool | None = None,
) -> Run:
    """Combine run directories from the same machine into cells.

    A directory holds one result file per tool and source, or several when the stages of a
    source were measured in separate sessions. Each cell comes from one file of a directory.

    *first_repeat_per_run* uses first_repeats on each directory. With None, select first
    repeats only when pooling directories. False keeps all repeats.
    """
    cfg = cfg or bench_config()
    paths = path if isinstance(path, list) else [path]
    if first_repeat_per_run is None:
        first_repeat_per_run = len(paths) > 1
    files: dict[str, list[dict]] = {}
    results: list[tuple[str, str, dict, list[dict]]] = []
    machines = []
    n_measured = 0
    measured_in: dict[tuple, Path] = {}  # (directory, cell) -> result file
    for p in sorted(q for d in paths for q in d.glob("*.json")):
        res = json.loads(p.read_text())
        if res.get("schema") != 1 or res.get("tool") not in TOOLS:
            raise SystemExit(f"{p.name}: not a schema-1 ricu/pricu result file")
        srcs = {r["source"] for r in res["runs"]}
        if len(srcs) > 1:
            raise SystemExit(f"{p.name}: more than one source")
        if not srcs:
            continue
        src = srcs.pop()
        if src not in cfg["sources"]:
            raise SystemExit(f"{p.name}: source {src} is not a benchmark source (demos are not reported)")
        for r in res["runs"]:
            key = (p.parent, src, res["tool"], r["workload"], r["setting"], r.get("variant"))
            if measured_in.setdefault(key, p) != p:
                raise SystemExit(f"{p.name} and {measured_in[key].name}: both measure "
                                 f"{'/'.join(str(k) for k in key[1:])}")
        files.setdefault(res["tool"], []).append(res)
        n_measured += len(res["runs"])
        runs = first_repeats(res["runs"], str(p)) if first_repeat_per_run else res["runs"]
        results.append((res["tool"], src, res, runs))
        machines.append(res["machine"])
    names = ", ".join(str(d) for d in paths)
    if not machines:
        raise SystemExit(f"no result files in {names}")
    if len({_hardware_key(m) for m in machines}) > 1:
        raise SystemExit(f"{names}: result files from different machines")

    cells: dict[tuple, Cell] = {}
    workloads: dict[str, dict] = {}
    for tool, src, res, runs in results:
        workloads.update(res["workloads"])
        for r in runs:
            key = (src, tool, r["workload"], r["setting"], r.get("variant"))
            cells.setdefault(key, Cell(*key)).runs.append(r)
    found = {src for _, src, _, _ in results}
    sources = [s for s in cfg["sources"] if s in found]
    planned = {
        (j.source, j.tool, j.workload, j.setting, j.variant)
        for j in rc.plan_jobs(cfg, workloads, sources)
    }
    return Run(paths, files, cells, machines[0], sources, planned, first_repeat_per_run, n_measured,
               frozenset(cfg.get("ricu_import_patched", [])))


# Machine record -----------------------------------------------------------------


def ram_label(n: float | None) -> str:
    """Memory size as people quote it: "256 GB", or "1 TB" from about 900 GiB up."""
    if n is None:
        return "?"
    gib = n / 2**30
    return f"{gib / 1024:.0f} TB" if gib >= 900 else f"{gib:.0f} GB"


def os_label(os_: dict) -> str:
    """E.g. "macOS 27.3" or "Ubuntu 24.04.5 LTS" (no repeated name)."""
    name, version = os_.get("name") or "", os_.get("version") or ""
    return version if name and version.startswith(name) else f"{name} {version}".strip()


def machine_short(machine: dict) -> str:
    """E.g. "Mac Studio, Apple M3 Ultra, 256 GB, macOS 27.3"."""
    hw, os_ = machine.get("hardware", {}), machine.get("os", {})
    model = re.sub(r"\s+\S*\d+,\d+$", "", hw.get("model") or "").strip()  # drop "Mac15,14"
    cpu = hw.get("cpu_model") or "unknown CPU"
    if (hw.get("sockets") or 1) > 1 and hw.get("sockets") != hw.get("physical_cores"):  # a VM: one vCPU per socket
        cpu = f"{hw['sockets']} x {cpu}"
    parts = [model, cpu, ram_label(hw.get("ram_bytes")), os_label(os_)]
    return ", ".join(p for p in parts if p)
