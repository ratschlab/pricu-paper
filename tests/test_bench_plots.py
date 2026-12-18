"""Test benchmark and parity figures and tables with synthetic results."""

import csv
import json

import pytest

from figures import bench_results as br
from figures import make_parity, plot_bench, plot_parity, style
from tables import make_tables, supplement
from tests.bench_fixtures import MACHINE, make_run

SOURCES = ["mimic", "eicu", "aumc"]
SPECIAL = {
    ("aumc", "ricu", "import", "default", "stock", 0): "timeout",
    ("eicu", "ricu", "grid", "default", "patched", 0): "killed_memory",
    ("eicu", "ricu", "grid", "default", "patched", 1): "ok",
    ("mimic", "ricu", "load_sofa", "single", "patched", 1): "error",
    ("mimic", "pricu", "load_hr", "single", None, 0): "error",
    ("mimic", "pricu", "load_hr", "single", None, 1): "error",
    ("mimic", "pricu", "load_hr", "single", None, 2): "error",
}
DROP = {("aumc", "ricu", "grid", "single", "patched", r) for r in range(3)}


@pytest.fixture
def run(tmp_path):
    return br.load_run(make_run(tmp_path / "m" / "r", SOURCES, SPECIAL, DROP))


def test_cells_and_statuses(run):
    assert run.sources == ["mimic", "eicu", "aumc"]  # config order
    ok = run.cell("mimic", "pricu", "grid", "default")
    assert ok.status == "ok" and ok.n == 3
    v = ok.value("wall_s")
    assert v.lo <= v.median <= v.hi and not v.lower_bound

    timeout = run.cell("aumc", "ricu", "import", "default")  # headline variant: stock
    assert timeout.variant == "stock" and timeout.status == "limit"
    assert timeout.value("wall_s").median == 43200 and timeout.value("wall_s").lower_bound
    assert timeout.value("peak_rss_bytes").lower_bound  # memory seen until the kill

    mem = run.cell("eicu", "ricu", "grid", "default")  # A memory kill makes this a limit cell.
    assert mem.status == "limit" and mem.n_limit == 1
    assert mem.value("peak_rss_bytes").median == 180e9

    assert run.cell("mimic", "ricu", "load_sofa", "single").status == "partial"
    err = run.cell("mimic", "pricu", "load_hr", "single")
    assert err.status == "error" and err.value("wall_s") is None

    assert run.cell("aumc", "ricu", "grid", "single") is None  # not run yet
    assert run.planned("aumc", "ricu", "grid", "single")
    assert not run.planned("eicu", "pricu", "grid", "pricu_w4")  # excluded in config
    assert not run.planned("mimic", "ricu", "load_leaf20", "pricu_w4")


def test_machine_short():
    assert br.machine_short(MACHINE) == "Mac Studio, Apple M3 Ultra, 256 GB, macOS 27.3"
    two = {**MACHINE, "hardware": {**MACHINE["hardware"], "model": "", "sockets": 2,
                                   "cpu_model": "Intel Xeon E5-2640 v4", "ram_bytes": 503 * 2**30},
           "os": {"name": "Ubuntu", "version": "24.04.5 LTS"}}
    assert br.machine_short(two) == "2 x Intel Xeon E5-2640 v4, 503 GB, Ubuntu 24.04.5 LTS"


def test_rejects_demo_and_mixed_machines(tmp_path):
    d = make_run(tmp_path / "a", ["mimic"])
    res = json.loads((d / "pricu_mimic.json").read_text())
    for r in res["runs"]:
        r["source"] = "mimic_demo"
    (d / "pricu_mimic_demo.json").write_text(json.dumps(res))
    with pytest.raises(SystemExit, match="demos"):
        br.load_run(d)

    d = make_run(tmp_path / "b", ["mimic", "eicu"])
    res = json.loads((d / "ricu_eicu.json").read_text())
    res["machine"] = {**res["machine"], "id": "other"}
    (d / "ricu_eicu.json").write_text(json.dumps(res))
    with pytest.raises(SystemExit, match="different machines"):
        br.load_run(d)


