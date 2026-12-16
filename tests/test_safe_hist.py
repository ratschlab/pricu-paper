"""safe_hist on synthetic data."""

import math

import numpy as np
import pytest

from figures import settings
from figures.safe_hist import (SmallCellError, bin_edges, count_bins, grid_points,
                               round_count, safe_hist, safe_kde, safe_total, write_tables)

K = 10
FINE = [0, 1, 2, 3, 4]
COARSE = [0, 2, 4]
WHOLE = [0, 4]


def hist(values, partitions=(FINE, COARSE, WHOLE)):
    return safe_hist(np.asarray(values, dtype=float), list(partitions), K, 10)


def counts_of(rows):
    return [(r["bin_lo"], r["bin_hi"], r["n_stays"]) for r in rows]


def test_bin_edges_and_grid():
    e = bin_edges(0, 6, 0.2, open_high=True)
    assert e[0] == 0 and e[3] == 0.6 and e[-2] == 6 and e[-1] == math.inf
    assert len(e) == 32
    assert bin_edges(20, 200, 5, open_low=True, open_high=True)[:2] == [-math.inf, 20]
    with pytest.raises(ValueError):
        bin_edges(0, 1, 0.3)
    assert grid_points(0, 1, 0.25) == [0, 0.25, 0.5, 0.75, 1]


def test_count_bins_left_closed_and_strict():
    edges = [0, 1, 2, math.inf]
    assert count_bins(np.array([0, 0.99, 1, 2, 50]), edges) == [2, 1, 2]
    with pytest.raises(ValueError):
        count_bins(np.array([-1.0]), edges)
    with pytest.raises(ValueError):
        count_bins(np.array([np.nan]), edges)


def test_finest_partition_when_no_small_cell():
    rows = hist([0.5] * 10 + [2.5] * 12)
    assert counts_of(rows) == [(0, 1, 10), (1, 2, 0), (2, 3, 10), (3, 4, 0)]


def test_small_cell_falls_back_to_a_coarser_partition():
    rows = hist([0.5] * 10 + [1.5] * 3 + [2.5] * 12)  # A fine cell falls below the threshold.
    assert counts_of(rows) == [(0, 2, 10), (2, 4, 10)]
    rows = hist([0.5] * 10 + [1.5] * 3 + [2.5] * 5)  # A coarse cell also falls below the threshold.
    assert counts_of(rows) == [(0, 4, 20)]


def test_nothing_fits():
    assert hist([0.5] * 9) == []
    assert hist([]) == []
    assert hist([0.5] * 10 + [2.5] * 3, partitions=(FINE, COARSE)) == []


@pytest.mark.parametrize("seed", range(300))
def test_random_histograms(seed):
    rng = np.random.default_rng(seed)
    values = rng.gamma(2, 1, int(rng.integers(0, 300))).clip(0, 3.99)
    rows = hist(values)
    if not rows:
        assert len(values) < K or any(0 < n < K for n in count_bins(values, WHOLE))
        return
    edges = [rows[0]["bin_lo"]] + [r["bin_hi"] for r in rows]
    assert edges in (FINE, COARSE, WHOLE)
    assert all(r["n_stays"] == 0 or (r["n_stays"] >= K and r["n_stays"] % 10 == 0)
               for r in rows)
    assert math.isclose(sum(r["share"] for r in rows), 1, abs_tol=1e-3)


def test_config_partitions_are_valid():
    for ccfg in settings.load()["concepts"].values():
        parts = settings.partitions(ccfg)  # each covers the range of the finest
        assert all(p[0] <= parts[0][0] and p[-1] >= parts[0][-1] for p in parts)


def test_round_count_and_total():
    assert [round_count(n, 10) for n in (0, 4, 5, 10, 14, 15, 1234)] == [0, 0, 10, 10, 10, 20, 1230]
    assert [safe_total(n, K, 10) for n in (0, 9, 10, 14, 15)] == [None, None, 10, 10, 20]


def test_safe_kde():
    rng = np.random.default_rng(0)
    values = np.concatenate([rng.normal(90, 15, 2000), [250.0]])  # one far outlier
    grid = grid_points(0, 300, 1)
    rows = safe_kde(values, grid, bandwidth=5, per=5, min_cell=K)
    assert len(rows) == len(grid) and set(rows[0]) == {"x", "share_per_bin"}
    y = [r["share_per_bin"] or 0 for r in rows]
    assert math.isclose(sum(y) / 5, 1, abs_tol=0.01)  # Undo the bin-width scaling before integrating.
    assert all(r["share_per_bin"] is None for r in rows if 235 <= r["x"] <= 265)
    assert safe_kde(np.array([1.0] * 9), grid, 5, 5, K) == []


def test_write_tables_refuses_small_or_unrounded(tmp_path):
    ok, path = tmp_path / "ok.csv", tmp_path / "x.csv"
    for bad in (7, 13, -10, 2.0):
        with pytest.raises(SmallCellError):
            write_tables({ok: (["n_stays"], [{"n_stays": 20}]),
                          path: (["n_stays"], [{"n_stays": 20}, {"n_stays": bad}])}, K, 10)
        assert not ok.exists() and not path.exists()  # nothing written
    write_tables({path: (["bin_lo", "n_stays", "n_other"],
                         [{"bin_lo": -math.inf, "n_stays": 0, "n_other": None}])}, K, 10)
    assert path.read_text() == "bin_lo,n_stays,n_other\n-inf,0,\n"


def test_write_tables_header_only(tmp_path):
    path = tmp_path / "x.csv"
    write_tables({path: (["concept", "n_stays"], [])}, K, 10)
    assert path.read_text() == "concept,n_stays\n"
