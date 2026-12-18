"""Comparison outcome matrix ("parity matrix") from JUnit XML -> results/parity/parity_matrix.csv.

Read ``<lane>_<suite>_patched_<tag>.xml`` from the patched comparison. ``ext`` supplies
``test_concept_comparison`` for ``load``. ``grid`` supplies ``test_clipped_grid_matches_r``.
Only test ids and outcomes are read. Skip messages are matched against fixed phrases and
never copied.

Omit ``--tag`` for a full release validation cycle. ``CYCLE`` uses ``<lane>_ext_patched.xml``
and ``<lane>_grid_patched_alldyn.xml``. The latter covers all time-dependent concepts.
``<lane>_grid_patched.xml`` is used only to check agreement with the full grid file.
``LANE_LABELS`` maps ``miiv31`` to ``miiv@3.1``. ``miiv`` is MIMIC-IV 2.2.

``--added <file>`` limits the main matrix to ricu 0.6.3 concepts. Supply a JSON dictionary,
such as the R definitions the harness adds to ricu, or a file with one concept per line.
For a cycle, ``<lane>_ext_ext.xml`` and ``<lane>_grid_ext.xml`` also produce
``parity_matrix_added.csv`` for added concepts and ``parity_matrix_ext_ricu.csv`` for the
ricu concepts tested by those lanes.

``load`` and ``grid`` record ``pass``, ``fail``, ``no_source_data`` when both tools return
empty results, ``not_available`` when pricu lacks a source definition, ``skipped`` for
other skips, or ``not_tested`` when the test is absent. Combined ``outcome`` takes the first
applicable value in this order: ``fail``, ``pass``, ``no_source_data``, ``skipped``, ``not_defined``.

The harness's "Extensive comparison report" supplies ``load_rows`` for passed or failed
concept tests. Read ``<lane>_ext_patched_<tag>.log`` beside the XML target. ``identical``
requires a pass, equal row counts and matching keys, using the status, row counts,
``diff`` and marker fields. Other compared rows are ``differ``.

``parity_tests.csv`` counts cases by source, suite, test function and outcome. It includes
other grid intervals, stay windows and tests that cover several concepts.

``--merge <dir> --merge-tag <tag>`` adds a second run to a cycle: its concept-test lanes
``<lane>_ext_patched_<tag>.xml`` and their logs, read like the cycle's. They fill ``load`` and
``load_rows`` of cells the cycle left ``not_tested``. The main matrix and
``parity_matrix_added.csv`` take them. ``parity_matrix_ext_ricu.csv`` keeps the cycle's ext
lanes only. A merged lane holds the concept test only. A test the cycle also ran is refused,
and so is a concept or source the cycle's matrix lacks. The test counts include the merged cases.

    python -m figures.make_parity <junit-dir> --tag fullnocap
    python -m figures.make_parity <cycle-dir> --added <concept-dict.json>
    python -m figures.make_parity <cycle-dir> --added <concept-dict.json> \\
        --merge <run-dir> --merge-tag four
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "parity" / "parity_matrix.csv"
TESTS = {"test_concept_comparison": "load", "test_clipped_grid_matches_r": "grid"}
FIELDS = ["concept", "category", "source", "load", "grid", "outcome", "load_rows"]
TEST_FIELDS = ["source", "suite", "test", "outcome", "tests"]
SUITES = {"ext": "load", "grid": "grid"}
# Order of precedence when one test runs at several grid intervals.
TEST_ORDER = ["fail", "pass", "no_source_data", "skipped", "not_available", "not_tested"]
# Map a lane's unversioned test source to its matrix label.
LANE_LABELS = {"miiv31": {"miiv": "miiv@3.1"}}
LANE_FILE = re.compile(r"(\w+?)_(ext|grid)_")
# Cycle file stems by variant. Check the subset against the full grid.
CYCLE = {"patched": ("ext_patched", "grid_patched_alldyn"), "ext": ("ext_ext", "grid_ext")}
CYCLE_SUBSET = {"patched": "grid_patched"}
# Further matrices written for a cycle, next to the main one: (file name, variant, concepts).
CYCLE_EXTRA = [("parity_matrix_added.csv", "ext", "added"),
               ("parity_matrix_ext_ricu.csv", "ext", "ricu")]
# The further matrices that also take merged concept-test lanes (--merge).
MERGE_INTO = {"parity_matrix_added.csv"}
CONCEPT_TEST = "test_concept_comparison"


def classify(tc: ET.Element) -> str:
    for tag in ("failure", "error"):
        if tc.find(tag) is not None:
            return "fail"
    sk = tc.find("skipped")
    if sk is None:
        return "pass"
    msg = sk.get("message") or ""
    if msg.startswith("no source data for"):
        # The harness reserves this prefix for results empty in both tools.
        return "no_source_data"
    # Use the missing pricu definition regardless of the R result.
    if re.match(r"extract_ts\(\w+\) not available for ", msg) or re.match(
        r"'\w+' is not defined for \w+; R", msg
    ):
        return "not_available"
    return "skipped"


def lane_of(path: Path) -> str:
    """Lane of a JUnit or log file name, e.g. 'miiv31' for 'miiv31_ext_patched.xml'."""
    m = LANE_FILE.match(path.name)
    if not m:
        raise SystemExit(f"{path.name}: not a <lane>_(ext|grid)_... file")
    return m.group(1)


def suite_of(path: Path) -> str:
    """``load`` or ``grid``, from the file name."""
    lane_of(path)
    return SUITES[LANE_FILE.match(path.name).group(2)]


def label(lane: str, source: str) -> str:
    """Source label of the matrix for a source named in a test id of *lane*."""
    return LANE_LABELS.get(lane, {}).get(source, source)


def parse_id(test: str, param: str) -> tuple[str, str]:
    """(source, concept) from a test id parameter: 'mimic-hr' or 'mimic-hr-1h'."""
    source, rest = param.split("-", 1)
    if TESTS[test] == "grid":
        rest = rest.rsplit("-", 1)[0]
    return source, rest


def keep_all(concept: str) -> bool:
    return True


def read_junit(files: list[Path], keep=keep_all) -> dict[tuple[str, str, str], str]:
    """{(concept, source, test): outcome}, for the concepts *keep* accepts."""
    seen: dict[tuple[str, str, str], list[str]] = {}
    ids: set[tuple[str, str]] = set()
    for path in files:
        lane = lane_of(path)
        for tc in ET.parse(path).iter("testcase"):
            m = re.fullmatch(r"(\w+)\[(.+)\]", tc.get("name", ""))
            if not m or m.group(1) not in TESTS:
                continue
            source, concept = parse_id(m.group(1), m.group(2))
            source = label(lane, source)
            if (source, m.group(0)) in ids:
                raise SystemExit(f"{path.name}: test {m.group(0)} of {source} appears in more "
                                 "than one file")
            ids.add((source, m.group(0)))
            if keep(concept):
                seen.setdefault((concept, source, TESTS[m.group(1)]), []).append(classify(tc))
    return {k: min(v, key=TEST_ORDER.index) for k, v in seen.items()}


# The harness's console report (tests/comparison/conftest.py, _print_extensive_console_report).
REPORT_TITLE = re.compile(r"Extensive comparison report: (\w+)")
REPORT_SUMMARY = re.compile(r"  Compared: (\d+)  \|  Passed: (\d+)  \|  Failed: (\d+)")
REPORT_UNMATCHED = re.compile(r"  Passes with a \[marker\]: .*\|  unmatched rows: (\d+)")
REPORT_LINE = re.compile(r"  \[(PASS|FAIL)\] (\S+)\s+R=\s*(\d+) rows  Py=\s*(\d+) rows"
                         r"(?:  \(diff=(\d+)\))?(.*)")
# The marker records comparison paths from compare_utils.PATH_* beyond a complete unique-key join.
REPORT_MARKER = re.compile(r"  \[(none|unique-key join|duplicate-key grouped|duplicate-key "
                           r"positional|positional); (.*)\]$")
REPORT_UNMATCHED_ROWS = re.compile(r"(?:unmatched|key groups differ \(compared across keys\)) "
                                   r"R ([\d,]+) / Py ([\d,]+)")
KEYED_PATHS = {"unique-key join", "duplicate-key grouped", "duplicate-key positional"}
RULE, DOUBLE_RULE = "-" * 70, "=" * 70


def rows_flag(status: str, r_rows: int, py_rows: int, diff: str | None,
              rest: str) -> tuple[str, bool]:
    """(identical / differ, whether the marker shows unmatched rows) for one report line."""
    marker = REPORT_MARKER.search(rest)
    path = marker.group(1) if marker else "unique-key join"
    unmatched = REPORT_UNMATCHED_ROWS.search(marker.group(2)) if marker else None
    n_unmatched = sum(int(n.replace(",", "")) for n in unmatched.groups()) if unmatched else 0
    same = (status == "PASS" and r_rows == py_rows and not int(diff or 0) and not n_unmatched
            and path in KEYED_PATHS)
    return ("identical" if same else "differ"), bool(n_unmatched)


def read_report(log: Path, lane: str = "") -> dict[tuple[str, str], tuple[str, str]]:
    """{(concept, source): (status, load_rows)} from the report blocks of one ext lane log.

    *lane* relabels the sources as in the JUnit files (``LANE_LABELS``).
    """
    if not log.exists():
        raise SystemExit(f"{log.name}: no lane log next to the JUnit file (load_rows needs it)")
    lines = log.read_text(errors="replace").splitlines()
    out: dict[tuple[str, str], tuple[str, str]] = {}
    i, blocks = 0, 0
    while i < len(lines):
        title = REPORT_TITLE.fullmatch(lines[i])
        i += 1
        if not title:
            continue
        source, blocks = label(lane, title.group(1)), blocks + 1
        summary = unmatched_passes = None
        while i < len(lines) and lines[i] != RULE:
            summary = summary or REPORT_SUMMARY.match(lines[i])
            m = REPORT_UNMATCHED.match(lines[i])
            unmatched_passes = int(m.group(1)) if m else unmatched_passes
            i += 1
        entries = {}
        i += 1
        while i < len(lines) and lines[i] not in (RULE, DOUBLE_RULE):
            m = REPORT_LINE.fullmatch(lines[i])
            if m:
                status, concept = m.group(1), m.group(2)
                flag, unmatched = rows_flag(status, int(m.group(3)), int(m.group(4)),
                                            m.group(5), m.group(6))
                entries[concept] = (status, flag, unmatched)
            i += 1
        passed = [e for e in entries.values() if e[0] == "PASS"]
        if summary is None or (int(summary.group(1)), int(summary.group(2))) != (
                len(entries), len(passed)):
            raise SystemExit(f"{log.name}: the report for {source} does not match its concept lines")
        if passed and unmatched_passes != sum(e[2] for e in passed):
            raise SystemExit(f"{log.name}: the report for {source} counts passes with unmatched "
                             "rows differently from its concept lines")
        for concept, (status, flag, _) in entries.items():
            if (concept, source) in out:
                raise SystemExit(f"{log.name}: {source}/{concept} reported twice")
            out[(concept, source)] = (status, flag)
    if not blocks:
        raise SystemExit(f"{log.name}: no 'Extensive comparison report' block (the harness's "
                         "console report), so load_rows cannot be derived")
    return out


def load_rows(files: list[Path], keep=keep_all) -> dict[tuple[str, str], tuple[str, str]]:
    """Report entries of every ext file's lane log, for the concepts *keep* accepts."""
    out: dict[tuple[str, str], tuple[str, str]] = {}
    for path in files:
        if suite_of(path) == "load":
            log = path.resolve().with_suffix(".log")
            for key, entry in read_report(log, lane_of(path)).items():
                if key in out:
                    raise SystemExit(f"{log.name}: {key[1]}/{key[0]} also in another lane log")
                if keep(key[0]):
                    out[key] = entry
    return out


