# Runbook: the ricu vs pricu benchmark campaign on a Linux server

For a coding agent on a Linux machine. Follow the steps in order; each one says what to check before you go on.
At the end you hand back result files and a short report (section 8). The campaign itself (jobs, settings,
measurement, limits, output schema) is described in [bench/README.md](README.md); read it once before you start.
This runbook only adds what is needed to set it up on a new machine and run it cleanly.

**SICdb add-on (2026-12):** to add SICdb to the existing Linux runs, skip to the section "SICdb add-on, 2026-12"
at the end of this file; it has its own commands and checks. The sections 1 to 9 are the full campaign and still
apply to it where the add-on refers to them.

The first target is `pex5` (two-socket Intel Xeon, Ubuntu 24.04, shared group server); the notes for it are in
the appendix. The reference run is `results/bench/m3ultra-256g/` (Apple M3 Ultra): open one of its files to see
what a complete result looks like (the keys; the numbers are not needed for anything here).

## 1. Rules

1. **Data.** Never open, print, `head` or `cat` raw or imported clinical data (MIMIC-III, MIMIC-IV, eICU, HiRID,
   AmsterdamUMCdb), never load it in an interactive session, never copy it off the machine. You may list file and
   directory *names* and sizes (metadata) to check a layout. The campaign writes only aggregates (timings, memory,
   row/column counts, statuses), and so do the checks below. If a log or error message shows data values, stop and
   tell the user; do not quote it.
2. **One heavy job at a time.** Imports and campaign jobs run one after another, never in parallel, and nothing else
   heavy of yours runs meanwhile (no tests, no builds, no second campaign).
3. **Commits.** Commit nothing except the result files `results/bench/<id>/<run-name>/*.json`, on a new branch of
   ratschlab/pricu-paper. No code, config or doc changes; if something in the code needs fixing, report it instead.
4. **Remotes.** Push only to ratschlab/pricu-paper. Never push to any other repository, never merge a PR.
5. **No AI attribution.** No `Co-Authored-By` or similar trailers in commits, no "Generated with ..." lines in PR
   bodies, issues or comments.
6. **No root changes without the user.** Do not use `sudo` unless the user explicitly asks you to (governor: section 6, item 1).

## 2. Prerequisites and sizing

| Resource | Needed | Notes |
|---|---|---|
| CPU | at least 8 logical CPUs (after NUMA binding) | the `default` setting uses 8 threads |
| RAM | about 135 GB free while the largest job runs; more is better | largest peaks on the Mac: ricu `aumc` import about 89 GB, pricu `hirid` import about 67 GB; a job is flagged `noisy` if, before it starts, less than 1.5 x its peak is available |
| Memory cap | `limits.mem_limit_gb` in `config/bench.json`: 180 GB | summed RSS of the job's process tree; see below if the machine has less RAM |
| Disk, raw files | about 170 GB for the five sources (hirid and aumc are most of it) | read only |
| Disk, imports | about 60 GB pricu Parquet + about 40 GB ricu fst | prepared once (section 4) |
| Disk, scratch | 60 GB free before each import job, 130 GB before the aumc import, 30 GB before any other job | checked by the campaign; a job without enough space is skipped (exit 3) |
| Disk, software | about 5 GB (R env, venv, pricu tree) | local disk, not NFS: interpreter and package start-up is inside the measurement |
| Time | the Mac needed about 15 h for four sources (about 17 h of measured job time with MIMIC-III); plan for 2 to 3 days on an older server | ricu imports took up to about 1.5 h each on the Mac; preparing the imports (section 4) takes several more hours |

All data directories and the scratch directory must be on a local disk. The campaign refuses a scratch directory on
tmpfs (RAM) and warns on a network file system.

**Memory cap.** On a machine with less than about 200 GB of RAM, lower `limits.mem_limit_gb` in
`config/bench.json` to the RAM minus about 16 GB *before the first job of the run* (it cannot change within a
run), and say so in the report. Do not commit that change. A job that goes over the cap is killed and recorded
with status `killed_memory` and its limit; tables show it as `> limit`. That is a result, not an error. A cap
above the physical RAM is worse: the kernel's OOM killer then ends the job first, which is recorded as `killed`
(retried once, then left as is).

## 3. Setup

### 3.1 Variables

Pick the locations once and use them in every command below (put them in `~/pricu-bench.env` and `source` it in
every new shell). All on local disks; check with `findmnt -T <dir> -o TARGET,FSTYPE,SOURCE` (the FSTYPE must not
be `nfs*`, `tmpfs`, `cifs`).

```bash
export WORK=$HOME/pricu-release                 # code: pricu-paper and the pricu release tree
export PAPER=$WORK/pricu-paper
export PRICU_TREE=$WORK/pricu-tree              # pricu 0.1.0 (3.3)
export RENV=$HOME/miniconda3/envs/pricu-cran063 # R environment (3.5); adjust to your conda location
export RAW=/path/to/raw                         # holds mimic/ miiv/ eicu/ hirid/ aumc/ with the raw files
export DATA=/path/to/bench-data                 # $DATA/pricu/<source>, $DATA/ricu/<source> (section 4)
export SCRATCH=/path/to/bench-scratch           # campaign scratch: import jobs, logs, locks
export PY=$PAPER/.venv/bin/python
export BENCH_ID=pex5                            # machine label (section 5)
export RUN=final                                # run name (section 5)
unset POLARS_MAX_THREADS                        # the campaign sets it per job
```

### 3.2 pricu-paper

