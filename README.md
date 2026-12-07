# pricu-paper

Code for the benchmark campaign, the distribution aggregates, the figures and the tables. pricu is not tagged yet:
the committed aggregates and figures come from the release tree, and the final benchmark numbers will come from the
tagged version (see Status).

## Purpose
Everything needed to reproduce the benchmark, figures and tables of the pricu Application Note that does not belong
in the pricu package itself:

- the ricu-vs-pricu head-to-head (import time, concept loading time, per-stay grid extraction time, peak memory per
  stage) on MIMIC-III, MIMIC-IV 2.2, eICU, HiRID and AmsterdamUMCdb (full datasets only);
- the paper figures (distributions of SOFA, heart rate and creatinine across datasets; benchmark; parity matrix);
- the paper tables.

It pins one pricu version. The Python side of the benchmark and the measuring code come from pricu's own
`benchmarks/` folder, so the measurement code exists once. Only the R stage scripts live here.
The repository is archived on Zenodo with the manuscript.

## Layout
```
env/                   pinned Python requirements; r-environment.yml (R 4.3.3 and packages from conda-forge; CRAN
                       ricu 0.6.3 on top, as in pricu's setup_ricu_env.sh)
config/                bench.json (sources, workloads, settings, repeats, limits); distributions.json (concepts,
                       partitions, KDE, small-cell threshold); paths.example.json, bench_paths.example.json (real
                       paths stay in the git-ignored *.local.json)
bench/
  run_campaign.py      job list, one job at a time, resume, time and memory limits; measures both tools with
                       pricu's measure.py (see bench/README.md)
  RUNBOOK_linux.md     step-by-step runbook for the campaign on a Linux server
  r/                   bench_import.R, bench_load.R, bench_grid.R (thin; same workloads.json as the Python side)
figures/
  safe_hist.py         only writer of aggregate files; enforces the small-cell rule
  get_demos.py         downloads and imports the open demos with pricu
  make_aggregates.py   needs imported data; writes results/aggregates/ through safe_hist
  make_parity.py       validation JUnit XML -> results/parity/parity_matrix.csv (outcomes only), parity_tests.csv
  parity_provenance.py JUnit set -> results/parity/provenance.json (lanes, counts, times, hashes)
  run_comparison.py    runs pricu's comparison suite against ricu 0.6.3 -> the JUnit XML for make_parity
  bench_results.py     reads one benchmark run for the plot and table scripts
  plot_*.py            read results/ only, never data: distributions, bench, parity
tables/make_tables.py  benchmark time/memory, machine record and parity tables (LaTeX)
tables/make_coverage.py
                       pricu concept dictionary -> results/coverage/ (configuration only, no data);
                       checks datasets.csv against the configured download URLs
tables/supplement.py   concept coverage, dataset and residual tables (LaTeX)
tables/make_comparison_tables.py
                       concept-test and per-stay tables of the ricu comparison (LaTeX), from results/parity/
tables/comparison_notes.csv
                       reasons behind the "no source data" pairs of the concept-test table (curated prose)
tables/datasets.csv    dataset versions, DOIs, access and licence (curated, checked against the public pages)
tables/residuals.csv   public residuals of the ricu comparison (curated; aggregate sizes only)
results/
  bench/<machine-id>/<run-name>/<tool>_<source>.json
                       m3ultra-256g/final: the paper's main run (both tools, all five sources, three
                       repeats per job; all 347 jobs ok)
                       epycmilan-62v-1t/prerelease-full-r1, -r2, -r3: the Linux server, three complete
                       campaigns on three identical virtual machines (327 jobs each, all ok); the
                       *_linux tables and figures use the first repeat of each job in each run
                       (n = 3 per cell, one per machine)
  aggregates/<set>/<source>_hist.csv, <source>_kde.csv    set = full | demo
  parity/parity_matrix.csv              final comparison: tag release105, with the no-source-data lanes rerun as release106 (JUnit set "final106")
  parity/parity_tests.csv               the same JUnit set: test counts per source, suite, test and outcome
  parity/provenance.json                that run: tags, pricu commits, ricu and R versions, lanes with counts and times,
                                        sha256 of both files
  coverage/concept_coverage.csv, coverage_summary.csv, provenance.json
                       concepts x datasets from the concept dictionary of the pricu tree
out/                   figure PDFs and table .tex of the archived version
tests/                 safe_hist on synthetic data; small-cell scan of results/; campaign and plots on fixtures
Makefile               demo | bench | aggregates | comparison | parity | coverage | figures | tables | supplement | check
scratch/               git-ignored; default work directory of make comparison when no scratch is configured
```
Planned: the git submodule `external/pricu/` at the pinned tag (for `benchmarks/`, the ricu harness scripts and the
comparison suite); until the tag exists, `config/bench_paths.local.json` points at a pricu checkout.