def test_find_run(tmp_path):
    assert br.find_run(base=tmp_path) is None
    make_run(tmp_path / "m" / "r1", ["mimic"])
    assert br.find_run(base=tmp_path) == [tmp_path / "m" / "r1"]
    make_run(tmp_path / "m" / "r2", ["mimic"])
    with pytest.raises(SystemExit, match="--run"):
        br.find_run(base=tmp_path)
    assert br.find_run(tmp_path / "x") == [tmp_path / "x"]
    assert br.find_run([tmp_path / "x", tmp_path / "y"]) == [tmp_path / "x", tmp_path / "y"]


def test_combines_runs_of_one_machine(tmp_path):
    one = br.load_run(make_run(tmp_path / "m" / "r1", ["mimic"]))
    assert not one.first_repeat_per_run  # one directory: every repeat
    assert max(c.n for c in one.cells.values()) == 3
    r2 = make_run(tmp_path / "m" / "r2", ["mimic"])
    res = json.loads((r2 / "pricu_mimic.json").read_text())
    res["machine"]["hardware"]["ram_bytes"] += 8192  # Allow small RAM differences between matching VMs.
    (r2 / "pricu_mimic.json").write_text(json.dumps(res))
    both = br.load_run([tmp_path / "m" / "r1", r2])  # several directories: first repeat of each
    assert both.first_repeat_per_run
    assert set(both.cells) == set(one.cells)
    assert all(c.n == 2 and [r["repeat"] for r in c.runs] == [0, 0] for c in both.cells.values())
    assert both.n_measured == 2 * one.n_measured
    assert both.paths == [tmp_path / "m" / "r1", r2]
    pooled = br.load_run([tmp_path / "m" / "r1", r2], first_repeat_per_run=False)
    assert all(c.n == 2 * one.cells[k].n for k, c in pooled.cells.items())
    first = br.load_run(tmp_path / "m" / "r1", first_repeat_per_run=True)
    assert all(c.n == 1 for c in first.cells.values())

    other = make_run(tmp_path / "o" / "r1", ["mimic"])
    res = json.loads((other / "ricu_mimic.json").read_text())
    res["machine"] = {**res["machine"], "id": "other"}
    (other / "ricu_mimic.json").write_text(json.dumps(res))
    with pytest.raises(SystemExit, match="different machines"):
        br.load_run([tmp_path / "m" / "r1", other])


def test_kernel_update_is_the_same_machine(tmp_path):
    r1 = make_run(tmp_path / "m" / "r1", ["mimic"])
    r2 = make_run(tmp_path / "m" / "r2", ["eicu"])
    for d, kernel in ((r1, "6.8.0-149-generic"), (r2, "6.8.0-155-generic")):
        for f in d.glob("*.json"):
            res = json.loads(f.read_text())
            res["machine"]["os"]["kernel"] = kernel
            res["pricu"]["commit"] = "a" * 40 if d == r1 else "b" * 40
            f.write_text(json.dumps(res))
    run = br.load_run([r1, r2])
    rows = dict(make_tables.machine_rows(run))
    assert rows["Kernel / architecture"].startswith("6.8.0 / ")
    assert rows["pricu"] == "0.1.0 (b11e45e)"  # the release commit, whatever builds the runs recorded


def _rerun(root, sources, workloads=("load_sofa", "grid"), machine_id=None):
    """A later run of *workloads* only, with other row counts and a finishing date."""
    d = make_run(root, sources)
    for f in d.glob("*.json"):
        res = json.loads(f.read_text())
        res["runs"] = [{**r, "rows": 2000, "finished": "2026-02-01T00:00:00Z"}
                       for r in res["runs"] if r["workload"] in workloads]
        if machine_id:
            res["machine"] = {**res["machine"], "id": machine_id}
        f.write_text(json.dumps(res))
    return d


def test_rerun_replaces_the_cells_it_measured(tmp_path):
    base = make_run(tmp_path / "m" / "final", ["mimic", "eicu"])
    alone = br.load_run(base)
    run = br.load_run(base, rerun=_rerun(tmp_path / "m" / "nolimit", ["mimic"]))
    assert set(run.cells) == set(alone.cells) and run.sources == ["mimic", "eicu"]
    for key, cell in run.cells.items():
        replaced = key[0] == "mimic" and key[2] in ("load_sofa", "grid")
        assert (key in run.replaced) == replaced
        assert cell.n == alone.cells[key].n
        assert cell.rows == (2000 if replaced else 1000)
    assert run.n_measured == alone.n_measured  # a replaced record counts once
    assert dict(make_tables.machine_rows(run))["Rerun"] == "Load SOFA and per-stay grid, 2026-02-01"
    assert "Rerun" not in dict(make_tables.machine_rows(alone))


