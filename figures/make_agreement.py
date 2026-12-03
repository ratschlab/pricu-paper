"""Observed agreement where the larger tolerance budgets apply -> results/agreement/*.csv.

Input: the lane logs of one validation run (``<lane>_ext_patched_<tag>.log`` for concept
loading, ``<lane>_grid_patched_<tag>.log`` for per-stay grids), next to the JUnit files that
make_parity reads. Only the harness's summary lines are parsed: per-concept counts of rows
and of values beyond the per-value tolerance (concept loading), and the ``[GRID]`` lines
with cell counts (grids). No values are read or written.

    loading_agreement.csv  every (source, concept) under the 5 % loading budget
                           (recursive concepts other than the pointwise scores)
    grid_agreement.csv     every grid comparison, with the budgets that applied

    python -m figures.make_agreement <log-dir> --tag release129
"""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "agreement"

# Recursive concepts with the 5 % loading budget in the harness (compare_utils.value_diff_pct:
# rec_cncpt other than the pointwise scores mews, news, sirs, qsofa, sofa, sofa_*).
LOOSE_LOADING = [
    "avpu", "bmi", "dobu60", "dopa60", "epi60", "gcs", "norepi60", "norepi_equiv", "pafi",
    "safi", "sep3", "supp_o2", "susp_inf", "urine24", "vaso_ind", "vent_ind",
]
LANE_SOURCE = {"demo": None, "miivdemo": "miiv_demo"}  # the demo lane holds mimic_demo and eicu_demo
EXT = re.compile(
    r"\[(PASS|FAIL)\]\s+(\S+)\s+R=\s*(\d+) rows\s+Py=\s*(\d+) rows.*?"
    r"values differing: exact ([\d,]+) / beyond tol ([\d,]+)(?:.*?([\d,]+) rows compared)?"
)
SRC_HEADER = re.compile(r"Extensive comparison report: (\S+)")
GRID = re.compile(
    r"\[GRID\] (\S+) (\S+)/(\S+) @ (\S+)h\s+cells=(\d+)\s+overlap=(\d+)\s+"
    r"value_disagree=(\d+) \(([\d.]+)%, tol ([\d.]+)%\)\s+null_disagree=(\d+) \(([\d.]+)%, tol ([\d.]+)%\)"
)


def _num(s: str) -> int:
    return int(s.replace(",", ""))


def _pct(bad: int, n: int) -> str:
    return f"{100 * (1 - bad / n):.4f}" if n else ""


def loading_rows(log_dir: Path, tag: str) -> list[dict]:
    rows = []
    for log in sorted(log_dir.glob(f"*_ext_patched_{tag}.log")):
        source = LANE_SOURCE.get(log.name.split("_ext_")[0], log.name.split("_ext_")[0])
        for line in log.read_text().splitlines():
            if h := SRC_HEADER.match(line):
                source = h.group(1)
            m = EXT.search(line)
            if not m or m.group(2) not in LOOSE_LOADING:
                continue
            status, concept, r_rows, _, exact, beyond, compared = m.groups()
            n = _num(compared) if compared else _num(r_rows)
            rows.append({
                "source": source, "concept": concept, "status": status, "rows_compared": n,
                "values_differing": _num(exact), "beyond_tolerance": _num(beyond),
                "agreement_pct": _pct(_num(beyond), n),
            })
    return rows


def grid_rows(log_dir: Path, tag: str) -> list[dict]:
    rows = []
    for log in sorted(log_dir.glob(f"*_grid_patched_{tag}.log")):
        for line in log.read_text().splitlines():
            m = GRID.search(line)
            if not m:
                continue
            test, source, concept, ih, cells, overlap, vd, _, vtol, nd, _, ntol = m.groups()
            cells, overlap, vd, nd = int(cells), int(overlap), int(vd), int(nd)
            rows.append({
                "test": test, "source": source, "concept": concept, "interval_h": ih,
                "cells": cells, "overlap": overlap, "value_disagree": vd, "null_disagree": nd,
                "value_agreement_pct": _pct(vd, overlap), "null_agreement_pct": _pct(nd, cells),
                "value_tol_pct": vtol, "null_tol_pct": ntol,
            })
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("log_dir", type=Path)
    parser.add_argument("--tag", required=True, help="run tag in the file names, e.g. release129")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("loading_agreement.csv", loading_rows(args.log_dir, args.tag)),
                       ("grid_agreement.csv", grid_rows(args.log_dir, args.tag))):
        if not rows:
            raise SystemExit(f"no lines for {name} in {args.log_dir} (tag {args.tag})")
        with open(args.out / name, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {args.out / name} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
