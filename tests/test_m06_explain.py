"""M6: per-alarm explanation (occlusion attribution)."""
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from explain import Explainer, groups


class _Mon:
    std = pd.Series(1.0, index=["rpm", "map_inhg", "boost_bar", "fuel_flow_lph", "egt_c", "cht_c",
                                "oil_temp_c", "oil_press_bar", "vib_rms_g"])
    limit = std * 3


def _data(n=400, seed=0):
    rng = np.random.default_rng(seed)
    cols = [f"r_{s}_{k}" for s in _Mon.std.index for k in ("mean", "std", "slope")] + ["spikes"]
    X = pd.DataFrame(rng.normal(0, 1, (n, len(cols))), columns=cols)
    y = np.array(["none"] * n, dtype=object)
    oil = rng.random(n) < 0.5
    X.loc[oil, "r_oil_press_bar_mean"] -= 6         # the oil fault only moves oil pressure
    y[oil] = "oil_leak"
    return X, y, cols


def test_groups_collect_each_sensors_features():
    _, _, cols = _data(10)
    g = groups(cols)
    assert g["oil_press_bar"] == ["r_oil_press_bar_mean", "r_oil_press_bar_std", "r_oil_press_bar_slope"]
    assert g["spikes"] == ["spikes"]


def test_top_contributor_is_the_sensor_that_carries_the_fault():
    X, y, cols = _data()
    rf = RandomForestClassifier(n_estimators=50, random_state=0).fit(X[cols], y)
    ex = Explainer(rf, cols, X[y == "none"], _Mon())
    faulty = X[y == "oil_leak"].head(20)
    idx = np.full(len(faulty), list(rf.classes_).index("oil_leak"))
    contrib, base = ex.contributions(faulty, idx)
    assert (contrib.idxmax(axis=1) == "oil_press_bar").all()
    assert (base > 0.5).all()
    text = ex.alert_text(faulty.iloc[0], "oil_leak", 0.9, contrib.iloc[0], 3725)
    assert text.startswith("ALERT t+01:02 | oil_leak") and "oil pressure" in text and "below expected" in text
