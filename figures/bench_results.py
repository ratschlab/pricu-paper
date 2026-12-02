"""Read one benchmark run (results/bench/<id>/<run>/*.json) into cells for plots and tables.

A cell is one source x tool x workload x setting x variant; its runs are the repeats.
Reads result files only, never data.
"""

from __future__ import annotations

import json
import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bench import run_campaign as rc

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "results" / "bench"
LIMIT_STATUSES = {"timeout", "killed_memory"}
TOOLS = ("ricu", "pricu")
WORKLOAD_LABELS = {
    "import": "Import",
    "load_hr": "Load hr",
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


def headline_variant(tool: str, workload: str) -> str | None:
    """ricu import is always stock; ricu load/grid are reported patched."""
    if tool == "pricu":
        return None
    return "stock" if workload == "import" else "patched"


@dataclass
class Bound:
    """A value, or a lower bound when the job hit a limit."""

    median: float
    lo: float
    hi: float
    lower_bound: bool = False
    mean: float | None = None
    sd: float | None = None  # sample standard deviation; None for one run or a limit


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
        """Mean, sample SD, median and min-max over the ok runs; for a limit cell, a lower bound.

        A job stopped at its time limit ran at least that long and used at least the
        peak memory seen until then. A job stopped at the memory limit (summed RSS of
        the process tree) needed more than the limit and ran at least as long as it
        did before the kill.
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
    path: Path
    files: dict[str, dict]  # tool -> {source -> result json}
    cells: dict[tuple, Cell]
    machine: dict
    sources: list[str]  # with results, in config order
    planned_cells: set[tuple]  # cells the campaign (config/bench.json) runs

    def cell(self, source, tool, workload, setting, variant="headline") -> Cell | None:
        if variant == "headline":
            variant = headline_variant(tool, workload)
        return self.cells.get((source, tool, workload, setting, variant))

    def planned(self, source, tool, workload, setting, variant="headline") -> bool:
        """Whether the campaign (config/bench.json) runs this cell."""
        if variant == "headline":
            variant = headline_variant(tool, workload)
        return (source, tool, workload, setting, variant) in self.planned_cells

    def result(self, tool: str) -> dict | None:
        """Any result file of *tool* (for the version and software records)."""
        by_src = self.files.get(tool, {})
        return next(iter(by_src.values()), None)


def find_run(run: Path | None = None, base: Path = BENCH) -> Path | None:
    """The run directory: *run*, else the only one under results/bench/, else None."""
    if run is not None:
        return run
    dirs = sorted({p.parent for p in base.glob("*/*/*.json")})
    if len(dirs) > 1:
        names = ", ".join(str(d.relative_to(base)) for d in dirs)
        raise SystemExit(f"several benchmark runs ({names}); choose one with --run")
    return dirs[0] if dirs else None


def _hardware_key(machine: dict) -> tuple:
    return (
        machine.get("id"),
        json.dumps(machine.get("hardware"), sort_keys=True),
        json.dumps(machine.get("os"), sort_keys=True),
    )


def load_run(path: Path, cfg: dict[str, Any] | None = None) -> Run:
    cfg = cfg or bench_config()
    files: dict[str, dict] = {}
    machines = []
    for p in sorted(path.glob("*.json")):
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
        files.setdefault(res["tool"], {})[src] = res
        machines.append(res["machine"])
    if not machines:
        raise SystemExit(f"no result files in {path}")
    if len({_hardware_key(m) for m in machines}) > 1:
        raise SystemExit(f"{path}: result files from different machines")

    cells: dict[tuple, Cell] = {}
    workloads: dict[str, dict] = {}
    for tool, by_src in files.items():
        for src, res in by_src.items():
            workloads.update(res["workloads"])
            for r in res["runs"]:
                key = (src, tool, r["workload"], r["setting"], r.get("variant"))
                cells.setdefault(key, Cell(*key)).runs.append(r)
    sources = [s for s in cfg["sources"] if any(s in by for by in files.values())]
    planned = {
        (j.source, j.tool, j.workload, j.setting, j.variant)
        for j in rc.plan_jobs(cfg, workloads, sources)
    }
    return Run(path, files, cells, machines[0], sources, planned)


# Machine record -----------------------------------------------------------------


def _gb(n: float | None) -> str:
    return "?" if n is None else f"{n / 2**30:.0f} GB"


def machine_short(machine: dict) -> str:
    """E.g. "Mac Studio, Apple M3 Ultra, 256 GB, macOS 27.3"."""
    hw, os_ = machine.get("hardware", {}), machine.get("os", {})
    model = re.sub(r"\s+\S*\d+,\d+$", "", hw.get("model") or "").strip()  # drop "Mac15,14"
    cpu = hw.get("cpu_model") or "unknown CPU"
    if (hw.get("sockets") or 1) > 1:
        cpu = f"{hw['sockets']} x {cpu}"
    parts = [model, cpu, _gb(hw.get("ram_bytes")), f"{os_.get('name', '')} {os_.get('version', '')}".strip()]
    return ", ".join(p for p in parts if p)
