# Runbook: the benchmark on a Linux server

For the benchmark protocol, see [bench/README.md](README.md).

Keep raw and imported clinical data on the machine under each dataset's data use agreement. Check file names and sizes only. Do not open, print or copy the data.

## Requirements

| Resource | Needed |
|---|---|
| CPU | at least 8 logical CPUs |
| RAM | about 150 GB |
| Memory cap | 180 GB (`limits.mem_limit_gb` in `config/bench.json`) |
| Disk space | about 450 GB |
| Time | several days |

Keep data, scratch and software on local disk.

Below about 200 GB of RAM, set `limits.mem_limit_gb` to RAM minus about 16 GB before the run. Keep the same cap when resuming.

## Setup

### Variables

Put these in `~/pricu-bench.env` and `source` it in every shell:

```bash
export WORK=$HOME/pricu-benchmark               # code: pricu-paper
export PAPER=$WORK/pricu-paper
export PRICU_TREE=$PAPER/external/pricu        # pricu v0.1.0 source, fetched below
export RENV=$HOME/miniconda3/envs/pricu-cran063 # R environment
export RAW=/path/to/raw                         # raw files in <source>/v<version>/, e.g. miiv/v2_2/
export DATA=/path/to/bench-data                 # $DATA/pricu/<source>/v<version>/, $DATA/ricu/<source>/
export SCRATCH=/path/to/bench-scratch           # benchmark scratch: import jobs, logs, locks
export PY=$PAPER/.venv/bin/python
export BENCH_ID=your-machine-name               # machine label, directory under results/bench/
export BENCH_RUN=final                          # run name, a directory under results/bench/<id>/
unset POLARS_MAX_THREADS                        # the benchmark sets it per job
```

Check each location with `findmnt -T <dir> -o TARGET,FSTYPE,SOURCE`. Avoid `nfs*`, `tmpfs` and `cifs` in FSTYPE.

### Code

```bash
git clone https://github.com/ratschlab/pricu-paper.git $PAPER
python3 $PAPER/env/fetch_pricu.py $PRICU_TREE    # pricu v0.1.0 source archive, checksum checked
```

Verify the fetched source with the commands below.

```bash
grep -m1 __version__ $PRICU_TREE/src/pricu/__init__.py      # 0.1.0
ls $PRICU_TREE/benchmarks                                    # compare.py machine.py measure.py run.py stages.py workloads.json
ls $PRICU_TREE/tests/comparison/r_scripts/source_overrides   # aumc.R eicu.R hirid.R miiv.R mimic.R sic.R (+ demos)
```

Do not change the code while a run is in progress.

### Python environment