## Two ways to run it
- **Demo path (anyone):** `make demo` downloads the three open demos (MIMIC-III, MIMIC-IV and eICU), imports them
  with pricu, writes the demo aggregates, draws the figures, writes the tables from whatever is in `results/`, and
  runs the checks. The demos are not benchmarked: they are too small to say anything about speed.
  `make comparison SET=demo` then reruns pricu's comparison with ricu on the three demos (it needs the R
  environment; see [The ricu comparison](#the-ricu-comparison)).
- **Full path (credentialed data):** point `config/paths.local.json` at the pricu imports and
  `config/bench_paths.local.json` at the raw files, both imports and the R environment, then
  `make bench BENCH_ID=<machine label>` (`RUN_NAME=<name>` resumes a run, `SOURCES=...` limits it),
  `make aggregates SET=full` (or `SOURCES=mimic`, one source at a time), `make figures`, `make tables`.
  `make comparison SET=full` (or `SOURCES=mimic`, one source at a time) reruns the comparison with ricu.
  The committed `results/` are from this path. To run the campaign on another machine (Linux), follow
  [bench/RUNBOOK_linux.md](bench/RUNBOOK_linux.md): setup, data preparation, run, checks and what to hand back.

Python environment: `env/requirements.txt` (psutil for the campaign's memory cap). Until pricu is on PyPI, a pricu release tree is put on the path (see the
comments in that file). `make check` runs the tests, including the small-cell scan of `results/`.

## The ricu comparison
`make comparison` runs the comparison suite of the pricu tree (`tests/comparison/`) against CRAN ricu 0.6.3 with the
harness's in-memory corrections, the reference of the paper. `make parity` turns its JUnit XML into
`results/parity/parity_matrix.csv` (one outcome per concept, source and test) and `parity_tests.csv` (test counts
per source, test and outcome). The matrix's `load_rows` (`identical` or `differ`: whether both tables of a concept
test hold exactly the same keys) comes from the harness's console report in the log next to each `ext` file; only
that flag is kept, no row counts. `make tables` writes the supplement's concept-test and per-stay tables from these two
files (`out/comparison_concept.tex`, `out/comparison_stay.tex`); the reasons behind "no source data" come from
`tables/comparison_notes.csv`. `make provenance` records the run behind the matrix in
`results/parity/provenance.json`: per lane the tag, test counts by outcome, start and duration, and the hashes of
both files; tags, pricu commits and the R and ricu versions are curated in that record and kept when it is rebuilt.

```bash
make comparison SET=demo                             # the three open demos (after make demo)
make comparison SET=full SOURCES=mimic               # credentialed data, one source at a time
make comparison SET=demo COMPARISON_ARGS=--dry-run   # checks and test collection only, no lane runs
make comparison SET=demo PARITY=1                    # then make parity on that run
```

Per source it runs two lanes, one after the other, each in its own pytest process: `ext` (every concept) and
`grid` (the per-stay grid of every concept that is not static; the list comes from the tree's concept
dictionary). `SUITES="ext grid other"` adds the core and id-table tests, which the matrix does not use. Before the
first lane it checks the following and stops with a message if one fails: the pricu tree has the suite, the Python
imports pricu from that tree, conda runs R 4.3.3 with ricu 0.6.3 and arrow in the environment the harness will
use, and every source has raw files.

