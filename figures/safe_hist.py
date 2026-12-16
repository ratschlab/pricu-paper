"""Build and write aggregates with small-cell suppression. The only writer of aggregate files.

- Partitions are fixed in the config, never derived from the data.
- Use the finest configured partition with at least ``min_cell`` stays overall and in
  each nonempty cell. Omit the histogram if none fits. The partition choice can reveal
  that a finer partition had a small cell.
- Round counts to the nearest multiple of ``round_to`` and compute shares from them.
  Leave totals below ``min_cell`` blank, including zero.
- :func:`safe_kde` reports densities on a fixed grid without counts. Leave a point blank
  if fewer than ``min_cell`` values lie within three bandwidths. Round densities to four
  decimals. This suppression has no formal bound.
- :func:`write_tables` rejects negative, small positive or unrounded counts in ``n_`` columns.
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
    """Count values per bin ``[lo, hi)``. Raise on values outside the edges."""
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
    """Return ``x, share_per_bin`` rows for a fixed-bandwidth Gaussian KDE.

    ``share_per_bin`` is the density times the bin width *per*. Return ``[]`` below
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
    """Check all tables before writing ``{path: (columns, rows)}`` as CSV files."""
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
