# Runbook: the benchmark on a Linux server

For the benchmark protocol, see [bench/README.md](README.md).

Keep raw and imported clinical data on the machine under each dataset's data use agreement.

## Requirements

| Resource | Needed |
|---|---|
| CPU | at least 8 logical CPUs |
| RAM | about 150 GB |
| Memory cap | 180 GB (`limits.mem_limit_gb` in `config/bench.json`) |
| Disk space | about 450 GB, on local disk |
| Time | several days |

Below about 200 GB of RAM, set `limits.mem_limit_gb` to RAM minus about 16 GB.

## Setup

### Variables

Put these in `~/pricu-bench.env` and `source` it in every shell:

```bash
export WORK=$HOME/pricu-benchmark
export PAPER=$WORK/pricu-paper
export PRICU_TREE=$PAPER/external/pricu        # pricu v0.1.0 source, fetched below
export RENV=$HOME/miniconda3/envs/pricu-cran063 # R environment
export RAW=/path/to/raw                         # raw files in <source>/v<version>/, e.g. miiv/v2_2/
export DATA=/path/to/bench-data                 # $DATA/pricu/<source>/v<version>/, $DATA/ricu/<source>/
export SCRATCH=/path/to/bench-scratch           # import jobs, logs, locks
export PY=$PAPER/.venv/bin/python
export BENCH_ID=your-machine-name               # directory under results/bench/
export BENCH_RUN=v0.1.0                         # directory under results/bench/<id>/
unset POLARS_MAX_THREADS                        # the benchmark sets it per job
```

### Code and environments

```bash
git clone https://github.com/ratschlab/pricu-paper.git $PAPER
python3 $PAPER/env/fetch_pricu.py $PRICU_TREE    # pricu v0.1.0 source archive, checksum checked

cd $PAPER
uv venv .venv --python 3.11
uv pip install --python .venv/bin/python -r env/requirements.txt
```

Create the R 4.3.3 environment from conda-forge and install CRAN ricu 0.6.3 in it:

```bash
CONDA=$HOME/miniconda3/bin/conda            # or Miniforge, mamba works the same way
$CONDA env create -f $PAPER/env/r-environment.yml -p $RENV

mkdir -p $SCRATCH && cd $(mktemp -d -p $SCRATCH)
curl -fsSLO https://cran.r-project.org/src/contrib/ricu_0.6.3.tar.gz \
  || curl -fsSLO https://cran.r-project.org/src/contrib/Archive/ricu/ricu_0.6.3.tar.gz
echo "c2fb9a467f05c1c0bb39a1edcea2c02d399a837b7a750d720136bcb115b2ca23  ricu_0.6.3.tar.gz" | sha256sum -c - \
  && $RENV/bin/R CMD INSTALL ricu_0.6.3.tar.gz
```

### Verify

```bash
cd $PAPER
$PY -c "import sys, pricu, polars, pyarrow, psutil; print(sys.version.split()[0], pricu.__version__, polars.__version__, pyarrow.__version__, psutil.__version__)"
# expect: 3.11.x 0.1.0 2.1.0 24.0.0 7.2.2
$RENV/bin/Rscript --vanilla bench/r/probe.R session
# expect JSON with "r":"4.3.3", ricu 0.6.3, data.table 1.17.8, fst 0.9.8, fstcore 0.10.0, readr 2.1.5,
# vroom 1.6.5, jsonlite 2.0.0, prt 0.2.1, backports 1.5.0, "openmp":{"datatable":true,"fst":true}
make check PYTHON=$PY
```

## Data

### Raw files

| source | dataset | version |
|---|---|---|
| `mimic` | MIMIC-III | 1.4 |
| `miiv` | MIMIC-IV | 2.2 |
| `eicu` | eICU | 2.0 |
| `hirid` | HiRID | 1.1.1 |
| `aumc` | AUMCdb | 1.0.2 |
| `sic` | SICdb | 1.0.6 |

Keep each source in its version folder `$RAW/<source>/v<version>/`, for example `$RAW/miiv/v2_2/`, with the distributed layout inside. Download PhysioNet sources with `pricu download <source>@<version> --data-dir $RAW`, with `PHYSIONET_USER` and `PHYSIONET_PASSWORD` set in the environment. Request AmsterdamUMCdb from its provider and place it in `$RAW/aumc/v1_0_2/`.

### Imports

`load_*` and `grid` read prepared imports of both tools. Import one source at a time.

**pricu (Parquet)**

```bash
mkdir -p $DATA/pricu $SCRATCH/tmp
for s in mimic@1.4 eicu@2.0 miiv@2.2 hirid@1.1.1 aumc@1.0.2 sic@1.0.6; do
  v=${s%@*}/v$(echo ${s#*@} | tr . _)          # e.g. miiv/v2_2
  $PY $PRICU_TREE/benchmarks/stages.py link-raw --source $s --raw-dir $RAW --scratch-dir $DATA/pricu
  POLARS_MAX_THREADS=8 TMPDIR=$SCRATCH/tmp $PY -c "import sys, pricu; from pathlib import Path; pricu.import_src(sys.argv[1], data_dir=Path(sys.argv[2]), verbose=False)" $s $DATA/pricu
  $PY $PRICU_TREE/benchmarks/stages.py count $DATA/pricu/$v     # {"tables": .., "rows": .., "cols": ..}
done
```

