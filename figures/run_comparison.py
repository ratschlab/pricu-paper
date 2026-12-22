"""Run pricu's comparison suite against ricu 0.6.3 and keep its JUnit XML (the input of make parity).

    python -m figures.run_comparison --set demo                # the open demos
    python -m figures.run_comparison --sources mimic           # one source at a time
    python -m figures.run_comparison --set full --dry-run      # checks and test collection only
    python -m figures.run_comparison --set demo --parity       # then results/parity/parity_matrix.csv

Run ``tests/comparison/`` from the pricu tree with the harness's in-memory ricu patches.
Each source and suite gets its own pytest process, called a lane.

- ``ext`` loads concepts in ``test_extensive_comparison.py``. The add-on
  ``harness/paper_concept_test.py`` also adds ``sofa``, ``urine24``, ``sofa4`` and ``pf_ratio``,
  which pricu's suite tests on the per-stay grid only.
- ``grid`` tests per-stay grids for time-dependent concepts in ``test_grid_comparison.py``.
- ``--suites ext grid other`` adds the core and id-table tests outside the parity matrix.

The source ``miiv`` is MIMIC-IV 2.2 and ``miiv31`` is MIMIC-IV 3.1 (``make_parity.LANE_LABELS``).
``--set full`` runs both. Below ``raw``, each lane reads the folder of its version
(``<source>/v<version>/``, versions of config/bench.json).

Each lane writes ``<work>/runs/<run-name>/<source>_<suite>_patched_<run-name>.xml`` and a log
beside it. ``make parity`` selects reports by run name. Run sources separately under the same
name to build up the report set.

Path defaults, in order:

- pricu tree uses ``--pricu``, the tree containing ``ricu_r_scripts`` in
  config/bench_paths.local.json, or ``external/pricu``. Its ``src`` goes first on ``PYTHONPATH``.
- Raw files use ``sources.<source>.raw`` in config/bench_paths.local.json, ``pricu_data`` in
  config/paths.local.json as used by ``make demo``, or pricu's default. The path holds ``<source>/``.
  ``miiv31`` uses its own entry or else that of ``miiv``.
- R uses ``PRICU_RICU_ENV``, the environment containing ``rscript``, or ``pricu-cran063``.
  Install R 4.3.3, ricu 0.6.3 and arrow.
- Work files go under ``comparison``, ``<scratch>/comparison`` or ``scratch/comparison``.
  The work directory holds the runs, the harness cache and raw-file links.

``<work>/data/<source>/`` links raw files for the lane's source. Both tools import into the
reused harness cache, which also stores ricu results. It holds one version per dataset, so
``miiv31`` has its own. Lanes use UTC and take ``lane_lock`` if set.

The runner prints paths, versions and outcome counts. pytest suppresses row values in failure
reports, and the runner removes remaining frame previews from logs and XML.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from bench.run_bench import RICU_VERSION, LaneLock, mirror_raw
from figures import make_parity, settings
from tables.make_coverage import load_dict

ROOT = Path(__file__).resolve().parent.parent
PATHS = ROOT / "config" / "bench_paths.local.json"
DEFAULT_TREE = ROOT / "external" / "pricu"  # make external/pricu fetches it
R_VERSION = "4.3.3"
RICU_ENV = "pricu-cran063"
HARNESS = "tests/comparison"
# R definitions of the concepts added beyond ricu, below the tree. They split the parity matrix.
ADDED_CONCEPTS = f"{HARNESS}/r_scripts/ricu_ext_config/concept-dict.json"
VERSIONS = json.loads((ROOT / "config" / "bench.json").read_text())["source_versions"]

# pytest selection per suite: marker expression, then the test files (relative to the tree).
SUITES = {
    "ext": ["-m", "extensive", f"{HARNESS}/test_extensive_comparison.py"],
    "grid": ["-m", "comparison or extensive", f"{HARNESS}/test_grid_comparison.py"],
    "other": ["-m", "comparison or extensive or integration", f"{HARNESS}/test_core_comparison.py",
              f"{HARNESS}/test_id_tables_comparison.py"],
}
DEFAULT_SUITES = ["ext", "grid"]
# pytest add-ons of this repository per suite, imported from harness/ (on PYTHONPATH in every lane).
ADDON_DIR = ROOT / "harness"
ADDONS = {"ext": ["-p", "paper_concept_test"]}

# Keep row values out of reports: plain assertions (rewriting prints the compared frames),
# short tracebacks and hidden capture.
# "-o addopts=" clears the tree's pytest options.
PYTEST_FLAGS = ["-p", "no:cacheprovider", "-o", "addopts=", "-q", "-rfs", "--assert=plain",
                "--tb=short", "--show-capture=no"]
# Reject flags that override report settings or expose locals or captured output, such as -vs.
UNSAFE_ARG = re.compile(r"--(assert|tb|show-capture|capture|showlocals|full-trace|override-ini)\b.*"
                        r"|-[A-Za-z]*[ls][A-Za-z]*|-[rop].*")

# Set default R timeouts and batch size. Existing environment values take precedence.
ENV_DEFAULTS = {"PRICU_R_TIMEOUT": "14400", "PRICU_R_BATCH_SIZE": "4", "PRICU_GRID_R_TIMEOUT": "43200"}

# Harness scripts that generate RICU_CONFIG_PATH for sources CRAN ricu lacks.
RICU_CONFIG_SCRIPTS = {"miiv_demo": "make_miivdemo_ricu_config.py"}

# Printed by R in the environment check, one "key value" pair per line.
R_CHECK = (
    'cat("R", paste(R.version$major, R.version$minor, sep = "."), "\\n"); '
    'cat("ricu", tryCatch(as.character(packageVersion("ricu")), error = function(e) "none"), "\\n"); '
    'cat("arrow", requireNamespace("arrow", quietly = TRUE), "\\n"); '
    'cat("home", R.home(), "\\n")'
)
R_HELP = (
    "Create the environment from env/r-environment.yml and add CRAN ricu 0.6.3 "
    "(bench/RUNBOOK_linux.md, \"R environment and ricu 0.6.3\"), or run "
    "tests/comparison/r_scripts/setup_ricu_env.sh of the pricu tree. PRICU_RICU_ENV names another "
    "conda environment; rscript in config/bench_paths.local.json selects the conda installation."
)
PY_CHECK = (
    "import pricu, pytest; from pricu.data.paths import data_dir; "
    "print(pricu.__version__); print(pricu.__file__); print(data_dir())"
)

# Match Polars frame previews and sample listings for removal.
PREVIEW = re.compile(r"shape: \(|[│┌└├╞═┆┬┴┼┐┘]|sample=|\(showing \d+\): \[|to_dicts")
REDACTED = "[removed: row-level preview]"


# --- paths ----------------------------------------------------------------------------------


def load_paths(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def pricu_tree(cli: Path | None, paths: Mapping) -> Path:
    """--pricu, else the tree that holds the paths file's ricu_r_scripts, else external/pricu."""
    if cli is not None:
        return Path(cli).resolve()
    scripts = paths.get("ricu_r_scripts")
    if scripts:
        r_scripts = (ROOT / scripts).resolve()
        if r_scripts.parts[-3:] != ("tests", "comparison", "r_scripts"):
            raise SystemExit(f"ricu_r_scripts ({scripts}) is not <pricu tree>/tests/comparison/r_scripts; "
                             "pass PRICU=<tree>")
        return r_scripts.parents[2]
    return DEFAULT_TREE