```bash
git clone git@github.com:ratschlab/pricu-paper.git $PAPER   # or: git -C $PAPER fetch && git -C $PAPER switch main && git -C $PAPER pull --ff-only
git -C $PAPER log --oneline -1
git -C $PAPER status --short                                 # must be empty
```

Check: the checkout is `main` at or after `c37614b` (contains the symlink fix of PR #6 and the psutil pin). Do not
pull or change the checkout while a run is in progress.

### 3.3 pricu 0.1.0

The benchmark measures pricu 0.1.0. Until it is tagged, it is the release tree from the release build, which is not
in any repository yet:

- **Before the tag:** the user copies the release tree to the machine, e.g. from the build machine
  `rsync -a --delete --exclude .git/ --exclude __pycache__/ --exclude htmlcov/ --exclude '*.egg-info/'
  <release tree>/ <host>:<$PRICU_TREE>/`. If `$PRICU_TREE` does not exist, stop and ask the user for it.
- **After the tag:** `git clone git@github.com:ratschlab/pricu.git $PRICU_TREE && git -C $PRICU_TREE checkout <tag>`.

A copied tree has no git history, so the results record `pricu.commit` as null (as the Mac run did); a checkout
of the tag records the commit.

Check:

```bash
grep -m1 __version__ $PRICU_TREE/src/pricu/__init__.py                      # 0.1.0
ls $PRICU_TREE/benchmarks                 # compare.py machine.py measure.py run.py stages.py workloads.json
ls $PRICU_TREE/tests/comparison/r_scripts/source_overrides   # aumc.R eicu.R hirid.R miiv.R mimic.R (+ demos)
```

### 3.4 Python environment

Python 3.11 (the Mac run used 3.11.14). With [uv](https://docs.astral.sh/uv/) (no root needed):

```bash
cd $PAPER
uv venv .venv --python 3.11
uv pip install --python .venv/bin/python -r env/requirements.txt -e $PRICU_TREE
```

Without uv, any Python 3.11 works the same way (`python3.11 -m venv .venv`, then
`.venv/bin/pip install -r env/requirements.txt -e $PRICU_TREE`); a conda env with `python=3.11` can provide
the interpreter. One venv serves both the campaign runner and the pricu stages.

### 3.5 R environment and ricu 0.6.3

The R side is R 4.3.3 from conda-forge with the package versions of the Mac run (`env/r-environment.yml`), plus
CRAN ricu 0.6.3, which is not on conda-forge. If there is no conda, install Miniforge in your home first
(`curl -fsSLO https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh &&
bash Miniforge3-Linux-x86_64.sh -b -p $HOME/miniforge3`, then use `$HOME/miniforge3/bin/conda` below and set
`RENV=$HOME/miniforge3/envs/pricu-cran063`).

```bash
CONDA=$HOME/miniconda3/bin/conda            # or $HOME/miniforge3/bin/conda; mamba works the same way
$CONDA env create -f $PAPER/env/r-environment.yml -p $RENV

# ricu 0.6.3 from CRAN (pure R, no compiler needed), checked against its SHA-256
mkdir -p $SCRATCH && cd $(mktemp -d -p $SCRATCH)
curl -fsSLO https://cran.r-project.org/src/contrib/Archive/ricu/ricu_0.6.3.tar.gz \
  || curl -fsSLO https://cran.r-project.org/src/contrib/ricu_0.6.3.tar.gz
echo "c2fb9a467f05c1c0bb39a1edcea2c02d399a837b7a750d720136bcb115b2ca23  ricu_0.6.3.tar.gz" | sha256sum -c -
$RENV/bin/R CMD INSTALL ricu_0.6.3.tar.gz
```

Use a new environment. Do not reuse an older ricu environment (`ricu` 0.6.0 and other versions are refused by the
campaign).

### 3.6 Verify

```bash
cd $PAPER
$PY -c "import sys, pricu, polars, pyarrow, psutil; print(sys.version.split()[0], pricu.__version__, polars.__version__, pyarrow.__version__, psutil.__version__)"
# expect: 3.11.x 0.1.0 2.1.0 24.0.0 7.2.2
$RENV/bin/Rscript --vanilla bench/r/probe.R session
# expect JSON with "r":"4.3.3", ricu 0.6.3, data.table 1.17.8, fst 0.9.8, fstcore 0.10.0, readr 2.1.5,
# vroom 1.6.5, jsonlite 2.0.0, prt 0.2.1, backports 1.5.0, "openmp":{"datatable":true,"fst":true}
make check PYTHON=$PY      # all tests pass
```

Stop and fix anything that differs before going on.

## 4. Data

### 4.1 Raw files

| source | dataset | version |
|---|---|---|
| `mimic` | MIMIC-III | 1.4 |
| `miiv` | MIMIC-IV | 2.2 |
| `eicu` | eICU-CRD | 2.0 |
| `hirid` | HiRID | 1.1.1 |
| `aumc` | AmsterdamUMCdb | 1.0.2 |

(`config/bench.json`, `source_versions`). `$RAW/<source>/` holds the files as distributed (the layout
`pricu download` produces; MIMIC-IV with `hosp/` and `icu/`, HiRID with `observation_tables/` and
`pharma_records/`). Symlinked directories are fine. Do not write anything into `$RAW`. If you do not know where
the raw files are on this machine, ask the user; do not search the disks for them.

Check the layout against pricu's source config without reading any data (file names only):

```bash
for s in mimic miiv eicu hirid aumc; do
  $PY -c "import sys; from pricu.config.loader import load_src_cfg; from pricu.data.importer import _format_expected_layout; print(_format_expected_layout(load_src_cfg(sys.argv[1])))" $s | head -15
  ls $RAW/$s | head -15
done
```

### 4.2 Why the imports are prepared separately

The campaign's `import` jobs import from `$RAW` into `$SCRATCH/jobs/<job>/` and delete the result after counting it,
so they leave nothing behind. The `load_*` and `grid` jobs read existing imports from `<pricu>/<source>/` and
`<ricu>/<source>/` of the paths file. Prepare both once, with the same pricu and ricu versions as the benchmark,
one at a time, before the campaign. Temporary files go to `$SCRATCH/tmp` (on pex5 `/tmp` is RAM).

### 4.3 pricu imports (Parquet)

```bash
mkdir -p $DATA/pricu $SCRATCH/tmp
for s in mimic eicu miiv hirid aumc; do
  $PY $PRICU_TREE/benchmarks/stages.py link-raw --source $s --raw-dir $RAW --scratch-dir $DATA/pricu
  POLARS_MAX_THREADS=8 TMPDIR=$SCRATCH/tmp $PY -c "import sys, pricu; from pathlib import Path; pricu.import_src(sys.argv[1], data_dir=Path(sys.argv[2]), verbose=False)" $s $DATA/pricu
  $PY $PRICU_TREE/benchmarks/stages.py count $DATA/pricu/$s     # {"tables": .., "rows": .., "cols": ..}
done
```

`link-raw` symlinks the raw files into `$DATA/pricu/<source>/` (it fails if that directory already exists; remove
an unfinished one first), and the importer writes the Parquet files next to the links.

### 4.4 ricu imports (fst)

The raw tree is mirrored with real directories and file links (the campaign's own `mirror_raw`), so ricu writes
only into `$DATA/ricu`. Import is stock ricu, as in the campaign.

```bash
cd $PAPER
mkdir -p $DATA/ricu
for s in mimic eicu miiv hirid aumc; do
  $PY -c "import sys; from pathlib import Path; from bench.run_campaign import mirror_raw; print(mirror_raw(Path(sys.argv[1]), Path(sys.argv[2])))" $RAW/$s $DATA/ricu/$s
  TMPDIR=$SCRATCH/tmp RICU_SRC_LOAD= $RENV/bin/Rscript --vanilla -e 'a <- commandArgs(TRUE); data.table::setDTthreads(8L); ricu::import_src(a[1], data_dir = a[2], force = TRUE, verbose = FALSE)' $s $DATA/ricu/$s
  $RENV/bin/Rscript --vanilla bench/r/probe.R count $DATA/ricu/$s $s   # tables must equal expected_tables
done
```

Both loops run for hours (ricu imports up to about 1.5 h per source on the Mac, longer on an older CPU): run them
inside tmux (section 6, item 5), one loop after the other. Check: for every source, pricu `tables` > 0 and ricu
`tables == expected_tables`. Put only these counts in the
report, nothing else from the data.

## 5. Config

Write `config/bench_paths.local.json` (git-ignored; template `config/bench_paths.example.json`). Use absolute
paths:

| field | value |
|---|---|
| `python` | `$PY`, the venv Python with pricu (runs the pricu stages) |
| `rscript` | `$RENV/bin/Rscript` (called by absolute path, not through `conda run`) |
| `pricu_benchmarks` | `$PRICU_TREE/benchmarks` (later: `external/pricu/benchmarks` at the tag) |
| `ricu_r_scripts` | `$PRICU_TREE/tests/comparison/r_scripts` (ricu patches and source wrappers) |
| `scratch` | `$SCRATCH` (local disk; job directories, logs, run locks) |
| `lane_lock` | `null`, unless the user names a lock directory shared with other pricu jobs on this machine |
| `sources.<s>.raw` | `$RAW` (the *parent* of `<s>/`) |
| `sources.<s>.pricu` | `$DATA/pricu` |
| `sources.<s>.ricu` | `$DATA/ricu` |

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
git status --short     # still empty (the file is ignored)
```

- **`BENCH_ID`** is the machine label written into every result (`--id`); it is the directory name under
  `results/bench/`. Use `pex5` on pex5. No host name, user name or path is stored otherwise.
- **`RUN`** is the run name (`--run-name`, directory under `results/bench/$BENCH_ID/`). Use `final` for the
  paper's run (as on the Mac), unless the user says otherwise. Always pass it explicitly: the default is the UTC date, which changes overnight.
- **`lane_lock`**: with a directory set, each job takes it (`mkdir`) and waits while another process holds it, so the
  campaign can share the machine with other pricu jobs that use the same lock. `--no-lock` ignores it.

## 6. Linux hygiene for clean timings

Do these checks before each source and record the answers for the report. The machine record (CPU, RAM, NUMA,
governor, CPU and memory binding, storage, load before and after) is written into every result file
automatically; you only have to make the conditions as good as the machine allows.

1. **CPU governor.** `cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort | uniq -c`. `performance`
   is best. Changing it needs root (`sudo cpupower frequency-set -g performance`): ask the user, do not do it
   yourself. If it stays as it is, that is fine; it is recorded (`settings.cpu_governor`).
2. **Other load.** `uptime`, `top -b -n 1 | head -20`, `free -g`. A job is flagged `noisy` if, in the second before
   it starts, more than 10 % of the CPUs it may use are busy, or less than 1.5 x its peak memory is available. Noisy
   runs are kept and reported, not rerun. If the machine is busy (load well above 10 % of the cores), wait or ask
   the user before you start a source. Never stop other people's processes.
3. **NUMA.** On a multi-socket machine (`lscpu | grep -i numa`), run the whole campaign bound to one node so that
   threads and memory stay local:
   `numactl --cpunodebind=0 --preferred=0 <command>`. `--preferred` keeps memory on node 0 but falls back to the
   other node instead of failing when node 0 is full (on a shared server, `--membind=0` could get a job OOM-killed).
   Use the same binding for every invocation of a run; the binding is recorded (`settings.numactl`,
   `cpus_allowed_list`, `mems_allowed_list`), and with it the busy-CPU check counts only the node's CPUs.
4. **Page cache.** Keep the configured policy (`warm`: the inputs of a source and tool are read once before its
   first job). Do not pass `--no-warm`, do not drop caches.
5. **Detach.** Run the campaign inside `tmux` (or `screen`, or `nohup`), so that a lost connection does not stop it
   (the campaign stops on SIGHUP and SIGTERM). Keep a log with `tee`.
6. **Environment.** No `POLARS_MAX_THREADS`, `OMP_NUM_THREADS`, `OMP_THREAD_LIMIT` or `R_DATATABLE_NUM_THREADS*`
   in your shell (`env | grep -E 'POLARS|OMP|THREAD'` prints nothing). The campaign sets the thread variables per
   job.

## 7. Run

Run the campaign script directly, as on the Mac. `make bench BENCH_ID=... RUN_NAME=... SOURCES=...` is equivalent
(it unsets the Makefile's `POLARS_MAX_THREADS` for the runner, so the record matches the Mac run).

### 7.1 Dry run

```bash
cd $PAPER
$PY bench/run_campaign.py --id $BENCH_ID --run-name $RUN --dry-run | tail -3
# expect "327 of 327 to run -> .../results/bench/<id>/<run>"   (mimic 66, miiv 66, eicu 63, hirid 66, aumc 66)
```

The dry run checks the config, the paths file and the raw directories. It does not check the R environment or the
imports; the smoke run does.

### 7.2 Smoke run

Three short jobs on full MIMIC-III (`load_hr`, pricu, patched ricu, stock ricu; one repeat), written to
`$SCRATCH/smoke/` instead of `results/`:

```bash
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_campaign.py --id $BENCH_ID --run-name smoke --smoke --sources mimic \
    --workloads load_hr --settings default --max-repeats 1
```

Check: three lines `mimic ... load_hr t8 w1 #0: ok ...` on stderr, exit status 0. This also checks ricu 0.6.3,
the harness patches (`patched` vs `stock`), the thread settings and both imports of `mimic`. Leave the smoke
directory alone; it is not part of the results.

### 7.3 Full campaign, one source at a time

Same `$RUN` for all sources; one invocation per source lets you check each (8.1) and the machine load (6) before
the next. The smaller sources go first.

Order: `mimic`, `eicu`, `miiv`, `hirid`, `aumc`. For each source, inside tmux (`tmux new -s pricu-bench`, later
`tmux attach -t pricu-bench`):

```bash
source ~/pricu-bench.env && cd $PAPER
numactl --cpunodebind=0 --preferred=0 \
  $PY bench/run_campaign.py --id $BENCH_ID --run-name $RUN --sources mimic 2>&1 | tee -a $SCRATCH/campaign_$RUN.log
echo "campaign exit ${PIPESTATUS[0]}"
```

Each finished job prints one line (`source tool [variant] workload tN wM #repeat: status wall s GB [noisy]`).
Per-job stderr goes to `$SCRATCH/logs/$BENCH_ID/$RUN/<job>.log`. The result files
`results/bench/$BENCH_ID/$RUN/<tool>_<source>.json` are rewritten after every job.

### 7.4 Resume, exit statuses, job statuses

- **Resume:** run the same command again with the same `--id` and `--run-name`; finished jobs are skipped. The
  campaign refuses to continue a run if the pricu version, the R packages, the harness, the R stage scripts, the
  measurement code, the limits, the page-cache policy or the hardware differ (start a new `--run-name` only if the
  user agrees). It does not check the NUMA binding: keep it the same yourself.
- **Exit 0:** all jobs of this invocation are done; the last stdout line is the result directory.
- **Exit 3:** at least one job was skipped because the scratch disk had too little free space (the jobs are
  listed). Free space (only your own files: e.g. leftover `$SCRATCH/jobs/`, `$SCRATCH/tmp/`), then resume.
- **Exit 1 with a message:** a check failed before or between jobs (paths, versions, locks); see section 9.
- **Exit 129 / 143:** stopped by SIGHUP / SIGTERM; resume.

| job status | meaning | what to do |
|---|---|---|
| `ok` | finished, output checked | nothing |
| `timeout` | over the time limit (12 h import, 4 h load, 8 h grid) | nothing; a result (`> limit`) |
| `killed_memory` | over the memory cap | nothing; a result (`> limit`); report it |
| `killed` | killed from outside (OOM killer, someone else) | rerun once automatically; if still `killed`, report it |
| `error` | non-zero exit, or the output check failed (`detail.check_failed`: `threads`, `variant`, `count`, `tables`; or `detail.error` and `detail.where`, the exception class and function) | find the cause (section 9), fix the environment (not the code), then resume with `--retry-errors` |

`--retry-errors` reruns only errors of earlier sessions; the earlier records move to `retried_runs`. Do not use it
for `timeout` or `killed_memory`; those are final.

### 7.5 The ricu comparison (not part of the campaign)

The same setup (pricu tree, R environment, raw files, paths file) also runs pricu's comparison with ricu
(README, "The ricu comparison"). Run it only if the user asks, after the campaign has finished, one source at a
time and inside tmux:

```bash
cd $PAPER
make comparison SET=full SOURCES=mimic PYTHON=$PY COMPARISON_ARGS=--dry-run   # checks R 4.3.3 + ricu 0.6.3, counts the tests
make comparison SET=full SOURCES=mimic PYTHON=$PY 2>&1 | tee -a $SCRATCH/comparison_full.log
```

It takes the tree from `ricu_r_scripts` and the raw files from `sources.<s>.raw`, and writes JUnit XML and logs to
`$SCRATCH/comparison/runs/full/`, its cache to `$SCRATCH/comparison/cache/` (both imports again, so plan the disk
space for it). Do not commit any of it. Hand back only the outcome counts it prints; leave out `PARITY=1` unless
the user asks for it (it rewrites `results/parity/parity_matrix.csv`).

## 8. Validate and hand back

### 8.1 Checks

```bash
cd $PAPER
$PY bench/run_campaign.py --id $BENCH_ID --run-name $RUN --dry-run | tail -1   # "0 of 327 to run"
ls results/bench/$BENCH_ID/$RUN/                                               # 10 files: {pricu,ricu}_{mimic,miiv,eicu,hirid,aumc}.json
$PY - results/bench/$BENCH_ID/$RUN <<'EOF'
import collections, json, pathlib, sys
run = pathlib.Path(sys.argv[1])
machine = None
for f in sorted(run.glob("*.json")):
    r = json.loads(f.read_text())
    runs = r["runs"]
    st = dict(collections.Counter(x["status"] for x in runs))
    print(f"{f.name}: {len(runs)} runs {st} noisy={sum(x['noisy'] for x in runs)} "
          f"retried={len(r['retried_runs'])} sessions={len(r['sessions'])}")
    for x in runs:
        if x["status"] != "ok":
            d = x["detail"]
            print("   ", x["workload"], x["setting"], x["variant"], "r", x["repeat"], x["status"],
                  {k: d.get(k) for k in ("check_failed", "error", "where") if d.get(k)})
    machine = machine or (r["machine"], r["settings"], r.get("deps"), r["pricu"])
m, s, deps, pricu = machine
hw, os_ = m["hardware"], m["os"]
print("hardware:", {k: hw[k] for k in ("model", "cpu_model", "sockets", "physical_cores",
      "logical_cpus", "smt", "max_mhz", "numa_nodes", "ram_bytes")})
print("os:", os_["version"], os_["kernel"], os_["arch"])
print("storage:", {k: (v["fs_type"], v["network"], v["ssd"]) for k, v in m["storage"].items()})
print("speed settings:", {k: s.get(k) for k in ("page_cache", "mem_limit_bytes", "polars_max_threads_env",
      "cpu_governor", "cpus_allowed_list", "mems_allowed_list", "numactl")})
print("pricu:", pricu)
print("null hardware/os fields:", [k for k, v in {**hw, **os_}.items() if v is None])
EOF
make check PYTHON=$PY      # includes the scan of every file under results/ (no local paths, no small cells)
```

Expected: 327 runs in total (pricu 36 per source, 33 for eicu; ricu 30 per source); the Linux fields filled
(`cpu_model`, `sockets`, `numa_nodes`, `cpu_governor`, `cpus_allowed_list`, `numactl` when bound; `model` and
`firmware` may be null if DMI is not readable); storage not `nfs`/`tmpfs`; `pricu.version` 0.1.0.

### 8.2 Medians (for the report)

`tables/make_tables.py` writes into `out/` by default, which is tracked; write to scratch instead:

```bash
$PY -m tables.make_tables --run results/bench/$BENCH_ID/$RUN --out-dir $SCRATCH/report
$PY - $SCRATCH/report/bench_summary.csv <<'EOF'
import csv, sys
cell = {}
for r in csv.DictReader(open(sys.argv[1])):
    tool = r["tool"] + (f" {r['variant']}" if r["variant"] else "")
    v = f"{r['wall_s_median']} s / {r['peak_rss_gb_median']} GB"
    if r["lower_bound"] not in ("", "0"):
        v = "> " + v
    cell.setdefault((r["source"], r["workload"], r["setting"]), {})[tool] = v
tools = ["pricu", "ricu patched", "ricu stock"]
print("| source | workload | setting | " + " | ".join(tools) + " |")
print("|---|---|---|" + "---|" * len(tools))
for (s, w, st), c in sorted(cell.items()):
    print(f"| {s} | {w} | {st} | " + " | ".join(c.get(t, "") for t in tools) + " |")
EOF
```

### 8.3 Commit and PR

```bash
cd $PAPER
git switch -c results/$BENCH_ID-$RUN
git add results/bench/$BENCH_ID/$RUN/*.json
git status --short          # only these files staged; nothing else modified
git commit -m "Benchmark results: $BENCH_ID, run $RUN"
git push -u origin results/$BENCH_ID-$RUN
gh pr create -R ratschlab/pricu-paper --base main --head results/$BENCH_ID-$RUN \
  --title "Benchmark results: $BENCH_ID, run $RUN" --body-file $SCRATCH/report.md
```

Do not merge. If you cannot push, stop after the commit and tell the user where the files are
(`results/bench/$BENCH_ID/$RUN/`).

### 8.4 Report

Write `$SCRATCH/report.md` (PR body) and send the same text back as your final message:

```markdown
## Benchmark run <BENCH_ID> / <RUN>

Machine: <cpu_model>, <sockets> sockets, <physical_cores> cores / <logical_cpus> threads, <numa_nodes> NUMA nodes,
<RAM GB> GB; <os version>, kernel <kernel>. Governor: <governor>. Binding: <numactl command or none>.
Storage (fs type, SSD): raw <..>, data <..>, scratch <..>. Memory cap: <GB> (changed from 180? why).
Versions: pricu <version> (<commit or release tree>), Python <..>, polars <..>; R <..>, ricu <..>, data.table <..>,
fst <..>. pricu-paper commit <sha>.

Prepared imports: pricu tables per source <..>; ricu tables / expected per source <..>.

| file | runs | statuses | noisy | retried |
|---|---|---|---|---|
| pricu_mimic.json | .. | ok .. | .. | .. |
| ... | | | | |

Over a limit (timeout / killed_memory): <none, or job list with limit>
Errors: <none, or job list with check_failed / error class and what was done>
Sessions: <invocations, interruptions, resumes, exit-3 skips>
Machine load: <busy or quiet; other users' jobs; anything unusual>

<medians table from 8.2>

Notes: <deviations from this runbook, open problems>
```

No data values, no paths outside the repository, no host names other than the `BENCH_ID`.

## 9. Troubleshooting

| symptom | cause | fix |
|---|---|---|
| `no raw files for miiv` at the first ricu miiv import | checkout before PR #6: symlinked raw directories (MIMIC-IV `hosp/`, `icu/`) were not followed | fixed on `main` since `6518d7b`; update the checkout (between runs, not during one) |
| `ModuleNotFoundError: No module named 'psutil'` at the first job | venv without psutil (needed for the memory cap) | `uv pip install --python $PY -r env/requirements.txt` |
| `ricu 0.6.0 found, 0.6.3 expected` (or another version) at the first ricu job | `rscript` points at an older R environment | build the environment of 3.5 and point `rscript` at it |
| ricu jobs `error` with `check_failed: ["threads"]` | data.table, fst or readr report other thread counts than the job asked for: no OpenMP (`probe.R session` shows `"openmp":{"datatable":false}`), `OMP_THREAD_LIMIT` or a thread variable in the environment, or fewer than 8 CPUs in the affinity mask | compare `detail.threads_set` / `threads_after` with the job; fix the environment (R env from 3.5, clean variables, binding to a node with at least 8 CPUs), then resume with `--retry-errors` |
| pricu jobs `error` with `check_failed: ["threads"]` | the Polars thread pool differs from `POLARS_MAX_THREADS` | check the affinity mask (`taskset -p $$`, at least 8 CPUs) |
| `check_failed: ["variant"]` | the harness wrapper did not activate the patches, or a stock run reported patches | check `ricu_r_scripts` points at the release tree's `tests/comparison/r_scripts` |
| import `error` with `count` or `tables` | the import output could not be counted, or ricu wrote fewer tables than it has raw files for | check the raw layout (4.1) and the job log in `$SCRATCH/logs/` (exception class only; do not quote data) |
| `error` on every load/grid job of a source with `FileNotFoundError` or similar in `detail.error` | the prepared import is missing or incomplete | redo 4.3 or 4.4 for that source, then `--retry-errors` |
| `<file>: <x> differs from the earlier session` | versions or limits changed in the middle of a run | restore the previous state, or start a new `--run-name` with the user's agreement |
| `another campaign is writing ...` | a second invocation for the same run (or a stale one still running) | `ps -ef | grep run_campaign`; never run two at once |
| `scratch dir is on tmpfs (RAM)` / warning about a network file system | scratch on `/tmp` or NFS | move `scratch` to a local disk |
| `no <raw>/<source> directory` | `raw` in the paths file is not the parent of `<source>/` | fix the paths file |
| `make check` fails in `test_no_local_paths` | a path got into a result file | do not commit; report it |

## SICdb add-on, 2026-12

Task: run the SICdb (`sic`, version 1.0.6) campaign on the three Linux VMs, **one repetition per VM**, and report
the numbers. The three earlier runs `results/bench/epycmilan-62v-1t/prerelease-full-r1`, `-r2`, `-r3` (one
repetition each, pooled to n = 3 per cell by the paper's figures and tables) get two new files each. Everything
else is as in the earlier Linux campaign: same machine id, same settings (8 and 1 thread, `pricu_w4`), same
limits (180 GB memory cap, 12 h / 4 h / 8 h), same binding, warm page cache. Rules 1 to 5 of section 1 apply
(no data values anywhere; one heavy job at a time; commit only result files; no AI attribution).

What is different for SICdb:

- ricu cannot import SICdb stock (CRAN ricu 0.6.3: the table configuration does not match the raw column names, and
  the `rawdata` column of `data_float_h` crashes the import). So **every ricu SICdb job runs patched**, the import
  too (`ricu_import_patched` in `config/bench.json`), with the harness wrapper `source_overrides/sic.R` from the
  pricu tree. There is no stock-ricu row for SICdb. The wrapper applies the in-memory patches `merge_ranges`,
  `fill_gaps`, `urine24`, `sic_cfg`, `sic_dict`, `sic_import`, `qsofa_empty`, `sic_win`, `sic_origin`, `sic_dur`
  (files `ricu_patches.R`, `ricu_patch_sic.R`, `ricu_patch_sic_windows.R`); the installed ricu is not modified.
- With `--max-repeats 1` the campaign has **22 jobs** for SICdb: pricu 12 (import 2, load 7, grid 3), ricu 10
  (import 2, load 6, grid 2).
- Per VM the work is: SICdb imports (pricu, ricu) once, then the campaign for `sic`. One VM after the other is
  not required; the three VMs are independent machines.

Set `N` to the number of this VM's run (1, 2 or 3; the user tells you which VM is which, and it must be the VM
that produced `prerelease-full-r$N`).

### A. Update the checkouts (between runs, nothing else running)

```bash
source ~/pricu-bench.env          # as in 3.1; then:
export BENCH_ID=epycmilan-62v-1t
export N=1                        # 1, 2 or 3: this VM
export RUN=prerelease-full-r$N
git -C $PAPER fetch && git -C $PAPER switch main && git -C $PAPER pull --ff-only   # or the branch bench/sicdb if not merged yet
git -C $PAPER status --short                                                      # empty (the local paths file is ignored)
```

`pricu-tree` must contain SICdb: the release tree at or after the commit the user names (or the tag), and
```bash
ls $PRICU_TREE/tests/comparison/r_scripts/source_overrides/sic.R $PRICU_TREE/tests/comparison/r_scripts/ricu_patch_sic.R \
   $PRICU_TREE/tests/comparison/r_scripts/ricu_patch_sic_windows.R $PRICU_TREE/src/pricu/config/data_sources/sic.json
grep -m1 __version__ $PRICU_TREE/src/pricu/__init__.py          # 0.1.0
```
must list all four files. If the tree on the VM is older, update it (3.3: copy from the build machine or
`git -C $PRICU_TREE fetch && git -C $PRICU_TREE checkout <tag or commit>`); if you do not know which, ask. Then
`$PY -m pip`-free check: `uv pip install --python $PY -e $PRICU_TREE` is only needed if the version changed.
Because the tree is newer than the one of the earlier files, the new `pricu_sic.json` / `ricu_sic.json` record
their own `pricu.commit` and code hashes; that is expected (the campaign only compares within one result file).
Report the commit of both trees.

### B. SICdb raw files (version 1.0.6)

SICdb 1.0.6 is credentialed on PhysioNet (`https://physionet.org/content/sicdb/1.0.6/`, files at
`https://physionet.org/files/sicdb/1.0.6`). First look for files that already exist on the VM (ask the user; do not
search the disks):

```bash
ls -la $RAW/sic 2>&1 | head -20          # names and sizes only
```

`$RAW/sic/` must hold exactly these eight files, flat (no sub-directories), uncompressed names as distributed:
`cases.csv.gz d_references.csv.gz data_float_h.csv.gz data_range.csv.gz data_ref.csv.gz laboratory.csv.gz
medication.csv.gz unitlog.csv.gz` (`data_float_h.csv.gz` is the large one). If they are not there and the user has
given you PhysioNet credentials in `PHYSIONET_USER` and `PHYSIONET_PASSWORD` (environment only, never in a file),
`pricu download sic --data-dir $RAW` (pricu's downloader; it writes into `$RAW/sic/`) fetches them; otherwise
ask the user where they are and symlink them into `$RAW/sic/`. Never open the files. Check the layout the way
section 4.1 does, with `s=sic`.

### C. Prepare the imports (hours; inside tmux, one after the other)

pricu (as 4.3, for `sic` only):

```bash
mkdir -p $DATA/pricu $SCRATCH/tmp
s=sic
$PY $PRICU_TREE/benchmarks/stages.py link-raw --source $s --raw-dir $RAW --scratch-dir $DATA/pricu
POLARS_MAX_THREADS=8 TMPDIR=$SCRATCH/tmp $PY -c "import sys, pricu; from pathlib import Path; pricu.import_src(sys.argv[1], data_dir=Path(sys.argv[2]), verbose=False)" $s $DATA/pricu
$PY $PRICU_TREE/benchmarks/stages.py count $DATA/pricu/$s     # {"tables": 8, ...}
```

ricu (**patched**, not the stock command of 4.4): the campaign's own import stage under the SICdb wrapper, with the
output directory `$DATA/ricu/sic`:

```bash
cd $PAPER
mkdir -p $DATA/ricu $SCRATCH/tmp/sic_out
$PY -c "import sys; from pathlib import Path; from bench.run_campaign import mirror_raw; print(mirror_raw(Path(sys.argv[1]), Path(sys.argv[2])))" $RAW/sic $DATA/ricu/sic    # 8
TZ=UTC TMPDIR=$SCRATCH/tmp PRICU_PAPER_BENCH_R_DIR=$PAPER/bench/r \
  OMP_NUM_THREADS=8 R_DATATABLE_NUM_THREADS=8 \
  $RENV/bin/Rscript --vanilla $PRICU_TREE/tests/comparison/r_scripts/source_overrides/sic.R \
  $PAPER/bench/r/bench_import.R $RAW sic $SCRATCH/tmp/sic_out 1 $DATA/ricu $PRICU_TREE/benchmarks/workloads.json import 8
$RENV/bin/Rscript --vanilla bench/r/probe.R count $DATA/ricu/sic sic     # tables == expected_tables
rm -rf $SCRATCH/tmp/sic_out
```

The import command prints one JSON line (timings, `"patches"` listing the ten patch names, no data); it must
show `"patches"` non-empty and no `"error"`. Check: pricu `tables` is 8 and the ricu `tables` equals
`expected_tables`. If the ricu import fails with an exception class, do not change code: report the class and the
`where` field.

### D. Config

Add `sic` to `config/bench_paths.local.json` (git-ignored), next to the other sources and with the same
three directories as for them (`raw` is the parent of `sic/`):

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

If `config/bench_paths.local.json` of the earlier campaign is gone, write it as in section 5 (now with `sic` in the
source list). Keep `lane_lock` null unless the user says otherwise.

### E. Smoke, dry run, run

Use the same CPU binding as the earlier runs, recorded in their result files (the earlier files say
`numactl --cpunodebind=0 --membind=0` and `cpus_allowed_list` 0-9; the VM has one NUMA node and 62 vCPUs).
Print what the earlier file recorded and reproduce it:

```bash
$PY - <<'EOF'
import json, os
d = json.load(open(f"results/bench/{os.environ['BENCH_ID']}/{os.environ['RUN']}/ricu_aumc.json"))
print({k: d["settings"][k] for k in ("numactl", "cpus_allowed_list", "mems_allowed_list", "mem_limit_bytes")})
EOF
```

If the earlier session used `taskset` or a cgroup for the 10 CPUs, apply the same one; if you cannot tell, ask
the user before the run. Then (call this `$BIND`, e.g. `numactl --cpunodebind=0 --membind=0`):

```bash
cd $PAPER
$PY bench/run_campaign.py --id $BENCH_ID --run-name $RUN --sources sic --max-repeats 1 --dry-run | tail -2
# expect "22 of 22 to run -> .../results/bench/epycmilan-62v-1t/prerelease-full-r$N"
$BIND $PY bench/run_campaign.py --id $BENCH_ID --run-name smoke --smoke --sources sic \
   --workloads import load_hr --settings default --max-repeats 1
# expect four lines "sic ... ok" (pricu import, ricu patched import, pricu load_hr, ricu patched load_hr), exit 0
$BIND $PY bench/run_campaign.py --id $BENCH_ID --run-name $RUN --sources sic --max-repeats 1 2>&1 | tee -a $SCRATCH/campaign_sic_$RUN.log
echo "campaign exit ${PIPESTATUS[0]}"
```

Run it in tmux. Resume = same command again (section 7.4). Do not pass `--no-warm`; do not drop caches. Do not
use `--max-repeats` for anything else, and do not run the other five sources again.

### F. Checks and report

```bash
cd $PAPER
git status --short            # exactly: ?? results/bench/epycmilan-62v-1t/prerelease-full-rN/pricu_sic.json and ricu_sic.json
ls results/bench/$BENCH_ID/$RUN/              # the ten earlier files plus pricu_sic.json and ricu_sic.json
$PY bench/run_campaign.py --id $BENCH_ID --run-name $RUN --sources sic --max-repeats 1 --dry-run | tail -1   # "0 of 22 to run"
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

Expected: `pricu_sic.json` 12 runs, `ricu_sic.json` 10 runs, all `ok`, ricu variant `patched` only,
`pricu.version` 0.1.0, ricu import `tables == expected_tables`, `rows` of pricu and ricu equal in every load cell
(same work; grid rows differ by well under 1 %, ricu import has one more column than pricu, as on the Mac), `make check` passes. Statuses `timeout`/`killed_memory` are results; `error` is not
(section 9; do not change code).

Report back (same style as 8.4, for this add-on only): VM and `N`; pricu tree commit; machine load; per run
(r$N) the table of workload, setting, tool, wall time (s) and peak RSS (GB) for the 22 jobs (the printout above,
plus the medians of the three VMs once you have all three: per cell the mean of the three VMs, pricu and ricu, and
the ratios ricu/pricu); statuses and `rows`/`cols` agreement; any import `tables` mismatch; deviations (binding,
memory cap).

Commit and push as in 8.3 but with the branch `results/sicdb-r$N` and the message
`Benchmark results: epycmilan-62v-1t, run prerelease-full-r$N, SICdb`; only the two files
`results/bench/$BENCH_ID/$RUN/{pricu,ricu}_sic.json` are staged. The three VMs use three branches, so they do not
conflict. Do not merge. The paper's figures and tables pick SICdb up from these files (`make figures`,
`make tables`, run by the user after the three branches are merged).

## Appendix: pex5

Checked read-only on 2026-12-02; re-check, things change on a shared server.

- 2 x Intel Xeon E5-2640 v4 (Broadwell, 2.4 GHz, turbo 3.4 GHz), 20 cores / 40 threads, 2 NUMA nodes (node 0:
  CPUs 0-9 and 20-29), 503 GB RAM, SATA SSDs. Ubuntu 24.04.5 LTS, kernel 6.8. Bound to node 0, the campaign has
  20 logical CPUs, so a job is `noisy` when more than 2 of them are busy.
- Shared group server: other users' jobs were running (load average about 4, a large part of the RAM in use, but
  more than 300 GB available). The 180 GB memory cap can stay. Expect noisy runs; check load before each source.
- Governor `ondemand` (driver `intel_cpufreq`), turbo on; changing it needs sudo (ask the user).
- `/tmp` is tmpfs (RAM): always set `TMPDIR` to a disk directory for the import preparation; never put `scratch`
  there. The home directory was on the local root disk, which had little free space (about 30 GB): enough for the
  code and environments, not for data. The large local volumes are under `/mnt` and `/raid0` (one had about 590 GB
  free); put `$DATA` and `$SCRATCH` on one with at least 300 GB free (450 GB if the raw files are copied there too).
- No R and no conda on `PATH`; a Miniconda (conda 25.5) is in the home directory, with conda-forge configured.
  An older environment there has ricu 0.6.0: do not use it; create `pricu-cran063` from `env/r-environment.yml`.
- Python: system 3.12; uv is installed in `~/.local/bin` (not on `PATH` in non-interactive shells) and already has
  CPython 3.11.14, the version of the Mac run.
- `numactl`, `numastat`, `tmux`, `screen`, `git`, `gh` (logged in, ssh) are installed.
- Not checked: where the raw files are on pex5 (ask the user), whether the pricu release tree is there (3.3).
