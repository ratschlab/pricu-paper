# Runbook: the benchmark on a Linux server

How to set up and run the ricu vs pricu benchmark on a new Linux machine. The benchmark itself (jobs, settings,
measurement, limits, output schema) is described in [bench/README.md](README.md).

Raw and imported clinical data stay on the machine, under the data use agreements of each dataset. The benchmark
and the checks below write only timings, memory, row and column counts and statuses.

To add SICdb to the earlier Linux runs, see [SICdb add-on, 2026-12](#sicdb-add-on-2026-12) at the end of this
file.

## Requirements

| Resource | Needed |
|---|---|
| CPU | at least 8 logical CPUs after NUMA binding (the `default` setting uses 8 threads) |
| RAM | about 135 GB free while the largest job runs |
| Memory cap | `limits.mem_limit_gb` in `config/bench.json` (180 GB), summed RSS of a job's process tree |
| Disk, raw files | about 170 GB for the five sources, read only |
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
export RAW=/path/to/raw                         # holds mimic/ miiv/ eicu/ hirid/ aumc/ with the raw files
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
ls $PRICU_TREE/tests/comparison/r_scripts/source_overrides   # aumc.R eicu.R hirid.R miiv.R mimic.R (+ demos)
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

`$RAW/<source>/` holds the files as distributed, in the layout `pricu download` produces (MIMIC-IV with `hosp/`
and `icu/`, HiRID with `observation_tables/` and `pharma_records/`). Symlinked directories are fine. Nothing is
written into `$RAW`. Compare the layout with pricu's source configuration, which lists file names only:

```bash
for s in mimic miiv eicu hirid aumc; do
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
for s in mimic eicu miiv hirid aumc; do
  $PY $PRICU_TREE/benchmarks/stages.py link-raw --source $s --raw-dir $RAW --scratch-dir $DATA/pricu
  POLARS_MAX_THREADS=8 TMPDIR=$SCRATCH/tmp $PY -c "import sys, pricu; from pathlib import Path; pricu.import_src(sys.argv[1], data_dir=Path(sys.argv[2]), verbose=False)" $s $DATA/pricu
  $PY $PRICU_TREE/benchmarks/stages.py count $DATA/pricu/$s     # {"tables": .., "rows": .., "cols": ..}
done
```

`link-raw` fails if `$DATA/pricu/<source>/` already exists. Remove an unfinished one first.

ricu (fst, stock ricu as in the benchmark). The raw tree is mirrored with real directories and file links, so ricu
writes only into `$DATA/ricu`:

```bash
cd $PAPER
mkdir -p $DATA/ricu
for s in mimic eicu miiv hirid aumc; do
  $PY -c "import sys; from pathlib import Path; from bench.run_bench import mirror_raw; print(mirror_raw(Path(sys.argv[1]), Path(sys.argv[2])))" $RAW/$s $DATA/ricu/$s
  TMPDIR=$SCRATCH/tmp RICU_SRC_LOAD= $RENV/bin/Rscript --vanilla -e 'a <- commandArgs(TRUE); data.table::setDTthreads(8L); ricu::import_src(a[1], data_dir = a[2], force = TRUE, verbose = FALSE)' $s $DATA/ricu/$s
  $RENV/bin/Rscript --vanilla bench/r/probe.R count $DATA/ricu/$s $s   # tables must equal expected_tables
done
```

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
       for s in ("mimic", "miiv", "eicu", "hirid", "aumc")}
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
- **Load:** check `uptime` and `free -g`. Wait if the machine is busy.
- **NUMA:** on a multi-socket machine, bind the whole run to one node with
  `numactl --cpunodebind=0 --preferred=0 <command>`. Use the same binding for every invocation of a run.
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
# expect "327 of 327 to run -> .../results/bench/<id>/<run>"   (mimic 66, miiv 66, eicu 63, hirid 66, aumc 66)
```

A smoke run runs one `load_hr` job per tool and variant on MIMIC-III and writes to `$SCRATCH/smoke/`. It also
checks ricu 0.6.3, the harness patches, the thread settings and both imports:

```bash
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_bench.py --id $BENCH_ID --run-name smoke --smoke --sources mimic \
    --workloads load_hr --settings default --max-repeats 1
```

Check: three lines `mimic ... load_hr t8 w1 #0: ok ...` on stderr, exit status 0.

