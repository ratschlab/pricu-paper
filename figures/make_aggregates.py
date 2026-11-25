"""Per-stay values from imported data, written as small-cell-safe aggregates.

Needs imported pricu data (see config/paths.example.json). For each source:

- cohort: ICU stays (``id_type="icustay"``) whose ``age`` concept is >= adult_age;
  stays without an age are left out;
- window: the first 24 h of the stay, i.e. the hourly grid steps from ICU admission
  up to 24 h, cut at ICU discharge (``extract_ts`` with ``clip=True``);
- one value per stay and concept (``stat`` in the config: SOFA max, ``hr``
  median, ``crea`` max) over the hourly values in that window; stays without a
  value are left out of that concept's histogram.

Values are pricu's harmonised values in the concept dictionary's unit (e.g.
``crea`` in mg/dL; pricu converts the umol/L of HiRID and AmsterdamUMCdb), with no
cleaning beyond the dictionary's valid range.

Writes ``results/aggregates/<set>/<source>_hist.csv`` and ``<source>_counts.csv``
through :mod:`figures.safe_hist` only. Per-stay values stay in memory; nothing
prints or logs them.

    python -m figures.make_aggregates --set demo
    python -m figures.make_aggregates --sources mimic
"""

from __future__ import annotations

import os

os.environ.setdefault("POLARS_MAX_THREADS", "8")

import argparse  # noqa: E402
from datetime import timedelta  # noqa: E402

import pricu  # noqa: E402  (before polars, so that pricu caps the thread pool)
import polars as pl  # noqa: E402

from figures import safe_hist, settings  # noqa: E402

STATS = {"max": pl.Expr.max, "median": pl.Expr.median}


def check_units(cfg: dict) -> None:
    """The config's unit of each concept must be the concept dictionary's."""
    cdict = pricu.load_concept_dict()
    for name, ccfg in cfg["concepts"].items():
        unit = cdict[name].unit
        units = unit if isinstance(unit, list) else [unit]
        if unit is not None and ccfg["unit"] not in units:
            raise ValueError(f"{name}: config unit {ccfg['unit']!r}, dictionary {unit!r}")


def per_stay_values(source: str, cfg: dict) -> tuple[int, int, dict]:
    """Return (number of ICU stays, number of adult stays, {concept: values})."""
    env = pricu.attach_src(source, data_dir=settings.data_dir(source))
    concepts = list(cfg["concepts"])
    window = timedelta(hours=cfg["window_hours"])
    dyn, sta = pricu.extract_ts(concepts, env, id_type="icustay", max_len=window,
                                clip=True, static=["age"])
    stay = sta.id_vars[0]
    missing = [c for c in concepts if c not in dyn.columns]
    if missing:
        raise ValueError(f"{source}: concepts not loaded: {missing}")

    adults = sta.df.filter(pl.col("age") >= cfg["adult_age"]).select(stay)
    # The grid starts at ICU admission; max_len includes the step at 24 h, drop it.
    first = (dyn.df.join(adults, on=stay, how="semi")
             .filter(pl.col("time") < pl.col("time").min().over(stay) + window))
    values = {}
    for c in concepts:
        stat = STATS[cfg["concepts"][c]["stat"]]
        per_stay = first.group_by(stay).agg(stat(pl.col(c)))
        values[c] = per_stay.get_column(c).drop_nulls().to_numpy()
    # sta only has stays with an age; the grid has every stay.
    return dyn.df.get_column(stay).n_unique(), adults.height, values


def write_source(source: str, cfg: dict) -> None:
    n_stays, n_adults, values = per_stay_values(source, cfg)
    k, r = cfg["min_cell"], cfg["round_to"]
    out = settings.AGGREGATES / settings.source_set(cfg, source)

    hist_rows = []
    counts = {"source": source,
              "n_icu_stays": safe_hist.safe_total(n_stays, k, r),
              "n_adult_stays": safe_hist.safe_total(n_adults, k, r)}
    for c, ccfg in cfg["concepts"].items():
        rows = safe_hist.safe_hist(values[c], settings.edges(ccfg), k, r)
        hist_rows += [{"concept": c, **row} for row in rows]
        counts[f"n_with_{c}"] = safe_hist.safe_total(len(values[c]), k, r)
    del values

    safe_hist.write_csv(out / f"{source}_hist.csv", hist_rows, k, r)
    safe_hist.write_csv(out / f"{source}_counts.csv", [counts], k, r)
    print(f"{source}: wrote {out.relative_to(settings.ROOT)}/{source}_{{hist,counts}}.csv")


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
