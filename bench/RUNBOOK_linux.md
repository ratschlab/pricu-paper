# Runbook: the benchmark on a Linux server

How to set up and run the ricu vs pricu benchmark on a new Linux machine. The benchmark itself (jobs, settings,
measurement, limits, output schema) is described in [bench/README.md](README.md).

Raw and imported clinical data stay on the machine, under the data use agreements of each dataset. Do not open,
print or copy them. File names and sizes are fine. The benchmark and the checks below write only timings, memory,
row and column counts and statuses.

## Requirements

| Resource | Needed |
|---|---|
| CPU | at least 8 logical CPUs after NUMA binding (the `default` setting uses 8 threads) |
| RAM | about 135 GB free while the largest job runs |
| Memory cap | `limits.mem_limit_gb` in `config/bench.json` (180 GB), summed RSS of a job's process tree |
| Disk, raw files | about 170 GB for the five sources other than SICdb, plus the SICdb files, read only |
| Disk, imports | about 60 GB pricu Parquet and 40 GB ricu fst, prepared once |
| Disk, scratch | 60 GB free before each import job, 130 GB before the aumc import, 30 GB before any other job |
| Disk, software | about 5 GB (R environment, venv, pricu tree) |
| Time | several days for the benchmark, plus several hours to prepare the imports |

All data, scratch and software directories must be on a local disk, not NFS or tmpfs, because interpreter and
package start-up are inside the measurement. The benchmark refuses a scratch directory on tmpfs and warns on a network
file system.

On a machine with less than about 200 GB of RAM, lower `limits.mem_limit_gb` to the RAM minus about 16 GB before
the first job of a run (it cannot change within a run). A job over the cap is recorded as `killed_memory`. A cap
above the physical RAM lets the kernel's OOM killer end the job first, which is recorded as `killed`.

## Setup

### Variables

Put these in `~/pricu-bench.env` and `source` it in every shell:

```bash
export WORK=$HOME/pricu-benchmark               # code: pricu-paper and the pricu tree
export PAPER=$WORK/pricu-paper
export PRICU_TREE=$WORK/pricu                   # pricu 0.1.0
export PRICU_TAG=pricu-0.1.0-release-tag        # replace with the tag of the pricu 0.1.0 release
export RENV=$HOME/miniconda3/envs/pricu-cran063 # R environment
export RAW=/path/to/raw                         # holds mimic/ miiv/ eicu/ hirid/ aumc/ sic/ with the raw files
export DATA=/path/to/bench-data                 # $DATA/pricu/<source>, $DATA/ricu/<source>
export SCRATCH=/path/to/bench-scratch           # benchmark scratch: import jobs, logs, locks
export PY=$PAPER/.venv/bin/python
export BENCH_ID=your-machine-name               # machine label, directory under results/bench/
export RUN=final                                # run name
unset POLARS_MAX_THREADS                        # the benchmark sets it per job
```

Check each location with `findmnt -T <dir> -o TARGET,FSTYPE,SOURCE`. The FSTYPE must not be `nfs*`, `tmpfs` or
`cifs`.

### Code

```bash
git clone https://github.com/ratschlab/pricu-paper.git $PAPER
git clone https://github.com/ratschlab/pricu.git $PRICU_TREE && git -C $PRICU_TREE checkout $PRICU_TAG
```

A pricu 0.1.0 release tree copied to `$PRICU_TREE` works as well. It has no git history, so the results record
`pricu.commit` as null. Check:

```bash
grep -m1 __version__ $PRICU_TREE/src/pricu/__init__.py      # 0.1.0
ls $PRICU_TREE/benchmarks                                    # compare.py machine.py measure.py run.py stages.py workloads.json
ls $PRICU_TREE/tests/comparison/r_scripts/source_overrides   # aumc.R eicu.R hirid.R miiv.R mimic.R sic.R (+ demos)
```

Do not change the checkouts while a run is in progress.

### Python environment

