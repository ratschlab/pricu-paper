# bench

ricu vs pricu: wall time and peak memory per stage on the full datasets.

```bash
.venv/bin/python bench/run_bench.py --id m3ultra-256g --dry-run             # job list and what is done
.venv/bin/python bench/run_bench.py --id m3ultra-256g --sources mimic       # one source
.venv/bin/python bench/run_bench.py --id m3ultra-256g --run-name <name>       # resume that run
```

The runner imports pricu, so use the Python environment of `env/requirements.txt`.

For Linux setup, see [RUNBOOK_linux.md](RUNBOOK_linux.md).

The runner uses psutil for the memory cap and checks for ricu 0.6.3. Settings are in `config/bench.json`. Copy `config/bench_paths.example.json` to `config/bench_paths.local.json`. Set `raw`, `pricu` and `ricu` to the parents of `<source>/` for the raw files, Parquet imports and fst imports. Raw files and Parquet imports sit in pricu's version folders `<source>/v<version>/`. The benchmarked versions are `source_versions` in `config/bench.json`: pricu gets `<source>@<version>`, and ricu imports a flat copy of the version folder.

## Code from pricu

- `pricu_benchmarks` points to `benchmarks/`, which supplies `measure.py`, `machine.py` and `workloads.json`.
- The stages run from `bench/pricu_stages.py`, a copy of pricu's `stages.py` with pricu's grid limits off (`max_grid_span=None`). pricu limits the time grid of a stay to 365 days for concepts that fill gaps, such as SOFA, and to 183 days in `extract_ts`. ricu has no such limit, so with the limits on, pricu returns fewer rows for very long stays. A test checks that this is the only change from v0.1.0.
- `ricu_r_scripts` points to the harness patches in `tests/comparison/r_scripts/`.

`make bench` fetches pricu v0.1.0 into `external/pricu`, where the example paths point.

## Jobs

A job measures a fresh process for a source, tool, workload, setting, variant and repeat.

| setting | threads | n_workers | tools |
|---|---|---|---|
| `default` | 8 | 1 | both |
| `single` | 1 | 1 | both |
| `pricu_w4` | 8 | 4 | pricu, for `load_leaf20` and `grid` (not eicu `grid`) |

- pricu uses `POLARS_MAX_THREADS`.
- ricu uses `data.table::setDTthreads()`, `fst::threads_fst()` and `options(readr.num_threads)`. It also gets `R_DATATABLE_NUM_THREADS`, `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS` and `VROOM_THREADS`. The stage reports the configured thread caps before and after the work.

Repeat settings are in `config/bench.json`.

| ricu variant | Workloads |
|---|---|
| `patched` | Main `load`/`grid` runs. The harness wrapper `source_overrides/<source>.R` applies the comparison patches in memory. |
| `stock` | `import` and the `default` sensitivity runs for `load`/`grid`. |
| SICdb (`sic`) | All stages use `patched`. `ricu_import_patched` in `config/bench.json` selects the patched `import`. |

Stock ricu 0.6.3 cannot import SICdb. Its table configuration uses different raw column names, and `rawdata` in `data_float_h` breaks the import. `source_overrides/sic.R` applies `sic_cfg`, `sic_dict` and `sic_import`. Loading also uses `sic_win`, `sic_origin`, `sic_dur`, `merge_ranges`, `fill_gaps`, `urine24` and `qsofa_empty`. The patch files are `ricu_patches.R`, `ricu_patch_sic.R` and `ricu_patch_sic_windows.R`.

The runner checks the Polars pool size, the R thread caps and the reported patches against the job settings. It checks that imports can be counted and that ricu wrote the tables with raw files. Failed checks change `ok` to `error`, keep the timing and record the reason in `detail.check_failed`.

## What the R stages run

The same calls as the comparison harness, for the workloads of `workloads.json`:

| workload | pricu (`stages.py`) | ricu (`bench/r/`) |
|---|---|---|
| `import` | `import_src` | `import_src(force = TRUE)` |
| `load_*` | `load_concepts(concepts, interval, max_grid_span=None)` | `load_concepts(concepts, interval, merge_data = TRUE)` |
| `grid` | `extract_ts(concepts, clip=True, static=..., max_grid_span=None)` | `stay_windows` -> `expand` -> `merge(grid, load_concepts(..., merge_data = TRUE), all.x = TRUE)`, static concepts restricted to the stays (as `mv_dyn`/`mv_sta` in `generate_grid_reference.R`) |