def check_tree(tree: Path, suites: list[str], sources: list[str]) -> None:
    need = [tree / "src" / "pricu" / "__init__.py", tree / "src" / "pricu" / "config" / "concept_dict"]
    need += [tree / f for s in suites for f in SUITES[s][2:]]
    need += [tree / HARNESS / RICU_CONFIG_SCRIPTS[s] for s in sources if s in RICU_CONFIG_SCRIPTS]
    missing = [p for p in need if not p.exists()]
    if missing:
        raise SystemExit(
            f"no pricu tree with the comparison suite at {tree} (missing {missing[0]}). Run "
            "make external/pricu to fetch pricu v0.1.0, pass PRICU=<tree>, or set ricu_r_scripts in "
            "config/bench_paths.local.json"
        )


def work_dir(paths: Mapping) -> Path:
    """``comparison`` of the paths file, else <scratch>/comparison, else scratch/comparison here."""
    if paths.get("comparison"):
        return ROOT / paths["comparison"]
    if paths.get("scratch"):
        return ROOT / paths["scratch"] / "comparison"
    return ROOT / "scratch" / "comparison"


def lane_source(lane: str) -> tuple[str, str | None]:
    """pricu's source and the dataset version of a lane, e.g. ("miiv", "3.1") for miiv31."""
    for source, key in make_parity.LANE_LABELS.get(lane, {}).items():
        return source, key.split("@")[1]
    return lane, VERSIONS.get(lane)