def test_rerun_of_pooled_runs(tmp_path):
    base = [make_run(tmp_path / "m" / f"final-r{i}", ["mimic"]) for i in (1, 2, 3)]
    reruns = [_rerun(tmp_path / "m" / f"nolimit-r{i}", ["mimic"], ("grid",)) for i in (1, 2, 3)]
    run = br.load_run(base, rerun=reruns)
    cell = run.cell("mimic", "pricu", "grid", "default")
    assert run.first_repeat_per_run and cell.n == 3 and cell.rows == 2000
    assert {r["repeat"] for r in cell.runs} == {0}
    assert run.cell("mimic", "pricu", "load_sofa", "default").rows == 1000
    with pytest.raises(SystemExit, match="must match"):
        br.load_run(base, rerun=reruns[:1])


def test_rerun_on_another_machine_is_rejected(tmp_path):
    base = make_run(tmp_path / "m" / "final", ["mimic"])
    with pytest.raises(SystemExit, match="different machines"):
        br.load_run(base, rerun=_rerun(tmp_path / "o" / "nolimit", ["mimic"], machine_id="other"))


def test_first_repeat_is_the_lowest_repeat_index(tmp_path):
    runs = []
    for d in ("r1", "r2", "r3"):
        root = make_run(tmp_path / "m" / d, ["mimic"])
        res = json.loads((root / "pricu_mimic.json").read_text())
        res["runs"].reverse()  # Select by repeat index regardless of record order.
        (root / "pricu_mimic.json").write_text(json.dumps(res))
        runs.append(root)
    run = br.load_run(runs)
    cell = run.cell("mimic", "pricu", "grid", "default")
    assert cell.n == 3 and {r["repeat"] for r in cell.runs} == {0}
    v = cell.value("wall_s")  # First repeats share the fixture's base time.
    assert v.mean == v.median == 40.0 and v.sd == 0.0


def test_first_repeat_is_never_replaced(tmp_path):
    special = {
        ("mimic", "ricu", "import", "default", "stock", 0): "timeout",
        ("mimic", "pricu", "load_hr", "default", None, 0): "error",
    }
    dirs = [make_run(tmp_path / "m" / "r1", ["mimic"], special), make_run(tmp_path / "m" / "r2", ["mimic"])]
    run = br.load_run(dirs)
    limit = run.cell("mimic", "ricu", "import", "default")  # a limit stays a lower bound
    assert limit.status == "limit" and limit.n == 2 and limit.value("wall_s").lower_bound
    failed = run.cell("mimic", "pricu", "load_hr", "default")  # Keep the failed first repeat of r1.
    assert failed.status == "partial" and len(failed.ok) == 1 and failed.n == 2


def test_first_repeats_checks_the_repeat_index():
    rec = {"source": "mimic", "workload": "grid", "setting": "default", "variant": None}
    assert br.first_repeats([{**rec, "repeat": 2}, {**rec, "repeat": 1}]) == [{**rec, "repeat": 1}]
    with pytest.raises(SystemExit, match="without a repeat"):
        br.first_repeats([rec])
    with pytest.raises(SystemExit, match="twice"):
        br.first_repeats([{**rec, "repeat": 0}, {**rec, "repeat": 0}])


def test_tables_name_the_first_repeat_selection(tmp_path):
    run = br.load_run([make_run(tmp_path / "m" / d, ["mimic"]) for d in ("r1", "r2", "r3")])
    t = make_tables.bench_table(run, "wall_s")
    assert ("Mean $\\pm$ SD of $n = 3$ runs, one on each of three virtual machines of the same "
            "type.}") in t
    assert "unless marked" not in t and "identical" not in t
    for c in run.cells.values():
        for r in c.runs:
            r["finished"] = "2026-01-01T00:00:00Z"
    rows = dict(make_tables.machine_rows(run))
    assert rows["Machines"] == "3 virtual machines of the same type, one run each"
    used = sum(c.n for c in run.cells.values())
    assert rows["Runs"] == f"{used} of {run.n_measured}, 2026-01-01 to 2026-01-01"
    assert used < run.n_measured


