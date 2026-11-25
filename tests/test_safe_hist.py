"""safe_hist on synthetic data."""

import math

import numpy as np
import pytest

from figures.safe_hist import (Cell, SmallCellError, bin_edges, count_bins,
                               merge_small_cells, round_count, safe_hist, write_csv)

K = 10


def cells(counts):
    return [Cell(float(i), float(i + 1), 1, n) for i, n in enumerate(counts)]


def merged_counts(counts):
    out = merge_small_cells(cells(counts), K)
    return None if out is None else [c.n for c in out]


def test_bin_edges():
    e = bin_edges(0, 6, 0.2, open_high=True)
    assert e[0] == 0 and e[3] == 0.6 and e[-2] == 6 and e[-1] == math.inf
    assert len(e) == 32
    assert bin_edges(20, 200, 5, open_low=True, open_high=True)[:2] == [-math.inf, 20]
    with pytest.raises(ValueError):
        bin_edges(0, 1, 0.3)


def test_count_bins_left_closed_and_strict():
    edges = [0, 1, 2, math.inf]
    assert count_bins(np.array([0, 0.99, 1, 2, 50]), edges) == [2, 1, 2]
    with pytest.raises(ValueError):
        count_bins(np.array([-1.0]), edges)
    with pytest.raises(ValueError):
        count_bins(np.array([np.nan]), edges)


def test_no_small_cells_unchanged():
    assert merged_counts([10, 0, 30, 12]) == [10, 0, 30, 12]


def test_tails_merge_inward():
    assert merged_counts([3, 4, 50, 20, 2]) == [57, 22]
    assert merged_counts([0, 0, 3, 50, 0, 0]) == [0, 0, 53, 0, 0]


def test_adjacent_small_cells():
    assert merged_counts([20, 3, 4, 100, 30]) == [20, 107, 30]
    assert merged_counts([3, 0, 4, 50]) == [57]
    assert merged_counts([40, 6, 6, 40]) == [40, 12, 40]  # the two small cells suffice


def test_all_small():
    assert merged_counts([3, 3, 3, 3]) == [12]
    assert merged_counts([5, 5, 9]) == [19]  # largest cell still small after the sweep
    assert merged_counts([3, 3, 3]) is None  # total below the threshold


def test_merged_cells_keep_their_range():
    out = merge_small_cells(cells([2, 50, 1]), K)
    assert [(c.lo, c.hi, c.merged_bins, c.n) for c in out] == [(0.0, 3.0, 3, 53)]


@pytest.mark.parametrize("seed", range(300))
def test_random_histograms(seed):
    rng = np.random.default_rng(seed)
    nbins = int(rng.integers(1, 40))
    counts = (rng.poisson(rng.uniform(0, 25), nbins) * (rng.random(nbins) < 0.7)).tolist()
    out = merge_small_cells(cells(counts), K)
    if sum(counts) < K:
        assert out is None
        return
    assert all(c.n == 0 or c.n >= K for c in out)
    assert sum(c.n for c in out) == sum(counts)
    assert sum(c.merged_bins for c in out) == nbins
    assert out[0].lo == 0 and out[-1].hi == nbins
    assert all(a.hi == b.lo for a, b in zip(out, out[1:]))


def test_round_count():
    assert [round_count(n, 10) for n in (0, 4, 5, 10, 14, 15, 1234)] == [0, 0, 10, 10, 10, 20, 1230]


def test_safe_hist_rows():
    rng = np.random.default_rng(0)
    values = np.concatenate([rng.normal(90, 15, 2000), [5.0, 230.0, 231.0]])
    rows = safe_hist(values, bin_edges(20, 200, 5, open_low=True, open_high=True), K, 10)
    assert all(r["n_stays"] == 0 or (r["n_stays"] >= K and r["n_stays"] % 10 == 0) for r in rows)
    assert rows[0]["bin_lo"] == -math.inf and rows[-1]["bin_hi"] == math.inf
    assert math.isclose(sum(r["share"] for r in rows), 1, abs_tol=1e-3)  # shares have 4 decimals
    assert safe_hist(np.array([1.0] * 9), [0, 2], K, 10) == []
    assert safe_hist(np.array([]), [0, 2], K, 10) == []


def test_write_csv_refuses_small_or_unrounded(tmp_path):
    path = tmp_path / "x.csv"
    for bad in (7, 13, 2.0):
        with pytest.raises(SmallCellError):
            write_csv(path, [{"n_stays": 20}, {"n_stays": bad}], K, 10)
        assert not path.exists()
    write_csv(path, [{"bin_lo": -math.inf, "n_stays": 0, "n_other": None}], K, 10)
    assert path.read_text() == "bin_lo,n_stays,n_other\n-inf,0,\n"