def lanes_of(source: str) -> list[str]:
    """The lanes of a source: its own, then those of its other versions."""
    return [source, *(lane for lane, names in make_parity.LANE_LABELS.items() if source in names)]


def raw_parent(lane: str, paths: Mapping, default: Path) -> Path:
    """The directory that holds ``<source>/`` with the raw files (see the module docstring)."""
    source, _ = lane_source(lane)
    for name in (lane, source):
        raw = paths.get("sources", {}).get(name, {}).get("raw")
        if raw:
            return ROOT / raw
    return settings.data_dir(source) or default


def raw_folder(lane: str, raw: Path) -> Path:
    """The lane's raw files below *raw*: ``<source>/v<version>``, or ``<source>`` without versions.

    ``miiv31`` always reads its version folder, so no other version runs under its name.
    """
    source, version = lane_source(lane)
    if lane in make_parity.LANE_LABELS or version and any((raw / source).glob("v[0-9]*")):
        return Path(source, f"v{version.replace('.', '_')}")
    return Path(source)


def grid_concepts(tree: Path) -> list[str]:
    """Every concept of the tree's dictionary that is not static (``id_tbl``)."""
    concepts = load_dict(tree / "src" / "pricu" / "config" / "concept_dict")
    return sorted(name for name, cfg in concepts.items() if cfg.get("target") != "id_tbl")


# --- environments ---------------------------------------------------------------------------


@dataclass
class REnv:
    name: str  # conda environment, as the harness calls it (conda run -n <name>)
    path: str  # PATH for the harness: the conda installation of rscript first, if known
    prefix: Path | None  # the environment's directory, if rscript names it


def r_env(paths: Mapping, environ: Mapping[str, str]) -> REnv:
    path = environ.get("PATH", os.defpath)
    name = environ.get("PRICU_RICU_ENV")
    prefix = None
    if paths.get("rscript"):
        env_dir = Path(paths["rscript"]).parent.parent  # <env>/bin/Rscript
        # Put the matching installation first on PATH for "conda run -n".
        condabin = env_dir.parent.parent / "condabin"
        if env_dir.parent.name == "envs" and condabin.is_dir():
            path = f"{condabin}{os.pathsep}{path}"
        if name in (None, env_dir.name):
            name, prefix = env_dir.name, env_dir
    return REnv(name or RICU_ENV, path, prefix)


def find_conda(path: str) -> str | None:
    """The conda the harness will use: the first of mamba, ~/miniconda3/bin/mamba, conda."""
    for candidate in ("mamba", os.path.expanduser("~/miniconda3/bin/mamba"), "conda"):
        found = shutil.which(candidate, path=path)
        if found:
            return found
    return None


