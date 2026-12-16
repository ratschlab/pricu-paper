"""Run the ricu-vs-pricu benchmark, one job at a time.

    python bench/run_bench.py --id m3ultra-256g --dry-run
    python bench/run_bench.py --id m3ultra-256g --sources mimic
    python bench/run_bench.py --id m3ultra-256g --run-name 2026-11-26     # resume that run

A job is one measured process: source x tool x workload x setting x variant x
repeat. The job list comes from config/bench.json, the paths from
config/bench_paths.local.json (see config/bench_paths.example.json).

Both tools are measured with pricu's benchmarks/measure.py. pricu runs
benchmarks/stages.py, ricu runs bench/r/bench_<stage>.R. Both read the same
workloads.json. Results go to results/bench/<id>/<run-name>/<tool>_<source>.json
(the schema of pricu's benchmarks/run.py plus tool, variant and setting),
rewritten after every job. A job already in those files is skipped, so an
interrupted run continues where it stopped. A job killed from outside
(status ``killed``) is tried once more. Timeouts and memory kills are results
and are kept.

With ``lane_lock`` set in the paths file, each job holds that lock while it
runs and while its inputs are read into the page cache. The lock is shared
with other heavy jobs on the machine, such as comparison runs. See
bench/README.md.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import warnings
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BENCH_R = ROOT / "bench" / "r"
CONFIG = ROOT / "config" / "bench.json"
PATHS = ROOT / "config" / "bench_paths.local.json"
SCHEMA = 1
TOOLS = ("pricu", "ricu")
STAGE_ORDER = {"import": 0, "load": 1, "grid": 2}
VARIANT_ORDER = {None: 0, "patched": 0, "stock": 1}
FINAL = {"ok", "error", "timeout", "killed_memory"}
JOB_TZ = "UTC"  # time zone of every measured process (see BenchRun.command)
RICU_VERSION = "0.6.3"


# --- job list ----------------------------------------------------------------


@dataclass(frozen=True)
class Job:
    source: str
    tool: str
    workload: str
    stage: str
    setting: str
    threads: int
    n_workers: int
    variant: str | None  # ricu: "patched" or "stock"; pricu: None
    repeat: int

    @property
    def key(self) -> tuple[Any, ...]:
        return (
            self.source,
            self.tool,
            self.workload,
            self.threads,
            self.n_workers,
            self.variant,
            self.repeat,
        )

    @property
    def id(self) -> str:
        v = f".{self.variant}" if self.variant else ""
        return (
            f"{self.source}.{self.tool}.{self.workload}.t{self.threads}"
            f".w{self.n_workers}{v}.r{self.repeat}"
        )


def run_key(run: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(
        run.get(k)
        for k in ("source", "tool", "workload", "threads", "n_workers", "variant", "repeat")
    )


def plan_jobs(
    cfg: dict[str, Any],
    workloads: dict[str, dict[str, Any]],
    sources: list[str],
    *,
    tools: Iterable[str] = TOOLS,
    only_workloads: Iterable[str] | None = None,
    only_settings: Iterable[str] | None = None,
    only_variants: Iterable[str] | None = None,
    max_repeats: int | None = None,
) -> list[Job]:
    """All jobs of the benchmark for *sources*, in the order they run.

    Order: source, stage (import, load, grid), workload, setting, repeat, then
    tool and variant. The tools alternate, and which goes first flips with each
    repeat, so that slow drift and cache history affect both tools alike.
    """
    tools = list(tools)
    wl_names = [w for w in cfg["workloads"] if only_workloads is None or w in set(only_workloads)]
    unknown = sorted(set(wl_names) - set(workloads))
    if unknown:
        raise SystemExit(f"workloads not in workloads.json: {unknown}")
    settings = list(cfg["settings"].items())
    combos = [(s["threads"], s["n_workers"]) for _, s in settings]
    if len(set(combos)) != len(combos):
        raise SystemExit("two settings with the same threads and n_workers")
    stock = cfg["ricu_stock"]
    jobs = []

    def reps(n: int) -> range:
        return range(min(n, max_repeats) if max_repeats else n)

    for src in sources:
        for wl in wl_names:
            stage = workloads[wl]["stage"]
            for sname, s in settings:
                if only_settings is not None and sname not in set(only_settings):
                    continue
                if wl not in s.get("workloads", wl_names):
                    continue
                if [src, wl] in s.get("exclude", []):
                    continue
                nw = s["n_workers"]
                if stage == "import" and nw != 1:
                    continue
                for tool in s["tools"]:
                    if tool not in tools:
                        continue
                    if tool == "ricu" and nw != 1:
                        raise SystemExit(f"setting {sname}: ricu has no n_workers")
                    if tool == "pricu":
                        variants = [(None, cfg["repeats"]["pricu"][stage])]
                    elif stage == "import":
                        # stock ricu cannot import some sources (sic), so those run patched
                        iv = "patched" if src in cfg.get("ricu_import_patched", []) else "stock"
                        variants = [(iv, cfg["repeats"]["ricu"]["import"])]
                    else:
                        variants = [("patched", cfg["repeats"]["ricu"][stage])]
                        if sname == stock["setting"] and src not in stock.get("exclude_sources", []):
                            variants.append(("stock", stock["repeats"]))
                    for variant, n in variants:
                        if (
                            only_variants is not None
                            and variant is not None
                            and variant not in set(only_variants)
                        ):
                            continue
                        for rep in reps(n):
                            jobs.append(
                                Job(src, tool, wl, stage, sname, s["threads"], nw, variant, rep)
                            )
    s_idx = {name: i for i, (name, _) in enumerate(settings)}
    w_idx = {w: i for i, w in enumerate(wl_names)}
    src_idx = {s: i for i, s in enumerate(sources)}
    t_idx = {t: i for i, t in enumerate(TOOLS)}
    jobs.sort(
        key=lambda j: (
            src_idx[j.source],
            STAGE_ORDER[j.stage],
            w_idx[j.workload],
            s_idx[j.setting],
            j.repeat,
            t_idx[j.tool] if j.repeat % 2 == 0 else -t_idx[j.tool],
            VARIANT_ORDER[j.variant],
        )
    )
    return jobs


def finished(
    runs: list[dict[str, Any]], max_killed: int, retry_errors: bool = False
) -> set[tuple[Any, ...]]:
    """Keys of jobs that need no (further) run.

    A job is finished once it has a final status (ok, error, timeout,
    killed_memory) or has been killed from outside *max_killed* times. With
    *retry_errors*, ``error`` does not count as final.
    """
    final = FINAL - {"error"} if retry_errors else FINAL
    killed: dict[tuple[Any, ...], int] = {}
    done = set()
    for r in runs:
        k = run_key(r)
        if r["status"] in final:
            done.add(k)
        elif r["status"] == "killed":
            killed[k] = killed.get(k, 0) + 1
    return done | {k for k, n in killed.items() if n >= max_killed}


# --- lane lock ---------------------------------------------------------------


class LaneLock:
    """A directory lock (``mkdir``) shared with other heavy jobs on this machine (``lane_lock``).

    The owner file holds this process's pid first. The lock is removed only if
    it still names this pid.
    """

    def __init__(self, path: Path | None, label: str, poll_s: float = 20) -> None:
        self.path, self.label, self.poll_s = path, label, poll_s

    def acquire(self, what: str) -> None:
        if self.path is None:
            return
        waited = False
        while True:
            try:
                self.path.mkdir()
                break
            except FileExistsError:
                if not waited:
                    print(f"waiting for lane lock {self.path.name}", file=sys.stderr, flush=True)
                    waited = True
                time.sleep(self.poll_s)
        stamp = datetime.now().strftime("%F %T")
        try:
            (self.path / "owner").write_text(f"{os.getpid()} {self.label} {what} {stamp}\n")
        except BaseException:
            shutil.rmtree(self.path, ignore_errors=True)
            raise

    def release(self) -> None:
        if self.path is None:
            return
        try:
            owner = (self.path / "owner").read_text().split()
        except OSError:
            return
        if owner[:1] != [str(os.getpid())]:
            warnings.warn("lane lock is held by another process; left alone", stacklevel=2)
            return
        shutil.rmtree(self.path, ignore_errors=True)


# --- helpers -----------------------------------------------------------------


def load_bench_modules(path: Path) -> dict[str, ModuleType]:
    """measure, machine, compare, stages and run from pricu's benchmarks/ at *path*."""
    if not (path / "measure.py").is_file():
        raise SystemExit(f"no measure.py in {path} (set pricu_benchmarks in the paths file)")
    sys.path.insert(0, str(path))
    return {
        m: importlib.import_module(m) for m in ("measure", "machine", "compare", "stages", "run")
    }