def test_os_label():
    assert br.os_label({"name": "Ubuntu", "version": "Ubuntu 24.04.5 LTS"}) == "Ubuntu 24.04.5 LTS"
    assert br.os_label({"name": "macOS", "version": "27.3"}) == "macOS 27.3"


def test_plots_write_files(run, tmp_path):
    assert plot_bench.plot_main(run, tmp_path / "main.pdf")
    assert plot_bench.plot_detail(run, tmp_path / "detail.pdf")
    assert (tmp_path / "main.pdf").stat().st_size > 1000


def test_plots_single_source(tmp_path):
    run = br.load_run(make_run(tmp_path / "m" / "r", ["hirid"]))
    assert plot_bench.plot_main(run, tmp_path / "main.pdf")


def test_n_note_marks_single_runs(tmp_path):
    # Drop later ricu import repeats to test the missing whisker and its note.
    single = {
        (s, "ricu", "import", st, "stock", r)
        for s in SOURCES for st in ("default", "single") for r in (1, 2)
    }
    run = br.load_run(make_run(tmp_path / "m" / "r", SOURCES, SPECIAL, DROP | single))
    notes = plot_bench.new_notes()
    for wl in plot_bench.MAIN_WORKLOADS:
        plot_bench.draw(plot_bench.plt.figure().gca(), run, wl, "wall_s",
                        plot_bench.MAIN_SERIES, notes)
    text = plot_bench.n_note(notes)
    assert "n = 3" in text and "n = 1: ricu import (no whisker)" in text
    assert notes["limit"]


def test_bench_table(run):
    t = make_tables.bench_table(run, "wall_s")
    lines = {ln.split(" & ")[0] + "|" + ln.split(" & ")[1]: ln.removesuffix(r" \\").split(" & ")
             for ln in t.splitlines() if ln.count(" & ") >= 8}
    aumc = lines["AUMCdb|Import"]
    assert aumc[2] == "$>$ 12 h (1/3)" and aumc[4].startswith("$>$ ")  # limit and ratio bound
    assert "n=" not in lines["MIMIC-III|Import"][2]  # ricu import uses the table's default n.
    assert "stock" not in t.split(r"\midrule")[0]  # no stock-ricu column
    assert any("(2/3 ok)" in ln for ln in t.splitlines() if "Load SOFA" in ln)
    assert any("not run" in ln for ln in t.splitlines() if "Per-stay grid" in ln)
    assert any("error" in ln for ln in t.splitlines() if "Load Heart Rate" in ln)
    m = make_tables.bench_table(run, "peak_rss_bytes")
    assert "$>$ 180 GB (1/3)" in m


def test_machine_table_and_summary(run, tmp_path):
    t = make_tables.machine_table(run)
    assert "Mac Studio, Apple M3 Ultra, 256 GB, macOS 27.3" in t and "R / ricu & 4.3.3 / 0.6.3" in t
    make_tables.summary_csv(run, tmp_path / "s.csv")
    rows = list(csv.DictReader(open(tmp_path / "s.csv")))
    lim = [r for r in rows if r["source"] == "aumc" and r["workload"] == "import"
           and r["tool"] == "ricu" and r["setting"] == "default"]
    assert lim[0]["status"] == "limit" and lim[0]["lower_bound"] == "1"


# Parity ---------------------------------------------------------------------------

