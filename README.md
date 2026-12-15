# pricu-paper

Benchmark, comparison, figures and tables of the pricu Application Note. The pricu package itself lives in
[ratschlab/pricu](https://github.com/ratschlab/pricu). This repository holds what the paper adds on top of it.

## Contents

| Folder | What |
|---|---|
| `env/` | Pinned Python requirements and the R environment (R 4.3.3, CRAN ricu 0.6.3) |
| `config/` | Benchmark and distribution settings, and example path files (real paths go in git-ignored `*.local.json`) |
| `bench/` | Benchmark runner and the R stage scripts, see [bench/README.md](bench/README.md) and the [Linux runbook](bench/RUNBOOK_linux.md) |
| `figures/`, `tables/` | Scripts for the figures and the LaTeX tables, from `results/` and the curated `tables/*.csv` |
| `results/` | Benchmark timings, binned distribution aggregates, the comparison outcome matrix, concept coverage, test coverage |
| `out/` | The figures (PDF) and tables (`.tex`) used in the manuscript |
| `tests/` | Tests on synthetic data, and a privacy check of every file in `results/` |

## Setup

```bash
uv venv .venv --python 3.11
uv pip install --python .venv/bin/python -r env/requirements.txt pricu==0.1.0   # or -e /path/to/pricu
conda env create -f env/r-environment.yml       # R side, for the comparison and the benchmark
```

The R environment also needs CRAN ricu 0.6.3, which is not on conda-forge. The
[runbook](bench/RUNBOOK_linux.md#r-environment-and-ricu-063) shows how to install it. The comparison and the
benchmark also use the test harness and benchmark code of a pricu checkout at the release tag. The example paths
assume it at `external/pricu`.

## Running it

On the open demo datasets (MIMIC-III, MIMIC-IV and eICU demos, no account needed):

```bash
make demo                   # download and import the demos, aggregates, figures, tables, checks
make comparison SET=demo    # pricu's comparison with ricu 0.6.3 on the demos (needs the R environment)
```

On the full databases (credentialed access): put the paths of the raw files, the imports and the R environment in
`config/paths.local.json` and `config/bench_paths.local.json` (see the `*.example.json` files), then

```bash
make bench BENCH_ID=your-machine-name    # benchmark campaign. RUN_NAME=<name> resumes, SOURCES=... limits it
make aggregates SET=full                 # distribution aggregates (SOURCES=mimic for one source at a time)
make comparison SET=full SOURCES=mimic   # ricu comparison, repeat for each source
make parity JUNIT=/path/to/comparison/runs/full TAG=full   # the directory printed as "runs ->"
make figures tables                      # figures and tables from results/
make check                               # tests and the privacy check
```

The benchmark runs on the full databases only. The full comparison needs about 70 GB of memory on eICU-CRD, so
run it one source at a time and not during a benchmark.

## How the numbers are made

- **Benchmark:** same machine and raw files for both tools, each with its own import. Every stage (import, concept
  loading, per-stay grid) runs in a fresh process. Wall time and peak memory are measured per stage, with three
  repeats per job. Both tools use 8 threads and 1 thread, and pricu also runs with 4 worker processes. ricu is CRAN
  0.6.3 with the corrections of pricu's comparison harness. Its import is stock. Stock ricu load and grid run once
  at 8 threads as a sensitivity check. A job that hits its time or memory limit is reported as a lower bound.
- **Comparison:** `make comparison` runs pricu's own comparison suite against ricu 0.6.3. `make parity` turns the
  test results into `results/parity/parity_matrix.csv` (one outcome per concept, source and test) and
  `make provenance` records which run it came from. Logs and test reports stay out of `results/`.
  The release results come from a full validation cycle (`make parity JUNIT=<cycle dir> ADDED=<list>`): the
  matrix holds the 121 concepts of ricu (per-stay column from the lane over all time-dependent concepts), with
  MIMIC-IV 3.1 as its own source `miiv@3.1`. The added concepts, compared with their R definitions added to ricu,
  are in `parity_matrix_added.csv`.

## Data and privacy

No patient data are in this repository. `results/` holds timings, test outcomes, binned aggregates, concept and
code coverage, and provenance records.
Histograms count one value per ICU stay. No published cell holds 1 to 9 stays, and counts are rounded to 10.
Density curves are left blank where fewer than 10 stays lie nearby.
`figures/safe_hist.py` is the only writer of aggregate files and enforces this. `make check` re-checks the
aggregate files and scans every file in `results/` for local paths.
Access to the full databases needs the providers' approval. The demos are open.
