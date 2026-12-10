"""Provenance record of the comparison behind the parity matrix -> results/parity/provenance.json.

Generated part: one record per lane (JUnit file) of the parity set and of any further lane
files given with --extra: lane, suite, run tag, sources, whether the parity matrix reads it,
start time, duration and test counts by outcome (make_parity's classes). Per tag: the lanes,
totals and time span. Also the sha256 of parity_matrix.csv and parity_tests.csv. The tag of a
file in the parity set is taken from the file it links to. Only suite attributes, test names
and outcomes are read, never messages or captured output. No host names or paths are written.

Curated part (``run``): tags, pricu commits, the ricu and R versions and notes. It comes from
--run <json>, or is kept from the existing record.

    python -m figures.parity_provenance <junit-set-dir> --tag final106 \\
        [--extra <lane>_<suite>_patched_<tag>.xml ...] [--run run.json]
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


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lane_record(path: Path, in_matrix: bool) -> dict:
    name = path.resolve().name
    m = LANE_FILE.fullmatch(name)
    if not m:
        raise SystemExit(f"{name}: not a <lane>_<suite>_patched_<tag>.xml file")
    root = ET.parse(path).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    outcomes: Counter[str] = Counter()
    sources = set()
    for tc in root.iter("testcase"):
        outcomes[make_parity.classify(tc)] += 1
        p = re.fullmatch(r"\w+\[(.+)\]", tc.get("name", ""))
        if p:
            sources.add(p.group(1).split("-", 1)[0])
    tests = sum(outcomes.values())
    attr = {k: int(suite.get(k, 0)) for k in ("tests", "failures", "errors", "skipped")}
    skipped = tests - outcomes["pass"] - outcomes["fail"]
    if (attr["tests"], attr["failures"] + attr["errors"], attr["skipped"]) != (
            tests, outcomes["fail"], skipped):
        raise SystemExit(f"{name}: suite counts {attr} disagree with its test cases")
    return {
        "file": name, "lane": m.group(1), "suite": m.group(2), "tag": m.group(3),
        "sources": sorted(sources), "in_parity_matrix": in_matrix,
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
            "lanes": [f"{r['lane']}_{r['suite']}" for r in group],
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("junit_dir", type=Path, help="the JUnit set the parity matrix was built from")
    parser.add_argument("--tag", required=True, help="tag of that set, as for make parity")
    parser.add_argument("--extra", type=Path, nargs="*", default=[],
                        help="further lane files of the same runs (e.g. lanes the matrix does not read)")
    parser.add_argument("--run", type=Path, help="curated run description (JSON); default: kept")
    parser.add_argument("--matrix", type=Path, default=make_parity.OUT)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    if args.run:
        run = json.loads(args.run.read_text())
    elif args.out.exists():
        run = json.loads(args.out.read_text())["run"]
    else:
        raise SystemExit(f"no {args.out.name} yet: pass the run description with --run")
    record = build(args.junit_dir, args.tag, args.extra, run, args.matrix)
    args.out.write_text(json.dumps(record, indent=2) + "\n")
    print(f"wrote {args.out} ({len(record['lanes'])} lanes, tags {', '.join(record['tags'])})")


if __name__ == "__main__":
    main()
