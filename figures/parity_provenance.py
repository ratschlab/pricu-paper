"""Provenance record of the comparison behind the parity matrix -> results/parity/provenance.json.

A lane is one pytest process of the comparison, for one source and suite, and writes one
JUnit file.

Generated part: one record per JUnit file of the set the matrix was built from, and of any
further files given with --extra. Each record holds the lane, suite, run tag, sources, whether
the matrix reads it, start time, duration and test counts by outcome (make_parity's classes).
Per tag it holds the lanes, totals and time span. It also holds the sha256 of
parity_matrix.csv and parity_tests.csv. If a file is a link, its tag is taken from the target.
Only suite attributes, test names and outcomes are read, never messages or captured output. No
host names or paths are written.

Curated part (``run``): tags, pricu commits, the ricu and R versions and notes. It comes from
--run <json>, or is kept from the existing record.

Without --tag the directory is pricu's full release validation run ("cycle", see make_parity),
and the tag is the directory name. Every lane of the patched and extension variants is
recorded with the matrix it enters. Stock lanes, which run unchanged ricu, are not part of the
results. The record also holds the hashes of the extension matrices, the list of added
concepts (--added: file name, hash, count) and the criterion lines of the cycle's gate.txt.

    python -m figures.parity_provenance <junit-set-dir> --tag final106 \\
        [--extra <lane>_<suite>_patched_<tag>.xml ...] [--run run.json]
    python -m figures.parity_provenance <cycle-dir> --added <concept-dict.json> --run run.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from figures import make_parity

OUT = make_parity.OUT.with_name("provenance.json")
LANE_FILE = re.compile(r"(\w+?)_(ext|grid|other)_patched_(\w+)\.xml")
CYCLE_LANE_FILE = re.compile(r"(\w+?)_(ext|grid|other)_(patched|ext|stock)(?:_(alldyn))?\.xml")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lane_record(path: Path, in_matrix: bool, cycle: str | None = None,
                in_added: bool | None = None) -> dict:
    """Record of one lane's JUnit file. *cycle*: the name of a full validation run, whose files carry no tag."""
    name = path.resolve().name
    m = (CYCLE_LANE_FILE if cycle else LANE_FILE).fullmatch(name)
    if not m:
        raise SystemExit(f"{name}: not a <lane>_<suite>_"
                         + ("<variant>.xml file" if cycle else "patched_<tag>.xml file"))
    root = ET.parse(path).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    outcomes: Counter[str] = Counter()
    sources = set()
    for tc in root.iter("testcase"):
        outcomes[make_parity.classify(tc)] += 1
        p = re.fullmatch(r"\w+\[(.+)\]", tc.get("name", ""))
        if p:
            sources.add(make_parity.label(m.group(1), p.group(1).split("-", 1)[0]))
    tests = sum(outcomes.values())
    attr = {k: int(suite.get(k, 0)) for k in ("tests", "failures", "errors", "skipped")}
    skipped = tests - outcomes["pass"] - outcomes["fail"]
    if (attr["tests"], attr["failures"] + attr["errors"], attr["skipped"]) != (
            tests, outcomes["fail"], skipped):
        raise SystemExit(f"{name}: suite counts {attr} disagree with its test cases")
    rec = {"file": name, "lane": m.group(1), "suite": m.group(2)}
    if cycle:
        rec |= {"variant": "_".join(g for g in m.group(3, 4) if g), "tag": cycle}
    else:
        rec["tag"] = m.group(3)
    rec |= {"sources": sorted(sources), "in_parity_matrix": in_matrix}
    if in_added is not None:
        rec["in_added_matrix"] = in_added
    return rec | {
        "started": suite.get("timestamp"), "duration_s": round(float(suite.get("time", 0))),
        "tests": tests, "outcomes": dict(sorted(outcomes.items())),
    }


def tag_summary(lanes: list[dict]) -> dict:
    out = {}
    for tag in sorted({r["tag"] for r in lanes}):
        group = [r for r in lanes if r["tag"] == tag]
        starts = [datetime.fromisoformat(r["started"]) for r in group]
        ends = [s + timedelta(seconds=r["duration_s"]) for s, r in zip(starts, group)]
        out[tag] = {
            "lanes": ["_".join(x for x in (r["lane"], r["suite"], r.get("variant")) if x)
                      for r in group],
            "tests": sum(r["tests"] for r in group),
            "failed": sum(r["outcomes"].get("fail", 0) for r in group),
            "first_start_utc": min(starts).astimezone(timezone.utc).isoformat(timespec="seconds"),
            "last_end_utc": max(ends).astimezone(timezone.utc).isoformat(timespec="seconds"),
        }
    return out