The full run goes one source at a time, in the order `mimic`, `eicu`, `miiv`, `hirid`, `aumc`, with the same `$RUN`
for all:

```bash
source ~/pricu-bench.env && cd $PAPER
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_bench.py --id $BENCH_ID --run-name $RUN --sources mimic 2>&1 | tee -a $SCRATCH/bench_$RUN.log
echo "benchmark exit ${PIPESTATUS[0]}"
```

Each finished job prints one line. Per-job stderr goes to `$SCRATCH/logs/$BENCH_ID/$RUN/`. The result files
`results/bench/$BENCH_ID/$RUN/<tool>_<source>.json` are rewritten after every job.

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
$PY bench/run_bench.py --id $BENCH_ID --run-name $RUN --dry-run | tail -1   # "0 of 327 to run"
ls results/bench/$BENCH_ID/$RUN/              # {pricu,ricu}_{mimic,miiv,eicu,hirid,aumc}.json
make check PYTHON=$PY                         # includes the scan of every file under results/
$PY -m tables.make_tables --run results/bench/$BENCH_ID/$RUN --out-dir $SCRATCH/report
```

The run holds 327 jobs: pricu 36 per source (33 for eicu), ricu 30 per source. `make_tables` writes to the tracked
`out/` by default. `--out-dir` keeps the tables of a new run apart.

## SICdb add-on, 2026-12

This section adds SICdb (`sic`, version 1.0.6) to the three earlier Linux runs
`results/bench/epycmilan-62v-1t/prerelease-full-r1`, `-r2` and `-r3`. Each run comes from its own VM and holds one
repeat per job. The figures and tables pool them to n = 3. Each VM runs SICdb once and adds two result files to
its run. Everything else stays as in the earlier runs: machine id, settings (8 and 1 thread, `pricu_w4`), limits
(180 GB memory cap, 12 h / 4 h / 8 h), CPU binding and warm page cache.

Ground rules:

- **Data.** Do not open, print, `head` or `cat` raw or imported clinical data, do not load it interactively, and do
  not copy it off the machine. File and directory names and sizes are fine. If a log or error message shows data
  values, stop and do not quote it.
- **One heavy job at a time.** Imports and benchmark jobs run one after another, with nothing else heavy meanwhile.
- **Code stays as it is.** Commit only the two new result files. If code needs a fix, report it instead.

What is different for SICdb:

- Stock CRAN ricu 0.6.3 cannot import SICdb, so every ricu SICdb job runs patched, the import too. There is no
  stock-ricu row. [bench/README.md](README.md#jobs) gives the reason and lists the patches.
- With `--max-repeats 1` the benchmark has 22 jobs for SICdb: pricu 12 (import 2, load 7, grid 3) and ricu 10
  (import 2, load 6, grid 2).
- Per VM the work is the SICdb imports (pricu, ricu) once, then the benchmark for `sic`. The three VMs are
  independent and can run at the same time.

`N` below is the number of the run this VM produced (`prerelease-full-r$N`).

### A. Update the checkouts

Do this between runs, with nothing else running.

```bash
source ~/pricu-bench.env          # see Setup, Variables
export BENCH_ID=epycmilan-62v-1t
export N=1                        # 1, 2 or 3: this VM
export RUN=prerelease-full-r$N
git -C $PAPER fetch && git -C $PAPER switch main && git -C $PAPER pull --ff-only
git -C $PAPER status --short                                                      # empty (the local paths file is ignored)
```

The pricu tree must support SICdb. These four files must exist:

```bash
ls $PRICU_TREE/tests/comparison/r_scripts/source_overrides/sic.R $PRICU_TREE/tests/comparison/r_scripts/ricu_patch_sic.R \
   $PRICU_TREE/tests/comparison/r_scripts/ricu_patch_sic_windows.R $PRICU_TREE/src/pricu/config/data_sources/sic.json
