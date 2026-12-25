"""Test comparison tables and provenance with synthetic parity results."""

import csv
import json

import pytest

from figures import make_parity, parity_provenance
from tables import make_comparison_tables as mct

SOURCES = ["mimic", "hirid", "miiv_demo"]
# (concept, source) -> (load, grid). Every other pair passes both tests.
SPECIAL = {
    ("age", s): ("pass", "not_tested") for s in SOURCES
} | {
    ("sofa", s): ("not_tested", "pass") for s in SOURCES
} | {
    ("hr", "mimic"): ("fail", "pass"),
    ("cort", "hirid"): ("not_tested", "not_available"),
    ("tri", "hirid"): ("not_tested", "not_available"),
    ("sep3", "hirid"): ("no_source_data", "no_source_data"),
    ("susp_inf", "hirid"): ("no_source_data", "no_source_data"),
    ("tri", "miiv_demo"): ("no_source_data", "pass"),
    ("methb", "miiv_demo"): ("no_source_data", "pass"),
}
CONCEPTS = ["age", "cort", "hr", "methb", "sep3", "sofa", "susp_inf", "tri"]
NOTES = [
    {"sources": "hirid", "concepts": "sep3 susp_inf", "text": "No samples."},
    {"sources": "miiv miiv_demo", "concepts": "tri", "text": r"No troponin~I."},
    {"sources": "aumc", "concepts": "tri", "text": "Unused."},
]
# Grid fixtures cover multiple intervals and stay windows.
GRID_TESTS = {
    "mimic": {"pass": 7, "fail": 1},
    "hirid": {"pass": 4, "not_available": 2, "no_source_data": 2},
    "miiv_demo": {"pass": 8},
}


def matrix_rows():
    rows = []
    for c in CONCEPTS:
        for s in SOURCES:
            load, grid = SPECIAL.get((c, s), ("pass", "pass"))
            flag = "" if load not in ("pass", "fail") else (
                "identical" if load == "pass" and (c, s) != ("hr", "hirid") else "differ")
            rows.append({"concept": c, "category": "", "source": s, "load": load, "grid": grid,
                         "outcome": make_parity.combine(load, grid), "load_rows": flag})
    return rows


def grid_test_rows(grid=GRID_TESTS):
    rows = [{"source": s, "suite": "load", "test": "test_concept_comparison", "outcome": "pass",
             "tests": "99"} for s in SOURCES]  # the concept suite does not enter the table
    for s, outcomes in grid.items():
        rows += [{"source": s, "suite": "grid", "test": "test_clipped_grid_matches_r",
                  "outcome": o, "tests": str(n)} for o, n in outcomes.items()]
        rows.append({"source": s, "suite": "grid", "test": "test_stay_windows_matches_r",
                     "outcome": "pass", "tests": "1"})
    return rows


def body(tex: str) -> list[str]:
    return [line for line in tex.splitlines() if line.endswith(r"\\")]


def test_concept_table_counts_and_order():
    tex, unused = mct.concept_table(matrix_rows(), NOTES)
    assert body(tex) == [
        r"Source & Compared & Passed & Identical rows & Not compared \\",
        r"\texttt{mimic} & 7 & 6 & 6 &  \\",
        r"\texttt{hirid} & 3 & 3 & 2 & 2 without a mapping in the source; "
        r"2 without data in either tool (\texttt{sep3}, \texttt{susp\_inf})$^{a}$ \\",
        r"Sum & 10 & 9 & 8 & \\",  # the generated configuration stays out of the sum
        r"\texttt{miiv\_demo} (generated reference configuration) & 5 & 5 & 5 & "
        r"2 without data in either tool (\texttt{methb}, \texttt{tri}$^{b}$) \\",  # methb has no note: no mark
    ]
    assert r"\texttt{sofa} is compared in the per-stay test only" in tex
    assert r"\label{tab:concept}" in tex and "exactly the same keys" in tex
    notes = [line for line in tex.splitlines() if line.startswith("$^")]
    assert notes == [
        "$^{a}$~No samples.",
        r"$^{b}$~No troponin~I.",
    ]
    assert "PENDING{" not in tex and "Without data in either tool'': both tools return an empty result" in tex
    assert unused == [NOTES[2]]