def mirror_raw(src: Path, dst: Path) -> int:
    """Recreate the tree under *src* in *dst* with real directories and file symlinks.

    Skips import outputs (.parquet, .fst) and dot files, so that ricu writes only
    into *dst* and starts from raw files. Symlinked directories are followed (e.g.
    MIMIC-IV's ``hosp`` and ``icu`` linked from a download tree). A directory already
    visited through another link is skipped, so a link cycle cannot loop. Returns the
    number of links.
    """
    n = 0
    seen = {Path(src).resolve()}
    for root, dirs, files in os.walk(src, followlinks=True):
        keep_dirs = []
        for d in sorted(dirs):
            real = Path(root, d).resolve()
            if not d.startswith(".") and real not in seen:
                seen.add(real)
                keep_dirs.append(d)
        dirs[:] = keep_dirs
        rel = Path(root).relative_to(src)
        keep = [
            f
            for f in sorted(files)
            if not f.startswith(".") and not f.endswith((".parquet", ".fst"))
        ]
        if not keep:
            continue
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for f in keep:
            (dst / rel / f).symlink_to(Path(root, f).resolve())
            n += 1
    return n


def file_hashes(paths: Iterable[Path]) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in paths if p.is_file()}


def git_state(path: Path) -> dict[str, Any]:
    def git(*a: str) -> str | None:
        try:
            r = subprocess.run(["git", "-C", str(path), *a], capture_output=True, text=True)
        except OSError:
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    commit = git("rev-parse", "HEAD")
    dirty = git("status", "--porcelain", "--untracked-files=no")
    return {"commit": commit, "dirty": bool(dirty) if commit else None}