grep -m1 __version__ $PRICU_TREE/src/pricu/__init__.py          # 0.1.0
```

If the tree is older, update it to the release tag or a later commit (see Setup, Code), e.g.
`git -C $PRICU_TREE fetch && git -C $PRICU_TREE checkout <tag or commit>`. Reinstall it with
`uv pip install --python $PY -e $PRICU_TREE` only if the version changed. The new `pricu_sic.json` and
`ricu_sic.json` then record their own `pricu.commit` and code hashes. This is expected, because the benchmark
compares versions only within one result file. Note the commit of both trees.

### B. SICdb raw files (version 1.0.6)

SICdb 1.0.6 is credentialed on PhysioNet (`https://physionet.org/content/sicdb/1.0.6/`, files at
`https://physionet.org/files/sicdb/1.0.6`). First check whether the files are already on the VM:

```bash
ls -la $RAW/sic 2>&1 | head -20          # names and sizes only
```

`$RAW/sic/` must hold exactly these eight files, flat and with the names as distributed:
`cases.csv.gz d_references.csv.gz data_float_h.csv.gz data_range.csv.gz data_ref.csv.gz laboratory.csv.gz
medication.csv.gz unitlog.csv.gz`. If they are missing, `pricu download sic --data-dir $RAW` fetches them into
`$RAW/sic/`. It needs PhysioNet credentials in `PHYSIONET_USER` and `PHYSIONET_PASSWORD` (environment only, never
in a file). Files stored elsewhere can be symlinked into `$RAW/sic/`. Check the layout as in "Data, Raw files",
with `s=sic`.

### C. Prepare the imports

This takes hours. Run the imports inside tmux, one after the other.

pricu, as in "Data, Imports", for `sic` only:

```bash
mkdir -p $DATA/pricu $SCRATCH/tmp
s=sic
$PY $PRICU_TREE/benchmarks/stages.py link-raw --source $s --raw-dir $RAW --scratch-dir $DATA/pricu
POLARS_MAX_THREADS=8 TMPDIR=$SCRATCH/tmp $PY -c "import sys, pricu; from pathlib import Path; pricu.import_src(sys.argv[1], data_dir=Path(sys.argv[2]), verbose=False)" $s $DATA/pricu
$PY $PRICU_TREE/benchmarks/stages.py count $DATA/pricu/$s     # {"tables": 8, ...}
```

ricu is imported patched, not with the stock command of "Data, Imports". This runs the benchmark's own import
stage under the SICdb wrapper, with the output directory `$DATA/ricu/sic`:

```bash
cd $PAPER
mkdir -p $DATA/ricu $SCRATCH/tmp/sic_out
$PY -c "import sys; from pathlib import Path; from bench.run_bench import mirror_raw; print(mirror_raw(Path(sys.argv[1]), Path(sys.argv[2])))" $RAW/sic $DATA/ricu/sic    # 8
TZ=UTC TMPDIR=$SCRATCH/tmp PRICU_PAPER_BENCH_R_DIR=$PAPER/bench/r \
  OMP_NUM_THREADS=8 R_DATATABLE_NUM_THREADS=8 \
  $RENV/bin/Rscript --vanilla $PRICU_TREE/tests/comparison/r_scripts/source_overrides/sic.R \
  $PAPER/bench/r/bench_import.R $RAW sic $SCRATCH/tmp/sic_out 1 $DATA/ricu $PRICU_TREE/benchmarks/workloads.json import 8
$RENV/bin/Rscript --vanilla bench/r/probe.R count $DATA/ricu/sic sic     # tables == expected_tables
rm -rf $SCRATCH/tmp/sic_out
```

The import prints one JSON line with timings and the names of the active patches, and no data. `"patches"` must
be non-empty and there must be no `"error"`. pricu `tables` must be 8, and ricu `tables` must equal
`expected_tables`. If the ricu import fails, do not change code. Report the exception class and the `where` field.

### D. Config

Add `sic` to `config/bench_paths.local.json` (git-ignored), with the same three directories as the other sources:

```bash
cd $PAPER
$PY - <<'EOF'
import json, os
e = os.environ
p = "config/bench_paths.local.json"
cfg = json.load(open(p))
cfg["sources"]["sic"] = {"raw": e["RAW"], "pricu": f"{e['DATA']}/pricu", "ricu": f"{e['DATA']}/ricu"}
json.dump(cfg, open(p, "w"), indent=2); open(p, "a").write("\n")
EOF
git status --short     # still empty
```

If the paths file of the earlier run is gone, write it as in "Paths file", with `sic` added to the source list.
Keep `lane_lock` null unless other jobs on the VM share a lock.

### E. Smoke, dry run, run

Use the same CPU binding as the earlier run. Its result files record it:

