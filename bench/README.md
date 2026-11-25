# bench

ricu vs pricu: wall time and peak memory per stage on the full datasets.

```bash
python bench/run_campaign.py --id m3ultra-256g --dry-run             # job list and what is done
python bench/run_campaign.py --id m3ultra-256g --sources mimic       # one source
python bench/run_campaign.py --id m3ultra-256g --run-name 2026-11-26 # resume that run
```

Run it with a Python that has psutil (the memory cap needs it). Paths are in
`config/bench_paths.local.json` (copy `config/bench_paths.example.json`); the campaign
definition is `config/bench.json`.

## Code from pricu

The measurement code and the workload definitions come from pricu's `benchmarks/`
(`measure.py`, `machine.py`, `stages.py`, `workloads.json`), the ricu patches from pricu's
`tests/comparison/r_scripts/`. Both will come from the git submodule `external/pricu` at the
pinned tag. Until pricu is tagged, `pricu_benchmarks` and `ricu_r_scripts` in the paths file
point at a pricu checkout with `benchmarks/` (PR #80 of pricu-internal) and at the release
tree.

## Jobs

One job is one measured process: source x tool x workload x setting x variant x repeat.

| setting | threads | n_workers | tools |
|---|---|---|---|
| `default` | 8 | 1 | both |
| `single` | 1 | 1 | both |
| `pricu_w4` | 8 | 4 | pricu; `load_leaf20` and `grid`, not eicu `grid` |

Threads are `POLARS_MAX_THREADS` for pricu. For ricu, the stage script calls
`data.table::setDTthreads()`, `fst::threads_fst()` and sets `options(readr.num_threads)`;
the process also gets `R_DATATABLE_NUM_THREADS`, `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`
and `VROOM_THREADS`. The script reports the data.table, fst and readr threads before and
after the work; a run where they differ from the job gets `threads_ok: false`.

Repeats: 3 for every pricu job and for ricu `load`/`grid`; 1 for a ricu import.

ricu variants:
- `patched` (primary, `load`/`grid`): the stage script runs under the harness wrapper
  `source_overrides/<source>.R`, which applies the in-memory ricu patches the validation
  used. The stage script checks the patches are live and reports them.
- `stock`: the stage script alone. Once per `load`/`grid` workload at the `default` setting
  (sensitivity row), and always for `import`.

A run whose reported patches do not match its variant gets status `error`.

## What the R stages run

The same calls as the comparison harness, for the workloads of `workloads.json`:

| workload | pricu (`stages.py`) | ricu (`bench/r/`) |
|---|---|---|
| `import` | `import_src` | `import_src(force = TRUE)` |
| `load_*` | `load_concepts(concepts, interval)` | `load_concepts(concepts, interval, merge_data = TRUE)` |
| `grid` | `extract_ts(concepts, clip=True, static=...)` | `stay_windows` -> `expand` -> `merge(grid, load_concepts(..., merge_data = TRUE), all.x = TRUE)`; static concepts restricted to the stays (as `mv_dyn`/`mv_sta` in `generate_grid_reference.R`) |

pricu loads the dynamic concepts for the cohort stays only; ricu loads them for all stays and
then joins them onto the grid. Both give the grid as the result.

Each stage reports `rows` and `cols` (for `grid` also `static_rows`, `static_cols`) to check
that both tools did the same work. For `import`, tables, rows and columns are counted after
the run, outside the measurement, from Parquet footers (pricu) and fst metadata (ricu,
`bench/r/probe.R count`).

## Measurement

- Each job is a fresh process under pricu's `measure.py`: wall time, user and system CPU, peak
  RSS from `wait4`, on macOS also the peak footprint. R is started as the environment's
  `Rscript --vanilla` by absolute path, not through `conda run`.
- Interpreter start, package load and attach are inside the measurement. The stages also
  report `import_pkg_s`, `attach_s` and `work_s`.
- ricu is loaded with `RICU_SRC_LOAD=""`, so it attaches only the benchmarked source (inside
  `attach_s`), as pricu does.
- Inputs are read once before the first job of a source and tool in a session (warm page
  cache). `--no-warm` skips this.
- Imports run in `<scratch>/jobs/<job>/`: the raw files are linked there (ricu: real
  directories with file links, so nothing is written next to the raw data), `TMPDIR` points
  there, and the directory is deleted after the job. `load`/`grid` read the existing imports.

## Limits and resuming

- Per job: 12 h for `import`, 4 h for `load`, 8 h for `grid`; 180 GB summed RSS of the process
  tree (sampled every 0.5 s). A job over a limit is recorded with status `timeout` or
  `killed_memory` and its limit; tables show it as `> limit`.
- A job killed from outside (status `killed`, e.g. by a watchdog) runs once more; the earlier
  record moves to `retried_runs`. `error` is final unless `--retry-errors`.
- Free disk is checked before each job (30 GB; before an import 60 GB, 130 GB for aumc). A job
  without enough space is skipped and the campaign exits with status 3; rerun the same
  `--run-name` later.
- Jobs already in the result files are skipped, so rerunning the same `--run-name` resumes.
  The campaign refuses to add to a run whose pricu, R package, harness or benchmark code
  versions differ.
- With `lane_lock` set, each job takes that lock directory (`mkdir`, retried every 20 s) and
  writes its pid to `owner`; it removes the lock only if `owner` still names it.

## Output

`results/bench/<id>/<run-name>/<tool>_<source>.json`, schema 1 of pricu's
`benchmarks/run.py` with these additions: `tool`; per run `setting`, `variant`, `threads_ok`
and `finished`; `sessions` (one per invocation, with the load at start and end); `code`
(hashes of the R stage scripts and of pricu's benchmark files, git state of this repo). ricu
files carry `deps` (R and package versions, BLAS), `r` (also OpenMP support and the default
thread counts of data.table, fst and readr) and `harness` (hashes of the patch files and
wrappers). `summary` is pricu's `compare.summarize` per variant.

stderr of each job goes to `<scratch>/logs/<id>/<run-name>/`, not into the repository.
Demo sources run only with `--smoke`, which writes to `<scratch>/smoke/` instead of
`results/`.