def test_concept_table_without_no_source_data_has_no_notes():
    rows = [r | {"load": "pass", "load_rows": "identical"} for r in matrix_rows()
            if r["load"] == "no_source_data"]
    rows += [r for r in matrix_rows() if r["load"] != "no_source_data"]
    tex, unused = mct.concept_table(rows, NOTES)
    assert "minipage" not in tex and "without data" not in tex and len(unused) == 3


def test_stay_table_counts_and_caption():
    tex = mct.stay_table(grid_test_rows(), matrix_rows())
    assert body(tex) == [
        r"Source & Passed & Failed & Skipped: no mapping in the source & Skipped: no data in either tool \\",
        r"\texttt{mimic} & 8 & 1 & 0 & 0 \\",
        r"\texttt{hirid} & 5 & 0 & 2 & 2 \\",
        r"\texttt{miiv\_demo} & 9 & 0 & 0 & 0 \\",
    ]
    assert "plus two additional tests per source" in tex and r"\label{tab:stay}" in tex


def test_stay_table_other_skips_and_uneven_extras():
    grid = GRID_TESTS | {"hirid": GRID_TESTS["hirid"] | {"skipped": 3}}
    tex = mct.stay_table(grid_test_rows(grid), matrix_rows())
    assert "Skipped: other" in tex and r"\texttt{hirid} & 5 & 0 & 2 & 2 & 3 \\" in tex
    assert "plus additional tests (" in tex
    with pytest.raises(ValueError, match="unknown outcomes"):
        mct.stay_table(grid_test_rows(GRID_TESTS | {"mimic": {"weird": 1}}), matrix_rows())


