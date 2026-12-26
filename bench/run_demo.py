"""Run the pricu side of the benchmark once on the open demos, to check the setup.

    python -m bench.run_demo        (part of ``make demo``, after figures.get_demos)

It needs no R and no paths file. Times go to scratch/smoke/, never to results/: the demos are too
small to compare the tools. The ricu side needs the R environment and config/bench_paths.local.json.
"""

from __future__ import annotations

import json
import sys

from bench import run_bench as rb
from figures import settings

SCRATCH = rb.ROOT / "scratch"


def demo_config(cfg: dict) -> dict:
    """The benchmark's config with disk limits that suit the demos."""
    return cfg | {"limits": cfg["limits"] | {"disk_floor_gb": 2, "import_min_free_gb": {"default": 2}}}


def demo_paths(sources: list[str]) -> dict:
    """Paths file of the demos: pricu downloads and imports into one folder per source."""
    from pricu.data.paths import data_dir

    dirs = {s: str(settings.data_dir(s) or data_dir()) for s in sources}
    return {
        "python": sys.executable,
        "rscript": None,
        "pricu_benchmarks": "external/pricu/benchmarks",
        "ricu_r_scripts": "external/pricu/tests/comparison/r_scripts",
        "scratch": str(SCRATCH),
        "sources": {s: {"raw": d, "pricu": d} for s, d in dirs.items()},
    }


def main() -> int:
    sources = settings.load()["sets"]["demo"]
    SCRATCH.mkdir(exist_ok=True)
    config, paths = SCRATCH / "bench_demo.json", SCRATCH / "bench_demo_paths.json"
    config.write_text(json.dumps(demo_config(json.loads(rb.CONFIG.read_text())), indent=1) + "\n")
    paths.write_text(json.dumps(demo_paths(sources), indent=1) + "\n")
    return rb.main(["--id", "demo", "--smoke", "--tools", "pricu", "--max-repeats", "1",
                    "--config", str(config), "--paths", str(paths), "--sources", *sources])


if __name__ == "__main__":
    sys.exit(main())
