"""Test paths, checks, lane names and scrubbing in figures/run_comparison.py.

The end-to-end fixture uses a stand-in pricu tree to check the lane environment.
"""

import csv
import json
import os
import stat
import sys
import textwrap
from collections import Counter
from pathlib import Path

import pytest

from figures import make_parity, settings
from figures import run_comparison as rc

ROOT = Path(__file__).resolve().parent.parent


def write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text))
    return path


def executable(path: Path, text: str) -> Path:
    write(path, text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


# --- paths ----------------------------------------------------------------------------------


def test_pricu_tree_precedence(tmp_path):
    scripts = tmp_path / "tree" / "tests" / "comparison" / "r_scripts"
    assert rc.pricu_tree(tmp_path / "cli", {"ricu_r_scripts": str(scripts)}) == (tmp_path / "cli").resolve()
    assert rc.pricu_tree(None, {"ricu_r_scripts": str(scripts)}) == (tmp_path / "tree").resolve()
    assert rc.pricu_tree(None, {}) == ROOT / "external" / "pricu"
    with pytest.raises(SystemExit, match="ricu_r_scripts"):
        rc.pricu_tree(None, {"ricu_r_scripts": str(tmp_path / "elsewhere")})


def fake_tree(root: Path, concepts: dict | None = None) -> Path:
    write(root / "src" / "pricu" / "__init__.py", '__version__ = "9.9.9"\n')
    write(root / "src" / "pricu" / "data" / "__init__.py")
    write(root / "src" / "pricu" / "data" / "paths.py", f"""
        from pathlib import Path
        def data_dir():
            return Path({str(root / "default_data")!r})
        """)
    concepts = concepts or {"age": {"target": "id_tbl"}, "hr": {}, "sofa": {"concepts": ["hr"]},
                            "dobu_dur": {"target": "win_tbl"}}
    write(root / "src" / "pricu" / "config" / "concept_dict" / "concept-dict.json", json.dumps(concepts))
    for f in rc.SUITES["other"][2:]:
        write(root / f)
    return root


def test_check_tree(tmp_path):
    with pytest.raises(SystemExit, match="PRICU=<tree>"):
        rc.check_tree(tmp_path / "none", ["ext"], ["mimic_demo"])
    tree = fake_tree(tmp_path / "tree")
    with pytest.raises(SystemExit, match="test_extensive_comparison.py"):
        rc.check_tree(tree, ["ext"], ["mimic_demo"])
    for suite in ("ext", "grid"):
        write(tree / rc.SUITES[suite][2])
    rc.check_tree(tree, ["ext", "grid", "other"], ["mimic_demo"])
    with pytest.raises(SystemExit, match="make_miivdemo_ricu_config.py"):
        rc.check_tree(tree, ["ext"], ["miiv_demo"])


def test_work_dir(tmp_path):
    assert rc.work_dir({"comparison": str(tmp_path / "c"), "scratch": "/x"}) == tmp_path / "c"
    assert rc.work_dir({"scratch": str(tmp_path / "s")}) == tmp_path / "s" / "comparison"
    assert rc.work_dir({}) == ROOT / "scratch" / "comparison"


def test_raw_parent_order(tmp_path, monkeypatch):
    paths = {"sources": {"mimic": {"raw": str(tmp_path / "raw")}}}
    monkeypatch.setattr(settings, "data_dir", lambda s: tmp_path / "imports" if s == "eicu_demo" else None)
    assert rc.raw_parent("mimic", paths, tmp_path / "default") == tmp_path / "raw"
    assert rc.raw_parent("eicu_demo", paths, tmp_path / "default") == tmp_path / "imports"
    assert rc.raw_parent("miiv_demo", paths, tmp_path / "default") == tmp_path / "default"


def test_miiv31_lane_reads_its_own_version(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", lambda s: None)
    own = {"sources": {"miiv": {"raw": str(tmp_path / "a")}, "miiv31": {"raw": str(tmp_path / "b")}}}
    shared = {"sources": {"miiv": {"raw": str(tmp_path / "a")}}}
    assert rc.raw_parent("miiv31", own, tmp_path) == tmp_path / "b"
    assert rc.raw_parent("miiv31", shared, tmp_path) == tmp_path / "a"
    raw = tmp_path / "a"
    write(raw / "miiv" / "hosp" / "flat.csv", "x")
    assert rc.raw_folder("miiv", raw) == Path("miiv")
    # Without version folders the files can be of any version.
    assert not (raw / rc.raw_folder("miiv31", raw)).exists()
    for version in ("v2_2", "v3_1"):
        write(raw / "miiv" / version / "hosp" / f"{version}.csv", "x")
    for lane, version in (("miiv", "v2_2"), ("miiv31", "v3_1")):
        dest = rc.link_raw(raw, lane, tmp_path / "data" / lane)
        files = [str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_symlink()]
        assert files == [f"miiv/{version}/hosp/{version}.csv"]
    assert rc.cache_dir("miiv", tmp_path) == rc.cache_dir("mimic", tmp_path) == tmp_path / "cache"
    assert rc.cache_dir("miiv31", tmp_path) == tmp_path / "cache_miiv31"


def test_grid_concepts_leave_out_static(tmp_path):
    tree = fake_tree(tmp_path / "tree")
    assert rc.grid_concepts(tree) == ["dobu_dur", "hr", "sofa"]


# --- R environment --------------------------------------------------------------------------


def test_r_env_from_rscript(tmp_path):
    base = tmp_path / "miniconda3"
    (base / "condabin").mkdir(parents=True)
    rscript = base / "envs" / "ricu063" / "bin" / "Rscript"
    paths = {"rscript": str(rscript)}
    env = rc.r_env(paths, {"PATH": "/usr/bin"})
    assert env.name == "ricu063" and env.prefix == base / "envs" / "ricu063"
    assert env.path.split(os.pathsep) == [str(base / "condabin"), "/usr/bin"]
    other = rc.r_env(paths, {"PATH": "/usr/bin", "PRICU_RICU_ENV": "mine"})
    assert other.name == "mine" and other.prefix is None
    assert rc.r_env({}, {"PATH": "/usr/bin"}) == rc.REnv("pricu-cran063", "/usr/bin", None)


def test_find_conda_order(tmp_path, monkeypatch):
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(tmp_path / "no-home" / p.lstrip("~/")))
    bin_dir = tmp_path / "bin"
    executable(bin_dir / "conda", "#!/bin/sh\n")
    assert rc.find_conda(str(bin_dir)) == str(bin_dir / "conda")
    executable(bin_dir / "mamba", "#!/bin/sh\n")
    assert rc.find_conda(str(bin_dir)) == str(bin_dir / "mamba")
    assert rc.find_conda(str(tmp_path / "empty")) is None


def test_r_check_parse_and_problems(tmp_path):
    prefix = tmp_path / "envs" / "pricu-cran063"
    out = f"some conda line\nR 4.3.3 \nricu 0.6.3 \narrow TRUE \nhome {prefix / 'lib' / 'R'} \n"
    info = rc.parse_r_check(out)
    assert info == {"R": "4.3.3", "ricu": "0.6.3", "arrow": "TRUE", "home": str(prefix / "lib" / "R")}
    assert rc.r_problems(info, prefix) == []
    bad = {**info, "R": "4.4.1", "ricu": "0.6.0", "arrow": "FALSE", "home": str(tmp_path / "other")}
    problems = rc.r_problems(bad, prefix)
    assert len(problems) == 4
    assert "4.3.3 expected" in problems[0] and "0.6.3 expected" in problems[1]
    assert "arrow" in problems[2] and "rscript" in problems[3]
    assert "ricu none found" in rc.r_problems({"R": "4.3.3", "arrow": "TRUE"}, None)[0]


def test_check_r_fails_clearly(tmp_path, monkeypatch):
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(tmp_path / "no-home"))
    with pytest.raises(SystemExit, match="no conda or mamba"):
        rc.check_r(rc.REnv("pricu-cran063", str(tmp_path / "empty"), None))
    bin_dir = tmp_path / "bin"
    executable(bin_dir / "conda", '#!/bin/sh\nprintf "R 4.3.3\\nricu 0.6.0\\narrow TRUE\\nhome /x\\n"\n')
    with pytest.raises(SystemExit, match=r"ricu 0.6.0 found, 0.6.3 expected(.|\n)*r-environment.yml"):
        rc.check_r(rc.REnv("pricu-cran063", str(bin_dir), None))
    executable(bin_dir / "conda", "#!/bin/sh\necho 'EnvironmentLocationNotFound' >&2\nexit 1\n")
    with pytest.raises(SystemExit, match="failed"):
        rc.check_r(rc.REnv("pricu-cran063", str(bin_dir), None))
    executable(bin_dir / "conda", '#!/bin/sh\nprintf "R 4.3.3\\nricu 0.6.3\\narrow TRUE\\nhome /x\\n"\n')
    assert rc.check_r(rc.REnv("pricu-cran063", str(bin_dir), None))["ricu"] == "0.6.3"