def build(junit_dir: Path, tag: str, extra: list[Path], run: dict,
          matrix: Path = make_parity.OUT) -> dict:
    in_set = make_parity.junit_files(junit_dir, tag)
    lanes = {}
    for path, in_matrix in [(p, True) for p in in_set] + [(p, False) for p in extra]:
        rec = lane_record(path, in_matrix)
        if rec["file"] not in lanes or in_matrix:
            lanes[rec["file"]] = rec
    records = sorted(lanes.values(), key=lambda r: (r["tag"], r["lane"], r["suite"]))
    tags = tag_summary(records)
    missing = sorted(set(tags) - set(run.get("tags", {})))
    if missing:
        raise SystemExit(f"the run description has no entry for tag(s) {missing}")
    return {
        "run": run,
        "junit_set": tag,
        "parity_matrix_sha256": sha256(matrix),
        "parity_tests_sha256": sha256(make_parity.tests_path(matrix)),
        "tags": tags,
        "lanes": records,
    }


def gate_lines(cycle_dir: Path) -> list[str]:
    """The criterion lines and the verdict of the cycle's gate (no counts of the run)."""
    path = cycle_dir / "gate.txt"
    if not path.exists():
        raise SystemExit(f"{cycle_dir.name}: no gate.txt")
    lines = [" ".join(x.split()) for x in path.read_text().splitlines()]
    return [x for x in lines if re.match(r"(PASS|FAIL|GATE) ", x)]


def build_cycle(cycle_dir: Path, run: dict, matrix: Path = make_parity.OUT,
                added: Path | None = None) -> dict:
    name = cycle_dir.name
    main = set(make_parity.cycle_files(cycle_dir, "patched"))
    ext = set(make_parity.cycle_files(cycle_dir, "ext")) if added else set()
    records = []
    for path in sorted(cycle_dir.glob("*.xml")):
        m = CYCLE_LANE_FILE.fullmatch(path.name)
        if m and m.group(3) != "stock":
            records.append(lane_record(path, path in main, name,
                                       path in ext if added else None))
    records.sort(key=lambda r: (r["lane"], r["suite"], r["variant"]))
    if name not in run.get("tags", {}):
        raise SystemExit(f"the run description has no entry for tag(s) {[name]}")
    out = {
        "run": run,
        "junit_set": name,
        "parity_matrix_sha256": sha256(matrix),
        "parity_tests_sha256": sha256(make_parity.tests_path(matrix)),
    }
    if added:
        for file, _, _ in make_parity.CYCLE_EXTRA:
            extra = matrix.with_name(file)
            out[f"{extra.stem}_sha256"] = sha256(extra)
            out[f"{make_parity.tests_path(extra).stem}_sha256"] = sha256(make_parity.tests_path(extra))
        out["added_concepts"] = {"file": added.name, "sha256": sha256(added),
                                 "concepts": len(make_parity.read_added(added))}
    out["gate"] = gate_lines(cycle_dir)
    return out | {"tags": tag_summary(records), "lanes": records}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("junit_dir", type=Path, help="the JUnit set the parity matrix was built from")
    parser.add_argument("--tag", help="tag of that set, as for make parity. Without it the "
                        "directory is a full validation run (cycle)")
    parser.add_argument("--extra", type=Path, nargs="*", default=[],
                        help="further lane files of the same runs (e.g. lanes the matrix does not read)")
    parser.add_argument("--run", type=Path, help="curated run description (JSON); default: kept")
    parser.add_argument("--matrix", type=Path, default=make_parity.OUT)
    parser.add_argument("--added", type=Path, help="the list of added concepts make parity used")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    if args.run:
        run = json.loads(args.run.read_text())
    elif args.out.exists():
        run = json.loads(args.out.read_text())["run"]
    else:
        raise SystemExit(f"no {args.out.name} yet: pass the run description with --run")
    if args.tag:
        record = build(args.junit_dir, args.tag, args.extra, run, args.matrix)
    else:
        record = build_cycle(args.junit_dir, run, args.matrix, args.added)
    args.out.write_text(json.dumps(record, indent=2) + "\n")
    print(f"wrote {args.out} ({len(record['lanes'])} lanes, tags {', '.join(record['tags'])})")


if __name__ == "__main__":
    main()