```bash
$PY - <<'EOF'
import json, os
d = json.load(open(f"results/bench/{os.environ['BENCH_ID']}/{os.environ['RUN']}/ricu_aumc.json"))
print({k: d["settings"][k] for k in ("numactl", "cpus_allowed_list", "mems_allowed_list", "mem_limit_bytes")})
EOF
```

The earlier runs used `numactl --cpunodebind=0 --membind=0` on CPUs 0-9 of a VM with one NUMA node. If the
earlier session restricted the CPUs with `taskset` or a cgroup, apply the same restriction. If that is unclear,
settle it before the run. In the commands below, `$BIND` stands for the binding, e.g.
`numactl --cpunodebind=0 --membind=0`.

```bash
cd $PAPER
$PY bench/run_bench.py --id $BENCH_ID --run-name $RUN --sources sic --max-repeats 1 --dry-run | tail -2
# expect "22 of 22 to run -> .../results/bench/epycmilan-62v-1t/prerelease-full-r$N"
$BIND $PY bench/run_bench.py --id $BENCH_ID --run-name smoke --smoke --sources sic \
   --workloads import load_hr --settings default --max-repeats 1
# expect four lines "sic ... ok" (pricu import, ricu patched import, pricu load_hr, ricu patched load_hr), exit 0
$BIND $PY bench/run_bench.py --id $BENCH_ID --run-name $RUN --sources sic --max-repeats 1 2>&1 | tee -a $SCRATCH/bench_sic_$RUN.log
echo "benchmark exit ${PIPESTATUS[0]}"
```

Run it in tmux. To resume, run the same command again (see "Resume and exit status"). Do not pass `--no-warm`
and do not drop caches. Use `--max-repeats` only as shown, and do not rerun the other five sources.

### F. Checks and commit

```bash
cd $PAPER
git status --short            # exactly: ?? results/bench/epycmilan-62v-1t/prerelease-full-rN/pricu_sic.json and ricu_sic.json
ls results/bench/$BENCH_ID/$RUN/              # the ten earlier files plus pricu_sic.json and ricu_sic.json
$PY bench/run_bench.py --id $BENCH_ID --run-name $RUN --sources sic --max-repeats 1 --dry-run | tail -1   # "0 of 22 to run"
$PY - results/bench/$BENCH_ID/$RUN <<'EOF'
import collections, json, pathlib, sys
for f in sorted(pathlib.Path(sys.argv[1]).glob("*_sic.json")):
    r = json.loads(f.read_text())
    runs = r["runs"]
    print(f.name, len(runs), dict(collections.Counter(x["status"] for x in runs)), "retried", len(r["retried_runs"]),
          "pricu", r["pricu"], "variants", sorted({str(x["variant"]) for x in runs}))
    for x in runs:
        print("  ", x["workload"], x["setting"], x["variant"], x["status"], round(x["wall_s"], 1), "s",
              round((x["peak_rss_bytes"] or 0) / 1e9, 2), "GB", "rows", x["rows"], "cols", x["cols"],
              {k: x["detail"].get(k) for k in ("check_failed", "error", "where", "tables", "expected_tables") if x["detail"].get(k) is not None})
EOF
make check PYTHON=$PY
```

Expected:

- `pricu_sic.json` holds 12 runs and `ricu_sic.json` 10 runs, all `ok`, with ricu variant `patched` only.
- `pricu.version` is 0.1.0, and the ricu import has `tables == expected_tables`.
- In every `load` cell, pricu and ricu report the same `rows`. `grid` rows and import columns can differ a little
  between the tools, because each builds its grid and its import tables in its own way.
- `make check` passes.

`timeout` and `killed_memory` are results. `error` is not: report it and do not change code.

Commit only the two files, on a branch of its own per VM, so the three VMs do not conflict:

```bash
cd $PAPER
git switch -c results/sicdb-r$N
git add results/bench/$BENCH_ID/$RUN/pricu_sic.json results/bench/$BENCH_ID/$RUN/ricu_sic.json
git status --short          # only these two files staged; nothing else modified
git commit -m "Benchmark results: $BENCH_ID, run $RUN, SICdb"
git push -u origin results/sicdb-r$N
```

Do not merge from the VM. Once the three branches are merged, `make figures` and `make tables` pick SICdb up from
these files.
