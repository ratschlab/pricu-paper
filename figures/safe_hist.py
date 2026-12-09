"""Histograms that are safe to publish, and the only writer of aggregate files.

Rule: no published count of stays lies between 1 and ``min_cell - 1``.

1. Each concept has a fixed list of partitions in the config, finest first, never
   derived from the data. The histogram uses the first partition in which every
   cell has 0 or at least ``min_cell`` stays (none fits: nothing is published).
   Cell boundaries do not show where a small cell was. The choice of partition
   does show that a finer one had a small cell somewhere.
2. Counts are rounded to the nearest ``round_to``, and shares are computed from
   the rounded counts, so exact totals cannot be recomputed.
3. Totals below ``min_cell``, 0 included, are left blank: one marker for 0 to
   ``min_cell - 1``.
4. :func:`safe_kde` writes a kernel density estimate of the per-stay values on a
   fixed grid, without a count. Grid points with fewer than ``min_cell`` values
   within three bandwidths are left blank, and densities are rounded to 4
   decimals. This hides isolated stays in the tails. It is not a formal bound.
5. :func:`write_tables` refuses any count column (name starting with ``n_``) that
   is negative, holds 1 to ``min_cell - 1`` or is not a multiple of ``round_to``.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np


class SmallCellError(ValueError):
    """A count that must not be published."""


def bin_edges(start: float, stop: float, width: float, open_low: bool = False,
              open_high: bool = False) -> list[float]:
    """Edges ``start, start + width, ..., stop``, optionally with open tails (+-inf)."""
    n = round((stop - start) / width)
    if not math.isclose(start + n * width, stop):
        raise ValueError("(stop - start) must be a multiple of width")
    edges = [round(start + i * width, 9) for i in range(n + 1)]
    return ([-math.inf] if open_low else []) + edges + ([math.inf] if open_high else [])


def count_bins(values: np.ndarray, edges: list[float]) -> list[int]:
    """Counts per bin ``[lo, hi)``. Values outside the edges are an error, not dropped."""
    values = np.asarray(values, dtype=float)
    if np.isnan(values).any():
        raise ValueError("values contain NaN")
    idx = np.searchsorted(np.asarray(edges), values, side="right") - 1
    if ((idx < 0) | (idx >= len(edges) - 1)).any():
        raise ValueError("values outside the bin edges; widen the edges or add open tails")
    return np.bincount(idx, minlength=len(edges) - 1).tolist()


def round_count(n: int, base: int) -> int:
    """Round half up to a multiple of *base*."""
    return (n + base // 2) // base * base


def safe_total(n: int, min_cell: int, round_to: int) -> int | None:
    """A total for publication: rounded, or ``None`` (blank) if below *min_cell*."""
    return None if n < min_cell else round_count(n, round_to)


def safe_hist(values: np.ndarray, partitions: list[list[float]], min_cell: int,
              round_to: int) -> list[dict]:
    """Rows ``bin_lo, bin_hi, n_stays, share`` (one value per stay).

    *partitions*: bin edges, finest first. Returns ``[]`` if no partition fits.
    """
    for edges in partitions:
        counts = count_bins(values, edges)
        if sum(counts) >= min_cell and all(n == 0 or n >= min_cell for n in counts):
            rounded = [round_count(n, round_to) for n in counts]
            total = sum(rounded)
            return [{"bin_lo": edges[i], "bin_hi": edges[i + 1], "n_stays": r,
                     "share": round(r / total, 4)} for i, r in enumerate(rounded)]
    return []


def grid_points(start: float, stop: float, step: float) -> list[float]:
    """``start, start + step, ..., stop``."""
    return [round(start + i * step, 9) for i in range(round((stop - start) / step) + 1)]


def safe_kde(values: np.ndarray, grid: list[float], bandwidth: float, per: float,
             min_cell: int) -> list[dict]:
    """Rows ``x, share_per_bin``: a Gaussian KDE with a fixed bandwidth.

    ``share_per_bin`` is the density times *per* (the bin width of the bars), so the
    curve and the bars share one scale. No count is written: a second total next to
    the histogram's would allow differencing. Returns ``[]`` if there are fewer than
    *min_cell* values.
    """
    v = np.sort(np.asarray(values, dtype=float))
    if len(v) < min_cell:
        return []
    x = np.asarray(grid, dtype=float)
    density = np.array([np.exp(-0.5 * ((xi - v) / bandwidth) ** 2).sum() for xi in x])
    density *= per / (len(v) * bandwidth * math.sqrt(2 * math.pi))
    near = (np.searchsorted(v, x + 3 * bandwidth, side="right")
            - np.searchsorted(v, x - 3 * bandwidth, side="left"))
    return [{"x": float(xi), "share_per_bin": round(float(d), 4) if k >= min_cell else None}
            for xi, d, k in zip(x, density, near)]


def check_row(row: dict, min_cell: int, round_to: int) -> None:
    """Raise :class:`SmallCellError` if a count column of *row* must not be published."""
    for key, value in row.items():
        if not key.startswith("n_") or value is None:
            continue
        if not isinstance(value, int) or isinstance(value, bool):
            raise SmallCellError(f"{key}: counts must be int or None")
        if value < 0 or 0 < value < min_cell or value % round_to:
            raise SmallCellError(f"{key}: count not publishable")


def _fmt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return format(value, ".10g")  # inf -> "inf"
    return str(value)


def write_tables(tables: dict[Path, tuple[list[str], list[dict]]], min_cell: int,
                 round_to: int) -> None:
    """Write ``{path: (columns, rows)}`` as CSV files.

    Every count of every table is checked first. If one fails, nothing is written.
    """
    for columns, rows in tables.values():
        for row in rows:
            if list(row) != columns:
                raise ValueError("row keys differ from the columns")
            check_row(row, min_cell, round_to)
    for path, (columns, rows) in tables.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            for row in rows:
                writer.writerow({k: _fmt(v) for k, v in row.items()})