# --- lanes ----------------------------------------------------------------------------------


def test_lane_files_are_what_make_parity_reads(tmp_path):
    for source in ("mimic", "mimic_demo", "miiv_demo"):
        for suite in rc.SUITES:
            write(tmp_path / f"{rc.lane_stem(source, suite, 'v0.1.0')}.xml", "<testsuite/>")
    files = make_parity.junit_files(tmp_path, "v0.1.0")
    assert len(files) == 6 and not [f for f in files if "_other_" in f.name]


def test_pytest_command_keeps_data_out_of_reports():
    cmd = rc.pytest_command("py", "grid", Path("x.xml"), ["-k", "hr"])
    for flag in ("--assert=plain", "--show-capture=no", "--tb=short", "addopts=", "--junitxml=x.xml"):
        assert flag in cmd
    assert cmd[-4:] == ["comparison or extensive", "tests/comparison/test_grid_comparison.py", "-k", "hr"]
    assert "--collect-only" in rc.pytest_command("py", "ext", None, [])


@pytest.mark.parametrize("arg", ["-l", "--showlocals", "-s", "-vs", "--capture=no", "--assert=rewrite",
                                 "--tb=long", "--show-capture=all", "-rA", "-o", "-p"])
def test_unsafe_pytest_args_refused(arg):
    with pytest.raises(SystemExit, match="data values"):
        rc.parse_args(["--set", "demo", "--", arg])