def r_session(rscript: str) -> dict[str, Any]:
    out = subprocess.run(
        [rscript, "--vanilla", str(BENCH_R / "probe.R"), "session"],
        capture_output=True,
        text=True,
        check=True,
        timeout=300,
    ).stdout
    info: dict[str, Any] = json.loads(out.strip().splitlines()[-1])
    return info


def summarize(compare: ModuleType, runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """pricu's compare.summarize, per variant (it does not know variants)."""
    out = []
    for variant in sorted({r.get("variant") for r in runs}, key=str):
        for row in compare.summarize([r for r in runs if r.get("variant") == variant]):
            out.append({**row, "variant": variant})
    return out


def write_json(path: Path, res: dict[str, Any], compare: ModuleType) -> None:
    res["summary"] = summarize(compare, res["runs"])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, indent=1) + "\n")
    tmp.replace(path)


def free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 1e9


# --- benchmark run -------------------------------------------------------------


class BenchRun:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.cfg: dict[str, Any] = json.loads(args.config.read_text())
        self.paths: dict[str, Any] = json.loads(args.paths.read_text())
        bench_dir = (ROOT / self.paths["pricu_benchmarks"]).resolve()
        self.mods = load_bench_modules(bench_dir)
        self.workloads_file = bench_dir / "workloads.json"
        self.workloads = self.mods["stages"].load_workloads(self.workloads_file)
        self.r_scripts = (ROOT / self.paths["ricu_r_scripts"]).resolve()
        self.python = self.paths["python"]
        self.rscript = self.paths["rscript"]
        self.scratch = Path(self.paths["scratch"])
        lock = self.paths.get("lane_lock")
        self.lock = LaneLock(Path(lock) if lock and not args.no_lock else None, args.lock_label)
        lim = self.cfg["limits"]
        self.timeouts = {st: h * 3600 for st, h in lim["timeout_h"].items()}
        self.mem_limit = int(lim["mem_limit_gb"] * 1e9)
        self.warmed: set[tuple[str, ...]] = set()
        if args.smoke:
            self.out_dir = self.scratch / "smoke" / args.id / args.run_name
        else:
            self.out_dir = ROOT / "results" / "bench" / args.id / args.run_name
        self.log_dir = self.scratch / "logs" / args.id / args.run_name
        self.results: dict[tuple[str, str], dict[str, Any]] = {}
        self.software: dict[str, dict[str, Any]] = {}
        self.done: set[tuple[Any, ...]] = set()

    # result files

    def result_path(self, tool: str, source: str) -> Path:
        return self.out_dir / f"{tool}_{source}.json"

    def lock_run_dir(self) -> None:
        """Hold an exclusive lock on the run directory for this invocation."""
        locks = self.scratch / "locks"
        locks.mkdir(parents=True, exist_ok=True)
        name = f"{self.out_dir.parent.name}_{self.out_dir.name}.lock"
        self._run_lock = open(locks / name, "w")  # noqa: SIM115
        try:
            fcntl.flock(self._run_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"another benchmark run is writing {self.out_dir}") from None

    def load_existing(self, jobs: list[Job]) -> None:
        for tool, src in sorted({(j.tool, j.source) for j in jobs}):
            p = self.result_path(tool, src)
            if p.exists():
                res = json.loads(p.read_text())
                if res["machine"]["id"] != self.args.id or res.get("tool") != tool:
                    raise SystemExit(f"{p.name} belongs to another machine or tool")
                self.results[(tool, src)] = res

    def policy(self) -> dict[str, Any]:
        return {
            "page_cache": "as_found" if self.args.no_warm else "warm",
            "timeouts_s": self.timeouts,
            "mem_limit_bytes": self.mem_limit,
        }

    def software_of(self, tool: str) -> dict[str, Any]:
        if tool not in self.software:
            m = self.mods["machine"]
            sw = m.software(self.python)
            rec: dict[str, Any] = {"pricu": sw["pricu"]}
            code = {
                "paper": git_state(ROOT),
                "bench_r": file_hashes(sorted(BENCH_R.glob("*.R"))),
                "runner": file_hashes([Path(__file__)]),
                "pricu_benchmarks": {
                    **git_state(self.workloads_file.parent),
                    "files": file_hashes(
                        sorted(self.workloads_file.parent.glob("*.py")) + [self.workloads_file]
                    ),
                },
            }
            if tool == "pricu":
                rec["deps"] = sw["deps"]
            else:
                r = r_session(self.rscript)
                if r["packages"]["ricu"] != RICU_VERSION:
                    raise SystemExit(f"ricu {r['packages']['ricu']} found, {RICU_VERSION} expected")
                rec["deps"] = {"r": r["r"], **r["packages"], "blas": r["blas"]}
                rec["r"] = r
                rec["harness"] = {
                    **git_state(self.r_scripts),
                    "files": file_hashes(
                        sorted(self.r_scripts.glob("ricu_patch*.R"))
                        + sorted((self.r_scripts / "source_overrides").glob("*.R"))
                    ),
                }
            rec["code"] = code
            self.software[tool] = rec
        return self.software[tool]

    def result_for(self, job: Job) -> dict[str, Any]:
        key = (job.tool, job.source)
        sw = self.software_of(job.tool)
        res = self.results.get(key)
        if res is not None:
            old, new = res.get("code", {}), sw["code"]
            same = {
                "pricu": res.get("pricu") == sw["pricu"],
                "deps": res.get("deps") == sw["deps"],
                "harness": res.get("harness") == sw.get("harness"),
                "bench_r": old.get("bench_r") == new["bench_r"],
                "measure code": (old.get("pricu_benchmarks") or {}).get("files")
                == new["pricu_benchmarks"]["files"],
                "limits or page cache": all(
                    res["settings"].get(k) == v for k, v in self.policy().items()
                ),
            }
            for k, ok in same.items():
                if not ok:
                    raise SystemExit(
                        f"{self.result_path(*key).name}: {k} differs from the earlier session; "
                        "use a new --run-name instead of mixing versions"
                    )
            if res["machine"]["hardware"] != self.hardware:
                raise SystemExit(f"{self.result_path(*key).name}: hardware differs")
            if self.session_start not in [s["started"] for s in res["sessions"]]:
                res["sessions"].append(
                    {"started": self.session_start, "load_start": self.load_start, "load_end": None}
                )
            return res
        m = self.mods["machine"]
        src_paths = self.paths["sources"][job.source]
        dirs = {"data": src_paths[job.tool], "raw": src_paths["raw"], "scratch": self.scratch}
        storage = {role: m.storage(Path(d)) for role, d in dirs.items() if d}
        res = {
            "schema": SCHEMA,
            "tool": job.tool,
            "created": self.session_start,
            **sw,
            "machine": {
                "id": self.args.id,
                "hardware": self.hardware,
                "os": self.os_info,
                "storage": storage,
                "load": {"start": self.load_start, "end": None},
                "noisy": m.is_noisy(self.load_start, None),
            },
            "settings": {
                "settings": self.cfg["settings"],
                "repeats": self.cfg["repeats"][job.tool],
                **self.policy(),
                **m.speed_settings(),
                "tz": JOB_TZ,
            },
            "workloads": self.workloads,
            "sessions": [
                {"started": self.session_start, "load_start": self.load_start, "load_end": None}
            ],
            "runs": [],
            "retried_runs": [],
        }
        if job.tool == "ricu":
            res["settings"]["r_thread_env"] = sorted(r_thread_env(1))
            res["settings"]["ricu_stock"] = self.cfg["ricu_stock"]
        self.results[key] = res
        return res

    # one job

    def warm(self, job: Job) -> None:
        if self.args.no_warm:
            return
        src = self.paths["sources"][job.source]
        run = self.mods["run"]
        if job.stage == "import":
            key, files = ("raw", job.source), run._files(Path(src["raw"]) / job.source)
            files = [f for f in files if f.suffix not in (".parquet", ".fst")]
        elif job.tool == "pricu":
            key = ("pricu", job.source)
            files = run._files(Path(src["pricu"]) / job.source, ".parquet")
        else:
            key = ("ricu", job.source)
            d = Path(src["ricu"]) / job.source
            files = run._files(d, ".fst") if d.is_dir() else []
        if key not in self.warmed:
            run.warm(files)
            self.warmed.add(key)

    def command(self, job: Job, job_dir: Path) -> tuple[list[str], dict[str, str], Path | None]:
        """Command and environment of the measured process, and the import dir if any."""
        src = self.paths["sources"][job.source]
        # Every job runs in UTC. ricu builds the MIMIC-IV patient-level origin in the local
        # time zone and pricu works in UTC, so R must not depend on the machine's setting.
        env = dict(os.environ) | {"TZ": JOB_TZ}
        import_dir = None
        if job.stage == "import":
            env["TMPDIR"] = str(job_dir / "tmp")  # temp files of the import land in scratch
            (job_dir / "tmp").mkdir()
        if job.tool == "pricu":
            env["POLARS_MAX_THREADS"] = str(job.threads)
            stages = str(self.workloads_file.parent / "stages.py")
            cmd = [
                self.python,
                stages,
                "run",
                job.workload,
                "--source",
                job.source,
                "--n-workers",
                str(job.n_workers),
                "--workloads-file",
                str(self.workloads_file),
            ]
            if job.stage == "import":
                import_dir = job_dir / "import"
                import_dir.mkdir()
                link = [
                    self.python,
                    stages,
                    "link-raw",
                    "--source",
                    job.source,
                    "--raw-dir",
                    src["raw"],
                    "--scratch-dir",
                    str(import_dir),
                ]
                subprocess.run(link, check=True, stdout=subprocess.DEVNULL)
            cmd += ["--data-dir", str(import_dir or src["pricu"])]
            return cmd, env, import_dir
        env.update(r_thread_env(job.threads))
        env["PRICU_PAPER_BENCH_R_DIR"] = str(BENCH_R)
        ricu_dir = Path(src["ricu"])
        if job.stage == "import":
            import_dir = ricu_dir = job_dir / "import"
            if mirror_raw(Path(src["raw"]) / job.source, import_dir / job.source) == 0:
                raise SystemExit(f"no raw files for {job.source}")
        cmd = [self.rscript, "--vanilla"]
        if job.variant == "patched":
            wrapper = self.r_scripts / "source_overrides" / f"{job.source}.R"
            if not wrapper.is_file():
                raise SystemExit(f"no harness wrapper for {job.source}")
            cmd.append(str(wrapper))
        interval = self.workloads[job.workload].get("interval_h", 1)
        (job_dir / "out").mkdir()
        cmd += [
            str(BENCH_R / f"bench_{job.stage}.R"),
            src["raw"],
            job.source,
            str(job_dir / "out"),
            f"{interval:g}",
            str(ricu_dir),
            str(self.workloads_file),
            job.workload,
            str(job.threads),
        ]
        return cmd, env, import_dir

    def count_import(self, job: Job, import_dir: Path) -> dict[str, Any]:
        d = import_dir / job.source
        if job.tool == "pricu":
            cmd = [self.python, str(self.workloads_file.parent / "stages.py"), "count", str(d)]
        else:
            cmd = [self.rscript, "--vanilla", str(BENCH_R / "probe.R"), "count", str(d), job.source]
        out = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=3600).stdout
        counted: dict[str, Any] = json.loads(out.strip().splitlines()[-1])
        return counted

    def run_job(self, job: Job) -> dict[str, Any]:
        m = self.mods["machine"]
        job_dir = self.scratch / "jobs" / job.id
        shutil.rmtree(job_dir, ignore_errors=True)
        job_dir.mkdir(parents=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        try:
            cmd, env, import_dir = self.command(job, job_dir)
            before = m.load_snapshot()
            with open(self.log_dir / f"{job.id}.log", "w") as log:
                rec = self.mods["measure"].measure(
                    cmd,
                    env=env,
                    timeout=self.timeouts[job.stage],
                    mem_limit_bytes=self.mem_limit,
                    stderr=log,
                )
            if import_dir is not None and rec["status"] == "ok":
                try:
                    counted = self.count_import(job, import_dir)
                except (subprocess.SubprocessError, ValueError, IndexError) as exc:
                    counted = {"count_error": type(exc).__name__}  # keep the timing
                rec["result"] = {**(rec["result"] or {}), **counted}
        finally:
            shutil.rmtree(job_dir, ignore_errors=True)
        result = rec.pop("result") or {}
        run: dict[str, Any] = {
            "source": job.source,
            "source_version": self.cfg["source_versions"].get(job.source),
            "tool": job.tool,
            "stage": job.stage,
            "workload": job.workload,
            "setting": job.setting,
            "variant": job.variant,
            "threads": job.threads,
            "n_workers": job.n_workers,
            "repeat": job.repeat,
            **rec,
            "rows": result.pop("rows", None),
            "cols": result.pop("cols", None),
            "detail": result,
            "load_before": {
                k: before[k] for k in ("busy_cpus", "usable_cpus", "mem_available_bytes", "loadavg")
            },
            "finished": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        run["noisy"] = m.is_noisy(before, run["peak_rss_bytes"])
        check_run(job, run)
        return run

    def record(self, job: Job, run: dict[str, Any]) -> None:
        res = self.result_for(job)
        keep, moved = [], []
        for r in res["runs"]:  # an earlier record of a job that runs again: killed or retried error
            (moved if run_key(r) == job.key else keep).append(r)
        res["runs"] = [*keep, run]
        res["retried_runs"] += moved
        # --retry-errors applies to errors of earlier sessions only, not to this attempt
        self.done = finished(
            [r for x in self.results.values() for r in x["runs"] + x["retried_runs"]],
            self.cfg["max_attempts_killed"],
        )
        if job.key not in self.done and run["status"] != "killed":
            raise RuntimeError(f"{job.id}: not finished after status {run['status']}")
        write_json(self.result_path(job.tool, job.source), res, self.mods["compare"])

    def disk_ok(self, job: Job) -> bool:
        lim = self.cfg["limits"]
        need = lim["disk_floor_gb"]
        if job.stage == "import":
            per = lim["import_min_free_gb"]
            need = max(need, per.get(job.source, per["default"]))
        free = free_gb(self.scratch)
        if free < need:
            print(f"skip {job.id}: {free:.0f} GB free < {need} GB", file=sys.stderr, flush=True)
            return False
        return True

    def attempt(self, job: Job) -> dict[str, Any] | None:
        """One run of *job* under the shared lock, or ``None`` if skipped for disk space."""
        try:
            self.lock.acquire(job.id)
            if not self.disk_ok(job):
                return None
            self.result_for(job)  # creates the file record, checks versions on resume
            self.warm(job)
            return self.run_job(job)
        finally:
            self.lock.release()

    def run(self, jobs: list[Job]) -> int:
        m = self.mods["machine"]
        self.session_start = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.hardware, self.os_info = m.hardware(), m.os_info()
        self.load_start = m.load_snapshot()
        self.scratch.mkdir(parents=True, exist_ok=True)
        m.check_storage("scratch", m.storage(self.scratch))
        self.out_dir.mkdir(parents=True, exist_ok=True)
        skipped = []
        try:
            for job in jobs:
                while job.key not in self.done:
                    run = self.attempt(job)
                    if run is None:
                        skipped.append(job.id)
                        break
                    self.record(job, run)
                    print(progress(run), file=sys.stderr, flush=True)
        finally:
            end = m.load_snapshot()
            for (tool, src), res in self.results.items():
                for s in res["sessions"]:
                    if s["started"] == self.session_start:
                        s["load_end"] = end
                res["machine"]["load"]["end"] = end
                res["machine"]["noisy"] = res["machine"]["noisy"] or any(
                    r["noisy"] for r in res["runs"]
                )
                if res["runs"] or res["retried_runs"]:
                    write_json(self.result_path(tool, src), res, self.mods["compare"])
        if skipped:
            print(
                f"{len(skipped)} job(s) skipped for disk space; rerun with the same "
                f"--run-name to do them: {skipped}",
                file=sys.stderr,
            )
            return 3
        print(self.out_dir)
        return 0


def r_thread_env(threads: int) -> dict[str, str]:
    """Thread caps for the R process. The stage scripts also set them explicitly."""
    t = str(threads)
    return {
        "R_DATATABLE_NUM_THREADS": t,
        "OMP_NUM_THREADS": t,
        "OPENBLAS_NUM_THREADS": t,
        "VROOM_THREADS": t,
    }


def check_run(job: Job, run: dict[str, Any]) -> None:
    """Turn an ``ok`` run into ``error`` if its output does not match the job.

    Checked: the thread settings the stage reports, the active ricu patches
    against the variant, and for an import that its output could be counted
    (ricu: every table with raw files was written). The timing is kept and the
    reason goes into ``detail.check_failed``.
    """
    d = run["detail"]
    if run["status"] != "ok":
        return
    failed = []
    if job.tool == "pricu":
        if d.get("polars_threads") != job.threads:
            failed.append("threads")
    else:
        want = {"datatable": job.threads, "fst": job.threads, "readr": job.threads}
        if d.get("threads_set") != want or d.get("threads_after") != want:
            failed.append("threads")
        if bool(d.get("patches")) != (job.variant == "patched"):
            failed.append("variant")
    if job.stage == "import":
        if "count_error" in d or d.get("tables") is None:
            failed.append("count")
        elif job.tool == "ricu" and d["tables"] != d.get("expected_tables"):
            failed.append("tables")
    if failed:
        run["status"] = "error"
        d["check_failed"] = failed
        warnings.warn(f"{job.id}: check failed: {failed}", stacklevel=2)


def progress(run: dict[str, Any]) -> str:
    gb = (run["peak_rss_bytes"] or 0) / 1e9
    v = f" {run['variant']}" if run["variant"] else ""
    return (
        f"{run['source']} {run['tool']}{v} {run['workload']} t{run['threads']} "
        f"w{run['n_workers']} #{run['repeat']}: {run['status']} {run['wall_s']:.1f} s {gb:.2f} GB"
        + (" noisy" if run["noisy"] else "")
    )


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--id", required=True, help="machine label (no host name)")
    ap.add_argument("--sources", nargs="+", help="default: the sources in the config")
    ap.add_argument("--tools", nargs="+", choices=TOOLS, default=list(TOOLS))
    ap.add_argument("--workloads", nargs="+")
    ap.add_argument("--settings", nargs="+")
    ap.add_argument("--variants", nargs="+", choices=("patched", "stock"), help="ricu only")
    ap.add_argument("--max-repeats", type=int, help="cap the repeats of the config")
    ap.add_argument(
        "--run-name",
        default=datetime.now(UTC).strftime("%Y-%m-%d"),
        help="result subdirectory; reuse it to resume (default: UTC date)",
    )
    ap.add_argument("--config", type=Path, default=CONFIG)
    ap.add_argument("--paths", type=Path, default=PATHS)
    ap.add_argument("--no-warm", action="store_true", help="do not pre-read input files")
    ap.add_argument("--retry-errors", action="store_true", help="run jobs with status error again")
    ap.add_argument("--no-lock", action="store_true", help="ignore lane_lock in the paths file")
    ap.add_argument("--lock-label", default="pricu-paper-bench")
    ap.add_argument(
        "--smoke",
        action="store_true",
        help="write to <scratch>/smoke/ instead of results/ (required for demos)",
    )
    ap.add_argument("--dry-run", action="store_true", help="list the jobs and their state")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    demos = [s for s in args.sources or [] if s.endswith("_demo")]
    if demos and not args.smoke:
        raise SystemExit(f"demo sources only with --smoke (no demo numbers in results/): {demos}")
    # The whole benchmark runs in UTC, so R calls outside the measured jobs (probes,
    # import counts) see the same time zone as the jobs.
    os.environ["TZ"] = JOB_TZ
    if hasattr(time, "tzset"):
        time.tzset()
    bench_run = BenchRun(args)
    sources = args.sources or bench_run.cfg["sources"]
    missing = [s for s in sources if s not in bench_run.paths["sources"]]
    if missing:
        raise SystemExit(f"no paths for {missing} in {args.paths}")
    jobs = plan_jobs(
        bench_run.cfg,
        bench_run.workloads,
        sources,
        tools=args.tools,
        only_workloads=args.workloads,
        only_settings=args.settings,
        only_variants=args.variants,
        max_repeats=args.max_repeats,
    )
    no_raw = sorted(
        {
            j.source
            for j in jobs
            if j.stage == "import"
            and not (Path(bench_run.paths["sources"][j.source]["raw"]) / j.source).is_dir()
        }
    )
    if no_raw:
        raise SystemExit(f"no <raw>/<source> directory for {no_raw} (raw is the parent)")
    if not args.dry_run:
        bench_run.lock_run_dir()
    bench_run.load_existing(jobs)
    runs = [r for res in bench_run.results.values() for r in res["runs"] + res["retried_runs"]]
    bench_run.done = finished(runs, bench_run.cfg["max_attempts_killed"], args.retry_errors)
    if args.dry_run:
        for j in jobs:
            print(("done " if j.key in bench_run.done else "todo ") + j.id)
        print(
            f"{sum(j.key not in bench_run.done for j in jobs)} of {len(jobs)} to run -> {bench_run.out_dir}"
        )
        return 0

    def stop(signum: int, _frame: Any) -> None:
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    return bench_run.run(jobs)


if __name__ == "__main__":
    sys.exit(main())
