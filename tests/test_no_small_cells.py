"""Re-check the aggregate files and scan every file under results/ for local paths (independent of safe_hist)."""

import csv
import json
import math
import re
from pathlib import Path

import pytest

from figures import settings

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config" / "distributions.json").read_text())
AGGREGATE_FILES = sorted((ROOT / "results" / "aggregates").rglob("*.csv"))
HIST_FILES = [p for p in AGGREGATE_FILES if p.name.endswith("_hist.csv")]
HEADERS = {"_hist.csv": ["concept", "bin_lo", "bin_hi", "n_stays", "share"],
           "_kde.csv": ["concept", "x", "share_per_bin"]}
RESULT_FILES = sorted(p for p in (ROOT / "results").rglob("*") if p.is_file())


def ids(path):
    return str(path.relative_to(ROOT))


def read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize("path", AGGREGATE_FILES, ids=ids)
def test_known_file_and_header(path):
    suffix = next((s for s in HEADERS if path.name.endswith(s)), None)
    assert suffix, "unknown aggregate file"
    with open(path, newline="") as f:
        assert next(csv.reader(f)) == HEADERS[suffix]


@pytest.mark.parametrize("path", AGGREGATE_FILES, ids=ids)
def test_no_small_counts(path):
    """Every count column (``n_*``) holds blank, 0, or a multiple of round_to >= min_cell.

    Other columns (bin edges, shares, KDE densities) are not counts.
    """
    for line, row in enumerate(read(path), start=2):
        for key, value in row.items():
            if not key.startswith("n_") or value == "":
                continue
            n = int(value)
            assert n >= 0, f"{key} in line {line} negative"
            assert not 0 < n < CFG["min_cell"], f"{key} in line {line} below threshold"
            assert n % CFG["round_to"] == 0, f"{key} in line {line} not rounded"


@pytest.mark.parametrize("path", HIST_FILES, ids=ids)
def test_hist_cells_follow_a_partition(path):
    """Cells are one predeclared partition, and shares come from the published counts."""
    rows = read(path)
    for concept, ccfg in CFG["concepts"].items():
        cells = [r for r in rows if r["concept"] == concept]
        if not cells:
            continue
        edges = [float(cells[0]["bin_lo"])] + [float(r["bin_hi"]) for r in cells]
        assert all(a["bin_hi"] == b["bin_lo"] for a, b in zip(cells, cells[1:]))
        assert any(len(edges) == len(p) and all(map(math.isclose, edges, p))
                   for p in settings.partitions(ccfg)), f"{concept}: not a config partition"
        total = sum(int(r["n_stays"]) for r in cells)
        for r in cells:
            assert abs(float(r["share"]) - int(r["n_stays"]) / total) < 1e-4


@pytest.mark.parametrize("path", RESULT_FILES, ids=ids)
def test_no_local_paths(path):
    text = path.read_text(errors="replace")
    assert not re.search(r"/Users/|/home/|[A-Z]:\\\\", text)
