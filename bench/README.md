# bench

ricu vs pricu: wall time and peak memory per stage on the full datasets. For setup on a Linux server, see [RUNBOOK_linux.md](RUNBOOK_linux.md).

```bash
.venv/bin/python bench/run_bench.py --id <machine> --dry-run             # job list and what is done
.venv/bin/python bench/run_bench.py --id <machine> --sources mimic       # one source
.venv/bin/python bench/run_bench.py --id <machine> --run-name <name>    # resume that run
```

Use the Python environment of `env/requirements.txt`. Settings are in `config/bench.json`. Copy `config/bench_paths.example.json` to `config/bench_paths.local.json` and set `raw`, `pricu` and `ricu` to the parents of `<source>/` for the raw files, Parquet imports and fst imports. The benchmarked versions are `source_versions` in `config/bench.json`.

## Code from pricu

`make bench` fetches pricu v0.1.0 into `external/pricu`. The benchmark uses its `benchmarks/` (`measure.py`, `machine.py`, `workloads.json`) and the ricu patches of its comparison harness (`tests/comparison/r_scripts/`). The pricu stages run from `bench/pricu_stages.py`, a copy of pricu's `stages.py` with the grid limits off (`max_grid_span=None`). By default, pricu limits the time grid of a stay to 365 days for concepts that fill gaps, such as SOFA, and to 183 days in `extract_ts`. ricu has no such limit. A test checks that this is the only change from v0.1.0.

## Jobs

Each job measures a fresh process for one source, tool, workload, setting, variant and repeat.

| setting | threads | n_workers | tools |
|---|---|---|---|
| `default` | 8 | 1 | both |
| `single` | 1 | 1 | both |
| `pricu_w4` | 8 | 4 | pricu, for `load_leaf20` and `grid` (not eicu `grid`) |

pricu uses `POLARS_MAX_THREADS`. ricu uses `data.table::setDTthreads()`, `fst::threads_fst()` and `options(readr.num_threads)`, plus the usual thread variables.

| ricu variant | Workloads |
|---|---|
| `stock` | `import`, and one run per machine of `load`/`grid` at `default` (not used in the paper) |
| `patched` | `load`/`grid`. The harness's `source_overrides/<source>.R` applies the corrections in memory |

Stock ricu 0.6.3 cannot import SICdb, so all SICdb stages run patched (`ricu_import_patched`).

## What the stages run

| workload | pricu | ricu (`bench/r/`) |
|---|---|---|
| `import` | `import_src` | `import_src(force = TRUE)` |
| `load_*` | `load_concepts(concepts, interval, max_grid_span=None)` | `load_concepts(concepts, interval, merge_data = TRUE)` |
| `grid` | `extract_ts(concepts, clip=True, static=..., max_grid_span=None)` | `stay_windows` -> `expand` -> `merge` with `load_concepts`, static concepts restricted to the stays |

The concepts of each workload are in pricu's `benchmarks/workloads.json`.

## Measurement

- Wall time, CPU time and peak RSS come from `wait4` (`measure.py`), and include interpreter startup and package loading.
- Jobs run with `TZ=UTC`. Inputs are read once into the page cache before they are first used.
- Within a session, the tools swap order on each repeat.
- Limits are 12 h for `import`, 4 h for `load`, 8 h for `grid` and 180 GB of memory. Tables show a job that hit one as `> limit`.
- Reusing `--run-name` resumes a run and skips finished jobs.

## Output

`results/bench/<id>/<run-name>/<tool>_<source>.json` extends schema 1 of pricu's `benchmarks/run.py`. Each file records the runs, the machine, the settings, the software versions and hashes of the benchmark code. A folder can hold a second file per tool and source, `<tool>_<source>_sofa_grid.json`, for stages measured in another session. Each cell is in one file.

## Published runs

The paper uses `results/bench/m3ultra-256g/v0.1.0/` (three repeats) and `results/bench/epycmilan-62v-1t/v0.1.0-vm1` to `-vm3` (one run on each of three identical virtual machines). Each folder holds three sessions.

| Files | Stages | Measured |
|---|---|---|
| `ricu_<source>.json` | `import`, `load_hr`, `load_leaf20`, `stock` runs of `load_sofa` and `grid` | 2026-12-02 to 2026-12-10 |
| `<tool>_<source>_sofa_grid.json` | `load_sofa` and `grid`, both tools | 2026-12-17 |
| `pricu_<source>.json` | `import`, `load_hr`, `load_leaf20` | 2026-12-18 |

ricu 0.6.3 and its R environment are the same in all sessions. SOFA and grids ran in a session of their own, with pricu's grid limits off and ricu with all corrections. The first ricu session ran this runner under its earlier name, `run_campaign.py`. In ricu files, `pricu.commit` is the commit of the harness tree, not of a measured tool.
