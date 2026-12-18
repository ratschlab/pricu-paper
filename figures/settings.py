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
    """Use the finest bin width for the y axis."""
    return concept_cfg["partitions"][0]["width"]


def kde_grid(concept_cfg: dict) -> list[float]:
    return grid_points(**concept_cfg["kde"]["grid"])


def source_set(cfg: dict, source: str) -> str:
    """The set ("full" or "demo") a source belongs to."""
    for name, sources in cfg["sets"].items():
        if source in sources:
            return name
    raise KeyError(f"source {source!r} is in no set of config/distributions.json")


def source_key(cfg: dict, source: str) -> str:
    """pricu's key of the version the figures show, e.g. ``miiv@2.2`` (``source_versions``).

    A source without a pinned version attaches its latest imported version.
    """
    version = cfg.get("source_versions", {}).get(source)
    return f"{source}@{version}" if version else source


def data_dir(source: str) -> Path | None:
    """Read pricu's ``data_dir`` for *source* from ``pricu_data`` in config/paths.local.json.

    Use the source entry, then ``default``. Return ``None`` for pricu's PRICU_DATA_PATH fallback.
    """
    path = ROOT / "config" / "paths.local.json"
    if not path.exists():
        return None
    dirs = json.loads(path.read_text()).get("pricu_data", {})
    value = dirs.get(source, dirs.get("default"))
    return Path(value) if value else None