EXT = """<?xml version='1.0' encoding='utf-8'?>
<testsuites><testsuite>
<testcase classname="t" name="test_concept_comparison[hirid-hr]" />
<testcase classname="t" name="test_concept_comparison[hirid-sep3]"><skipped message="no source data for hirid/sep3 (ricu and pricu both empty)" /></testcase>
<testcase classname="t" name="test_concept_comparison[hirid-age]" />
<testcase classname="t" name="test_concept_comparison[mimic_demo-hr]"><failure message="2 values differ" /></testcase>
<testcase classname="t" name="test_concept_comparison[mimic_demo-sep3]" />
<testcase classname="t" name="test_concept_comparison[mimic_demo-etco2]"><skipped message="no data in R for mimic_demo/etco2" /></testcase>
</testsuite></testsuites>"""
GRID = """<?xml version='1.0' encoding='utf-8'?>
<testsuites><testsuite>
<testcase classname="t" name="test_stay_windows_matches_r[hirid]" />
<testcase classname="t" name="test_clipped_grid_matches_r[hirid-hr-1h]" />
<testcase classname="t" name="test_clipped_grid_matches_r[hirid-sep3-1h]"><skipped message="no source data for hirid/sep3 @ 1.0h (ricu and pricu both empty); R produced no clipped grid for hirid/sep3 @ 1.0h; R error: x" /></testcase>
<testcase classname="t" name="test_clipped_grid_matches_r[hirid-cort-1h]"><skipped message="extract_ts(cort) not available for hirid: ValueError" /></testcase>
<testcase classname="t" name="test_clipped_grid_matches_r[hirid-sofa-1h]" />
<testcase classname="t" name="test_clipped_grid_matches_r[hirid-dopa60-1h]"><skipped message="'dopa60' is not defined for hirid; R's grid has no values for it" /></testcase>
<testcase classname="t" name="test_clipped_grid_matches_r[mimic_demo-cort-1h]"><skipped message="R produced no clipped grid for mimic_demo/cort @ 1.0h (R grid script timed out)" /></testcase>
</testsuite></testsuites>"""


RULE, DOUBLE = "-" * 70, "=" * 70
# Synthetic ext lane report in the harness format from tests/comparison/conftest.py.
REPORT = f"""tests running
{DOUBLE}
Extensive comparison report: hirid
  threads: 8
{DOUBLE}
  Compared: 2  |  Passed: 2  |  Failed: 0  |  Skipped: 0  |  No data: 1  |  Total: 2
  Match rate: 100.0%
  Passes with a [marker]: 1  |  duplicate-key grouped: 0  |  duplicate-key positional: 1  |  unmatched rows: 1
  Values differing: exact 1 / beyond tol 0  |  concepts with values compared: 2
{RULE}
  [PASS] age                   R=    10 rows  Py=    10 rows  values differing: exact 0 / beyond tol 0
  [PASS] hr                    R=    10 rows  Py=    10 rows  values differing: exact 1 / beyond tol 0  [duplicate-key positional; 10 rows compared; key groups differ (compared across keys) R 2 / Py 2]
{RULE}
  No data (1): sep3
{DOUBLE}

{DOUBLE}
Extensive comparison report: mimic_demo
  threads: 8
{DOUBLE}
  Compared: 2  |  Passed: 1  |  Failed: 1  |  Skipped: 1  |  Total: 3
  Match rate: 50.0%
  Passes with a [marker]: 0  |  duplicate-key grouped: 0  |  duplicate-key positional: 0  |  unmatched rows: 0
  Values differing: exact 0 / beyond tol 0  |  concepts with values compared: 2
{RULE}
  [FAIL] hr                    R=    10 rows  Py=     9 rows  (diff=1)  values differing: exact 0 / beyond tol 0  [unique-key join; 9 rows compared; unmatched R 1 / Py 0]
         Row count differs
  [PASS] sep3                  R=    10 rows  Py=    10 rows  (diff=0)  values differing: exact 0 / beyond tol 0
{RULE}
  Skipped:
    etco2                 no data
{DOUBLE}
"""


@pytest.fixture
def junit(tmp_path):
    (tmp_path / "x_ext_patched_t1.xml").write_text(EXT)
    (tmp_path / "x_ext_patched_t1.log").write_text(REPORT)
    (tmp_path / "x_grid_patched_t1.xml").write_text(GRID)
    (tmp_path / "x_ext_stock_t1.xml").write_text(EXT)  # other variant: ignored
    (tmp_path / "x_ext_patched_t2.xml").write_text(EXT)  # other run: ignored
    return tmp_path