def count_tests(files: list[Path], keep=keep_all) -> list[dict]:
    """Count cases by source, suite, test function and outcome.

    Read ``load`` or ``grid`` from file names as in ``junit_files``. Apply *keep* to
    single-concept tests and include all other tests.
    """
    counts: Counter[tuple[str, str, str, str]] = Counter()
    for path in files:
        suite, lane = suite_of(path), lane_of(path)
        for tc in ET.parse(path).iter("testcase"):
            m = re.fullmatch(r"(\w+)\[(.+)\]", tc.get("name", ""))
            if not m:
                continue
            if m.group(1) in TESTS and not keep(parse_id(m.group(1), m.group(2))[1]):
                continue
            source = label(lane, m.group(2).split("-", 1)[0])
            counts[(source, suite, m.group(1), classify(tc))] += 1
    return [{"source": s, "suite": u, "test": t, "outcome": o, "tests": n}
            for (s, u, t, o), n in sorted(counts.items())]


def combine(load: str, grid: str) -> str:
    vals = {load, grid}
    for outcome in ("fail", "pass", "no_source_data", "skipped"):
        if outcome in vals:
            return outcome
    return "not_defined"


def categories(concepts: set[str]) -> dict[str, str]:
    """Concept category from pricu's concept dictionary, if pricu is importable."""
    try:
        from pricu import load_concept_dict
    except ImportError:
        return {}
    cd = load_concept_dict()
    return {c: (getattr(cd[c], "category", None) or "") for c in concepts if c in cd}


