"""Per-stay values from imported data, written as small-cell-safe aggregates.

Use imported pricu data. See config/paths.example.json for paths.

- Include ICU stays with ``id_type="icustay"`` and ``age`` >= adult_age.
- Use hourly steps from admission up to the 24 h boundary, excluding the boundary.
  ``extract_ts`` with ``clip=True`` clips the grid at discharge.
- Apply ``stat`` per stay in the dictionary's unit. Use max for SOFA and ``crea``,
  and median for ``hr``. Skip stays without a value for that concept.

:mod:`figures.safe_hist` writes histogram cells to ``results/aggregates/<set>/<source>_hist.csv``
 and densities to ``<source>_kde.csv``. Published stay totals sum the rounded cells.
The rounded cohort size goes to stdout only. It is not written, so no two rounded totals can be
subtracted. Per-stay values stay in memory and are never printed or logged.

    python -m figures.make_aggregates --set demo
    python -m figures.make_aggregates --sources mimic
"""

from __future__ import annotations

import os

os.environ.setdefault("POLARS_MAX_THREADS", "8")

import argparse  # noqa: E402
from datetime import timedelta  # noqa: E402

import pricu  # noqa: E402  (before polars to cap its thread pool)
import polars as pl  # noqa: E402

from figures import safe_hist, settings  # noqa: E402

STATS = {"max": pl.Expr.max, "median": pl.Expr.median}
HIST_COLUMNS = ["concept", "bin_lo", "bin_hi", "n_stays", "share"]
KDE_COLUMNS = ["concept", "x", "share_per_bin"]


def check_units(cfg: dict) -> None:
    """The config's unit of each concept must be the concept dictionary's."""
    cdict = pricu.load_concept_dict()
    for name, ccfg in cfg["concepts"].items():
        unit = cdict[name].unit
        units = unit if isinstance(unit, list) else [unit]
        if unit is not None and ccfg["unit"] not in units:
            raise ValueError(f"{name}: config unit {ccfg['unit']!r}, dictionary {unit!r}")


def per_stay_values(source: str, cfg: dict) -> tuple[int, dict]:
    """Return (number of adult stays, {concept: values of the adult stays})."""
    env = pricu.attach_src(settings.source_key(cfg, source), data_dir=settings.data_dir(source))
    concepts = list(cfg["concepts"])
    window = timedelta(hours=cfg["window_hours"])
    dyn, sta = pricu.extract_ts(concepts, env, id_type="icustay", max_len=window,
                                clip=True, static=["age"])
    stay = sta.id_vars[0]
    missing = [c for c in concepts if c not in dyn.columns]
    if missing:
        raise ValueError(f"{source}: concepts not loaded: {missing}")

    adults = sta.df.filter(pl.col("age") >= cfg["adult_age"]).select(stay)  # sta: stays with an age
    # Drop the window endpoint included by max_len.
    first = (dyn.df.join(adults, on=stay, how="semi")
             .filter(pl.col("time") < pl.col("time").min().over(stay) + window))
    values = {}
    for c in concepts:
        stat = STATS[cfg["concepts"][c]["stat"]]
        per_stay = first.group_by(stay).agg(stat(pl.col(c)))
        values[c] = per_stay.get_column(c).drop_nulls().to_numpy()
    return adults.height, values


def write_source(source: str, cfg: dict) -> None:
    n_adults, values = per_stay_values(source, cfg)
    k, r = cfg["min_cell"], cfg["round_to"]
    out = settings.AGGREGATES / settings.source_set(cfg, source)

    hist_rows, kde_rows = [], []
    for c, ccfg in cfg["concepts"].items():
        rows = safe_hist.safe_hist(values[c], settings.partitions(ccfg), k, r)
        hist_rows += [{"concept": c, **row} for row in rows]
        rows = safe_hist.safe_kde(values[c], settings.kde_grid(ccfg), ccfg["kde"]["bandwidth"],
                                  settings.bar_width(ccfg), k)
        kde_rows += [{"concept": c, **row} for row in rows]
    del values

    for kind in ("hist", "kde", "counts"):  # Also clear stale counts files.
        (out / f"{source}_{kind}.csv").unlink(missing_ok=True)
    safe_hist.write_tables({out / f"{source}_hist.csv": (HIST_COLUMNS, hist_rows),
                            out / f"{source}_kde.csv": (KDE_COLUMNS, kde_rows)}, k, r)
    adults = safe_hist.safe_total(n_adults, k, r)
    print(f"{source}: {adults if adults is not None else f'<{k}'} adult stays "
          f"(rounded, not written); wrote {out.relative_to(settings.ROOT)}/{source}_{{hist,kde}}.csv")


def main() -> None:
    cfg = settings.load()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--set", choices=sorted(cfg["sets"]))
    group.add_argument("--sources", nargs="+")
    args = parser.parse_args()
    check_units(cfg)
    for source in args.sources or cfg["sets"][args.set]:
        write_source(source, cfg)


if __name__ == "__main__":
    main()