def test_parse_args_run_name():
    args = rc.parse_args(["--set", "demo", "--", "-k", "not sofa", "--durations=25", "-x", "-vv"])
    assert args.run_name == "demo" and args.sources == settings.load()["sets"]["demo"]
    assert args.pytest_args == ["-k", "not sofa", "--durations=25", "-x", "-vv"]
    assert rc.parse_args(["--sources", "mimic"]).run_name == "full"
    assert rc.parse_args(["--sources", "miiv31"]).run_name == "full"
    full = rc.parse_args(["--set", "full"]).sources
    assert set(full) == {*settings.load()["sets"]["full"], "miiv31"} and len(full) == len(set(full))
    with pytest.raises(SystemExit, match="both sets"):
        rc.parse_args(["--sources", "mimic", "mimic_demo"])
    assert rc.parse_args(["--sources", "mimic", "mimic_demo", "--run-name", "all"]).run_name == "all"
    with pytest.raises(SystemExit, match="in no set"):
        rc.parse_args(["--sources", "nosuch"])
    with pytest.raises(SystemExit, match="run name"):
        rc.parse_args(["--set", "demo", "--run-name", "a/b"])


def test_scrub_text_and_files(tmp_path):
    text = "PASSED x\nE   where n = shape: (3, 2)\nE   │ 1 │\nfailed: 2 of 10 rows differ\n"
    clean, n = rc.scrub_text(text)
    assert n == 2 and "shape" not in clean and "│" not in clean
    assert clean.splitlines()[1] == "E   " + rc.REDACTED and "2 of 10 rows differ" in clean
    log = write(tmp_path / "lane.log", text)
    assert rc.scrub_file(log) == 2 and rc.scrub_file(log) == 0
    junit = write(tmp_path / "lane.xml", """\
        <testsuites><testsuite>
        <testcase classname="t" name="test_concept_comparison[mimic-hr]"><failure message="shape: (1, 1)">┌─┐</failure></testcase>
        <testcase classname="t" name="test_concept_comparison[mimic-sofa]"/>
        </testsuite></testsuites>
        """)
    assert rc.scrub_file(junit) == 2
    assert "shape" not in junit.read_text() and "┌" not in junit.read_text()
    assert rc.outcomes(junit) == Counter({"fail": 1, "pass": 1})