def merge_lanes(files: list[Path], merge: list[Path], tests: dict, report: dict,
                keep=keep_all) -> None:
    """Add the concept tests of *merge* to the cycle's *tests* and *report*, in place.

    Refuse a (concept, source) whose concept test the cycle ran, whatever *keep* accepts, and a
    kept concept or source that is not in the cycle's matrix.
    """
    cycle = read_junit(files)
    extra = read_junit(merge)
    both = sorted(f"{s}/{c}" for c, s, t in extra if (c, s, t) in cycle)
    if both:
        raise SystemExit(f"merged lanes run the concept test of {', '.join(both)}, which the "
                         "cycle ran too; merge only tests the cycle left out")
    extra = {k: v for k, v in extra.items() if keep(k[0])}
    concepts, sources = {c for c, _, _ in tests}, {s for _, s, _ in tests}
    outside = sorted(f"{s}/{c}" for c, s, _ in extra if c not in concepts or s not in sources)
    if outside:
        raise SystemExit(f"merged lanes test {', '.join(outside)}, a concept or source the "
                         "cycle's matrix does not have")
    tests.update(extra)
    report.update(load_rows(merge, keep))


def build(files: list[Path], keep=keep_all, merge: list[Path] = ()) -> list[dict]:
    """Matrix rows from *files*, with the concept tests of *merge* in cells the files leave out."""
    tests = read_junit(files, keep)
    report = load_rows(files, keep)
    if merge:
        merge_lanes(files, merge, tests, report, keep)
    sources = sorted({s for _, s, _ in tests})
    concepts = {c for c, _, _ in tests}
    unknown = sorted(f"{s}/{c}" for c, s in report if (c, s, "load") not in tests)
    if unknown:
        raise SystemExit(f"in a lane log's report but not in the JUnit files: {', '.join(unknown)}")
    cats = categories(concepts)
    rows = []
    for concept in sorted(concepts):
        for source in sources:
            load = tests.get((concept, source, "load"), "not_tested")
            grid = tests.get((concept, source, "grid"), "not_tested")
            rows.append({"concept": concept, "category": cats.get(concept, ""), "source": source,
                         "load": load, "grid": grid, "outcome": combine(load, grid),
                         "load_rows": rows_outcome(report, concept, source, load)})
    return rows


