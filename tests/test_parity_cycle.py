"""Test make_parity and parity_provenance on a synthetic validation cycle.

The ``miiv`` and ``miiv31`` lanes share test ids. ``hr`` and ``sofa`` represent ricu concepts.
``newc`` is added, and extension lanes also cover ``sofa``. A second run ``four_x`` adds the
concept test of ``sofa`` and of ``newg``, an added concept the cycle compares per stay only.
"""

import csv
import json

import pytest

from figures import make_parity, parity_provenance
from tables import make_comparison_tables as mct

ADDED = ["newc"]


def case(name, outcome="pass"):
    inner = {"pass": "", "fail": '<failure message="m" />',
             "nsd": '<skipped message="no source data for s/c (ricu and pricu both empty)" />',
             "nmap": "<skipped message=\"'x' is not defined for s; R's grid has no values for it\" />",
             }[outcome]
    return f'<testcase classname="t" name="{name}">{inner}</testcase>'


def junit(cases):
    fails = sum("<failure" in c for c in cases)
    skips = sum("<skipped" in c for c in cases)
    return (f'<testsuites><testsuite name="pytest" errors="0" failures="{fails}" '
            f'skipped="{skips}" tests="{len(cases)}" time="12.0" '
            f'timestamp="2026-01-02T10:00:00+01:00" hostname="h">' + "".join(cases)
            + "</testsuite></testsuites>")


def report(source, lines):
    """Build a harness report from *lines* of (status, concept, r_rows, py_rows)."""
    n_pass = sum(s == "PASS" for s, *_ in lines)
    out = ["=" * 70, f"Extensive comparison report: {source}", "=" * 70,
           f"  Compared: {len(lines)}  |  Passed: {n_pass}  |  Failed: {len(lines) - n_pass}",
           "  Passes with a [marker]: 0  |  duplicate-key grouped: 0  |  "
           "duplicate-key positional: 0  |  unmatched rows: 0", "-" * 70]
    out += [f"  [{s}] {c:20s}  R={r:6d} rows  Py={p:6d} rows  (diff={abs(r - p)})"
            for s, c, r, p in lines]
    return "\n".join(out + ["=" * 70]) + "\n"


def write_lane(d, lane, source, newc_rows=(5, 5)):
    load = [f"test_concept_comparison[{source}-hr]", f"test_concept_comparison[{source}-newc]"]
    (d / f"{lane}_ext_patched.xml").write_text(junit([case(t) for t in load]))
    (d / f"{lane}_ext_patched.log").write_text(
        report(source, [("PASS", "hr", 5, 5), ("PASS", "newc", *newc_rows)]))
    grid_all = [f"test_clipped_grid_matches_r[{source}-{c}-1h]" for c in ("hr", "sofa", "map")]
    other = [f"test_stay_windows_matches_r[{source}]"]
    (d / f"{lane}_grid_patched_alldyn.xml").write_text(
        junit([case(t) for t in grid_all[:2]] + [case(grid_all[2], "nmap")]
              + [case(t) for t in other]))
    (d / f"{lane}_grid_patched.xml").write_text(junit([case(grid_all[0])] + [case(other[0])]))
    (d / f"{lane}_other_patched.xml").write_text(junit([case(f"test_id_windows_matches_r[{source}]")]))
    (d / f"{lane}_ext_stock.xml").write_text(junit([case(load[0], "fail")]))
    (d / f"{lane}_ext_ext.xml").write_text(junit([case(load[1])]))
    (d / f"{lane}_ext_ext.log").write_text(report(source, [("PASS", "newc", *newc_rows)]))
    (d / f"{lane}_grid_ext.xml").write_text(junit(
        [case(f"test_clipped_grid_matches_r[{source}-newc-1h]"),
         case(f"test_clipped_grid_matches_r[{source}-sofa-1h]")]))