def parse_r_check(out: str) -> dict[str, str]:
    info = {}
    for line in out.splitlines():
        key, _, value = line.strip().partition(" ")
        if key in ("R", "ricu", "arrow", "home"):
            info[key] = value.strip()
    return info


def r_problems(info: Mapping[str, str], prefix: Path | None) -> list[str]:
    problems = []
    if info.get("R") != R_VERSION:
        problems.append(f"R {info.get('R', '?')} found, {R_VERSION} expected")
    if info.get("ricu") != RICU_VERSION:
        problems.append(f"ricu {info.get('ricu', 'none')} found, {RICU_VERSION} expected")
    if info.get("arrow") != "TRUE":
        problems.append("the R package arrow is missing (the harness stores ricu's results as Parquet)")
    home = info.get("home")
    if prefix is not None and home and not Path(home).resolve().is_relative_to(prefix.resolve()):
        problems.append(f"conda resolves the name to {home}, not to the environment of rscript ({prefix})")
    return problems


def check_r(renv: REnv) -> dict[str, str]:
    """R and ricu versions in the environment, checked the way the harness will call R."""
    conda = find_conda(renv.path)
    if conda is None:
        raise SystemExit("no conda or mamba found (the harness runs R through conda run). " + R_HELP)
    cmd = [conda, "run", "-n", renv.name, "Rscript", "-e", R_CHECK]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=600,
                             env={**os.environ, "PATH": renv.path})
    except subprocess.TimeoutExpired:
        raise SystemExit(f"the R check in conda environment {renv.name!r} timed out") from None
    info = parse_r_check(res.stdout)
    if res.returncode != 0:
        tail = "\n  ".join(res.stderr.strip().splitlines()[-5:])
        problems = [f"conda run -n {renv.name} Rscript failed (exit {res.returncode}):\n  {tail}"]
    else:
        problems = r_problems(info, renv.prefix)
    if problems:
        raise SystemExit(f"R environment {renv.name!r} is not the comparison reference: "
                         + "; ".join(problems) + "\n" + R_HELP)
    return info


def harness_env(environ: Mapping[str, str], tree: Path, renv: REnv) -> dict[str, str]:
    """Environment shared by every lane (and by the checks that run the tree's code)."""
    env = {**ENV_DEFAULTS, **environ}
    env.pop("RICU_CONFIG_PATH", None)  # stock CRAN configuration unless a source needs its own
    env.pop("PRICU_GRID_CONCEPTS", None)
    env.update({
        "PATH": renv.path,
        "PYTHONPATH": os.pathsep.join(
            filter(None, [str(tree / "src"), str(ADDON_DIR), environ.get("PYTHONPATH")])
        ),
        "PRICU_RICU_ENV": renv.name,
        "PRICU_RICU_PATCHES": "1",
        # Use UTC for ricu time origins regardless of the machine's time zone.
        "TZ": "UTC",
    })
    return env


def check_python(python: str, tree: Path, env: Mapping[str, str]) -> tuple[str, Path]:
    """pricu's version and default data directory, imported the way the lanes import it."""
    res = subprocess.run([python, "-c", PY_CHECK], capture_output=True, text=True, cwd=tree, env=dict(env))
    lines = res.stdout.strip().splitlines()
    if res.returncode != 0 or len(lines) < 3:
        last = (res.stderr.strip().splitlines() or ["no output"])[-1]
        raise SystemExit(f"{python} cannot import pricu and pytest with {tree / 'src'} on the path: {last}")
    version, module, data = lines[-3:]
    if not Path(module).resolve().is_relative_to((tree / "src").resolve()):
        raise SystemExit(f"{python} imports pricu from {module}, not from {tree / 'src'}")
    return version, Path(data)


# --- lanes ----------------------------------------------------------------------------------


def lane_stem(source: str, suite: str, tag: str) -> str:
    return f"{source}_{suite}_patched_{tag}"


