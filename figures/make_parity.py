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
FIELDS = ["concept", "category", "source", "load", "grid", "outcome"]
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
    sources = sorted({s for _, s, _ in tests})
    concepts = {c for c, _, _ in tests}
    cats = categories(concepts)
    rows = []
    for concept in sorted(concepts):
        for source in sources:
            load = tests.get((concept, source, "load"), "not_tested")
            grid = tests.get((concept, source, "grid"), "not_tested")
            rows.append({"concept": concept, "category": cats.get(concept, ""), "source": source,
                         "load": load, "grid": grid, "outcome": combine(load, grid)})
    return rows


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
