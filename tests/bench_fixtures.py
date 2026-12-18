"""Synthetic results in the schema used by bench/run_bench.py."""

from __future__ import annotations

import json
from pathlib import Path

from bench import run_bench as rc
from figures import bench_results as br

WORKLOADS = {
    "import": {"stage": "import"},
    "load_hr": {"stage": "load", "concepts": ["hr"], "interval_h": 1},
    "load_leaf20": {"stage": "load", "concepts": ["hr", "map"], "interval_h": 1},
    "load_sofa": {"stage": "load", "concepts": ["sofa"], "interval_h": 1},
    "grid": {"stage": "grid", "concepts": ["hr", "sofa"], "static": ["age"], "interval_h": 1},
}
MACHINE = {
    "id": "test-machine",
    "hardware": {
        "model": "Mac Studio Mac15,14", "cpu_model": "Apple M3 Ultra", "sockets": 1,
        "physical_cores": 32,
        "core_types": [{"name": "Performance", "cores": 24}, {"name": "Efficiency", "cores": 8}],
        "logical_cpus": 32, "smt": False, "max_mhz": None, "l3_cache_bytes": None,
        "numa_nodes": 1, "ram_bytes": 256 * 2**30, "firmware": "1.0",
    },
    "os": {"name": "macOS", "version": "27.3", "build": "26C5035r", "kernel": "27.3.0",
           "arch": "arm64"},
    "storage": {"data": {"fs_type": "apfs", "network": False, "device_model": "SSD X",
                         "ssd": True, "total_bytes": 4e12, "free_bytes": 3e11}},
    "load": {"start": {"loadavg": [1.0, 1.0, 1.0], "busy_cpus": 0.5, "usable_cpus": 32,
                       "mem_used_bytes": 2e10, "mem_available_bytes": 2.5e11,
                       "swap_used_bytes": 0}},
    "noisy": False,
}
BASE_S = {"import": 600.0, "load_hr": 2.0, "load_leaf20": 10.0, "load_sofa": 20.0, "grid": 40.0}
LIMITS = {"timeout_s": {"import": 43200, "load": 14400, "grid": 28800}, "mem_bytes": 180e9}


def make_run(root: Path, sources: list[str], special: dict | None = None,
             drop: set | None = None, repeats: int | None = None) -> Path:
    """Write <tool>_<source>.json under *root* for the requested *sources*.

    *special* assigns statuses by (source, tool, workload, setting, variant, repeat).
    *drop* omits records with those job keys. *repeats* caps the repeats (one VM of a pooled run: 1).
    """
    special, drop = special or {}, drop or set()
    cfg = br.bench_config()
    root.mkdir(parents=True, exist_ok=True)
    for tool in ("pricu", "ricu"):
        for src in sources:
            runs = []
            for j in rc.plan_jobs(cfg, WORKLOADS, [src], tools=[tool]):
                key = (j.source, j.tool, j.workload, j.setting, j.variant, j.repeat)
                if key in drop or (repeats is not None and j.repeat >= repeats):
                    continue
                factor = (8.0 if tool == "ricu" else 1.0) * (2.0 if j.threads == 1 else 1.0)
                wall = BASE_S[j.workload] * factor * (1 + 0.05 * j.repeat)
                status = special.get(key, "ok")
                timeout = LIMITS["timeout_s"][j.stage]
                if status == "timeout":
                    wall = timeout
                runs.append({
                    "source": src, "source_version": "1", "tool": tool, "stage": j.stage,
                    "workload": j.workload, "setting": j.setting, "variant": j.variant,
                    "threads": j.threads, "n_workers": j.n_workers, "repeat": j.repeat,
                    "status": status, "exit_code": 0 if status == "ok" else -9,
                    "wall_s": wall, "user_s": wall, "sys_s": 1.0,
                    "peak_rss_bytes": (190e9 if status == "killed_memory"
                                       else 4e9 * factor * (1 + 0.01 * j.repeat)),
                    "peak_footprint_bytes": None,
                    "limit": {"timeout_s": timeout, "mem_bytes": LIMITS["mem_bytes"]},
                    "rows": 1000 if status == "ok" else None, "cols": 3,
                    "detail": {}, "noisy": False,
                })
            res = {
                "schema": 1, "tool": tool, "created": "2026-01-01T00:00:00Z",
                "pricu": {"version": "0.1.0", "commit": "abc", "dirty": False},
                "deps": ({"python": "3.11", "polars": "2.1.0", "pyarrow": "24.0.0"}
                         if tool == "pricu" else
                         {"r": "4.3.3", "ricu": "0.6.3", "data.table": "1.17.8", "fst": "0.9.8",
                          "blas": "libopenblas"}),
                "machine": MACHINE, "workloads": WORKLOADS,
                "settings": {"page_cache": "warm"}, "runs": runs, "retried_runs": [],
                "summary": [],
            }
            if tool == "ricu":
                res["r"] = {"openmp": {"datatable": True, "fst": True}}
            (root / f"{tool}_{src}.json").write_text(json.dumps(res))
    return root