**ricu (fst)**, stock ricu except SICdb:

```bash
cd $PAPER
mkdir -p $DATA/ricu
for s in mimic@1.4 eicu@2.0 miiv@2.2 hirid@1.1.1 aumc@1.0.2; do
  n=${s%@*}; v=v$(echo ${s#*@} | tr . _)       # e.g. miiv, v2_2
  $PY -c "import sys; from pathlib import Path; from bench.run_bench import mirror_raw; print(mirror_raw(Path(sys.argv[1]), Path(sys.argv[2])))" $RAW/$n/$v $DATA/ricu/$n
  TMPDIR=$SCRATCH/tmp RICU_SRC_LOAD= $RENV/bin/Rscript --vanilla -e 'a <- commandArgs(TRUE); data.table::setDTthreads(8L); ricu::import_src(a[1], data_dir = a[2], force = TRUE, verbose = FALSE)' $n $DATA/ricu/$n
  $RENV/bin/Rscript --vanilla bench/r/probe.R count $DATA/ricu/$n $n   # tables must equal expected_tables
done
```

SICdb imports under the patched wrapper:

```bash
cd $PAPER
mkdir -p $SCRATCH/tmp/sic_out
$PY -c "import sys; from pathlib import Path; from bench.run_bench import mirror_raw; print(mirror_raw(Path(sys.argv[1]), Path(sys.argv[2])))" $RAW/sic/v1_0_6 $DATA/ricu/sic
TZ=UTC TMPDIR=$SCRATCH/tmp PRICU_PAPER_BENCH_R_DIR=$PAPER/bench/r \
  OMP_NUM_THREADS=8 R_DATATABLE_NUM_THREADS=8 \
  $RENV/bin/Rscript --vanilla $PRICU_TREE/tests/comparison/r_scripts/source_overrides/sic.R \
  $PAPER/bench/r/bench_import.R $RAW sic $SCRATCH/tmp/sic_out 1 $DATA/ricu $PRICU_TREE/benchmarks/workloads.json import 8
$RENV/bin/Rscript --vanilla bench/r/probe.R count $DATA/ricu/sic sic     # tables must equal expected_tables
rm -rf $SCRATCH/tmp/sic_out
```

## Paths file

Write absolute paths to the git-ignored `config/bench_paths.local.json` (template: `config/bench_paths.example.json`):

```bash
cd $PAPER
$PY - <<'EOF'
import json, os
e = os.environ
src = {s: {"raw": e["RAW"], "pricu": f"{e['DATA']}/pricu", "ricu": f"{e['DATA']}/ricu"}
       for s in ("mimic", "miiv", "eicu", "hirid", "aumc", "sic")}
cfg = {"python": e["PY"], "rscript": f"{e['RENV']}/bin/Rscript",
       "pricu_benchmarks": f"{e['PRICU_TREE']}/benchmarks",
       "ricu_r_scripts": f"{e['PRICU_TREE']}/tests/comparison/r_scripts",
       "scratch": e["SCRATCH"], "lane_lock": None, "sources": src}
open("config/bench_paths.local.json", "w").write(json.dumps(cfg, indent=2) + "\n")
EOF
```

## Machine settings

- Use the `performance` CPU governor if possible, and keep the machine otherwise idle.
- On multi-socket machines, bind the run to one node with `numactl --cpunodebind=0 --preferred=0`.
- Run inside `tmux` or `screen`. Check that `env | grep -E 'POLARS|OMP|THREAD'` prints nothing.

## Run

```bash
source ~/pricu-bench.env && cd $PAPER
$PY bench/run_bench.py --id $BENCH_ID --run-name $BENCH_RUN --dry-run | tail -3   # every job still to run
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_bench.py --id $BENCH_ID --run-name $BENCH_RUN --sources mimic 2>&1 | tee -a $SCRATCH/bench_$BENCH_RUN.log
```

Run `mimic`, `eicu`, `miiv`, `hirid`, `aumc` and `sic` in turn under the same `$BENCH_RUN`. Each job updates `results/bench/$BENCH_ID/$BENCH_RUN/<tool>_<source>.json`. Repeat a command to resume it.

**Identical machines.** The published Linux results are one run on each of three identical virtual machines (`v0.1.0-vm1` to `-vm3` of `epycmilan-62v-1t`). For this, use `--max-repeats 1` and a separate run name on each machine. The figures and tables pool the runs.

| exit | meaning |
|---|---|
| 0 | All scheduled jobs processed. |
| 1 | A path, version or lock check failed. |
| 3 | Insufficient scratch space. Free space and resume. |
| 129, 143 | SIGHUP or SIGTERM. Resume. |

A job ends as `ok`, `timeout` or `killed_memory` (shown as `> limit`), or `error` (see `detail.check_failed`, then resume with `--retry-errors`).

## Checks

```bash
cd $PAPER
$PY bench/run_bench.py --id $BENCH_ID --run-name $BENCH_RUN --dry-run | tail -1   # expect "0 of ... to run"
make check PYTHON=$PY                         # includes the scan of every file under results/
$PY -m tables.make_tables --run results/bench/$BENCH_ID/$BENCH_RUN --out-dir $SCRATCH/report
```
