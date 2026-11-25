"""Histograms that are safe to publish, and the only writer of aggregate files.

Rule: no published count of stays lies between 1 and ``min_cell - 1``.

1. Bin edges are fixed in the config, never derived from the data.
2. Cells with 1 to ``min_cell - 1`` stays are merged with a neighbour, from both
   tails towards the largest cell, until every cell has 0 or at least ``min_cell``
   stays. Merging instead of blanking means no cell can be recovered by
   subtracting the others from a total.
3. Counts are rounded to the nearest ``round_to`` (cells and totals), and shares
   are computed from the rounded counts, so exact totals cannot be recomputed.
4. :func:`write_csv` refuses any count column (name starting with ``n_``) that
   holds 1 to ``min_cell - 1`` or is not a multiple of ``round_to``.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np


class SmallCellError(ValueError):
    """A count that must not be published."""


@dataclass(frozen=True)
class Cell:
    lo: float
    hi: float
    merged_bins: int  # number of configured bins this cell spans
    n: int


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


def _join(a: Cell, b: Cell) -> Cell:
    return Cell(min(a.lo, b.lo), max(a.hi, b.hi), a.merged_bins + b.merged_bins, a.n + b.n)


def merge_small_cells(cells: list[Cell], min_cell: int) -> list[Cell] | None:
    """Merge cells with 1 to ``min_cell - 1`` stays into neighbours.

    Returns cells with 0 or >= ``min_cell`` stays each, or ``None`` if the total
    is below ``min_cell`` (nothing can be published).
    """
    if sum(c.n for c in cells) < min_cell:
        return None

    def small(c: Cell) -> bool:
        return 0 < c.n < min_cell

    def sweep(seq):
        """Walk from a tail towards the largest cell; a small cell joins the next one."""
        out, carry = [], None
        for c in seq:
            if carry is not None:
                c, carry = _join(carry, c), None
            if small(c):
                carry = c
            else:
                out.append(c)
        return out, carry

    m = max(range(len(cells)), key=lambda i: cells[i].n)  # first largest cell
    left, left_carry = sweep(cells[:m])
    right, right_carry = sweep(reversed(cells[m + 1:]))
    mid = cells[m]
    for carry in (left_carry, right_carry):
        if carry is not None:
            mid = _join(carry, mid)
    out = left + [mid] + right[::-1]

    # Only possible when the largest cell itself is small: join it to its smaller
    # neighbour until it is large enough (the total is >= min_cell, so this ends).
    while any(small(c) for c in out):
        i = next(i for i, c in enumerate(out) if small(c))
        if i == 0:
            j = 1
        elif i == len(out) - 1:
            j = i - 1
        else:
            j = i - 1 if out[i - 1].n <= out[i + 1].n else i + 1
        a, b = sorted((i, j))
        out[a:b + 1] = [_join(out[a], out[b])]
    return out


def round_count(n: int, base: int) -> int:
    """Round half up to a multiple of *base*."""
    return (n + base // 2) // base * base


def safe_total(n: int, min_cell: int, round_to: int) -> int | None:
    """A total for publication: rounded, or ``None`` (suppressed) if 1 to min_cell - 1."""
    return None if 0 < n < min_cell else round_count(n, round_to)


def safe_hist(values: np.ndarray, edges: list[float], min_cell: int,
              round_to: int) -> list[dict]:
    """Rows ``bin_lo, bin_hi, merged_bins, n_stays, share`` (one value per stay).

    Returns ``[]`` if fewer than *min_cell* stays have a value.
    """
    counts = count_bins(values, edges)
    cells = [Cell(edges[i], edges[i + 1], 1, n) for i, n in enumerate(counts)]
    merged = merge_small_cells(cells, min_cell)
    if merged is None:
        return []
    rounded = [round_count(c.n, round_to) for c in merged]
    total = sum(rounded)
    return [
        {"bin_lo": c.lo, "bin_hi": c.hi, "merged_bins": c.merged_bins,
         "n_stays": r, "share": round(r / total, 4)}
        for c, r in zip(merged, rounded)
    ]


def check_row(row: dict, min_cell: int, round_to: int) -> None:
    """Raise :class:`SmallCellError` if a count column of *row* must not be published."""
    for key, value in row.items():
        if not key.startswith("n_") or value is None:
            continue
        if not isinstance(value, int) or isinstance(value, bool):
            raise SmallCellError(f"{key}: counts must be int or None")
        if 0 < value < min_cell or value % round_to:
            raise SmallCellError(f"{key}: count not publishable")


def _fmt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return format(value, ".10g")  # inf -> "inf"
    return str(value)


def write_csv(path: Path, rows: list[dict], min_cell: int, round_to: int) -> None:
    """Write *rows* after checking every count; nothing is written if one fails."""
    if not rows:
        raise ValueError("no rows")
    for row in rows:
        check_row(row, min_cell, round_to)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _fmt(v) for k, v in row.items()})
