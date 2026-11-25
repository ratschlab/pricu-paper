"""Config shared by the aggregate and plot scripts (config/distributions.json)."""

from __future__ import annotations

import json
from pathlib import Path

from figures.safe_hist import bin_edges, grid_points

ROOT = Path(__file__).resolve().parent.parent
AGGREGATES = ROOT / "results" / "aggregates"


def load() -> dict:
    return json.loads((ROOT / "config" / "distributions.json").read_text())


def partitions(concept_cfg: dict) -> list[list[float]]:
    """Bin edges of the concept's partitions, finest first."""
    return [bin_edges(**spec) for spec in concept_cfg["partitions"]]


def bar_width(concept_cfg: dict) -> float:
    """Width of the finest partition: the "per bin" of the y axis."""
    return concept_cfg["partitions"][0]["width"]


def kde_grid(concept_cfg: dict) -> list[float]:
    return grid_points(**concept_cfg["kde"]["grid"])


def source_set(cfg: dict, source: str) -> str:
    """The set ("full" or "demo") a source belongs to."""
    for name, sources in cfg["sets"].items():
        if source in sources:
            return name
    raise KeyError(f"source {source!r} is in no set of config/distributions.json")


def data_dir(source: str) -> Path | None:
    """Base directory of the imported data (pricu's ``data_dir``) for *source*.

    From config/paths.local.json, key ``pricu_data``: the source's own entry, else
    ``default``. ``None`` (no file or no entry): pricu falls back to PRICU_DATA_PATH.
    """
    path = ROOT / "config" / "paths.local.json"
    if not path.exists():
        return None
    dirs = json.loads(path.read_text()).get("pricu_data", {})
    value = dirs.get(source, dirs.get("default"))
    return Path(value) if value else None