def pytest_command(python: str, suite: str, junit: Path | None, extra: list[str]) -> list[str]:
    out = [f"--junitxml={junit}"] if junit is not None else ["--collect-only"]
    return [python, "-m", "pytest", *PYTEST_FLAGS, *out, *ADDONS.get(suite, []), *SUITES[suite], *extra]


def lane_env(base: Mapping[str, str], data: Path, cache: Path, grid: list[str] | None,
             ricu_config: Path | None) -> dict[str, str]:
    env = {**base, "PRICU_TEST_DATA": str(data), "PRICU_TEST_CACHE": str(cache)}
    if grid:
        env["PRICU_GRID_CONCEPTS"] = ",".join(grid)
    if ricu_config is not None:
        env["RICU_CONFIG_PATH"] = str(ricu_config)
    return env


def clear_links(dest: Path) -> None:
    """Remove a directory that link_raw made. Refuse one that holds anything but links."""
    if dest.is_symlink():
        raise SystemExit(f"{dest} is a link; not removing it")
    for root, _dirs, files in os.walk(dest):
        if any(not Path(root, f).is_symlink() for f in files):
            raise SystemExit(f"{dest} holds files that are not links; not removing it (check the work directory)")
    shutil.rmtree(dest, ignore_errors=True)


def link_raw(raw: Path, lane: str, dest: Path) -> Path:
    """Rebuild the links to the lane's raw files at ``dest/<source>/``.

    Keep the path stable for the harness cache. Skip import outputs.
    """
    clear_links(dest)
    folder = raw_folder(lane, raw)
    if mirror_raw(raw / folder, dest / folder) == 0:
        raise SystemExit(f"no raw files in {raw / folder}")
    return dest


def cache_dir(lane: str, work: Path) -> Path:
    """The harness cache of a lane. It holds one version per dataset."""
    return work / (f"cache_{lane}" if lane in make_parity.LANE_LABELS else "cache")


def ricu_config(source: str, python: str, tree: Path, work: Path, env: Mapping[str, str]) -> Path | None:
    """A ricu configuration for a source CRAN ricu lacks (RICU_CONFIG_PATH), else None."""
    script = RICU_CONFIG_SCRIPTS.get(source)
    if script is None:
        return None
    out = work / "ricu_config" / source
    res = subprocess.run([python, str(tree / HARNESS / script), str(out)], cwd=tree, env=dict(env),
                         capture_output=True, text=True)
    if res.returncode != 0:
        last = (res.stderr.strip().splitlines() or ["no output"])[-1]
        raise SystemExit(f"{script} failed for {source}: {last}")
    return out


def scrub_text(text: str) -> tuple[str, int]:
    out, n = [], 0
    for line in text.split("\n"):
        if PREVIEW.search(line):
            n += 1
            out.append(re.match(r"\s*(E\s+)?", line).group(0) + REDACTED)
        else:
            out.append(line)
    return "\n".join(out), n


def scrub_file(path: Path) -> int:
    """Remove preview lines from a log or JUnit file in place. Returns how many."""
    if path.suffix != ".xml":
        text, n = scrub_text(path.read_text(errors="replace"))
        if n:
            path.write_text(text)
        return n
    tree = ET.parse(path)
    n = 0
    for el in tree.iter():
        for key, value in list(el.attrib.items()):
            el.attrib[key], k = scrub_text(value)
            n += k
        for part in ("text", "tail"):
            value = getattr(el, part)
            if value:
                new, k = scrub_text(value)
                setattr(el, part, new)
                n += k
    if n:
        tree.write(path, encoding="utf-8", xml_declaration=True)
    return n


def outcomes(junit: Path) -> Counter:
    """Outcome counts of a JUnit file, in make_parity's classes (pass, fail, skipped, ...)."""
    return Counter(make_parity.classify(tc) for tc in ET.parse(junit).iter("testcase"))


