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
| `results/` | Benchmark timings, binned distribution aggregates, the comparison outcomes, concept coverage, test coverage |
| `out/` | The figures (PDF) and tables (`.tex`) used in the manuscript |
| `tests/` | Tests on synthetic data |

## Setup

```bash
uv venv .venv --python 3.11
uv pip install --python .venv/bin/python -r env/requirements.txt pricu==0.1.0   # or -e /path/to/pricu
conda env create -f env/r-environment.yml       # R side, for the comparison and the benchmark
```

The R environment also needs CRAN ricu 0.6.3, which is not on conda-forge. The
[runbook](bench/RUNBOOK_linux.md#r-environment-and-ricu-063) shows how to install it. The comparison and the
benchmark also use the test harness and benchmark code of a pricu checkout at the release tag. The example paths
expect it at `external/pricu`.

## Data

This repository contains no data. Where the data come from depends on the dataset.

**Demo datasets.** `make demo` downloads the open demos of MIMIC-III, MIMIC-IV and eICU-CRD from PhysioNet and
imports them with pricu. No account is needed. They are stored in pricu's data directory. That is
`PRICU_DATA_PATH` if set, otherwise `~/.local/share/pricu` on Linux or `~/Library/Application Support/pricu` on
macOS. To use another directory, set `pricu_data` in `config/paths.local.json` (copy
`config/paths.example.json`). A second run skips what is already there.

**Full databases.** This repository never downloads them. MIMIC-III, MIMIC-IV, eICU-CRD, HiRID and SICdb require
credentialed access on PhysioNet. AmsterdamUMCdb requires a request to its provider. Once you have access, download
the raw files (`pricu download <source>`) and import them (`pricu.import_src("<source>")`), as described in the
[pricu data guide](https://github.com/ratschlab/pricu/blob/main/docs/data.md). pricu keeps each source in
`<data dir>/<source>/v<version>/`, with the raw files and the imported tables side by side.

**Where each step reads from.** The distribution aggregates read pricu's imports from `pricu_data` in
`config/paths.local.json`. The benchmark and the comparison read the paths in `config/bench_paths.local.json`.
Each source has three entries there: `raw` (the raw files), `pricu` (pricu's imports) and `ricu` (ricu's
imports). The benchmark writes its temporary imports and logs to `scratch`. Both local path files are ignored by
git, so paths on your machine are never committed.

## Running it

On the open demo datasets (MIMIC-III, MIMIC-IV and eICU demos, no account needed):

```bash
make demo                   # download and import the demos, aggregates, figures, tables, checks
make comparison SET=demo    # pricu's comparison with ricu 0.6.3 on the demos (needs the R environment)
```

On the full databases (credentialed access), first put the paths of the raw files, the imports and the R
environment in `config/paths.local.json` and `config/bench_paths.local.json` (see the `*.example.json` files).
Then:

```bash
make bench BENCH_ID=your-machine-name    # benchmark run. RUN_NAME=<name> resumes, SOURCES=... limits it
make aggregates SET=full                 # distribution aggregates (SOURCES=mimic for one source at a time)
make comparison SET=full SOURCES=mimic   # ricu comparison, repeat for each source
make parity JUNIT=/path/to/comparison/runs/full TAG=full   # the directory printed as "runs ->"
make figures tables                      # figures and tables from results/
make check                               # tests and the privacy check
```

The published benchmark ran on the full databases. On the demo datasets the benchmark runs only as a smoke test (`--smoke`), which checks the setup and writes nothing to `results/`. The full comparison needs about 70 GB of memory on eICU-CRD.

## How the numbers are made

**Benchmark.** Both tools run on the same machine and the same raw files, each with its own import. Every stage
(import, concept loading, per-stay grid) runs in a fresh process, and wall time and peak memory are measured per
stage. Each job is repeated three times. Both tools run with 8 threads and with 1 thread. pricu also runs with 4
worker processes. ricu is CRAN 0.6.3 with the corrections of pricu's comparison harness ("patched"
ricu). Its import is stock. Stock ricu load and grid run once at 8 threads as a sensitivity check.
Details are in [bench/README.md](bench/README.md).

**Comparison.** `make comparison` runs pricu's comparison test suite (`tests/comparison/` in the pricu tree)
against ricu 0.6.3. It runs one pytest process per source and suite. The code and the Makefile call such a
process a *lane*. `make parity` turns the JUnit test reports into `results/parity/parity_matrix.csv`, with one
outcome per concept, source and test. `make provenance` records which run the matrix came from. Logs and test
reports stay out of `results/`.

The released matrix comes from pricu's full release validation run, called a *cycle* in the code. It is built
with `make parity JUNIT=<cycle dir> ADDED=<list>`. The matrix holds the 121 concepts of ricu. Its per-stay column
comes from the grid test over all time-dependent concepts. MIMIC-IV 3.1 is a source of its own, `miiv@3.1`. The
concepts added in the ICareFM work are compared with R definitions added to ricu. Their outcomes are in
`parity_matrix_added.csv`.
