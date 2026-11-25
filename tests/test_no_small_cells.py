"""Second net: re-check every committed file under results/ (independent of safe_hist)."""

import csv
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config" / "distributions.json").read_text())
AGGREGATE_FILES = sorted((ROOT / "results" / "aggregates").rglob("*.csv"))
RESULT_FILES = sorted(p for p in (ROOT / "results").rglob("*") if p.is_file())


@pytest.mark.parametrize("path", AGGREGATE_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_small_cells(path):
    with open(path, newline="") as f:
        for line, row in enumerate(csv.DictReader(f), start=2):
            for key, value in row.items():
                if not key.startswith("n_") or value == "":
                    continue
                n = int(value)
                assert not 0 < n < CFG["min_cell"], f"{key} in line {line} below threshold"
                assert n % CFG["round_to"] == 0, f"{key} in line {line} not rounded"


@pytest.mark.parametrize("path", RESULT_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_local_paths(path):
    text = path.read_text(errors="replace")
    assert not re.search(r"/Users/|/home/|[A-Z]:\\\\", text)