def test_parity_matrix(junit):
    files = make_parity.junit_files(junit, "t1")
    assert [f.name for f in files] == ["x_ext_patched_t1.xml", "x_grid_patched_t1.xml"]
    rows = {(r["concept"], r["source"]): r for r in make_parity.build(files)}
    assert rows[("hr", "hirid")]["outcome"] == "pass"
    assert rows[("sep3", "hirid")]["load"] == "no_source_data"
    assert rows[("sep3", "hirid")]["grid"] == "no_source_data"
    assert rows[("sep3", "hirid")]["outcome"] == "no_source_data"
    # a skip without the pricu check is not counted as "no source data"
    assert rows[("etco2", "mimic_demo")]["load"] == "skipped"
    assert rows[("cort", "hirid")]["grid"] == "not_available"
    assert rows[("cort", "hirid")]["outcome"] == "not_defined"
    assert rows[("dopa60", "hirid")]["grid"] == "not_available"
    assert rows[("sofa", "hirid")]["load"] == "not_tested"
    assert rows[("sofa", "hirid")]["outcome"] == "pass"
    assert rows[("age", "mimic_demo")]["outcome"] == "not_defined"
    assert rows[("hr", "mimic_demo")]["outcome"] == "fail"
    assert rows[("cort", "mimic_demo")]["grid"] == "skipped"  # timed out, not "no data"
    assert rows[("cort", "mimic_demo")]["outcome"] == "skipped"
    # A passing test can still report unmatched keys.
    assert rows[("age", "hirid")]["load_rows"] == "identical"
    assert rows[("sep3", "mimic_demo")]["load_rows"] == "identical"
    assert rows[("hr", "hirid")]["load_rows"] == "differ"
    assert rows[("hr", "mimic_demo")]["load_rows"] == "differ"
    assert rows[("sep3", "hirid")]["load_rows"] == ""
    assert rows[("sofa", "hirid")]["load_rows"] == ""


@pytest.mark.parametrize("status,r,py,diff,rest,flag", [
    ("PASS", 5, 5, None, "", "identical"),
    ("PASS", 5, 5, "0", "  values differing: exact 2 / beyond tol 0", "identical"),
    ("PASS", 5, 5, None, "  [duplicate-key positional; 5 rows compared]", "identical"),
    ("PASS", 5, 5, "0", "  [unique-key join; 5 rows compared; cols only in R ['x']]", "identical"),
    ("PASS", 5, 4, "1", "", "differ"),
    ("PASS", 5, 5, "0", "  [unique-key join; 4 rows compared; unmatched R 1 / Py 1]", "differ"),
    ("PASS", 5, 5, None, "  [positional; 5 rows compared]", "differ"),  # no keys to match
    ("FAIL", 5, 5, "0", "", "differ"),
])
def test_rows_flag(status, r, py, diff, rest, flag):
    assert make_parity.rows_flag(status, r, py, diff, rest)[0] == flag


def test_report_errors(junit, tmp_path):
    log = tmp_path / "x_ext_patched_t1.log"
    files = make_parity.junit_files(junit, "t1")
    log.write_text("tests running\n1 passed\n")
    with pytest.raises(SystemExit, match="no 'Extensive comparison report' block"):
        make_parity.build(files)
    log.unlink()
    with pytest.raises(SystemExit, match="no lane log"):
        make_parity.build(files)
    log.write_text(REPORT.replace("Compared: 2  |  Passed: 2", "Compared: 3  |  Passed: 2"))
    with pytest.raises(SystemExit, match="does not match its concept lines"):
        make_parity.build(files)
    log.write_text(REPORT.replace("unmatched rows: 1", "unmatched rows: 0"))
    with pytest.raises(SystemExit, match="unmatched"):
        make_parity.build(files)
    # Reject report entries absent from JUnit or inconsistent with its outcomes.
    log.write_text(REPORT.replace("  [PASS] sep3 ", "  [PASS] zzzz "))
    with pytest.raises(SystemExit, match="not in the JUnit files: mimic_demo/zzzz"):
        make_parity.build(files)
    log.write_text(REPORT.replace("  [PASS] sep3 ", "  [PASS] etco2"))
    with pytest.raises(SystemExit, match="mimic_demo/etco2: in the report but skipped"):
        make_parity.build(files)