def test_clear_links_refuses_real_files(tmp_path):
    target = write(tmp_path / "raw" / "a.csv", "x")
    dest = tmp_path / "data" / "mimic"
    (dest / "mimic").mkdir(parents=True)
    (dest / "mimic" / "a.csv").symlink_to(target)
    rc.clear_links(dest)
    assert not dest.exists() and target.exists()
    write(dest / "mimic" / "real.csv", "x")
    with pytest.raises(SystemExit, match="not links"):
        rc.clear_links(dest)
    assert (dest / "mimic" / "real.csv").exists()


def test_link_raw_leaves_out_import_outputs(tmp_path):
    raw = tmp_path / "raw"
    for name in ("a.csv", "a.parquet", "b.fst", ".hidden", "hosp/c.csv.gz"):
        write(raw / "miiv" / name, "x")
    dest = tmp_path / "data" / "miiv"
    for _ in range(2):  # rebuilt on every run
        rc.link_raw(raw, "miiv", dest)
        files = sorted(str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_symlink())
        assert files == ["miiv/a.csv", "miiv/hosp/c.csv.gz"]
    with pytest.raises(SystemExit, match="no raw files"):
        rc.link_raw(raw, "eicu", tmp_path / "data" / "eicu")


def test_lane_result_problem():
    assert rc.LaneResult("l", 0, Counter({"pass": 3, "skipped": 1})).problem is None
    assert rc.LaneResult("l", 0, Counter({"no_source_data": 2})).problem is None
    assert rc.LaneResult("l", 1, Counter({"pass": 3, "fail": 1})).problem == "1 failed"
    assert "skipped" in rc.LaneResult("l", 0, Counter({"skipped": 3, "not_available": 1})).problem
    assert rc.LaneResult("l", 5, Counter()).problem == "pytest exit 5"
    assert "without a failed test" in rc.LaneResult("l", 1, Counter({"pass": 3})).problem
    assert "no JUnit" in rc.LaneResult("l", 2, None).problem


# --- end to end, with a stand-in pricu tree -------------------------------------------------

