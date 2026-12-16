# bench

ricu vs pricu: wall time and peak memory per stage on the full datasets.

```bash
python bench/run_bench.py --id m3ultra-256g --dry-run             # job list and what is done
python bench/run_bench.py --id m3ultra-256g --sources mimic       # one source
python bench/run_bench.py --id m3ultra-256g --run-name 2026-11-26 # resume that run
```

Setup on a new Linux machine: [RUNBOOK_linux.md](RUNBOOK_linux.md).

The runner needs psutil for the memory cap. The benchmark is defined in `config/bench.json`.
Paths go in `config/bench_paths.local.json` (copy `config/bench_paths.example.json`). There,
`raw`, `pricu` and `ricu` of a source are parent directories that hold `<source>/` with the
raw files, the pricu Parquet import and the ricu fst import. The benchmark checks that the R
environment has ricu 0.6.3.

## Code from pricu

The measurement code and the workload definitions come from pricu's `benchmarks/`
(`measure.py`, `machine.py`, `stages.py`, `workloads.json`). The ricu patches come from
pricu's `tests/comparison/r_scripts/`. `pricu_benchmarks` and
`ricu_r_scripts` in the paths file point at them. The example paths assume a pricu checkout
at `external/pricu`.

## Jobs

One job is one measured process: source x tool x workload x setting x variant x repeat.

| setting | threads | n_workers | tools |
|---|---|---|---|
| `default` | 8 | 1 | both |
| `single` | 1 | 1 | both |
| `pricu_w4` | 8 | 4 | pricu, for `load_leaf20` and `grid` (not eicu `grid`) |

Threads are `POLARS_MAX_THREADS` for pricu. For ricu, the stage script calls
`data.table::setDTthreads()`, `fst::threads_fst()` and sets `options(readr.num_threads)`.
The process also gets `R_DATATABLE_NUM_THREADS`, `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`
and `VROOM_THREADS`. The script reports the data.table, fst and readr threads before and
after the work. These are the configured caps, not a count of threads a call used.

Repeats: 3 for every job of both tools, ricu imports included, except the stock ricu
sensitivity runs of `load`/`grid` (one repeat).

ricu variants:
- `patched` (primary, `load`/`grid`): the stage script runs under the harness wrapper
  `source_overrides/<source>.R`. The wrapper applies the in-memory ricu patches that
  the comparison used. The stage script checks that the patches are active and reports them.
- `stock`: the stage script alone. It runs once per `load`/`grid` workload at the `default`
  setting (sensitivity row), and for every `import`.
- SICdb (`sic`) is the exception. CRAN ricu 0.6.3 cannot import it: its table configuration
  does not match the raw column names, and the `rawdata` column of `data_float_h` breaks the
  import. So there is no stock row, and the ricu `import` runs `patched` too
  (`ricu_import_patched` in `config/bench.json`). The wrapper `source_overrides/sic.R`
  applies `sic_cfg`, `sic_dict` and `sic_import` (configuration, dictionary, import). For
  loading it also applies `sic_win`, `sic_origin` and `sic_dur` (stay windows, time origin,
  durations) and the generic patches `merge_ranges`, `fill_gaps`, `urine24` and
  `qsofa_empty`. They come from `ricu_patches.R`, `ricu_patch_sic.R` and
  `ricu_patch_sic_windows.R`. The installed ricu package is not modified.

An `ok` run becomes `error` if the reported threads differ from the job (for pricu, the
Polars pool size), if the reported patches do not match the variant, or if an import's
output cannot be counted. A ricu import also fails this check if it lacks a table that has
raw files. The timing is kept and the reason goes to `detail.check_failed`.

## What the R stages run

The same calls as the comparison harness, for the workloads of `workloads.json`:

| workload | pricu (`stages.py`) | ricu (`bench/r/`) |
|---|---|---|
| `import` | `import_src` | `import_src(force = TRUE)` |
| `load_*` | `load_concepts(concepts, interval)` | `load_concepts(concepts, interval, merge_data = TRUE)` |
| `grid` | `extract_ts(concepts, clip=True, static=...)` | `stay_windows` -> `expand` -> `merge(grid, load_concepts(..., merge_data = TRUE), all.x = TRUE)`, static concepts restricted to the stays (as `mv_dyn`/`mv_sta` in `generate_grid_reference.R`) |