@pytest.fixture
def cycle(tmp_path):
    d = tmp_path / "cycle_x"
    d.mkdir()
    write_lane(d, "miiv", "miiv")
    write_lane(d, "miiv31", "miiv", newc_rows=(5, 6))
    (d / "gate.txt").write_text("PASS  unit exited 0\nPASS  78 lanes complete\n\n"
                                "INFO  count lines that differ: 0\n  x: 'R= 5 rows'\nGATE PASS\n")
    added = tmp_path / "added.json"
    added.write_text(json.dumps({c: {} for c in ADDED}))
    return d, added


def rows_of(path):
    with open(path, newline="") as f:
        return {(r["concept"], r["source"]): r for r in csv.DictReader(f)}


def test_cycle_matrices(cycle, tmp_path, monkeypatch):
    d, added = cycle
    out = tmp_path / "parity" / "parity_matrix.csv"
    monkeypatch.setattr("sys.argv", ["p", str(d), "--added", str(added), "--out", str(out)])
    make_parity.main()
    main = rows_of(out)
    # Keep distinct source versions and restrict this matrix to ricu concepts.
    assert {s for _, s in main} == {"miiv", "miiv@3.1"}
    assert {c for c, _ in main} == {"hr", "sofa", "map"}
    assert main[("hr", "miiv@3.1")]["outcome"] == "pass"
    assert main[("hr", "miiv@3.1")]["load_rows"] == "identical"
    assert main[("map", "miiv")]["grid"] == "not_available"
    # The per-stay column comes from the lane over all time-dependent concepts.
    assert main[("sofa", "miiv")]["grid"] == "pass" and main[("sofa", "miiv")]["load"] == "not_tested"
    added_rows = rows_of(out.with_name("parity_matrix_added.csv"))
    assert set(added_rows) == {("newc", "miiv"), ("newc", "miiv@3.1")}
    assert added_rows[("newc", "miiv")]["load_rows"] == "identical"
    assert added_rows[("newc", "miiv@3.1")]["load_rows"] == "differ"
    assert set(rows_of(out.with_name("parity_matrix_ext_ricu.csv"))) == {
        ("sofa", "miiv"), ("sofa", "miiv@3.1")}
    with open(make_parity.tests_path(out), newline="") as f:
        tests = list(csv.DictReader(f))
    load = {r["source"]: int(r["tests"]) for r in tests if r["suite"] == "load"}
    assert load == {"miiv": 1, "miiv@3.1": 1}  # the added concept's test is not counted
    stay = sum(int(r["tests"]) for r in tests
               if r["test"] == "test_stay_windows_matches_r" and r["source"] == "miiv@3.1")
    assert stay == 1
    assert make_parity.tests_path(out.with_name("parity_matrix_added.csv")).exists()


def test_cycle_without_added_keeps_every_concept(cycle):
    d, _ = cycle
    rows = make_parity.build(make_parity.cycle_files(d, "patched"))
    assert {r["concept"] for r in rows} == {"hr", "newc", "sofa", "map"}


def test_subset_lane_must_agree(cycle):
    d, _ = cycle
    (d / "miiv_grid_patched.xml").write_text(junit(
        [case("test_clipped_grid_matches_r[miiv-hr-1h]", "fail")]))
    with pytest.raises(SystemExit, match="another outcome"):
        make_parity.cycle_files(d, "patched")


def test_cycle_layout_needs_both_files(cycle):
    d, _ = cycle
    (d / "miiv31_grid_patched_alldyn.xml").unlink()
    with pytest.raises(SystemExit, match="missing miiv31_grid_patched_alldyn.xml"):
        make_parity.cycle_files(d, "patched")


def test_same_id_twice_in_one_version_is_refused(cycle):
    d, _ = cycle
    files = make_parity.cycle_files(d, "patched")
    with pytest.raises(SystemExit, match="more than one file"):
        make_parity.read_junit(files + [d / "miiv_grid_patched.xml"])