# The stand-in suite checks the harness environment for each lane.
FAKE_CHECKS = """\
    import os
    from pathlib import Path

    import pytest

    DATA = Path(os.environ["PRICU_TEST_DATA"])
    SOURCES = sorted(p.name for p in DATA.iterdir())


    def check_env(source):
        import pricu
        assert pricu.__version__ == "9.9.9"
        assert SOURCES == [source], "a lane sees only its own source"
        assert sorted(p.name for p in (DATA / source).iterdir()) == ["a.csv"]
        assert os.environ["TZ"] == "UTC" and os.environ["PRICU_RICU_PATCHES"] == "1"
        assert os.environ["PRICU_RICU_ENV"] == "pricu-cran063"
        assert Path(os.environ["PRICU_TEST_CACHE"]).name == "cache"
        assert ("RICU_CONFIG_PATH" in os.environ) == (source == "miiv_demo")
        assert os.environ.get("POLARS_MAX_THREADS") == "8"
        assert os.environ.get("FAKE_FAIL") != source
"""
# The layout of pricu's test_extensive_comparison.py: sofa is left to the per-stay test,
# and the add-on harness/paper_concept_test.py adds it back.
FAKE_EXT = FAKE_CHECKS + """
    _GRID_TESTED_CONCEPTS = {"sofa"}
    _AVAILABLE = SOURCES
    _SKIP_SOURCES = set()


    def _concepts_for_source(source):
        return [c for c in ("hr", "sofa") if c not in _GRID_TESTED_CONCEPTS]


    _PARAMS = [(s, c) for s in _AVAILABLE for c in _concepts_for_source(s)]
    _IDS = [f"{s}-{c}" for s, c in _PARAMS]


    @pytest.mark.extensive
    @pytest.mark.parametrize("source,concept", _PARAMS, ids=_IDS)
    def test_concept_comparison(source, concept):
        check_env(source)
        if concept == "sofa":
            pytest.skip(f"no source data for {source}/{concept} (ricu and pricu both empty)")
"""
FAKE_GRID = FAKE_CHECKS + """

    CONCEPTS = os.environ["PRICU_GRID_CONCEPTS"].split(",")


    @pytest.mark.comparison
    @pytest.mark.parametrize("source,concept", [pytest.param(s, c, id=f"{s}-{c}-1h")
                                                for s in SOURCES for c in CONCEPTS])
    def test_clipped_grid_matches_r(source, concept, request):
        check_env(source)
        request.config.grid_lines.append(
            f"  [GRID] clipped {source}/{concept} @ 1h  cells=100  overlap=90  "
            "value_disagree=0 (0.000000%, tol 0.10%)  null_disagree=0 (0.000000%, tol 2.00%)")
"""
# Synthetic harness report for make_parity's load_rows and counts.
FAKE_CONFTEST = """\
    import re


    def pytest_configure(config):
        config.grid_lines = []


    def pytest_terminal_summary(terminalreporter):
        for line in terminalreporter.config.grid_lines:
            terminalreporter.write_line(line)
        stats = terminalreporter.stats
        done = [(m.group(1), m.group(2), key) for key in ("passed", "failed")
                for r in stats.get(key, []) if r.when == "call"
                for m in [re.search(r"test_concept_comparison\\[(\\w+)-(\\w+)\\]", r.nodeid)] if m]
        write = terminalreporter.write_line
        for source in sorted({s for s, _, _ in done}):
            mine = sorted((c, k) for s, c, k in done if s == source)
            n_pass = sum(k == "passed" for _, k in mine)
            write("=" * 70)
            write(f"Extensive comparison report: {source}")
            write("=" * 70)
            write(f"  Compared: {len(mine)}  |  Passed: {n_pass}  |  Failed: {len(mine) - n_pass}")
            write("  Passes with a [marker]: 0  |  duplicate-key grouped: 0  |  "
                  "duplicate-key positional: 0  |  unmatched rows: 0")
            write("-" * 70)
            for c, k in mine:
                status = "PASS" if k == "passed" else "FAIL"
                write(f"  [{status}] {c:20s}  R=     5 rows  Py=     5 rows  (diff=0)  "
                      "values differing: exact 1 / beyond tol 0")
            write("=" * 70)
"""
FAKE_RICU_CONFIG = """\
    import sys
    from pathlib import Path
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    (out / "data-sources.json").write_text("[]")
"""


@pytest.fixture
def stand_in(tmp_path, monkeypatch):
    tree = fake_tree(tmp_path / "tree")
    # Check that lane startup clears the tree's pytest options.
    write(tree / "pytest.ini", """\
        [pytest]
        addopts = --cov=pricu
        markers =
            comparison: x
            extensive: x
        """)
    write(tree / rc.SUITES["ext"][2], FAKE_EXT)
    write(tree / rc.HARNESS / "conftest.py", FAKE_CONFTEST)
    write(tree / rc.SUITES["grid"][2], FAKE_GRID)
    write(tree / rc.HARNESS / "make_miivdemo_ricu_config.py", FAKE_RICU_CONFIG)
    raw = tmp_path / "raw"
    for source in ("mimic_demo", "miiv_demo"):
        write(raw / source / "a.csv", "x")
        write(raw / source / "a.parquet", "x")
    paths = write(tmp_path / "paths.json", json.dumps({
        "ricu_r_scripts": str(tree / "tests" / "comparison" / "r_scripts"),
        "scratch": str(tmp_path / "scratch"),
        "sources": {s: {"raw": str(raw)} for s in ("mimic_demo", "miiv_demo")},
    }))
    monkeypatch.setattr(rc, "check_r", lambda renv: {"R": "4.3.3", "ricu": "0.6.3"})
    monkeypatch.setattr(settings, "data_dir", lambda source: None)
    monkeypatch.setenv("POLARS_MAX_THREADS", "8")
    monkeypatch.delenv("PRICU_RICU_ENV", raising=False)
    return tmp_path, ["--sources", "mimic_demo", "miiv_demo", "--paths", str(paths),
                      "--python", sys.executable, "--parity-out", str(tmp_path / "parity.csv")]


