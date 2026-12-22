"""Provenance record of the comparison behind the parity matrix -> results/parity/provenance.json.

Record lane, suite, tag, sources, matrix membership, timing and make_parity outcomes for the
matrix's JUnit files and any files passed with --extra. Resolve symlinks for tags. Read suite
attributes, test names and outcomes only, never messages or captured output. Write no host
names or paths. Report timing and totals by tag and the sha256 of
parity_matrix.csv, parity_tests.csv and parity_counts.csv.

``run`` holds curated tags, pricu commits, ricu and R versions, and notes. Use --run <json>
to replace it. Omit the flag to keep the existing description.

Omit --tag for a release validation cycle as in make_parity. The directory name supplies the
tag. Record patched and extension lanes, and copy criteria and the verdict from gate.txt.
With --added, also record the concept file name, hash and count and the hashes of the further outputs.
With --merge and --merge-tag as for make_parity, also record the merged run's lanes. Their tag
is the name of that run's directory, so ``run`` needs an entry for it as well.

    python -m figures.parity_provenance <junit-set-dir> --tag <tag> \\
        [--extra <lane>_<suite>_patched_<tag>.xml ...] [--run run.json]
    python -m figures.parity_provenance <cycle-dir> --added <concept-dict.json> --run run.json \\
        [--merge <run-dir> --merge-tag four]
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
LANE_FILE = re.compile(r"(\w+?)_(ext|grid|other)_patched_([\w.-]+)\.xml")
CYCLE_LANE_FILE = re.compile(r"(\w+?)_(ext|grid|other)_(patched|ext|stock)(?:_(alldyn))?\.xml")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def output_record(matrix: Path, added: Path | None, further: list[str]) -> dict:
    """sha256 of every output of make_parity, and the list of added concepts."""
    out = {}
    for path in [matrix] + [matrix.with_name(name) for name in further if added]:
        for file in (path, make_parity.tests_path(path), make_parity.counts_path(path)):
            out[f"{file.stem}_sha256"] = sha256(file)
    if added:
        out["added_concepts"] = {"file": added.name, "sha256": sha256(added),
                                 "concepts": len(make_parity.read_added(added))}
    return out


def lane_record(path: Path, in_matrix: bool, cycle: str | None = None,
                in_added: bool | None = None) -> dict:
    """Record a lane's JUnit file. Use *cycle* as the tag for a validation run.

    With *cycle*, a ``<lane>_<suite>_patched_<tag>.xml`` file (a merged run) is recorded as
    variant ``patched`` under that tag too.
    """
    name = path.resolve().name
    m = ((CYCLE_LANE_FILE.fullmatch(name) or LANE_FILE.fullmatch(name)) if cycle
         else LANE_FILE.fullmatch(name))
    if not m:
        raise SystemExit(f"{name}: not a <lane>_<suite>_"
                         + ("<variant>.xml or " if cycle else "") + "patched_<tag>.xml file")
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
        variant = ("_".join(g for g in m.group(3, 4) if g) if m.re is CYCLE_LANE_FILE
                   else "patched")
        rec |= {"variant": variant, "tag": cycle}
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
          matrix: Path = make_parity.OUT, added: Path | None = None) -> dict:
    in_set = make_parity.junit_files(junit_dir, tag)
    lanes = {}
    for path, in_matrix in [(p, True) for p in in_set] + [(p, False) for p in extra]:
        rec = lane_record(path, in_matrix, in_added=in_matrix if added else None)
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
        **output_record(matrix, added, [make_parity.ADDED_MATRIX]),
        "tags": tags,
        "lanes": records,
    }


def gate_lines(cycle_dir: Path) -> list[str]:
    """Return the cycle's gate criteria and verdict."""
    path = cycle_dir / "gate.txt"
    if not path.exists():
        raise SystemExit(f"{cycle_dir.name}: no gate.txt")
    lines = [" ".join(x.split()) for x in path.read_text().splitlines()]
    return [x for x in lines if re.match(r"(PASS|FAIL|GATE) ", x)]


def merged_records(merge: list[Path], tag: str, added: Path | None) -> list[dict]:
    """Records of merged concept-test lanes, with the matrices their concepts go to."""
    concepts = make_parity.read_added(added) if added else None
    records = []
    for path in merge:
        tested = {c for c, _, _ in make_parity.read_junit([path])}
        into = {kind: any(map(make_parity.selector(concepts, kind), tested))
                for kind in ("ricu", "added")}
        records.append(lane_record(path, into["ricu"], tag, into["added"] if added else None))
    return records


def build_cycle(cycle_dir: Path, run: dict, matrix: Path = make_parity.OUT,
                added: Path | None = None, merge_dir: Path | None = None,
                merge_tag: str | None = None) -> dict:
    name = cycle_dir.name
    main = set(make_parity.cycle_files(cycle_dir, "patched"))
    ext = set(make_parity.cycle_files(cycle_dir, "ext")) if added else set()
    records = []
    for path in sorted(cycle_dir.glob("*.xml")):
        m = CYCLE_LANE_FILE.fullmatch(path.name)
        if m and m.group(3) != "stock":
            records.append(lane_record(path, path in main, name,
                                       path in ext if added else None))
    merge = make_parity.merge_args(merge_dir, merge_tag, None)
    if merge:
        records += merged_records(merge, merge_dir.name, added)
    records.sort(key=lambda r: (r["tag"] != name, r["lane"], r["suite"], r["variant"]))
    missing = [t for t in (name, merge_dir.name if merge else None)
               if t and t not in run.get("tags", {})]
    if missing:
        raise SystemExit(f"the run description has no entry for tag(s) {missing}")
    out = {
        "run": run,
        "junit_set": name,
    }
    if merge:
        out |= {"merged_set": merge_dir.name, "merged_tag": merge_tag}
    out |= output_record(matrix, added, [name for name, _, _ in make_parity.CYCLE_EXTRA])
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
    parser.add_argument("--merge", type=Path, metavar="DIR",
                        help="the merged run's directory, as for make parity (cycle only)")
    parser.add_argument("--merge-tag", metavar="TAG", help="the merged lanes' run tag")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    if args.run:
        run = json.loads(args.run.read_text())
    elif args.out.exists():
        run = json.loads(args.out.read_text())["run"]
    else:
        raise SystemExit(f"no {args.out.name} yet: pass the run description with --run")
    if args.tag:
        make_parity.merge_args(args.merge, args.merge_tag, args.tag)
        record = build(args.junit_dir, args.tag, args.extra, run, args.matrix, args.added)
    else:
        record = build_cycle(args.junit_dir, run, args.matrix, args.added, args.merge,
                             args.merge_tag)
    args.out.write_text(json.dumps(record, indent=2) + "\n")
    print(f"wrote {args.out} ({len(record['lanes'])} lanes, tags {', '.join(record['tags'])})")


if __name__ == "__main__":
    main()
