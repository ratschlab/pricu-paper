# pricu-paper

Benchmark, comparison, figures and tables of the pricu Application Note. The pricu package itself lives in
[ratschlab/pricu](https://github.com/ratschlab/pricu); this repository holds what the paper adds on top of it.

## Contents

| Folder | What |
|---|---|
| `env/` | Pinned Python requirements and the R environment (R 4.3.3, CRAN ricu 0.6.3) |
| `config/` | Benchmark and distribution settings; example path files (real paths go in git-ignored `*.local.json`) |
| `bench/` | Benchmark runner and the R stage scripts; [bench/README.md](bench/README.md), [Linux runbook](bench/RUNBOOK_linux.md) |
| `figures/`, `tables/` | Scripts for the figures and the LaTeX tables; they read `results/` only, never data |
| `results/` | Benchmark timings, binned distribution aggregates, the comparison outcome matrix, concept coverage, test coverage |
| `out/` | The figures (PDF) and tables (`.tex`) used in the manuscript |
| `tests/` | Tests on synthetic data, and a privacy check of every file in `results/` |

## Setup

```bash
uv venv .venv --python 3.11 && uv pip install -r env/requirements.txt   # Python side
conda env create -f env/r-environment.yml                                # R side, for the comparison and the benchmark
```

The comment at the top of `env/requirements.txt` says how pricu itself is installed.

## Running it

On the open demo datasets (MIMIC-III, MIMIC-IV and eICU demos, no account needed):

```bash
make demo                   # download and import the demos, aggregates, figures, tables, checks
make comparison SET=demo    # pricu's comparison with ricu 0.6.3 on the demos (needs the R environment)
```

On the full databases (credentialed access): put the paths of the raw files, the imports and the R environment in
`config/paths.local.json` and `config/bench_paths.local.json` (see the `*.example.json` files), then

```bash
make bench BENCH_ID=<machine>         # benchmark campaign; RUN_NAME=<name> resumes, SOURCES=... limits it
make aggregates SET=full              # distribution aggregates (SOURCES=mimic for one source at a time)
make comparison SET=full SOURCES=mimic && make parity    # ricu comparison, one source at a time
make figures tables                   # figures and tables from results/
make check                            # tests and the privacy check
```

The demos are not benchmarked; they are too small to say anything about speed. The full comparison needs a lot of
memory on eICU-CRD (about 70 GB), so run it one source at a time and not during a benchmark.

## How the numbers are made

- **Benchmark:** same machine and raw files for both tools, each with its own import. Every stage (import, concept
  loading, per-stay grid) runs in a fresh process; wall time and peak memory are measured per stage, three repeats
  per job. Both tools use 8 threads and 1 thread; pricu also runs with 4 worker processes. ricu is CRAN 0.6.3 with
  the corrections of pricu's comparison harness; its import is stock. A job that hits its time or memory limit is
  reported as such, never dropped.
- **Comparison:** `make comparison` runs pricu's own comparison suite against ricu 0.6.3; `make parity` turns the
  test results into `results/parity/parity_matrix.csv` (one outcome per concept, source and test) and
  `make provenance` records which run it came from. Logs and test reports stay out of `results/`.

## Data and privacy

No patient data are in this repository: `results/` holds timings, test outcomes and binned aggregates only.
Histograms count one value per ICU stay, and no published cell holds 1 to 9 stays; counts are rounded to 10.
Density curves are left blank where fewer than 10 stays lie nearby.
`figures/safe_hist.py` is the only writer of aggregate files and enforces this, and `make check` re-checks every
committed file. Access to the full databases needs the providers' approval; the demos are open.