def test_end_to_end_with_stand_in_tree(stand_in, capsys):
    tmp_path, argv = stand_in
    assert rc.main([*argv, "--parity"]) == 0
    run = tmp_path / "scratch" / "comparison" / "runs" / "demo"
    names = sorted(p.name for p in run.iterdir())
    assert names == sorted(["lanes.log"] + [f"{s}_{u}_patched_demo.{x}" for s in ("mimic_demo", "miiv_demo")
                                           for u in ("ext", "grid") for x in ("xml", "log")])
    with open(tmp_path / "parity.csv", newline="") as f:
        rows = {(r["concept"], r["source"]): r for r in csv.DictReader(f)}
    assert rows[("hr", "mimic_demo")]["outcome"] == "pass"
    assert rows[("hr", "mimic_demo")]["load_rows"] == "identical"
    assert rows[("sofa", "miiv_demo")]["load"] == "no_source_data"
    assert rows[("sofa", "miiv_demo")]["grid"] == "pass"
    assert rows[("dobu_dur", "mimic_demo")]["grid"] == "pass" and ("age", "mimic_demo") not in rows
    out = capsys.readouterr().out
    assert "mimic_demo_ext_patched_demo: no_source_data 1, pass 1" in out
    with open(tmp_path / "parity_counts.csv", newline="") as f:
        counts = {(r["concept"], r["source"], r["test"]): r for r in csv.DictReader(f)}
    assert counts[("hr", "mimic_demo", "load")]["values_differ"] == "1"
    assert counts[("dobu_dur", "miiv_demo", "grid")]["cells_filled_by_both"] == "90"
    assert not (tmp_path / "parity_matrix_added.csv").exists()  # the tree has no added concepts
    assert (tmp_path / "scratch" / "comparison" / "ricu_config" / "miiv_demo" / "data-sources.json").exists()


def test_parity_splits_off_the_added_concepts(stand_in):
    tmp_path, argv = stand_in
    write(tmp_path / "tree" / rc.ADDED_CONCEPTS, json.dumps({"dobu_dur": {}}))
    assert rc.main([*argv, "--parity"]) == 0
    concepts = {}
    for name in ("parity.csv", "parity_matrix_added.csv"):
        with open(tmp_path / name, newline="") as f:
            concepts[name] = {r["concept"] for r in csv.DictReader(f)}
    assert concepts == {"parity.csv": {"hr", "sofa"}, "parity_matrix_added.csv": {"dobu_dur"}}
    assert (tmp_path / "parity_counts_added.csv").exists()


def test_failed_lane_exits_nonzero_and_keeps_parity(stand_in, monkeypatch, capsys):
    tmp_path, argv = stand_in
    monkeypatch.setenv("FAKE_FAIL", "miiv_demo")
    assert rc.main([*argv, "--parity"]) == 1
    with open(tmp_path / "parity.csv", newline="") as f:
        rows = {(r["concept"], r["source"]): r["outcome"] for r in csv.DictReader(f)}
    assert rows[("hr", "miiv_demo")] == "fail" and rows[("hr", "mimic_demo")] == "pass"
    assert "lanes not clean" in capsys.readouterr().err


def test_dry_run_collects_and_writes_nothing(stand_in, capsys):
    tmp_path, argv = stand_in
    assert rc.main([*argv, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "mimic_demo_ext_patched_demo: 2 tests" in out and "miiv_demo_grid_patched_demo: 3 tests" in out
    assert not (tmp_path / "scratch").exists() and not (tmp_path / "parity.csv").exists()


def test_missing_raw_files_named(stand_in):
    tmp_path, argv = stand_in
    with pytest.raises(SystemExit, match="no raw files for eicu_demo"):
        rc.main([*argv[:3], "eicu_demo", *argv[3:]])