@dataclass
class LaneResult:
    name: str
    returncode: int
    counts: Counter | None  # None: no JUnit file

    @property
    def problem(self) -> str | None:
        if self.counts is None:
            return f"pytest exit {self.returncode}, no JUnit file"
        if self.returncode not in (0, 1):
            return f"pytest exit {self.returncode}"
        if not self.counts:
            return "no tests"
        if self.counts["fail"]:
            return f"{self.counts['fail']} failed"
        if self.returncode:  # for example a failed check of the reference's configuration
            return "pytest exit 1 without a failed test"
        if set(self.counts) <= {"skipped", "not_available"}:
            return "every test was skipped (reasons in the log)"
        return None

    def line(self) -> str:
        counts = ", ".join(f"{k} {v}" for k, v in sorted(self.counts.items())) if self.counts else "-"
        return f"{self.name}: {counts}" + (f"  [{self.problem}]" if self.problem else "")


def run_lane(python: str, tree: Path, suite: str, junit: Path, env: Mapping[str, str],
             extra: list[str]) -> LaneResult:
    log = junit.with_name(junit.name.removesuffix(".xml") + ".log")
    junit.unlink(missing_ok=True)  # Clear stale reports before the lane starts.
    with open(log, "w") as f:
        rc = subprocess.run(pytest_command(python, suite, junit, extra), cwd=tree, env=dict(env),
                            stdout=f, stderr=subprocess.STDOUT).returncode
    scrub_file(log)
    if not junit.exists():
        return LaneResult(junit.stem, rc, None)
    scrub_file(junit)
    return LaneResult(junit.stem, rc, outcomes(junit))


def collect(python: str, tree: Path, suite: str, lane: str, env: Mapping[str, str],
            extra: list[str]) -> int:
    """Number of tests the lane would run (pytest --collect-only)."""
    source, _ = lane_source(lane)
    res = subprocess.run(pytest_command(python, suite, None, extra), cwd=tree, env=dict(env),
                         capture_output=True, text=True)
    if res.returncode not in (0, 5):
        last = (res.stdout.strip().splitlines() or ["no output"])[-1]
        raise SystemExit(f"collecting {lane} {suite} failed: {last}")
    ids = re.findall(r"^\S+::\S+\[([^\]]+)\]$", res.stdout, flags=re.M)
    return sum(1 for p in ids if p == source or p.startswith(f"{source}-"))