Python 3.11, here with [uv](https://docs.astral.sh/uv/):

```bash
cd $PAPER
uv venv .venv --python 3.11
uv pip install --python .venv/bin/python -r env/requirements.txt
```

`python3.11 -m venv .venv` and `pip install` also work.

### R environment and ricu 0.6.3

Create a new R 4.3.3 environment from conda-forge using `env/r-environment.yml`. Install CRAN ricu 0.6.3 in it.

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
| `eicu` | eICU-CRD | 2.0 |
| `hirid` | HiRID | 1.1.1 |
| `aumc` | AmsterdamUMCdb | 1.0.2 |
| `sic` | SICdb | 1.0.6 |

The benchmark uses these versions (`source_versions` in `config/bench.json`). Keep each source in its version folder `$RAW/<source>/v<version>/`, for example `$RAW/miiv/v2_2/`, with the distributed layout inside. MIMIC-IV uses `hosp/` and `icu/`, HiRID uses `observation_tables/` and `pharma_records/`, and SICdb uses flat `.csv.gz` files. To use a symlink, link the version folder itself. Page-cache warming skips linked folders inside it. The benchmark leaves `$RAW` untouched.

Download PhysioNet sources into their version folders with `pricu download <source>@<version> --data-dir $RAW`, for example `miiv@2.2`. Set `PHYSIONET_USER` and `PHYSIONET_PASSWORD` in the environment only. Request AmsterdamUMCdb from its provider and place it in `$RAW/aumc/v1_0_2/` by hand.

Compare file names with pricu's source configuration using the commands below.

```bash
for s in mimic@1.4 miiv@2.2 eicu@2.0 hirid@1.1.1 aumc@1.0.2 sic@1.0.6; do
  d=$RAW/${s%@*}/v$(echo ${s#*@} | tr . _)      # e.g. $RAW/miiv/v2_2
  $PY -c "import sys; from pathlib import Path; from pricu.config.loader import load_src_cfg; from pricu.data.importer import _format_expected_layout; print(_format_expected_layout(load_src_cfg(sys.argv[1]), Path(sys.argv[2])))" $s $d | head -15
  ls $d | head -15
done
```

### Imports

Prepare imports for `load_*` and `grid` using the benchmark's pricu and ricu versions. Import one source at a time in tmux.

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

`link-raw` fails if `$DATA/pricu/<source>/v<version>/` already exists. Remove an unfinished one first.

**ricu (fst)**

Use stock ricu for the sources below. The mirrored directories and file links keep import output in `$DATA/ricu`.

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

For SICdb, run the import stage under the patched wrapper described in [bench/README.md](README.md#jobs).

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

Check that the SICdb import JSON lists active `"patches"` and has no `"error"`. For each source, check pricu `tables` > 0 and ricu `tables == expected_tables`.

## Paths file

Write absolute paths to the git-ignored `config/bench_paths.local.json`. The template is `config/bench_paths.example.json`.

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

Use the parents of `<source>/` for `raw`, `pricu` and `ricu`. Give `rscript` as an absolute path. The runner calls it directly and skips `conda run`. Set `lane_lock` only to a directory shared with other pricu jobs on the machine.

## Machine settings

Check these settings before each source.

- **CPU governor.** Use `performance` if possible. `cpupower frequency-set -g performance` needs root.
- **Load.** Check `uptime` and `free -g`. Wait if the machine is busy. Avoid running heavy jobs or imports in parallel.
- **NUMA.** On multi-socket machines, bind the run to one node with `numactl --cpunodebind=0 --preferred=0 <command>`. Keep the same binding when resuming.
- **Page cache.** Keep the `warm` policy. Avoid `--no-warm` and leave caches in place.
- **Shell.** Run inside `tmux` or `screen`. SIGHUP and SIGTERM stop the benchmark.
- **Environment.** Check that `env | grep -E 'POLARS|OMP|THREAD'` prints nothing.

## Run

`make bench BENCH_ID=... RUN_NAME=... SOURCES=...` is equivalent to calling the script directly.

A dry run checks the config, the paths file and the raw directories:

```bash
cd $PAPER
$PY bench/run_bench.py --id $BENCH_ID --run-name $BENCH_RUN --dry-run | tail -3
# expect every job to be still to run, written to .../results/bench/<id>/<run>
```

Smoke-test MIMIC-III `load_hr` and the patched SICdb import. Results go to `$SCRATCH/smoke/`.

```bash
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_bench.py --id $BENCH_ID --run-name smoke --smoke --sources mimic \
    --workloads load_hr --settings default --max-repeats 1
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_bench.py --id $BENCH_ID --run-name smoke --smoke --sources sic \
    --workloads import load_hr --settings default --max-repeats 1
```

Check stderr for `ok` on each job and exit status 0.

Run `mimic`, `eicu`, `miiv`, `hirid`, `aumc` and `sic` in that order, one source at a time under the same `$BENCH_RUN`.

```bash
source ~/pricu-bench.env && cd $PAPER
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_bench.py --id $BENCH_ID --run-name $BENCH_RUN --sources mimic 2>&1 | tee -a $SCRATCH/bench_$BENCH_RUN.log
echo "benchmark exit ${PIPESTATUS[0]}"
```

Job stderr goes to `$SCRATCH/logs/$BENCH_ID/$BENCH_RUN/`. Each job updates `results/bench/$BENCH_ID/$BENCH_RUN/<tool>_<source>.json`.

**Repeats.** To share work across identical machines, use `--max-repeats 1` and a separate run name on each machine. The figures and tables pool the runs. The published Linux results use `final-r1` to `-r3` of `epycmilan-62v-1t`, with the SOFA and grid cells from `nolimit-r1` to `-r3`.

**Adding a source later.** Use `--sources <source>` with the same `$BENCH_ID`, `$BENCH_RUN` and `--max-repeats`. Match the binding recorded under `settings`. Each result file records the pricu version and the hashes of the benchmark code.

### Resume and exit status

Repeat the same command to resume. Keep the software, hardware, limits and page-cache policy the same. Check the recorded NUMA binding yourself.

| exit | meaning |
|---|---|
| 0 | All scheduled jobs processed. The last stdout line gives the result directory. |
| 1 | A path, version or lock check failed. |
| 3 | Insufficient scratch space. Free space and resume. |
| 129, 143 | SIGHUP or SIGTERM. Resume. |

| job status | meaning |
|---|---|
| `ok` | Finished and checked. |
| `timeout`, `killed_memory` | Hit a time or memory limit. Final, shown as `> limit`. |
| `killed` | Stopped externally. The runner retries automatically. |
| `error` | Nonzero exit or failed output check. See `detail.check_failed` for `threads`, `variant`, `count` or `tables`. |

Fix the cause of `error`, then resume with `--retry-errors`.

## The ricu comparison

Run the ricu comparison after the benchmark, one source at a time. See "How the numbers are made" in the main README.

The harness reads one version folder per source and stops if `$RAW/<source>/` holds two. Keep other versions, such as MIMIC-IV 3.1, under a separate raw folder.

```bash
cd $PAPER
make comparison SET=full SOURCES=mimic PYTHON=$PY COMPARISON_ARGS=--dry-run   # checks R 4.3.3 + ricu 0.6.3, counts the tests
make comparison SET=full SOURCES=mimic PYTHON=$PY 2>&1 | tee -a $SCRATCH/comparison_full.log
```

Find JUnit XML and logs in `$SCRATCH/comparison/runs/full/` and the harness cache in `$SCRATCH/comparison/cache/`. `PARITY=1` rewrites `results/parity/parity_matrix.csv`.

## Checks

```bash
cd $PAPER
$PY bench/run_bench.py --id $BENCH_ID --run-name $BENCH_RUN --dry-run | tail -1   # expect "0 of ... to run"
ls results/bench/$BENCH_ID/$BENCH_RUN/        # {pricu,ricu}_{mimic,miiv,eicu,hirid,aumc,sic}.json
make check PYTHON=$PY                         # includes the scan of every file under results/
$PY -m tables.make_tables --run results/bench/$BENCH_ID/$BENCH_RUN --out-dir $SCRATCH/report
```

Use `--out-dir` to keep `make_tables` output out of the tracked `out/` directory.

Commit only the run's result files. Use a branch per machine.
