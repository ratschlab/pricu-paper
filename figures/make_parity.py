"""Parity matrix from the validation run's JUnit XML -> results/parity/parity_matrix.csv.

Input: the JUnit files of one validation run of pricu's comparison suite against patched
ricu, named ``<lane>_<suite>_patched_<tag>.xml`` with suite ``ext`` (concept loading,
``test_concept_comparison``) or ``grid`` (per-stay grids, ``test_clipped_grid_matches_r``).
Only test ids and outcomes are read; skip messages are matched against fixed phrases
and never copied.

Per concept, source and test (``load``, ``grid``):
    pass, fail, no_source_data (ricu and pricu both returned no data: the dataset holds none
    for the concept), not_available (pricu: the concept is
    not available for the source), skipped (other reason), not_tested (no such test)
Combined ``outcome``: fail if any test failed, else pass if any passed, else no_source_data,
else skipped, else not_defined (the suite does not test the concept for this source
because the concept dictionary has no items for it there).

``load_rows`` (for a concept test that passed or failed): ``identical`` if the test passed, both
tables have the same number of rows and every row found its counterpart by key; ``differ``
otherwise. A test can pass with a tolerated share of unmatched rows, so the outcome alone does
not say this. It comes from the harness's console report ("Extensive comparison report") in the
log next to each ``ext`` file (``<lane>_ext_patched_<tag>.log``, beside the file a link points
to); only the status, row-count, ``diff`` and marker fields of each concept line are parsed, and
only the flag is kept.

Next to the matrix, ``parity_tests.csv`` counts the individual test cases of the same files
per source, suite, test function and outcome (same classes). The matrix keeps one outcome per
concept; the per-stay table of the supplement counts tests, which include a concept at more
than one grid interval and the grid tests that are not about one concept (stay windows,
several concepts at once).

    python -m figures.make_parity <junit-dir> --tag fullnocap
"""

from __future__ import annotations

import argparse
import csv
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


def classify(tc: ET.Element) -> str:
    for tag in ("failure", "error"):
        if tc.find(tag) is not None:
            return "fail"
    sk = tc.find("skipped")
    if sk is None:
        return "pass"
    msg = sk.get("message") or ""
    if msg.startswith("no source data for"):
        # The harness checked that pricu is empty as well. Older runs skipped as
        # "no data in R" without that check; those count as "skipped".
        return "no_source_data"
    if re.match(r"extract_ts\(\w+\) not available for ", msg) or re.match(
        r"'\w+' is not defined for \w+; R's grid has no values for it", msg
    ):
        return "not_available"
    return "skipped"


def parse_id(test: str, param: str) -> tuple[str, str]:
    """(source, concept) from a test id parameter: 'mimic-hr' or 'mimic-hr-1h'."""
    source, rest = param.split("-", 1)
    if TESTS[test] == "grid":
        rest = rest.rsplit("-", 1)[0]
    return source, rest


def read_junit(files: list[Path]) -> dict[tuple[str, str, str], str]:
    """{(concept, source, test): outcome}."""
    seen: dict[tuple[str, str, str], list[str]] = {}
    ids: set[str] = set()
    for path in files:
        for tc in ET.parse(path).iter("testcase"):
            m = re.fullmatch(r"(\w+)\[(.+)\]", tc.get("name", ""))
            if not m or m.group(1) not in TESTS:
                continue
            if m.group(0) in ids:
                raise SystemExit(f"{path.name}: test {m.group(0)} appears in more than one file")
            ids.add(m.group(0))
            source, concept = parse_id(m.group(1), m.group(2))
            seen.setdefault((concept, source, TESTS[m.group(1)]), []).append(classify(tc))
    return {k: min(v, key=TEST_ORDER.index) for k, v in seen.items()}


# The harness's console report (tests/comparison/conftest.py, _print_extensive_console_report).
REPORT_TITLE = re.compile(r"Extensive comparison report: (\w+)")
REPORT_SUMMARY = re.compile(r"  Compared: (\d+)  \|  Passed: (\d+)  \|  Failed: (\d+)")
REPORT_UNMATCHED = re.compile(r"  Passes with a \[marker\]: .*\|  unmatched rows: (\d+)")
REPORT_LINE = re.compile(r"  \[(PASS|FAIL)\] (\S+)\s+R=\s*(\d+) rows  Py=\s*(\d+) rows"
                         r"(?:  \(diff=(\d+)\))?(.*)")
# Comparison paths (compare_utils.PATH_*); the marker is printed when the comparison was not a
# unique-key join with every row matched.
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


def read_report(log: Path) -> dict[tuple[str, str], tuple[str, str]]:
    """{(concept, source): (status, load_rows)} from the report blocks of one ext lane log."""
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
        source, blocks = title.group(1), blocks + 1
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


def load_rows(files: list[Path]) -> dict[tuple[str, str], tuple[str, str]]:
    """Report entries of every ext file's lane log."""
    out: dict[tuple[str, str], tuple[str, str]] = {}
    for path in files:
        if re.search(r"_ext_patched_", path.name):
            log = path.resolve().with_suffix(".log")
            for key, entry in read_report(log).items():
                if key in out:
                    raise SystemExit(f"{log.name}: {key[1]}/{key[0]} also in another lane log")
                out[key] = entry
    return out


def count_tests(files: list[Path]) -> list[dict]:
    """Test cases per (source, suite, test function, outcome), over every test in *files*.

    The suite (``load`` or ``grid``) comes from the file name, as in ``junit_files``.
    """
    counts: Counter[tuple[str, str, str, str]] = Counter()
    for path in files:
        suite = SUITES[re.search(r"_(ext|grid)_patched_", path.name).group(1)]
        for tc in ET.parse(path).iter("testcase"):
            m = re.fullmatch(r"(\w+)\[(.+)\]", tc.get("name", ""))
            if m:
                counts[(m.group(2).split("-", 1)[0], suite, m.group(1), classify(tc))] += 1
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


def build(files: list[Path]) -> list[dict]:
    tests = read_junit(files)
    report = load_rows(files)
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


def tests_path(matrix: Path) -> Path:
    """parity_tests.csv next to the matrix."""
    return matrix.with_name("parity_tests.csv")


def write(rows: list[dict], path: Path, fields: list[str] = FIELDS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def write_all(files: list[Path], path: Path) -> list[dict]:
    """The matrix at *path* and the test counts next to it; returns the matrix rows."""
    rows = build(files)
    write(rows, path)
    write(count_tests(files), tests_path(path), TEST_FIELDS)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("junit_dir", type=Path)
    parser.add_argument("--tag", required=True, help="run tag in the file names, e.g. fullnocap")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    files = junit_files(args.junit_dir, args.tag)
    rows = write_all(files, args.out)
    print(f"wrote {args.out} ({len(rows)} rows from {len(files)} files) "
          f"and {tests_path(args.out).name}")


if __name__ == "__main__":
    main()
