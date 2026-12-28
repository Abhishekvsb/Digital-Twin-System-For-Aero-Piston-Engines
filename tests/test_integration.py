"""Integration: data path aircraft -> ground and the health-factor alarm."""
import numpy as np
import pandas as pd

import pipeline as pl


def _flight(minutes=6):
    import generator_v2 as g
    df = g.generate("none", dt=1.0, seed=3)
    return df[df["time_s"] < minutes * 60].reset_index(drop=True)


def test_can_bus_and_encrypted_link_keep_the_data():
    fl = _flight()
    buf, acq, _ = pl.m1_acquire(fl, seed=1)
    gcs, link = pl.m9_downlink(buf, seed=1)
    assert link["rejected"] == 0 and link["kbps"] < 20
    assert len(gcs) == len(buf)
    ok = buf["all_valid"].to_numpy() == 1
    assert np.allclose(gcs["egt_c"].to_numpy()[ok], buf["egt_c"].to_numpy()[ok], atol=0.06)
    d5, d2, store = pl.m2_store_and_prepare(gcs, fl)
    assert np.allclose(np.diff(d5["time_s"]), 5.0) and np.allclose(np.diff(d2["time_s"]), 2.0)
    assert (d5["fault"] == "unknown").all() and set(pl.AIR_DATA) <= set(d5.columns)


def test_health_factor_alarm():
    t = np.arange(0, 7200, 60.0)
    h = pd.DataFrame({"time_s": t, **{f: np.ones_like(t) for f in pl.FACTOR_FAULT}})
    assert pl.m4_health_alarm(h) is None
    h.loc[h["time_s"] < 600, "h_cooling"] = 0.5          # warm-up transient is ignored
    assert pl.m4_health_alarm(h) is None
    h.loc[h["time_s"] >= 3600, "h_oil_pump"] = 0.85
    t_alarm, fault = pl.m4_health_alarm(h)
    assert fault == "oil_leak" and t_alarm == 3600 + 120
