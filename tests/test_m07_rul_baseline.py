"""M7: trend-extrapolation RUL baseline."""
import numpy as np

import degradation_dataset as dd
from rul_baseline import CAP_H, at_checkpoints, crossing, predict_engine


def test_linear_trend_crossing_is_exact():
    x = np.arange(0, 500, 10.0)
    y = 1 - 0.0004 * x                       # reaches 0.75 at 625 h
    assert abs(crossing(x, y, 0.75, False, "linear-all") - (625 - x[-1])) < 1e-6
    assert abs(crossing(x, 1 + 0.001 * x, 1.6, True, "linear-recent") - (600 - x[-1])) < 1e-6


def test_no_wear_gives_the_cap_and_past_limit_gives_zero():
    x = np.arange(0, 300, 10.0)
    assert crossing(x, np.ones_like(x) + 1e-4 * np.sin(x), 0.75, False, "linear-all") == CAP_H
    assert crossing(x, 0.7 - 0.0001 * x, 0.75, False, "linear-all") == 0.0


def test_predictions_improve_with_life_on_a_small_fleet():
    flights, _ = dd.build(15, seed=4)
    choice = {"turbo": "quadratic", "injector": "linear-all", "cooling": "linear-all",
              "oil_pump": "quadratic", "bearing": "quadratic"}
    import pandas as pd
    pred = pd.concat([predict_engine(d, choice) for _, d in flights.groupby("engine")])
    c = at_checkpoints(pred)
    early = c[c["checkpoint"] == 0.25]["abs_err"].mean()
    late = c[c["checkpoint"] == 0.90]["abs_err"].mean()
    assert late < early