| What | Where it comes from (the first that is set) |
|---|---|
| pricu tree | `PRICU=<tree>`; the tree that holds `ricu_r_scripts` of `config/bench_paths.local.json`; `external/pricu` (the submodule) |
| Python | `$(PYTHON)`, with `<tree>/src` first on `PYTHONPATH` |
| R environment | `PRICU_RICU_ENV`; the conda environment of `rscript` in the paths file (that conda installation goes first on `PATH`); `pricu-cran063` |
| raw files of a source | `sources.<source>.raw` of the paths file; `pricu_data` of `config/paths.local.json` (where `make demo` puts the demos); pricu's default data directory. Each must hold `<source>/` |
| work directory | `comparison` of the paths file; `<scratch>/comparison`; `scratch/comparison` in this repository |

So the demo path needs no paths file: after `make demo`, with the R environment `pricu-cran063` and the submodule
checked out, `make comparison SET=demo` finds everything (until the tag, add `PRICU=<pricu tree>`). The full
datasets use the benchmark's paths file as it is.

What it writes, under the work directory:
- `runs/<RUN_NAME>/<source>_<suite>_patched_<RUN_NAME>.xml`, a `.log` per lane, and `lanes.log` (versions, start,
  end and outcome counts per lane). `RUN_NAME` defaults to the set (`demo` or `full`) and is the `TAG` of
  `make parity`. Files of other sources stay, so a run can be built one source at a time. The matrix covers the
  sources of one run directory: for the paper's matrix, run both sets under one `RUN_NAME`, then
  `make parity JUNIT=<work>/runs/<RUN_NAME> TAG=<RUN_NAME>` (or add `PARITY=1` to the last call).
- `cache/`: both tools' imports and ricu's results, reused by later runs (the harness regenerates ricu's results when
  its scripts or the concept dictionary change). It grows to the size of both imports of every source; delete it
  to start over.
- `data/<source>/`: links to the raw files, without import outputs, so that both tools import from the raw files.

The JUnit XML and the logs stay out of `results/`: they are test logs with local paths, and only the outcome matrix
is a result (with the test counts and the provenance record derived from it). The suite runs with the flags from pricu's comparison README that keep row values out of failure
reports (`--assert=plain --tb=short --show-capture=no`; never `-l` or `-s`), and a second pass removes any line that
looks like a frame preview from the logs and the XML. More pytest arguments go after `--` in `COMPARISON_ARGS`
(e.g. `COMPARISON_ARGS='-- -k "not sofa"'`); arguments that would undo those flags are refused. Every lane runs in
UTC, as pricu does. `PRICU_N_WORKERS` (concept-level threads, default 1) and the harness's R timeouts
(`PRICU_R_TIMEOUT`, `PRICU_GRID_R_TIMEOUT`; generous defaults here) are taken from the environment. With
`lane_lock` in the paths file, each lane holds that lock, so no lane runs during a benchmark job. The exit status is
1 if a lane has a failed test, skipped every test or wrote no JUnit file.

The full comparison takes long and needs a lot of memory on the large sources, eICU most of all (pricu's
`tests/comparison/README.md`): run it one source at a time, and not while the benchmark runs.

## Method in short
- Same machine and raw files; each tool imports with its own importer (ricu to fst, pricu to Parquet).
- One fresh process per stage (import, load, grid); import is measured separately.
- Wall time and peak resident memory per stage process; mean ± SD over repeats (median and min–max in `bench_summary.csv`).
- Full datasets only; the demos are not benchmarked (the campaign runs them only with `--smoke`, as a functional
  test that writes nothing to `results/`).
- Threads: 8 vs 8 (headline) and 1 vs 1 for both tools (Polars; data.table, fst and readr on the R side), each with
  `n_workers=1`; plus a pricu-only row with 8 threads and `n_workers=4`. Stated with every number.
- Repeats: 3 per job, ricu imports included, so every cell has a standard deviation.
- ricu 0.6.3 from CRAN with the in-memory corrections of the pricu comparison harness (validated reference); import
  always stock. The campaign also times stock ricu load/grid once (in the result files, not in the paper).
- A job that exceeds its time or memory limit is reported as such (`> limit`), never left out.

