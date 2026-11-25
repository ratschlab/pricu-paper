"""Per-stay logic of make_aggregates and the plot geometry, on synthetic tables (no data)."""

import math
from datetime import timedelta

import numpy as np
import polars as pl
import pricu

from figures import make_aggregates, settings
from figures.plot_distributions import bars, curve

H = timedelta(hours=1)


def test_per_stay_values(monkeypatch):
    # stay 1: adult, 25 grid steps 0..24 h; stay 2: child; stay 3: no age; stay 4: adult, no crea
    times = [i * H for i in range(25)]
    dyn = pl.DataFrame({
        "id": [1] * 25 + [2, 3, 4],
        "time": times + [0 * H, 0 * H, 0 * H],
        "sofa": [1] * 23 + [5, 9] + [3, 3, 2],
        "hr": [60.0] * 12 + [100.0] * 12 + [300.0] + [80.0, 80.0, 70.0],
        "crea": [1.0] * 23 + [2.0, 7.0] + [1.0, 1.0, None],
    })
    sta = pl.DataFrame({"id": [1, 2, 4], "age": [40.0, 10.0, 18.0]})
    monkeypatch.setattr(pricu, "attach_src", lambda *a, **k: None)
    monkeypatch.setattr(pricu, "extract_ts", lambda *a, **k: (
        pricu.TsTable(dyn, id_vars=["id"], index_var="time", interval=H),
        pricu.IdTable(sta, id_vars=["id"])))
    n_adults, values = make_aggregates.per_stay_values("mimic_demo", settings.load())
    assert n_adults == 2
    assert sorted(values["sofa"]) == [2, 5]          # step 24 h (value 9) is outside
    assert sorted(values["hr"]) == [70.0, 80.0]      # median of 12 x 60 and 12 x 100
    assert values["crea"].tolist() == [2.0]          # stay 4 has no crea


def test_bars_and_curve():
    rows = [{"bin_lo": "-inf", "bin_hi": "40", "share": "0.2"},
            {"bin_lo": "40", "bin_hi": "60", "share": "0.5"},
            {"bin_lo": "60", "bin_hi": "inf", "share": "0.3"}]
    edges, heights = bars(rows, per=5)
    assert edges == [20, 40, 60, 80]
    assert np.allclose(heights, [0.05, 0.125, 0.075])  # share per 5 units
    x, y = curve([{"x": "1", "share_per_bin": "0.1"}, {"x": "2", "share_per_bin": ""}])
    assert x == [1, 2] and y[0] == 0.1 and math.isnan(y[1])
