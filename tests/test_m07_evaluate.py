"""M7: prognostics metrics."""
import numpy as np
import pandas as pd

from evaluate_rul import hybrid, metrics, prognostic_horizon


def _engine(e, life=1000.0, bias=0.0, n=50):
    h = np.linspace(100, life - 1, n)
    true = life - h
    return pd.DataFrame({"engine": e, "hours": h, "true_rul": true, "life_frac": h / life,
                         "pred": true * (1 + bias)})


def test_perfect_predictor_scores_perfectly():
    P = pd.concat([_engine(1), _engine(2, life=1500)], ignore_index=True)
    m, ph = metrics(P, "pred")
    assert m["RMSE (h)"] == 0 and m["NFR-05 within ±10 %"] == 1 and m["alpha-lambda 25%"] == 1
    assert np.allclose(ph, [900, 1400])        # inside from the first prediction


def test_prognostic_horizon_starts_when_predictions_settle():
    d = _engine(1)
    d.loc[d["true_rul"] > 400, "pred"] += 300   # bad until 400 h before failure
    ph = prognostic_horizon(d, "pred")
    assert 350 < ph <= 400


def test_optimistic_bias_counts_as_late_and_hybrid_switches():
    m, _ = metrics(_engine(1, bias=0.3), "pred")
    assert m["late predictions"] == 1 and m["alpha-lambda 50%"] == 0
    assert list(hybrid(np.array([500., 500.]), np.array([50., 300.]), 100)) == [50., 500.]