pricu loads the dynamic concepts for the cohort stays only. ricu loads them for all stays and
then joins them onto the grid. Both return the grid, so `grid` times the whole pipeline. The
comparison, not the benchmark, checks that the values agree.

Each `load` and `grid` stage reports `rows` and `cols`. `grid` also reports `static_rows`
and `static_cols` when the workload has static concepts. These show whether both tools did
the same work. For `import`, tables, rows and columns are counted after the run, outside the
measurement. pricu's are read from Parquet footers, ricu's from fst metadata
(`bench/r/probe.R count`).

## Measurement

- Each job is a fresh process under pricu's `measure.py`. It records wall time, user and
  system CPU and peak RSS from `wait4`, and on macOS also the peak footprint. R is started as
  the environment's `Rscript --vanilla` by absolute path, not through `conda run`.
- Interpreter start, package load and attach are inside the measurement. The stages also
  report `import_pkg_s`, `attach_s` and `work_s`. Wall time and peak memory are end-to-end
  numbers. For patched ricu they include the wrapper (sourcing the patch files, checking
  them, writing a small provenance file).
- ricu is loaded with `RICU_SRC_LOAD=""`, so it attaches only the benchmarked source (inside
  `attach_s`), as pricu does.
- Every job, and the benchmark itself, runs with `TZ=UTC`. ricu builds the MIMIC-IV
  patient-level time origin in the local time zone, so R must not depend on the machine's
  setting. The result files record it as `settings.tz`.
- Each invocation reads the inputs once before the first job that uses them, so the page
  cache is warm. The raw files are read once per source, each prepared import once per
  source and tool. `--no-warm` skips this.
- A *cell* is one source, workload, setting and variant. Within a cell the tools alternate,
  and which one goes first flips with each repeat.
- Imports run in `<scratch>/jobs/<job>/`. The raw files are linked there, for ricu as real
  directories with file links, so nothing is written next to the raw data. `TMPDIR` points
  there too, and the directory is deleted after the job. `load`/`grid` read the existing
  imports.

## Limits and resuming

- Per job: 12 h for `import`, 4 h for `load`, 8 h for `grid`, and 180 GB summed RSS of the
  process tree (sampled every 0.5 s). A job over a limit is recorded with status `timeout` or
  `killed_memory` and its limit. Tables show it as `> limit`.
- A job killed from outside (status `killed`, e.g. by a watchdog) runs once more right away.
  The earlier record moves to `retried_runs`. `error` is final unless `--retry-errors`, which
  reruns errors of earlier sessions.
- Free disk is checked before each job: 30 GB, before an import 60 GB, 130 GB for aumc. A job
  without enough space is skipped and the benchmark exits with status 3. Rerun the same
  `--run-name` later.
- Jobs already in the result files are skipped, so rerunning the same `--run-name` resumes.
  The benchmark refuses to add to a run if the versions of pricu, the R packages, the harness
  or the benchmark code differ, or if the limits or the page-cache policy differ.
  Only one invocation can write a run at a time (a lock file under `<scratch>/locks/`).
- `lane_lock` in the paths file names a lock directory shared with other heavy jobs on the
  machine, such as comparison runs. When it is set, each job takes the lock (`mkdir`,
  retried every 20 s) and writes its pid to `owner`. It removes the lock only if `owner`
  still names it.

## Output

`results/bench/<id>/<run-name>/<tool>_<source>.json`, schema 1 of pricu's
`benchmarks/run.py` with these additions:

- `tool`, and per run `setting`, `variant` and `finished`.
- `sessions`: one per invocation, with the machine load at start and end.
- `code`: hashes of the runner, the R stage scripts and pricu's benchmark files, and the git
  state of this repository.
- ricu only: `deps` (R and package versions, BLAS), `r` (also OpenMP support and the default
  thread counts of data.table, fst and readr) and `harness` (hashes of the patch files and
  wrappers).
- `summary`: pricu's `compare.summarize`, per variant.

The stderr of each job goes to `<scratch>/logs/<id>/<run-name>/`, not into the repository.
Demo sources run only with `--smoke`, which writes to `<scratch>/smoke/` instead of
`results/`.