def test_lane_and_suite_from_file_names():
    from pathlib import Path
    assert make_parity.lane_of(Path("mimic_demo_ext_patched_demo.xml")) == "mimic_demo"
    assert make_parity.lane_of(Path("miiv31_grid_patched_alldyn.xml")) == "miiv31"
    assert make_parity.suite_of(Path("demo_grid_ext.xml")) == "grid"
    assert make_parity.label("miiv31", "miiv") == "miiv@3.1"
    assert make_parity.label("miiv", "miiv") == "miiv"
    assert make_parity.tests_path(Path("a/parity_matrix_added.csv")).name == "parity_tests_added.csv"
    assert make_parity.tests_path(Path("a/x.csv")).name == "parity_tests.csv"


def test_read_added_list(tmp_path):
    path = tmp_path / "added.txt"
    path.write_text("# added\nnewc\n\nother\n")
    assert make_parity.read_added(path) == {"newc", "other"}


def test_cycle_provenance(cycle, tmp_path):
    d, added = cycle
    out = tmp_path / "parity" / "parity_matrix.csv"
    make_parity.write_all(make_parity.cycle_files(d, "patched"), out,
                          make_parity.selector(make_parity.read_added(added), "ricu"))
    for name, variant, concepts in make_parity.CYCLE_EXTRA:
        make_parity.write_all(make_parity.cycle_files(d, variant), out.with_name(name),
                              make_parity.selector(make_parity.read_added(added), concepts))
    run = {"tags": {"cycle_x": {"release_commit": "abc"}}}
    rec = parity_provenance.build_cycle(d, run, out, added)
    lanes = {r["file"]: r for r in rec["lanes"]}
    assert not [f for f in lanes if "_stock" in f]
    assert lanes["miiv31_ext_patched.xml"]["sources"] == ["miiv@3.1"]
    assert lanes["miiv31_ext_patched.xml"]["in_parity_matrix"]
    assert not lanes["miiv31_ext_patched.xml"]["in_added_matrix"]
    assert lanes["miiv_grid_ext.xml"]["in_added_matrix"]
    assert lanes["miiv_grid_patched_alldyn.xml"]["variant"] == "patched_alldyn"
    assert not lanes["miiv_grid_patched.xml"]["in_parity_matrix"]
    assert lanes["miiv_other_patched.xml"]["tag"] == "cycle_x"
    assert rec["added_concepts"]["concepts"] == 1
    assert rec["gate"] == ["PASS unit exited 0", "PASS 78 lanes complete", "GATE PASS"]
    assert "parity_matrix_added_sha256" in rec and "parity_tests_ext_ricu_sha256" in rec
    assert "miiv31_grid_patched_alldyn" in rec["tags"]["cycle_x"]["lanes"]
    assert str(tmp_path) not in json.dumps(rec)
    with pytest.raises(SystemExit, match="no entry for tag"):
        parity_provenance.build_cycle(d, {"tags": {}}, out, added)


def test_added_tables(cycle, tmp_path):
    d, added = cycle
    keep = make_parity.selector(make_parity.read_added(added), "added")
    files = make_parity.cycle_files(d, "ext")
    rows = [{k: str(v) for k, v in r.items()} for r in make_parity.build(files, keep)]
    tex, _ = mct.concept_table(rows, [], "added")
    assert r"\label{tab:concept-added}" in tex and "added beyond" in tex
    assert r"\texttt{miiv@3.1} & 1 & 1 & 0 &" in tex  # passed, rows differ
    tests = [{k: str(v) for k, v in r.items()} for r in make_parity.count_tests(files, keep)]
    stay = mct.stay_table(tests, rows, "added")
    assert r"\label{tab:stay-added}" in stay and "additional" not in stay


def write_merged(d, lane, source, lines, tag="four"):
    """A concept-test lane of a second run, from (status, concept, r_rows, py_rows)."""
    cases = [case(f"test_concept_comparison[{source}-{c}]", "pass" if s == "PASS" else "fail")
             for s, c, *_ in lines]
    (d / f"{lane}_ext_patched_{tag}.xml").write_text(junit(cases))
    (d / f"{lane}_ext_patched_{tag}.log").write_text(report(source, lines))