# --- main -----------------------------------------------------------------------------------


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    cfg = settings.load()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--set", choices=sorted(cfg["sets"]))
    group.add_argument("--sources", nargs="+")
    ap.add_argument("--suites", nargs="+", choices=sorted(SUITES), default=DEFAULT_SUITES)
    ap.add_argument("--pricu", type=Path, help="pricu tree (default: see the module docstring)")
    ap.add_argument("--run-name", help="run directory and file tag (default: the set of the sources)")
    ap.add_argument("--paths", type=Path, default=PATHS)
    ap.add_argument("--python", default=sys.executable, help="Python for the suite (default: this one)")
    ap.add_argument("--parity", action="store_true",
                    help="then rebuild the parity matrix from the run directory (make parity)")
    ap.add_argument("--parity-out", type=Path, default=make_parity.OUT)
    ap.add_argument("--dry-run", action="store_true", help="checks and test collection, no lane runs")
    ap.add_argument("pytest_args", nargs="*", help="after --: more pytest arguments, e.g. -k")
    args = ap.parse_args(argv)
    args.sources = args.sources or [lane for s in cfg["sets"][args.set] for lane in lanes_of(s)]
    try:
        sets = {settings.source_set(cfg, lane_source(s)[0]) for s in args.sources}
    except KeyError as exc:
        raise SystemExit(exc.args[0]) from None
    if args.run_name is None:
        if len(sets) > 1:
            raise SystemExit("sources of both sets: give a run name (RUN_NAME=...)")
        args.run_name = sets.pop()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.run_name):
        raise SystemExit(f"run name {args.run_name!r}: letters, digits, '_', '.', '-' only")
    unsafe = [a for a in args.pytest_args if UNSAFE_ARG.fullmatch(a)]
    if unsafe:
        raise SystemExit(f"{unsafe}: these print local variables or captured output (data values)")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    paths = load_paths(args.paths)
    tree = pricu_tree(args.pricu, paths)
    check_tree(tree, args.suites, args.sources)
    renv = r_env(paths, os.environ)
    base = harness_env(os.environ, tree, renv)
    version, default_data = check_python(args.python, tree, base)
    raws = {s: raw_parent(s, paths, default_data) for s in args.sources}
    folders = {s: raws[s] / raw_folder(s, raws[s]) for s in args.sources}
    missing = [f"{s} (looked in {folders[s]})" for s in args.sources if not folders[s].is_dir()]
    if missing:
        raise SystemExit("no raw files for " + ", ".join(missing) + ": run make demo for the demos, or set "
                         "sources.<source>.raw in config/bench_paths.local.json")
    rinfo = check_r(renv)
    grid = grid_concepts(tree) if "grid" in args.suites else []
    work = work_dir(paths)
    run_dir = work / "runs" / args.run_name
    print(f"pricu {version} from {tree}")
    print(f"R {rinfo['R']}, ricu {rinfo['ricu']} (conda environment {renv.name}); harness patches on")
    print(f"runs -> {run_dir}", flush=True)
    lanes = [(s, suite) for s in args.sources for suite in args.suites]

    if args.dry_run:
        for s in args.sources:
            print(f"{s}: raw files from {folders[s]}")
            with tempfile.TemporaryDirectory() as tmp:
                data = link_raw(raws[s], s, Path(tmp) / s)
                for suite in args.suites:
                    env = lane_env(base, data, cache_dir(s, work), grid if suite == "grid" else None,
                                   None)
                    n = collect(args.python, tree, suite, s, env, args.pytest_args)
                    print(f"  {lane_stem(s, suite, args.run_name)}: {n} tests")
        return 0

    run_dir.mkdir(parents=True, exist_ok=True)
    lock = LaneLock(Path(paths["lane_lock"]) if paths.get("lane_lock") else None, "pricu-paper-comparison")

    def note(text: str) -> None:
        with open(run_dir / "lanes.log", "a") as f:
            f.write(f"{datetime.now():%F %T} {text}\n")

    note(f"pricu {version} ({tree}), R {rinfo['R']}, ricu {rinfo['ricu']} ({renv.name}), "
         f"lanes {' '.join(f'{s}/{u}' for s, u in lanes)}")
    results = []
    for s in args.sources:
        data = link_raw(raws[s], s, work / "data" / s)
        rcfg = ricu_config(s, args.python, tree, work, base)
        for suite in args.suites:
            env = lane_env(base, data, cache_dir(s, work), grid if suite == "grid" else None, rcfg)
            junit = run_dir / f"{lane_stem(s, suite, args.run_name)}.xml"
            lock.acquire(f"{s} {suite}")
            try:
                note(f"start {junit.stem}")
                res = run_lane(args.python, tree, suite, junit, env, args.pytest_args)
            finally:
                lock.release()
            note(f"end {res.line()} (exit {res.returncode})")
            print(res.line(), flush=True)
            results.append(res)

    failed = [r for r in results if r.problem]
    if args.parity:
        if any(r.counts is None for r in results):
            print("parity matrix not rebuilt: a lane wrote no JUnit file", file=sys.stderr)
        else:
            added = tree / ADDED_CONCEPTS
            make_parity.write_run(run_dir, args.run_name, args.parity_out,
                                  added if added.exists() else None)
    if failed:
        print(f"{len(failed)} of {len(results)} lanes not clean; logs in {run_dir}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
