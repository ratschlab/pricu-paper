# pricu-paper

Draft skeleton (2026-11-24). No code yet; the layout and method below are proposals, still open for decisions.

## Purpose
Everything needed to reproduce the benchmark, figures and tables of the pricu Application Note that does not belong
in the pricu package itself:

- the ricu-vs-pricu head-to-head (import time, concept loading time, per-stay grid extraction time, peak memory per
  stage) on MIMIC-III, MIMIC-IV 2.2, eICU, HiRID, AmsterdamUMCdb and the three open demos;
- the paper figures (distributions of SOFA, heart rate and creatinine across datasets; benchmark; parity matrix);
- the paper tables.

It pins one pricu version. The Python side of the benchmark and the measuring code come from pricu's own
`benchmarks/` folder, so the measurement code exists once. Only the R stage scripts live here.
The repository is archived on Zenodo with the manuscript.

## Planned layout
```
external/pricu/        git submodule at the pinned pricu tag (benchmarks/, tests/comparison/r_scripts/)
env/                   pinned Python requirements; R env = pricu's setup_ricu_env.sh (R 4.3.3, CRAN ricu 0.6.3)
config/                sources and limits; distributions.json (concepts, partitions, KDE, small-cell threshold);
                       paths.example.json (real paths stay in a git-ignored paths.local.json)
bench/
  run_campaign.py      job list, one job at a time, resume, limits; measures both tools with pricu's measure.py
  r/                   bench_import.R, bench_load.R, bench_grid.R (thin; same workloads.json as the Python side)
  guard.sh             timeout and memory cap for one job
figures/
  safe_hist.py         only writer of aggregate files; enforces the small-cell rule
  make_aggregates.py   needs imported data; writes results/aggregates/ through safe_hist
  make_parity.py       validation JUnit XML -> results/parity/parity_matrix.csv (outcomes only)
  bench_results.py     reads one benchmark run for the plot and table scripts
  plot_*.py            read results/ only, never data: distributions, bench, parity
tables/make_tables.py  benchmark time/memory, machine record and parity tables (LaTeX)
results/
  bench/<machine-id>/<run-name>/<tool>_<source>.json
                       committed so far (pre-release, pricu untagged; the paper numbers come from the run on
                       the tag): m3ultra-256g/calib-mimic (MIMIC-III calibration), m3ultra-256g/prerelease-full
                       (rehearsal on miiv, eicu, hirid, aumc; all 261 jobs ok)
  aggregates/<set>/<source>_hist.csv, <source>_kde.csv    set = full | demo
  parity/parity_matrix.csv
  provenance.json
out/                   figure PDFs and table .tex of the archived version
tests/                 safe_hist on synthetic data; small-cell scan of results/; JSON schema
Makefile               demo | bench | aggregates | parity | figures | tables | check
```

## Two ways to run it
- **Demo path (anyone):** `make demo` downloads the three open demos, imports them with both tools, runs every
  workload and draws all figures from the demo results.
- **Full path (credentialed data):** point `config/paths.local.json` at the raw files and the pricu imports, then
  `make bench`, `make aggregates SET=full` (or `SOURCES=mimic`, one source at a time), `make figures`,
  `make tables`. The committed `results/` are from this path.

Python environment: `env/requirements.txt`. Until pricu is on PyPI, a pricu release tree is put on the path (see the
comments in that file). `make check` runs the tests, including the small-cell scan of `results/`.

## Method in short
- Same machine and raw files; each tool imports with its own importer (ricu to fst, pricu to Parquet).
- One fresh process per stage (import, load, grid); import is measured separately.
- Wall time and peak resident memory per stage process; median and min–max over repeats.
- Threads: 1 and 8 for both tools (Polars; data.table and fst on the R side), stated with every number.
- ricu 0.6.3 from CRAN with the in-memory corrections of the pricu comparison harness (validated reference); stock
  ricu as a sensitivity row; import always stock.
- A job that exceeds its time or memory limit is reported as such (`> limit`), never left out.

## Figures and tables
| File | Where | Shows |
|---|---|---|
| `out/bench_main.pdf` | main figure, benchmark panel | import, `load_sofa`, grid at 8 threads: wall time and peak RSS, ricu vs pricu per dataset |
| `out/bench_detail.pdf` | supplement | all workloads; 8 and 1 threads; pricu 8 threads + 4 workers |
| `out/parity_matrix.pdf` | supplement | concepts x datasets, concept loading and per-stay grid, from the validation JUnit XML |
| `out/bench_time.tex`, `bench_memory.tex` | supplement | median (min–max) per dataset x workload x setting, ratios, stock ricu |
| `out/bench_machine.tex` | supplement | full machine and software record |
| `out/parity_summary.tex` | main text or supplement | parity outcomes per dataset |

Every benchmark figure and table states the machine (short form). A job that hit its time or memory limit is
drawn as an open marker with an arrow at the value it reached and printed as `> value`; ratios are then bounds.
Whiskers are min–max; n is stated, and n = 1 (ricu import) has no whisker. The tables need `booktabs`.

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
- [ ] pricu `benchmarks/` merged and tagged
- [ ] skeleton + R stage scripts, end-to-end on demos
- [ ] calibration run (demos + one full source)
- [x] aggregates and distribution figures (run on the demos; full sources pending)
- [ ] full campaign on the tagged pricu version
- [x] benchmark and parity figures and tables (tested on synthetic results; previews from the calibration run)
- [ ] figures and tables handed to the manuscript