@pytest.fixture
def merged(cycle, tmp_path):
    d, _ = cycle
    for lane in ("miiv", "miiv31"):  # newg: added, compared per stay only in the cycle
        (d / f"{lane}_grid_ext.xml").write_text(junit(
            [case(f"test_clipped_grid_matches_r[miiv-{c}-1h]") for c in ("newc", "sofa", "newg")]))
    added = tmp_path / "added_g.json"
    added.write_text(json.dumps({"newc": {}, "newg": {}}))
    m = tmp_path / "four_x"
    m.mkdir()
    write_merged(m, "miiv", "miiv", [("PASS", "sofa", 5, 5), ("PASS", "newg", 5, 5)])
    write_merged(m, "miiv31", "miiv", [("FAIL", "sofa", 5, 9), ("PASS", "newg", 5, 6)])
    return d, added, m


def test_merge_fills_the_load_cells_the_cycle_left_out(merged, tmp_path, monkeypatch):
    d, added, m = merged
    out = tmp_path / "parity" / "parity_matrix.csv"
    monkeypatch.setattr("sys.argv", ["p", str(d), "--added", str(added), "--merge", str(m),
                                     "--merge-tag", "four", "--out", str(out)])
    make_parity.main()
    main = rows_of(out)
    assert {c for c, _ in main} == {"hr", "sofa", "map"}
    assert (main[("sofa", "miiv")]["load"], main[("sofa", "miiv")]["load_rows"]) == (
        "pass", "identical")
    assert main[("sofa", "miiv")]["grid"] == "pass"  # the per-stay column stays the cycle's
    assert (main[("sofa", "miiv@3.1")]["load"], main[("sofa", "miiv@3.1")]["outcome"],
            main[("sofa", "miiv@3.1")]["load_rows"]) == ("fail", "fail", "differ")
    assert main[("hr", "miiv")]["load_rows"] == "identical"
    added_rows = rows_of(out.with_name("parity_matrix_added.csv"))
    assert added_rows[("newg", "miiv")]["load_rows"] == "identical"
    assert (added_rows[("newg", "miiv@3.1")]["load"],
            added_rows[("newg", "miiv@3.1")]["load_rows"]) == ("pass", "differ")
    assert added_rows[("newc", "miiv")]["load"] == "pass"  # from the cycle
    # The extension lanes' ricu matrix keeps the cycle only.
    ext_ricu = rows_of(out.with_name("parity_matrix_ext_ricu.csv"))
    assert ext_ricu[("sofa", "miiv")]["load"] == "not_tested"

    def load_counts(path):
        with open(path, newline="") as f:
            return {(r["source"], r["outcome"]): int(r["tests"])
                    for r in csv.DictReader(f) if r["suite"] == "load"}

    assert load_counts(make_parity.tests_path(out)) == {
        ("miiv", "pass"): 2, ("miiv@3.1", "pass"): 1, ("miiv@3.1", "fail"): 1}
    assert load_counts(make_parity.tests_path(out.with_name("parity_matrix_added.csv"))) == {
        ("miiv", "pass"): 2, ("miiv@3.1", "pass"): 2}
    assert load_counts(make_parity.tests_path(out.with_name("parity_matrix_ext_ricu.csv"))) == {}


@pytest.mark.parametrize("concept, matrix", [("hr", "ricu"), ("newc", "added")])
def test_merge_refuses_a_test_the_cycle_ran(merged, concept, matrix):
    d, added, m = merged
    write_merged(m, "miiv31", "miiv", [("PASS", "sofa", 5, 5), ("PASS", concept, 5, 5)])
    variant = "patched" if matrix == "ricu" else "ext"
    keep = make_parity.selector(make_parity.read_added(added), matrix)
    with pytest.raises(SystemExit, match=rf"miiv@3\.1/{concept}, which the cycle ran too"):
        make_parity.build(make_parity.cycle_files(d, variant), keep,
                          make_parity.merge_files(m, "four"))