## Figures and tables
| File | Where | Shows |
|---|---|---|
| `out/bench_compact.pdf` | main figure, benchmark (compact, proposed) | speedup and memory ratio ricu/pricu per workload, one bar per machine (median over datasets, dots = datasets, whiskers = quartiles); both tools 8 threads, one worker |
| `out/bench_main.pdf` | main figure, benchmark panel | import, `load_sofa`, grid at 8 threads: wall time and peak RSS, ricu vs pricu per dataset |
| `out/bench_detail.pdf` | supplement | all workloads; 8 and 1 threads; pricu 8 threads + 4 workers |
| `out/parity_matrix.pdf` | supplement | concepts x datasets, concept loading and per-stay grid, from the validation JUnit XML |
| `out/bench_time.tex`, `bench_memory.tex` | supplement | mean ± SD per dataset x workload x setting, ratios |
| `out/bench_machine.tex` | supplement | full machine and software record |
| `out/bench_*_linux.*` | supplement | the same for the Linux server: the first repeat of each of the three runs (n = 3) |
| `out/parity_summary.tex` | main text or supplement | parity outcomes per dataset |
| `out/comparison_concept.tex` | supplement (`tab:concept`) | concept test per dataset: compared, passed, not compared (with the reasons for "no source data") |
| `out/comparison_stay.tex` | supplement (`tab:stay`) | per-stay test per dataset: tests passed, failed and skipped |
| `out/concept_coverage.tex` | supplement (long table) | every concept: category, unit, recursive, OMOP id and match, datasets with a mapping |
| `out/concept_coverage_summary.tex` | supplement | concepts per category and per dataset |
| `out/datasets.tex` | supplement | dataset versions, DOIs, access and licence |
| `out/residuals.tex` | supplement (long table) | remaining differences to the ricu reference, by category, with size and status |

Every benchmark figure and table states the machine (short form). A job that hit its time or memory limit is
drawn as an open marker with an arrow at the value it reached and printed as `> value`; ratios are then bounds.
Whiskers are ± one SD; n is stated. The tables need `booktabs`;
the long tables also `longtable`. Generated table text (captions, residual wording) is a scaffold for the
author to rewrite; open values print as `\PENDING{...}`.

The concept tables come from the configuration alone: `make coverage PRICU=/path/to/pricu` (default
`external/pricu`) rewrites `results/coverage/`, then `make supplement` (or `make tables`) writes the LaTeX.
`tables/datasets.csv` and `tables/residuals.csv` are edited by hand; `make coverage` fails if a configured
download URL names another version than `datasets.csv`.

## Data and privacy
- No patient data in this repository. `results/` holds timings, row counts, statuses and binned aggregates only.
- Histograms count one value per ICU stay. No published cell has 1–9 stays: each histogram uses the finest of a few
  fixed partitions (config) in which every cell has 0 or at least 10 stays. Counts are rounded to 10; totals under 10
  are left blank. `figures/safe_hist.py` enforces this and `tests/` re-checks every committed file.
- The curve over the bars is a Gaussian KDE of the per-stay values, with a fixed bandwidth per concept (one bin width
  of the finest partition), on a fixed grid, written without a count. Grid points with fewer than 10 stays within three
  bandwidths are left blank and densities are rounded to 4 decimals. This hides isolated stays in the tails but is not
  a formal guarantee.
- Access to the full datasets needs the providers' approval (PhysioNet credentialed access, AmsterdamUMCdb); the
  demos are open (ODbL).

## Status
- [x] pricu `benchmarks/` merged
- [ ] pricu tagged (then `external/pricu/` as a submodule)
- [x] R stage scripts and campaign runner; functional smoke test on a demo
- [x] calibration run on full MIMIC-III, both tools (demos not benchmarked)
- [x] aggregates and distribution figures, demos and all five full datasets (release tree, before the tag)
- [x] `make demo` end to end
- [x] `make comparison SET=demo` end to end on the release tree: the demo rows of the rebuilt parity matrix equal
  the committed ones
- [ ] `make comparison SET=full` from this repository (the committed matrix comes from the release validation runs)
- [x] pre-tag rehearsal of the campaign on the other four full datasets (261 jobs ok, none over a limit; not committed)
- [ ] full campaign on the tagged pricu version
- [x] benchmark and parity figures and tables (tested on synthetic results; previews from the calibration run)
- [ ] figures and tables handed to the manuscript
