"""Concept coverage from pricu's concept dictionary -> results/coverage/ (configuration only, no data).

    results/coverage/concept_coverage.csv   one row per concept: category, type, unit, recursive,
                                            components, OMOP link, and per source how it is mapped
    results/coverage/coverage_summary.csv   counts: concepts, categories, recursive, per category,
                                            per source, per OMOP match type
    results/coverage/provenance.json        pricu version and a hash of the dictionary files

Per source a concept is ``items`` (the dictionary lists items for the source), ``derived``
(a recursive concept with at least one input that resolves to items in the source) or empty.
The callbacks decide what a missing input means.

The same run checks tables/datasets.csv against the ``url`` of each dataset configuration:
the version in the table must be one of the versions in the URLs (a dataset with several
supported versions has one configuration file per version in its own directory).

    python -m tables.make_coverage --pricu /path/to/pricu     (default: external/pricu)
    [--commit <sha>]   pricu commit for the provenance when the tree is not a git checkout
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "results" / "coverage"
DATASETS = ROOT / "tables" / "datasets.csv"
FULL_SOURCES = ["mimic", "miiv", "eicu", "hirid", "aumc", "sic"]
DEMO_SOURCES = ["mimic_demo", "miiv_demo", "eicu_demo"]
DEMO_PARENT = {"mimic_demo": "mimic", "miiv_demo": "miiv", "eicu_demo": "eicu"}
SOURCES = FULL_SOURCES + DEMO_SOURCES
CATEGORY_ORDER = ["vitals", "respiratory", "blood gas", "chemistry", "hematology", "neurological",
                  "output", "medications", "microbiology", "demographics", "outcome"]
FIELDS = ["concept", "category", "description", "type", "unit", "levels", "recursive",
          "components", "omop_concept_id", "omop_vocabulary", "omop_code", "omop_name",
          "omop_match", *SOURCES]
KIND = {"rec_cncpt": "derived", "lgl_cncpt": "logical", "fct_cncpt": "factor"}
SHAPE = {"id_tbl": "static", "win_tbl": "window"}


def load_dict(concept_dir: Path) -> dict[str, dict]:
    concepts: dict[str, dict] = {}
    for path in sorted(concept_dir.glob("*.json")):
        for name, cfg in json.loads(path.read_text()).items():
            if name in concepts:
                raise SystemExit(f"concept {name!r} defined twice ({path.name})")
            concepts[name] = cfg
    if not concepts:
        raise SystemExit(f"no concept files in {concept_dir}")
    return concepts


def as_list(x) -> list:
    if x is None:
        return []
    return list(x) if isinstance(x, list) else [x]


def components(cfg: dict) -> list[str]:
    return [str(c) for c in as_list(cfg.get("concepts"))]


def leaf_inputs(name: str, concepts: dict[str, dict], seen: tuple[str, ...] = ()) -> set[str]:
    """Concepts with items that a concept resolves to (itself, if it has no components)."""
    if name in seen:
        raise SystemExit(f"concept cycle: {' -> '.join((*seen, name))}")
    comps = components(concepts[name])
    if not comps:
        return {name}
    out: set[str] = set()
    for c in comps:
        if c not in concepts:
            raise SystemExit(f"{name}: unknown component {c!r}")
        out |= leaf_inputs(c, concepts, (*seen, name))
    return out


def concept_type(cfg: dict) -> str:
    cls = as_list(cfg.get("class"))
    kind = KIND.get(str(cls[0]) if cls else "", "numeric")
    shape = SHAPE.get(cfg.get("target") or "")
    return f"{kind}, {shape}" if shape else kind


def mapping(name: str, concepts: dict[str, dict], source: str) -> str:
    cfg = concepts[name]
    if not components(cfg):
        return "items" if (cfg.get("sources") or {}).get(source) else ""
    leaves = leaf_inputs(name, concepts)
    return "derived" if any((concepts[c].get("sources") or {}).get(source) for c in leaves) else ""


def coverage_rows(concepts: dict[str, dict]) -> list[dict]:
    order = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    rows = []
    for name, cfg in concepts.items():
        omop = cfg.get("omop") or {}
        row = {
            "concept": name,
            "category": cfg.get("category") or "",
            "description": cfg.get("description") or "",
            "type": concept_type(cfg),
            "unit": " | ".join(str(u) for u in as_list(cfg.get("unit"))),
            "levels": " | ".join(str(v) for v in as_list(cfg.get("levels"))),
            "recursive": int(bool(components(cfg))),
            "components": " ".join(components(cfg)),
            "omop_concept_id": omop.get("concept_id") if omop.get("concept_id") is not None else "",
            "omop_vocabulary": omop.get("vocabulary_id") or "",
            "omop_code": omop.get("concept_code") or "",
            "omop_name": omop.get("concept_name") or "",
            "omop_match": omop.get("match") or "",
        }
        row.update({s: mapping(name, concepts, s) for s in SOURCES})
        rows.append(row)
    rows.sort(key=lambda r: (order.get(r["category"], len(order)), r["category"], r["concept"]))
    return rows


def demo_differences(concepts: dict[str, dict]) -> list[tuple[str, str]]:
    """(concept, demo) where the demo's items are not those of its full dataset."""
    return [(name, demo) for name, cfg in concepts.items() for demo, parent in DEMO_PARENT.items()
            if (cfg.get("sources") or {}).get(demo) != (cfg.get("sources") or {}).get(parent)]