Python 3.11, here with [uv](https://docs.astral.sh/uv/):

```bash
cd $PAPER
uv venv .venv --python 3.11
uv pip install --python .venv/bin/python -r env/requirements.txt -e $PRICU_TREE
```

`python3.11 -m venv .venv` and `pip install` work the same way. One venv serves the benchmark runner and the pricu
stages.

### R environment and ricu 0.6.3

R 4.3.3 from conda-forge (`env/r-environment.yml`), plus CRAN ricu 0.6.3, which is not on conda-forge:

```bash
CONDA=$HOME/miniconda3/bin/conda            # or Miniforge, mamba works the same way
$CONDA env create -f $PAPER/env/r-environment.yml -p $RENV

mkdir -p $SCRATCH && cd $(mktemp -d -p $SCRATCH)
curl -fsSLO https://cran.r-project.org/src/contrib/Archive/ricu/ricu_0.6.3.tar.gz \
  || curl -fsSLO https://cran.r-project.org/src/contrib/ricu_0.6.3.tar.gz
echo "c2fb9a467f05c1c0bb39a1edcea2c02d399a837b7a750d720136bcb115b2ca23  ricu_0.6.3.tar.gz" | sha256sum -c -
$RENV/bin/R CMD INSTALL ricu_0.6.3.tar.gz
```

Use a new environment. The benchmark refuses any ricu version other than 0.6.3.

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

`$RAW/<source>/` holds the files as distributed, in the layout `pricu download` produces (MIMIC-IV with `hosp/`
and `icu/`, HiRID with `observation_tables/` and `pharma_records/`, SICdb as eight flat `.csv.gz` files). Symlinked
directories are fine. Nothing is written into `$RAW`.

All sources except AmsterdamUMCdb are credentialed on PhysioNet. `pricu download <source> --data-dir $RAW` fetches
them into `$RAW/<source>/`, with the credentials in `PHYSIONET_USER` and `PHYSIONET_PASSWORD` (environment only,
never in a file). AmsterdamUMCdb is requested from its provider and placed by hand.

Compare the layout with pricu's source configuration, which lists file names only:

```bash
for s in mimic miiv eicu hirid aumc sic; do
  $PY -c "import sys; from pricu.config.loader import load_src_cfg; from pricu.data.importer import _format_expected_layout; print(_format_expected_layout(load_src_cfg(sys.argv[1])))" $s | head -15
  ls $RAW/$s | head -15
done
```

### Imports

The benchmark's `import` jobs delete their output after counting it. The `load_*` and `grid` jobs read imports
prepared once beforehand, with the same pricu and ricu versions. Prepare them one at a time, inside tmux.

pricu (Parquet):

```bash
mkdir -p $DATA/pricu $SCRATCH/tmp
for s in mimic eicu miiv hirid aumc sic; do
  $PY $PRICU_TREE/benchmarks/stages.py link-raw --source $s --raw-dir $RAW --scratch-dir $DATA/pricu
  POLARS_MAX_THREADS=8 TMPDIR=$SCRATCH/tmp $PY -c "import sys, pricu; from pathlib import Path; pricu.import_src(sys.argv[1], data_dir=Path(sys.argv[2]), verbose=False)" $s $DATA/pricu
  $PY $PRICU_TREE/benchmarks/stages.py count $DATA/pricu/$s     # {"tables": .., "rows": .., "cols": ..}
done
```

`link-raw` fails if `$DATA/pricu/<source>/` already exists. Remove an unfinished one first.

ricu (fst). The raw tree is mirrored with real directories and file links, so ricu writes only into `$DATA/ricu`.
The five sources other than SICdb use stock ricu, as in the benchmark:

```bash
cd $PAPER
mkdir -p $DATA/ricu
for s in mimic eicu miiv hirid aumc; do
  $PY -c "import sys; from pathlib import Path; from bench.run_bench import mirror_raw; print(mirror_raw(Path(sys.argv[1]), Path(sys.argv[2])))" $RAW/$s $DATA/ricu/$s
  TMPDIR=$SCRATCH/tmp RICU_SRC_LOAD= $RENV/bin/Rscript --vanilla -e 'a <- commandArgs(TRUE); data.table::setDTthreads(8L); ricu::import_src(a[1], data_dir = a[2], force = TRUE, verbose = FALSE)' $s $DATA/ricu/$s
  $RENV/bin/Rscript --vanilla bench/r/probe.R count $DATA/ricu/$s $s   # tables must equal expected_tables
done
```

Stock ricu 0.6.3 cannot import SICdb. Every ricu SICdb job runs patched, the import too, so there is no stock-ricu
row for SICdb ([bench/README.md](README.md#jobs) gives the reason and lists the patches). Its import runs the
benchmark's own import stage under the SICdb wrapper:

```bash
cd $PAPER
mkdir -p $SCRATCH/tmp/sic_out
$PY -c "import sys; from pathlib import Path; from bench.run_bench import mirror_raw; print(mirror_raw(Path(sys.argv[1]), Path(sys.argv[2])))" $RAW/sic $DATA/ricu/sic
TZ=UTC TMPDIR=$SCRATCH/tmp PRICU_PAPER_BENCH_R_DIR=$PAPER/bench/r \
  OMP_NUM_THREADS=8 R_DATATABLE_NUM_THREADS=8 \
  $RENV/bin/Rscript --vanilla $PRICU_TREE/tests/comparison/r_scripts/source_overrides/sic.R \
  $PAPER/bench/r/bench_import.R $RAW sic $SCRATCH/tmp/sic_out 1 $DATA/ricu $PRICU_TREE/benchmarks/workloads.json import 8
$RENV/bin/Rscript --vanilla bench/r/probe.R count $DATA/ricu/sic sic     # tables must equal expected_tables
rm -rf $SCRATCH/tmp/sic_out
```

It prints one JSON line with timings and the names of the active patches. `"patches"` must be non-empty and there
must be no `"error"`.

Check: pricu `tables` > 0 and ricu `tables == expected_tables` for every source.

## Paths file

Write `config/bench_paths.local.json` (git-ignored, template `config/bench_paths.example.json`) with absolute
paths:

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

`raw`, `pricu` and `ricu` are the parents of `<source>/`. `rscript` is called by absolute path, not through
`conda run`. Set `lane_lock` to a directory only if other pricu jobs on the machine share that lock.

## Machine settings

The machine record (CPU, RAM, NUMA, governor, binding, storage, load) is written into every result file. Check
these before each source.

- **CPU governor:** `performance` if possible (`cpupower frequency-set -g performance`, needs root). The setting
  is recorded either way.
- **Load:** check `uptime` and `free -g`. Wait if the machine is busy. Run one heavy job at a time, imports
  included.
- **NUMA:** on a multi-socket machine, bind the whole run to one node with
  `numactl --cpunodebind=0 --preferred=0 <command>`. Use the same binding for every invocation of a run. The
  published Linux runs used `numactl --cpunodebind=0 --membind=0`.
- **Page cache:** keep the configured `warm` policy. Do not pass `--no-warm` and do not drop caches.
- **Detach:** run inside `tmux` or `screen`. The benchmark stops on SIGHUP and SIGTERM.
- **Environment:** `env | grep -E 'POLARS|OMP|THREAD'` prints nothing. The benchmark sets the thread variables
  per job.

## Run

`make bench BENCH_ID=... RUN_NAME=... SOURCES=...` is equivalent to calling the script directly.

A dry run checks the config, the paths file and the raw directories:

```bash
cd $PAPER
$PY bench/run_bench.py --id $BENCH_ID --run-name $RUN --dry-run | tail -3
# expect every job to be still to run, written to .../results/bench/<id>/<run>
```

A smoke run runs one `load_hr` job per tool and variant on MIMIC-III and writes to `$SCRATCH/smoke/`. It also
checks ricu 0.6.3, the harness patches, the thread settings and both imports. A second smoke run on SICdb checks
the patched ricu import:

```bash
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_bench.py --id $BENCH_ID --run-name smoke --smoke --sources mimic \
    --workloads load_hr --settings default --max-repeats 1
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_bench.py --id $BENCH_ID --run-name smoke --smoke --sources sic \
    --workloads import load_hr --settings default --max-repeats 1
```

Check: every job line on stderr reports `ok`, and the exit status is 0.

The full run goes one source at a time, in the order `mimic`, `eicu`, `miiv`, `hirid`, `aumc`, `sic`, with the
same `$RUN` for all:

```bash
source ~/pricu-bench.env && cd $PAPER
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_bench.py --id $BENCH_ID --run-name $RUN --sources mimic 2>&1 | tee -a $SCRATCH/bench_$RUN.log
echo "benchmark exit ${PIPESTATUS[0]}"
```

Each finished job prints one line. Per-job stderr goes to `$SCRATCH/logs/$BENCH_ID/$RUN/`. The result files
`results/bench/$BENCH_ID/$RUN/<tool>_<source>.json` are rewritten after every job.

**Repeats.** By default every job runs three times on one machine. Three identical machines can share the work
instead: each runs with `--max-repeats 1` under its own run name, and the figures and tables pool the runs. The
published Linux numbers come from three such runs, `prerelease-full-r1` to `-r3` of `epycmilan-62v-1t`.

**Adding a source later.** Run it with `--sources <source>` under the same `$BENCH_ID`, `$RUN`, binding and
`--max-repeats` as the existing run. The binding of a run is recorded in its result files, under `settings`. The
new result files record their own pricu commit and code hashes. This is expected, because the benchmark compares
versions only within one result file.

### Resume and exit status

Running the same command again resumes the run. The benchmark refuses to continue if the pricu version, the R
packages, the harness, the stage scripts, the measurement code, the limits, the page-cache policy or the hardware
differ. It does not check the NUMA binding.

| exit | meaning |
|---|---|
| 0 | no job skipped. The job statuses are in the result files, whose directory is the last stdout line |
| 1 | a check failed before or between jobs (paths, versions, locks) |
| 3 | a job was skipped for lack of scratch space. Free space, then resume |
| 129, 143 | stopped by SIGHUP or SIGTERM. Resume |

| job status | meaning |
|---|---|
| `ok` | finished, output checked |
| `timeout`, `killed_memory` | over the time limit or the memory cap. Final, shown as `> limit` |
| `killed` | killed from outside. Rerun once automatically |
| `error` | non-zero exit, or the output check failed (`detail.check_failed`: `threads`, `variant`, `count`, `tables`) |

After fixing the environment behind an `error`, resume with `--retry-errors`.

## The ricu comparison

The same setup runs pricu's comparison with ricu (see "How the numbers are made" in the main README). Run it
after the benchmark, one source at a time:

```bash
cd $PAPER
make comparison SET=full SOURCES=mimic PYTHON=$PY COMPARISON_ARGS=--dry-run   # checks R 4.3.3 + ricu 0.6.3, counts the tests
make comparison SET=full SOURCES=mimic PYTHON=$PY 2>&1 | tee -a $SCRATCH/comparison_full.log
```

JUnit XML and logs go to `$SCRATCH/comparison/runs/full/`, the harness cache (both imports again) to
`$SCRATCH/comparison/cache/`. `PARITY=1` rewrites `results/parity/parity_matrix.csv`.

## Checks

```bash
cd $PAPER
$PY bench/run_bench.py --id $BENCH_ID --run-name $RUN --dry-run | tail -1   # expect "0 of ... to run"
ls results/bench/$BENCH_ID/$RUN/              # {pricu,ricu}_{mimic,miiv,eicu,hirid,aumc,sic}.json
make check PYTHON=$PY                         # includes the scan of every file under results/
$PY -m tables.make_tables --run results/bench/$BENCH_ID/$RUN --out-dir $SCRATCH/report
```

`make_tables` writes to the tracked `out/` by default. `--out-dir` keeps the tables of a new run apart.

Expected in the result files: every job `ok`, `timeout` or `killed_memory`, and ricu SICdb jobs with the variant
`patched` only. `timeout` and `killed_memory` are results. `error` is not (see "Resume and exit status").

Commit only the result files of the run, on a branch per machine, so that machines sharing the work do not
conflict.