def rows_outcome(report: dict, concept: str, source: str, load: str) -> str:
    """load_rows of one concept test, checked against its JUnit outcome."""
    if load not in ("pass", "fail"):
        if (concept, source) in report:
            raise SystemExit(f"{source}/{concept}: in the report but {load} in the JUnit file")
        return ""
    status, flag = report.get((concept, source), (None, "differ"))
    if status is None and load == "pass":
        raise SystemExit(f"{source}/{concept}: passed but missing from the lane log's report")
    if status is not None and status != load.upper():
        raise SystemExit(f"{source}/{concept}: {status} in the report, {load} in the JUnit file")
    return flag


def junit_files(junit_dir: Path, tag: str) -> list[Path]:
    files = sorted(p for p in junit_dir.glob(f"*_patched_{tag}.xml")
                   if re.fullmatch(rf"\w+?_(ext|grid)_patched_{re.escape(tag)}\.xml", p.name))
    if not files:
        raise SystemExit(f"no <lane>_(ext|grid)_patched_{tag}.xml in {junit_dir}")
    return files


def cycle_files(cycle_dir: Path, variant: str = "patched") -> list[Path]:
    """The files of one variant in the full-cycle layout: per lane, concept and per-stay test."""
    load, grid = CYCLE[variant]
    lanes = sorted(p.name[: -len(f"_{load}.xml")] for p in cycle_dir.glob(f"*_{load}.xml"))
    if not lanes:
        raise SystemExit(f"no <lane>_{load}.xml in {cycle_dir}")
    files = [cycle_dir / f"{lane}_{kind}.xml" for lane in lanes for kind in (load, grid)]
    missing = [p.name for p in files if not p.exists()]
    if missing:
        raise SystemExit(f"{cycle_dir}: missing {', '.join(missing)}")
    check_subsets(cycle_dir, variant, lanes)
    return files


def merge_files(merge_dir: Path, tag: str) -> list[Path]:
    """The concept-test lanes of a run to merge into a cycle: ``<lane>_ext_patched_<tag>.xml``."""
    files = junit_files(merge_dir, tag)
    for path in files:
        if suite_of(path) != "load":
            raise SystemExit(f"{path.name}: only concept-test lanes (<lane>_ext_patched_{tag}.xml) "
                             "can be merged")
        names = [tc.get("name", "") for tc in ET.parse(path).iter("testcase")]
        other = [n for n in names if not re.fullmatch(rf"{CONCEPT_TEST}\[.+\]", n)]
        if other:
            raise SystemExit(f"{path.name}: {other[0]} is not a concept test; a merged lane holds "
                             "the concept test only")
    return files