def test_merge_refuses_what_the_cycle_lacks(merged):
    d, added, m = merged
    files = make_parity.cycle_files(d, "patched")
    keep = make_parity.selector(make_parity.read_added(added), "ricu")
    write_merged(m, "hirid", "hirid", [("PASS", "sofa", 5, 5)])
    with pytest.raises(SystemExit, match="test hirid/sofa, a concept or source"):
        make_parity.build(files, keep, make_parity.merge_files(m, "four"))
    (m / "hirid_ext_patched_four.xml").unlink()
    write_merged(m, "miiv", "miiv", [("PASS", "sofa", 5, 5), ("PASS", "other", 5, 5)])
    with pytest.raises(SystemExit, match="test miiv/other, a concept or source"):
        make_parity.build(files, keep, make_parity.merge_files(m, "four"))


def test_merged_lanes_hold_the_concept_test_only(merged):
    _, _, m = merged
    (m / "miiv_grid_patched_four.xml").write_text(junit(
        [case("test_clipped_grid_matches_r[miiv-sofa-1h]")]))
    with pytest.raises(SystemExit, match="only concept-test lanes"):
        make_parity.merge_files(m, "four")
    (m / "miiv_grid_patched_four.xml").unlink()
    (m / "miiv_ext_patched_four.xml").write_text(junit(
        [case("test_concept_comparison[miiv-sofa]"), case("test_id_windows_matches_r[miiv]")]))
    with pytest.raises(SystemExit, match="not a concept test"):
        make_parity.merge_files(m, "four")


def test_merge_options(merged):
    _, _, m = merged
    with pytest.raises(SystemExit, match="go together"):
        make_parity.merge_args(m, None, None)
    with pytest.raises(SystemExit, match="omit --tag"):
        make_parity.merge_args(m, "four", "t1")
    assert make_parity.merge_args(None, None, None) == []


def test_merged_provenance(merged, tmp_path):
    d, added, m = merged
    out = tmp_path / "parity" / "parity_matrix.csv"
    merge = make_parity.merge_files(m, "four")
    concepts = make_parity.read_added(added)
    make_parity.write_all(make_parity.cycle_files(d, "patched"), out,
                          make_parity.selector(concepts, "ricu"), merge)
    for name, variant, kind in make_parity.CYCLE_EXTRA:
        make_parity.write_all(make_parity.cycle_files(d, variant), out.with_name(name),
                              make_parity.selector(concepts, kind),
                              merge if name in make_parity.MERGE_INTO else [])
    run = {"tags": {"cycle_x": {}, "four_x": {}}}
    rec = parity_provenance.build_cycle(d, run, out, added, m, "four")
    assert (rec["junit_set"], rec["merged_set"], rec["merged_tag"]) == ("cycle_x", "four_x", "four")
    lanes = {r["file"]: r for r in rec["lanes"]}
    four = lanes["miiv31_ext_patched_four.xml"]
    assert (four["tag"], four["variant"], four["sources"]) == ("four_x", "patched", ["miiv@3.1"])
    assert four["in_parity_matrix"] and four["in_added_matrix"]
    assert four["outcomes"] == {"fail": 1, "pass": 1}
    assert rec["tags"]["four_x"]["lanes"] == ["miiv_ext_patched", "miiv31_ext_patched"]
    assert rec["tags"]["four_x"]["failed"] == 1
    assert rec["parity_matrix_sha256"] == parity_provenance.sha256(out)
    assert str(tmp_path) not in json.dumps(rec)
    with pytest.raises(SystemExit, match=r"no entry for tag\(s\) \['four_x'\]"):
        parity_provenance.build_cycle(d, {"tags": {"cycle_x": {}}}, out, added, m, "four")


def test_undefined_concept_is_not_available_whatever_r_does():
    import xml.etree.ElementTree as ET

    from figures.make_parity import classify

    def skip(msg):
        return ET.fromstring(f'<testcase name="t"><skipped message="{msg}" /></testcase>')

    assert classify(skip("'x' is not defined for s; R's grid has no values for it")) == "not_available"
    assert classify(skip("'x' is not defined for s; R produced no clipped grid for s/x @ 1.0h; "
                         "R error: x does not contain column `unit_var`")) == "not_available"
    assert classify(skip("R produced no clipped grid for s/x @ 1.0h (R grid script timed out)")) == "skipped"