def _write_csv(path, fields, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return path


def test_write_all(tmp_path, capsys):
    out = tmp_path / "out"
    out.mkdir()
    assert mct.write_all(out, matrix=tmp_path / "none.csv") == []
    matrix = _write_csv(tmp_path / "parity_matrix.csv", make_parity.FIELDS, matrix_rows())
    notes = _write_csv(tmp_path / "notes.csv", mct.NOTE_FIELDS, NOTES)
    written = mct.write_all(out, matrix=matrix, tests=tmp_path / "parity_tests.csv", notes=notes)
    assert [p.name for p in written] == ["comparison_concept.tex"]
    assert "no per-stay table" in capsys.readouterr().out
    tests = _write_csv(tmp_path / "parity_tests.csv", make_parity.TEST_FIELDS, grid_test_rows())
    written = mct.write_all(out, matrix=matrix, tests=tests, notes=notes)
    assert [p.name for p in written] == ["comparison_concept.tex", "comparison_stay.tex"]
    assert "note for aumc / tri not used" in capsys.readouterr().out
    # The tables of the added concepts follow when their matrix is there.
    _write_csv(tmp_path / "parity_matrix_added.csv", make_parity.FIELDS, matrix_rows())
    _write_csv(tmp_path / "parity_tests_added.csv", make_parity.TEST_FIELDS, grid_test_rows())
    written = mct.write_all(out, matrix=matrix, tests=tests, notes=notes)
    assert [p.name for p in written] == ["comparison_concept.tex", "comparison_stay.tex",
                                         "comparison_concept_added.tex", "comparison_stay_added.tex"]
    assert r"\label{tab:stay-added}" in (out / "comparison_stay_added.tex").read_text()


def test_committed_notes_have_the_expected_header():
    rows = mct.read_csv(mct.NOTES, mct.NOTE_FIELDS)
    assert rows and all(r["text"] for r in rows)


# --- provenance -------------------------------------------------------------------------


def _junit(tests, failures=0, skipped=0, ts="2026-01-02T10:00:00+01:00", name="test_x"):
    cases = []
    for i in range(tests):
        if i < failures:
            inner = '<failure message="m" />'
        elif i < failures + skipped:
            inner = '<skipped message="no source data for s/c" />'
        else:
            inner = ""
        cases.append(f'<testcase classname="t" name="{name}[src-c{i}]">{inner}</testcase>')
    return (f'<testsuites><testsuite name="pytest" errors="0" failures="{failures}" '
            f'skipped="{skipped}" tests="{tests}" time="60.4" timestamp="{ts}" hostname="h">'
            + "".join(cases) + "</testsuite></testsuites>")


@pytest.fixture
def runs(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "src_ext_patched_r1.xml").write_text(_junit(3, skipped=1))
    (logs / "src_grid_patched_r1.xml").write_text(_junit(4))
    (logs / "src_other_patched_r1.xml").write_text(_junit(2))
    (logs / "src_ext_patched_r2.xml").write_text(_junit(3, skipped=1, ts="2026-01-02T12:00:00+01:00"))
    parity = tmp_path / "set"
    parity.mkdir()
    (parity / "src_ext_patched_s.xml").symlink_to(logs / "src_ext_patched_r2.xml")
    (parity / "src_grid_patched_s.xml").symlink_to(logs / "src_grid_patched_r1.xml")
    matrix = tmp_path / "parity_matrix.csv"
    matrix.write_text("x\n")
    make_parity.tests_path(matrix).write_text("y\n")
    make_parity.counts_path(matrix).write_text("z\n")
    return tmp_path, sorted(logs.glob("*_r1.xml")), matrix


def test_provenance_record(runs, monkeypatch):
    tmp_path, extra, matrix = runs
    run = {"tags": {"r1": {"pricu_commit": "a"}, "r2": {"pricu_commit": "b"}}}
    rec = parity_provenance.build(tmp_path / "set", "s", extra, run, matrix)
    lanes = {(r["tag"], r["suite"]): r for r in rec["lanes"]}
    assert set(lanes) == {("r1", "ext"), ("r1", "grid"), ("r1", "other"), ("r2", "ext")}
    assert lanes[("r2", "ext")]["in_parity_matrix"] and lanes[("r1", "grid")]["in_parity_matrix"]
    assert not lanes[("r1", "ext")]["in_parity_matrix"]
    assert lanes[("r2", "ext")]["outcomes"] == {"no_source_data": 1, "pass": 2}
    assert lanes[("r1", "grid")]["sources"] == ["src"] and lanes[("r1", "grid")]["duration_s"] == 60
    assert rec["tags"]["r1"]["tests"] == 9 and rec["tags"]["r1"]["lanes"] == [
        "src_ext", "src_grid", "src_other"]
    assert rec["tags"]["r2"]["first_start_utc"] == "2026-01-02T11:00:00+00:00"
    assert rec["parity_matrix_sha256"] == parity_provenance.sha256(matrix)
    assert rec["parity_counts_sha256"] == parity_provenance.sha256(make_parity.counts_path(matrix))
    text = json.dumps(rec)
    assert str(tmp_path) not in text and '"h"' not in text
    with pytest.raises(SystemExit, match="no entry for tag"):
        parity_provenance.build(tmp_path / "set", "s", extra, {"tags": {"r1": {}}}, matrix)

    # Rebuilding without --run keeps the curated description.
    out = tmp_path / "provenance.json"
    out.write_text(json.dumps(rec))
    monkeypatch.setattr("sys.argv", ["p", str(tmp_path / "set"), "--tag", "s", "--matrix",
                                     str(matrix), "--out", str(out)])
    parity_provenance.main()
    again = json.loads(out.read_text())
    assert again["run"] == run and len(again["lanes"]) == 2


def test_provenance_rejects_inconsistent_suite_counts(runs):
    tmp_path, extra, matrix = runs
    bad = tmp_path / "logs" / "src_other_patched_r1.xml"
    bad.write_text(_junit(2).replace('tests="2"', 'tests="5"'))
    with pytest.raises(SystemExit, match="disagree"):
        parity_provenance.build(tmp_path / "set", "s", extra, {"tags": {"r1": {}, "r2": {}}}, matrix)
