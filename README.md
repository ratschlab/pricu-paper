# Reproducing the pricu paper

Benchmark, comparison, figures and tables for the paper on pricu. pricu is a Python package for harmonized intensive care unit (ICU) data, ported from the R package ricu. The package itself is in [ratschlab/pricu](https://github.com/ratschlab/pricu).

## Quick start

The figures and tables of the paper are rebuilt from the committed `results/`. This needs no data.

```bash
uv venv .venv --python 3.11
uv pip install --python .venv/bin/python -r env/requirements.txt
make figures tables   # rebuilds out/ from results/
make check            # tests
```

To run the benchmark or the comparison yourself, see Setup, Data and Running it below.

## Contents

| Folder | What |
|---|---|
| `env/` | Pinned Python requirements and the R environment |
| `harness/` | Add-on to pricu's comparison: four concepts in the concept test |
| `config/` | Benchmark and distribution settings, path templates for git-ignored `*.local.json` files |
| `bench/` | Benchmark runner and R stages. [bench/README.md](bench/README.md) and the [Linux runbook](bench/RUNBOOK_linux.md) |
| `figures/`, `tables/` | Scripts that read `results/` and `tables/*.csv` |
| `results/` | Timings, binned distributions, comparison outcomes and counts, concept and test coverage |
| `out/` | Manuscript figures (PDF) and tables (`.tex`) |
| `tests/` | Tests on synthetic data |

## Setup

For the comparison and the benchmark, also create the R environment and install CRAN ricu 0.6.3 in it, as in the
[runbook](bench/RUNBOOK_linux.md#code-and-environments):

```bash
conda env create -f env/r-environment.yml
```

Both also need pricu's test harness and benchmark code, which the PyPI package does not ship. `make comparison`
and `make bench` fetch them from the v0.1.0 release into `external/pricu`.

## Data

This repository contains no data. Where the data come from depends on the dataset.

**Demo datasets.** `make demo` downloads the open demos of MIMIC-III, MIMIC-IV and the eICU Collaborative Research Database (eICU) from PhysioNet and
imports them with pricu. No account is needed. They are stored in pricu's data directory. That is
`PRICU_DATA_PATH` if set, otherwise `~/.local/share/pricu` on Linux or `~/Library/Application Support/pricu` on
macOS. To use another directory, set `pricu_data` in `config/paths.local.json` (copy
`config/paths.example.json`). A second run skips what is already there.
The demos are available under the Open Data Commons Open Database License v1.0. The demo aggregates in
`results/aggregates/demo/` and `out/distributions_demo.pdf` contain information from them and are shared under that
licence. Versions and DOIs of all datasets are in `tables/datasets.csv`.

**Full databases.** This repository never downloads them. MIMIC-III, MIMIC-IV, eICU, HiRID and SICdb require
credentialed access on PhysioNet. AmsterdamUMCdb (AUMCdb) requires a request to its provider. Once you have access, download
the raw files (`pricu download <source>`) and import them (`pricu.import_src("<source>")`), as described in the
[pricu data guide](https://github.com/ratschlab/pricu/blob/main/docs/data.md). pricu keeps each source in
`<data dir>/<source>/v<version>/`, with the raw files and the imported tables side by side.

**Where each step reads from.** The distribution aggregates read pricu's imports from `pricu_data` in
`config/paths.local.json`. The benchmark and the comparison read the paths in `config/bench_paths.local.json`.
Each source has three entries there: `raw` (the raw files), `pricu` (pricu's imports) and `ricu` (ricu's
imports). The benchmark writes its temporary imports and logs to `scratch`. Both local path files are ignored by
git, so paths on your machine are never committed.

## Running it

For the open demos, run the following commands.

```bash
make demo                   # download and import the demos, aggregates, figures, tables, checks
make comparison SET=demo    # pricu's comparison with ricu 0.6.3 on the demos (needs the R environment)
```

For the full databases, copy the `*.example.json` templates to `config/paths.local.json` and `config/bench_paths.local.json`. Set the raw file, import and R environment paths before running the commands below.

```bash
make bench BENCH_ID=your-machine-name    # benchmark run. RUN_NAME=<name> resumes, SOURCES=... limits it
make aggregates SET=full                 # distribution aggregates (SOURCES=mimic for one source at a time)
make comparison SET=full SOURCES=mimic   # ricu comparison, repeat for each source (miiv31 is MIMIC-IV 3.1)
make parity JUNIT=/path/to/comparison/runs/full TAG=full \
    ADDED=external/pricu/tests/comparison/r_scripts/ricu_ext_config/concept-dict.json   # JUNIT is printed as "runs ->"
make figures tables                      # figures and tables from results/
make check                               # tests and the privacy check
```

The published benchmark ran on the full databases. On the demo datasets the benchmark runs only as a smoke test (`--smoke`), which checks the setup and writes nothing to `results/`. The full comparison needs about 80 GB of memory. Its per-stay test on eICU peaked at 77 GB.

## How the numbers are made

**Benchmark.** Both tools use the same machine and raw files, with separate imports. The benchmark measures wall time and peak memory for import, concept loading and per-stay grids. See [bench/README.md](bench/README.md) for settings, ricu variants and the published runs.

**Comparison.** `make comparison` runs `tests/comparison/` from the pricu tree against ricu 0.6.3, with the corrections of ricu's defects that the harness applies in memory. It has two tests. The *concept test* loads each concept on its own at a one-hour time step and compares the complete tables. The *per-stay test* compares each stay's grid from `extract_ts`. Each source and suite gets its own pytest process, called a *lane*. `make parity` writes outcomes by concept, source and test to `results/parity/parity_matrix.csv`. `parity_counts.csv` holds, for the concept test, the rows of each tool, the rows without a match in the other tool, and the values that differ at all and beyond the tolerance. For the per-stay test it holds the grid cells, the cells filled by both tools, those of them that differ beyond the tolerance, and the cells filled by one tool only. `make provenance` records the source run. Logs and JUnit reports stay out of `results/`.

**Published parity matrix.** `make parity JUNIT=<run dir> ADDED=<dict>` builds the matrix from the full validation run. `<dict>` is the R concept dictionary of the concepts added for the ICU foundation model ICareFM ([preprint](https://doi.org/10.1101/2025.07.25.25331635)). The per-stay column covers all time-dependent concepts, and MIMIC-IV 3.1 appears as `miiv@3.1`. The added concepts have their own files, `parity_matrix_added.csv` and `parity_counts_added.csv`. The validation run used pricu commit `ccac893`, as `results/parity/provenance.json` records. Its library code differs from v0.1.0 (`b11e45e`) only in the description text of `death_hosp` and three reordered statements in `pricu download`, which the comparison does not run. Its harness differs in the checksums that follow from that text and in the R setup script, which v0.1.0 pins more tightly.

**Four concepts in the concept test.** pricu's suite compares `sofa`, `urine24`, `sofa4` and `pf_ratio` in the per-stay test only. The add-on `harness/paper_concept_test.py` adds them to the concept test, with pricu's default settings like every other concept there. `make comparison` loads it for the concept-test lanes, and pricu stays unchanged. Without a stay window, the SOFA scores are a known failure case: pricu limits their gap filling to one year by default, so eICU and AUMCdb have fewer rows. A second run tests the four concepts on every source. `make parity MERGE=<dir> MERGE_TAG=four` adds its concept-test results to the validation run. `results/parity/provenance.json` records both runs.

## Citation

If you use these materials, please cite the paper:

> Manuel Burger and Gunnar Rätsch. pricu: a Python interface to harmonized intensive care data. arXiv:2612.31738,
> 2026. https://arxiv.org/abs/2612.31738

```bibtex
@misc{burger2026pricu,
  title         = {pricu: a Python interface to harmonized intensive care data},
  author        = {Burger, Manuel and R{\"a}tsch, Gunnar},
  year          = {2026},
  eprint        = {2612.31738},
  archivePrefix = {arXiv},
  primaryClass  = {cs.DB},
  url           = {https://arxiv.org/abs/2612.31738}
}
```

Archived versions: these materials at https://doi.org/10.5281/zenodo.24970556, the pricu software at
https://doi.org/10.5281/zenodo.24970393.

## License

GPL-3.0, see [LICENSE](LICENSE).