def test_parity_rejects_duplicates_and_empty(junit, tmp_path):
    (junit / "y_ext_patched_t1.xml").write_text(EXT)
    with pytest.raises(SystemExit, match="more than one file"):
        make_parity.build(make_parity.junit_files(junit, "t1"))
    with pytest.raises(SystemExit, match="no <lane>"):
        make_parity.junit_files(junit, "nope")


def test_parity_test_counts(junit, tmp_path):
    files = make_parity.junit_files(junit, "t1")
    counts = {(r["source"], r["suite"], r["test"], r["outcome"]): r["tests"]
              for r in make_parity.count_tests(files)}
    # The counts include stay-window tests.
    assert counts[("hirid", "grid", "test_stay_windows_matches_r", "pass")] == 1
    assert counts[("hirid", "grid", "test_clipped_grid_matches_r", "not_available")] == 2
    assert counts[("hirid", "load", "test_concept_comparison", "no_source_data")] == 1
    assert counts[("mimic_demo", "grid", "test_clipped_grid_matches_r", "skipped")] == 1
    assert sum(counts.values()) == 13
    out = tmp_path / "parity" / "parity_matrix.csv"
    make_parity.write_all(files, out)
    with open(make_parity.tests_path(out), newline="") as f:
        assert next(csv.reader(f)) == make_parity.TEST_FIELDS


def test_parity_csv_plot_and_table(junit, tmp_path):
    rows = make_parity.build(make_parity.junit_files(junit, "t1"))
    out = tmp_path / "parity" / "parity_matrix.csv"
    make_parity.write(rows, out)
    assert open(out).readline().strip() == ",".join(make_parity.FIELDS)
    plot_parity.plot(plot_parity.read(out), tmp_path / "p.pdf")
    assert (tmp_path / "p.pdf").stat().st_size > 1000
    t = make_tables.parity_table(out)
    assert t.index("HiRID") < t.index("MIMIC-III demo")
    assert "fail" in t and "no data available" in t


def test_machine_notes():
    assert "SATA SSD" in br.machine_notes("epycmilan-62v-1t")["storage"]
    assert br.machine_notes("unknown") == {}
    assert br.machine_notes(None) == {}


def test_machine_table_has_one_storage_row(tmp_path):
    run = br.load_run(make_run(tmp_path / "m" / "r1", ["mimic"]))
    disk = {"device_model": "Disk A", "fs_type": "apfs", "ssd": True}
    run.machine["storage"] = {"data": disk, "raw": dict(disk), "scratch": dict(disk)}
    rows = [k for k, _ in make_tables.machine_rows(run) if k.startswith("Storage")]
    assert rows == ["Storage"]
    run.machine["storage"]["scratch"] = {**disk, "device_model": "Disk B"}
    storage = dict(make_tables.machine_rows(run))["Storage"]
    assert storage.count(";") == 1 and "Disk A" in storage and "Disk B" in storage


def test_machine_pair_table_keeps_both_captions(run):
    t = make_tables.machine_pair_table(run, run)
    assert t.count(r"\begin{table*}") == 1 and t.count(r"\begin{minipage}") == 2
    assert t.count(r"\caption{") == 2
    assert r"\label{tab:bench-machine}" in t and r"\label{tab:bench-linux-machine}" in t
    assert t.count("R / ricu & 4.3.3 / 0.6.3") == 2


def test_ram_label():
    assert br.ram_label(256 * 2**30) == "256 GB"
    assert br.ram_label(994 * 2**30) == "1 TB"
    assert br.ram_label(None) == "?"


def test_limit_legend_only_when_a_job_hit_a_limit(run, tmp_path):
    assert "hit its limit" in make_tables.bench_table(run, "wall_s")
    clean = br.load_run(make_run(tmp_path / "c" / "r", ["mimic"]))
    t = make_tables.bench_table(clean, "wall_s")
    assert "$>$" not in t and "hit its limit" not in t