def outcomes_by_id(path: Path) -> dict[str, str]:
    return {tc.get("name", ""): classify(tc) for tc in ET.parse(path).iter("testcase")}


def check_subsets(cycle_dir: Path, variant: str, lanes: list[str]) -> None:
    """The per-stay file over a subset of concepts agrees test by test with the full one."""
    sub = CYCLE_SUBSET.get(variant)
    if sub is None:
        return
    full = CYCLE[variant][1]
    for lane in lanes:
        part = cycle_dir / f"{lane}_{sub}.xml"
        if not part.exists():
            continue
        whole = outcomes_by_id(cycle_dir / f"{lane}_{full}.xml")
        diff = [t for t, o in outcomes_by_id(part).items() if whole.get(t) != o]
        if diff:
            raise SystemExit(f"{part.name}: {len(diff)} tests not in {lane}_{full}.xml or with "
                             f"another outcome there, e.g. {diff[0]}")


def read_added(path: Path) -> set[str]:
    """Concept names: the keys of a JSON concept dictionary, or one name per line."""
    text = path.read_text()
    if path.suffix == ".json":
        return set(json.loads(text))
    return {line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")}


def selector(added: set[str] | None, concepts: str):
    """keep() for 'all', 'ricu' (not added) or 'added' concepts."""
    if concepts == "all" or added is None:
        return keep_all
    return (lambda c: c in added) if concepts == "added" else (lambda c: c not in added)


def tests_path(matrix: Path) -> Path:
    """parity_tests.csv next to parity_matrix.csv (parity_tests_<x>.csv for parity_matrix_<x>)."""
    return matrix.with_name(matrix.name.replace("parity_matrix", "parity_tests", 1)
                            if matrix.name.startswith("parity_matrix") else "parity_tests.csv")


def write(rows: list[dict], path: Path, fields: list[str] = FIELDS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def write_all(files: list[Path], path: Path, keep=keep_all, merge: list[Path] = ()) -> list[dict]:
    """The matrix at *path* and the test counts next to it. Returns the matrix rows."""
    rows = build(files, keep, merge)
    write(rows, path)
    write(count_tests(list(files) + list(merge), keep), tests_path(path), TEST_FIELDS)
    return rows


def merge_args(merge_dir: Path | None, merge_tag: str | None, tag: str | None) -> list[Path]:
    """The merged lane files named on the command line, or none."""
    if merge_dir is None and merge_tag is None:
        return []
    if merge_dir is None or merge_tag is None:
        raise SystemExit("--merge and --merge-tag go together")
    if tag:
        raise SystemExit("--merge adds to a cycle: omit --tag")
    return merge_files(merge_dir, merge_tag)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("junit_dir", type=Path)
    parser.add_argument("--tag", help="run tag in the file names, e.g. fullnocap. Without it the "
                        "directory is read as a full validation run (cycle layout)")
    parser.add_argument("--added", type=Path,
                        help="concepts added beyond ricu (JSON concept dictionary or a list). "
                             "The matrix holds the others. For a cycle, also writes the "
                             "matrices of the extension lanes")
    parser.add_argument("--merge", type=Path, metavar="DIR",
                        help="directory of a second run whose concept-test lanes fill load cells "
                             "the cycle left out (cycle layout only; needs --merge-tag)")
    parser.add_argument("--merge-tag", metavar="TAG",
                        help="run tag of the merged lanes: <lane>_ext_patched_<TAG>.xml")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    merge = merge_args(args.merge, args.merge_tag, args.tag)
    added = read_added(args.added) if args.added else None
    files = (junit_files(args.junit_dir, args.tag) if args.tag
             else cycle_files(args.junit_dir, "patched"))
    jobs = [(args.out, files, selector(added, "ricu"), merge)]
    if added is not None and not args.tag:
        jobs += [(args.out.with_name(name), cycle_files(args.junit_dir, variant),
                  selector(added, concepts), merge if name in MERGE_INTO else [])
                 for name, variant, concepts in CYCLE_EXTRA]
    for out, job_files, keep, job_merge in jobs:
        rows = write_all(job_files, out, keep, job_merge)
        merged = f" and {len(job_merge)} merged" if job_merge else ""
        print(f"wrote {out} ({len(rows)} rows, {len({r['concept'] for r in rows})} concepts, "
              f"from {len(job_files)} files{merged}) and {tests_path(out).name}")


if __name__ == "__main__":
    main()