def summary_rows(rows: list[dict]) -> list[tuple[str, str, int]]:
    cats = Counter(r["category"] for r in rows)
    out = [("total", "concepts", len(rows)), ("total", "categories", len(cats)),
           ("total", "recursive", sum(r["recursive"] for r in rows))]
    out += [("category", c, cats[c]) for c in CATEGORY_ORDER if c in cats]
    out += [("category", c, n) for c, n in sorted(cats.items()) if c not in CATEGORY_ORDER]
    out += [("source_items", s, sum(r[s] == "items" for r in rows)) for s in SOURCES]
    out += [("source_derived", s, sum(r[s] == "derived" for r in rows)) for s in SOURCES]
    matches = Counter(r["omop_match"] or "missing" for r in rows)
    out += [("omop_match", m, matches[m]) for m in ("exact", "broader", "related", "none", "missing")
            if matches[m]]
    out += [("omop_match", m, n) for m, n in sorted(matches.items())
            if m not in ("exact", "broader", "related", "none", "missing")]
    return out


def write_csv(path: Path, header: list[str], rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def pricu_version(pricu: Path) -> str:
    init = pricu / "src" / "pricu" / "__init__.py"
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', init.read_text(), re.M) if init.exists() else None
    return m.group(1) if m else ""


def pricu_commit(pricu: Path) -> str:
    try:
        res = subprocess.run(["git", "-C", str(pricu), "rev-parse", "HEAD"], capture_output=True,
                             text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return res.stdout.strip() if res.returncode == 0 else ""


def dict_hash(concept_dir: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(concept_dir.glob("*.json")):
        h.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


def url_versions(source_dir: Path) -> dict[str, set[str] | None]:
    """Dataset versions from the last path element of each configuration's url (None: no url).

    A configuration names its dataset; the version files of a dataset's own directory do not,
    and belong to the dataset of that directory.
    """
    out: dict[str, set[str]] = {}
    for path in sorted(source_dir.rglob("*.json")):
        cfgs = json.loads(path.read_text())
        for cfg in cfgs if isinstance(cfgs, list) else [cfgs]:
            name = cfg.get("name") or (path.parent.name if path.parent != source_dir else None)
            if name is None:
                continue
            versions = out.setdefault(name, set())
            if cfg.get("url"):
                versions.add(cfg["url"].rstrip("/").rsplit("/", 1)[-1])
    return {name: versions or None for name, versions in out.items()}


def check_datasets(source_dir: Path, datasets: Path | None = None) -> list[str]:
    """Problems between the dataset table and the configurations ([] when they agree)."""
    datasets = datasets or DATASETS
    with open(datasets, newline="") as f:
        table = {r["source"]: r for r in csv.DictReader(f)}
    configured = url_versions(source_dir)
    problems = [f"{s}: configured but not in {datasets.name}" for s in configured if s not in table]
    problems += [f"{s}: in {datasets.name} but not configured" for s in table if s not in configured]
    for s, versions in configured.items():
        if s in table and versions is not None and table[s]["version"] not in versions:
            said = ", ".join(sorted(versions))
            problems.append(f"{s}: config url{'s say' if len(versions) > 1 else ' says'} {said}, "
                            f"{datasets.name} says {table[s]['version']}")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--pricu", type=Path, default=ROOT / "external" / "pricu",
                        help="pricu source tree (default: external/pricu)")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--commit", default="",
                        help="pricu commit of the tree, if it is not a git checkout of it")
    args = parser.parse_args()
    config = args.pricu / "src" / "pricu" / "config"
    concepts = load_dict(config / "concept_dict")
    rows = coverage_rows(concepts)
    write_csv(args.out_dir / "concept_coverage.csv", FIELDS,
              ([r[k] for k in FIELDS] for r in rows))
    summary = summary_rows(rows)
    write_csv(args.out_dir / "coverage_summary.csv", ["section", "key", "count"], summary)
    prov = {"pricu_version": pricu_version(args.pricu),
            "pricu_commit": args.commit or pricu_commit(args.pricu),
            "concept_dict_sha256": dict_hash(config / "concept_dict"),
            "demo_items_differ": [f"{c} ({d})" for c, d in demo_differences(concepts)]}
    (args.out_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n")
    for section, key, n in summary:
        if section in ("total", "source_items", "source_derived"):
            print(f"  {section:15s} {key:12s} {n}")
    if prov["demo_items_differ"]:
        print("demo items that differ from the full dataset:", ", ".join(prov["demo_items_differ"]))
    print(f"wrote {args.out_dir}/concept_coverage.csv, coverage_summary.csv, provenance.json")
    problems = check_datasets(config / "data_sources")
    if problems:
        raise SystemExit("tables/datasets.csv disagrees with the configurations:\n  "
                         + "\n  ".join(problems))
    print("tables/datasets.csv agrees with the configured download URLs")


if __name__ == "__main__":
    main()