def test_row_count_note_only_when_a_cell_carries_the_mark(tmp_path):
    d = make_run(tmp_path / "m" / "r", ["mimic"])
    t = make_tables.bench_table(br.load_run(d), "wall_s")
    assert r"$^\ddagger$" not in t and "row counts differ" not in t
    res = json.loads((d / "pricu_mimic.json").read_text())
    for r in res["runs"]:
        if r["workload"] == "grid":
            r["rows"] = 999
    (d / "pricu_mimic.json").write_text(json.dumps(res))
    t = make_tables.bench_table(br.load_run(d), "wall_s")
    grid = next(ln for ln in t.splitlines() if "Per-stay grid" in ln)
    assert r"$^\ddagger$" in grid and r"$^\ddagger$: ricu and pricu row counts differ." in t


def test_unless_marked_only_when_a_cell_has_another_run_count(run, tmp_path):
    assert "$n = 3$ runs unless marked.}" in make_tables.bench_table(run, "wall_s")  # a partial cell
    clean = br.load_run(make_run(tmp_path / "c" / "r", ["mimic"]))
    t = make_tables.bench_table(clean, "wall_s")
    assert "Mean $\\pm$ SD of $n = 3$ runs.}" in t and "unless marked" not in t
    short = br.load_run(make_run(tmp_path / "s" / "r", ["mimic"],
                                 drop={("mimic", "pricu", "grid", "default", None, 2)}))
    t = make_tables.bench_table(short, "wall_s")
    assert "$^{n=2}$" in t and "$n = 3$ runs unless marked.}" in t
    special = {("mimic", "pricu", "load_hr", "default", None, 0): "error"}
    pooled = br.load_run([make_run(tmp_path / "p" / "r1", ["mimic"], special)]
                         + [make_run(tmp_path / "p" / d, ["mimic"]) for d in ("r2", "r3")])
    assert ("$n = 3$ runs unless marked, one on each of three virtual machines of the same type.}"
            in make_tables.bench_table(pooled, "wall_s"))


def test_memory_unit_only_in_memory_tables(run):
    assert "Memory in GB" not in make_tables.bench_table(run, "wall_s")
    assert r"Memory in GB ($10^9$ bytes).}" in make_tables.bench_table(run, "peak_rss_bytes")


def test_four_worker_column_is_headed_pricu(run):
    head = make_tables.bench_table(run, "wall_s").split(r"\midrule")[0].splitlines()
    assert head[-4:] == [
        r" & & & & & & & & 8 threads, \\",
        r" & & \multicolumn{3}{c}{8 threads} & \multicolumn{3}{c}{1 thread} & 4 workers \\",
        r"\cmidrule(lr){3-5}\cmidrule(lr){6-8}\cmidrule(l){9-9}",
        r"Dataset & Workload & ricu & pricu & ratio & ricu & pricu & ratio & pricu \\",
    ]
    assert r"\begin{tabular}{llllrllrl}" in head  # nine columns, as in each header row above


def test_short_database_names():
    for labels in (make_tables.SOURCE_LABELS, style.LABELS, supplement.SOURCE_LABELS,
                   plot_bench.SHORT, plot_parity.SHORT):
        assert labels["eicu"] == "eICU" and labels["aumc"] == "AUMCdb"
    for labels in (make_tables.SOURCE_LABELS, style.LABELS, supplement.SOURCE_LABELS,
                   plot_parity.SHORT):
        assert labels["eicu_demo"] == "eICU demo"


def test_caption_title_names_the_setting():
    assert br.caption_title({"id": "m3ultra-256g"}, "Wall time") == "Mac workstation: wall time"
    assert br.caption_title({"id": "epycmilan-62v-1t"}, "Wall time") == "Linux server: wall time"
    assert br.caption_title({"id": "unknown"}, "Wall time") == "Wall time"


def test_patched_import_is_the_headline_for_sources_stock_ricu_cannot_import(tmp_path):
    assert br.headline_variant("ricu", "import", "sic", frozenset({"sic"})) == "patched"
    assert br.headline_variant("ricu", "import", "mimic", frozenset({"sic"})) == "stock"
    assert br.headline_variant("ricu", "grid", "sic", frozenset({"sic"})) == "patched"
    assert br.headline_variant("pricu", "import", "sic", frozenset({"sic"})) is None
    run = br.load_run(make_run(tmp_path / "m" / "r1", ["mimic"]))
    assert run.import_patched == frozenset(br.bench_config().get("ricu_import_patched", []))