pricu loads dynamic concepts for the cohort stays. ricu loads them for all stays, then joins them onto the grid. The benchmark times the full `grid` stage. The comparison checks the values.

`load` and `grid` report `rows` and `cols`. `grid` also reports `static_rows` and `static_cols` for static concepts. After `import`, the runner counts tables, rows and columns outside the measurement using Parquet footers or fst metadata (`bench/r/probe.R count`).

## Measurement

- `measure.py` records wall time, user and system CPU and peak RSS from `wait4`. On macOS it also records peak footprint. R runs via the absolute path to `Rscript --vanilla`. The benchmark does not use `conda run`.
- Wall time and peak memory include interpreter startup, package loading, source attachment and the patched ricu wrapper. The stages also report `import_pkg_s`, `attach_s` and `work_s`. `RICU_SRC_LOAD=""` limits ricu attachment to the benchmarked source during `attach_s`.
- The benchmark and its jobs use `TZ=UTC`, recorded as `settings.tz`.
- Each invocation warms the page cache before the first use of each input. Raw files are warmed per source and prepared imports per source and tool. `--no-warm` skips this.
- A *cell* groups a source, workload, setting and variant. Within a session, the tools swap order on each repeat.
- Imports use file links and `TMPDIR` under `<scratch>/jobs/<job>/`. ricu uses real directories with file links. The runner deletes the job directory afterwards. `load`/`grid` use the prepared imports.

## Limits and resuming

- Time limits are 12 h for `import`, 4 h for `load` and 8 h for `grid`. The memory cap is 180 GB of summed process-tree RSS, sampled every 0.5 s. The runner records `timeout` or `killed_memory` and the limit. Tables show `> limit`.
- The runner retries `killed` jobs immediately and moves the earlier record to `retried_runs`. Use `--retry-errors` to retry `error` records from earlier sessions.
- Free space is checked before each job. The minimum is 30 GB, rising to 60 GB for imports and 130 GB for aumc imports. A skipped job gives exit status 3. Free space and resume with the same `--run-name`.
- Reuse `--run-name` to skip finished jobs. Resume requires the same pricu, R packages, harness, benchmark code, hardware, limits and page-cache policy. A lock under `<scratch>/locks/` gives the run a single writer.
- Set `lane_lock` in the paths file to share a lock with other heavy jobs, including the comparison. Jobs retry `mkdir` every 20 s, write their PID to `owner` and release the lock only if they still own it.

## Output

`results/bench/<id>/<run-name>/<tool>_<source>.json` extends schema 1 of pricu's `benchmarks/run.py`.

- `tool` for the file and `setting`, `variant` and `finished` for each run.
- `sessions` records machine load at the start and end of each invocation.
- `code` records this repository's git state and hashes the runner, R stages and pricu benchmark files.
- For ricu, `deps` records R and package versions and BLAS. `r` also records OpenMP support and default data.table, fst and readr threads. `harness` hashes the patches and wrappers.
- `summary` uses pricu's `compare.summarize` per variant.
- A run directory can hold a second file per tool and source, such as `<tool>_<source>_sofa_grid.json` for the SOFA and grid stages measured in a separate session. Each file records its own `code` and `sessions`, and each cell is in one file.

Job stderr goes to `<scratch>/logs/<id>/<run-name>/`. Use `--smoke` for demos. Smoke results go to `<scratch>/smoke/` outside `results/`. ricu 0.6.3 has no MIMIC-IV demo, so its side of a smoke test runs on `mimic_demo` and `eicu_demo`.

## Published runs

The paper uses `results/bench/m3ultra-256g/v0.1.0/` (three repeats) and `results/bench/epycmilan-62v-1t/v0.1.0-vm1` to `-vm3` (one run on each of three identical virtual machines). Each folder holds three sessions.

| Files | Stages | Measured |
|---|---|---|
| `ricu_<source>.json` | `import`, `load_hr`, `load_leaf20`, `stock` runs of `load_sofa` and `grid` | 2026-12-02 to 2026-12-10 |
| `<tool>_<source>_sofa_grid.json` | `load_sofa` and `grid`, both tools | 2026-12-17 |
| `pricu_<source>.json` | `import`, `load_hr`, `load_leaf20` | 2026-12-18 |

ricu 0.6.3 and its R environment are the same in all sessions. SOFA and grids ran in a session of their own, with pricu's grid limits off and ricu with all corrections. The first ricu session ran this runner under its earlier name, `run_campaign.py`. In ricu files, `pricu.commit` is the commit of the harness tree, not of a measured tool.
