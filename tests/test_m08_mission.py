"""M8: mission success probability."""
import numpy as np

from mission_reliability import (EngineState, Fault, Leg, equivalent_hours, lognormal_from_band,
                                 mission_success, survival_closed_form)


def test_lognormal_band_round_trip():
    from scipy.stats import norm
    mu, s = lognormal_from_band(50, 100, 200)
    assert np.isclose(np.exp(mu), 100)
    assert np.isclose(np.exp(mu - s * norm.ppf(0.9)), 50, rtol=0.05)


def test_power_raises_wear():
    assert equivalent_hours([Leg(10, 0.75)])[-1] == 10
    assert equivalent_hours([Leg(10, 1.0)])[-1] > 20 and equivalent_hours([Leg(10, 0.5)])[-1] < 4


def test_monte_carlo_matches_closed_form_and_ordering():
    legs = [Leg(2, 1.0), Leg(10, 0.6), Leg(2, 0.75)]
    healthy = EngineState(500, 800, 1200)
    worn = EngineState(5, 10, 18)
    leak = EngineState(500, 800, 1200, faults=[Fault("oil_leak", 0.9, 0.6)])
    for st in (healthy, worn, leak):
        r = mission_success(st, legs, n=40000, seed=3)
        assert abs(r["p_mc"] - r["p_exact"]) < 0.01
    p = {k: survival_closed_form(v, legs) for k, v in {"h": healthy, "w": worn, "l": leak}.items()}
    assert p["h"] > 0.99 and p["w"] < p["h"] and p["l"] < p["h"]


def test_spark_plug_only_removes_redundancy_and_sensor_fault_is_harmless():
    legs = [Leg(20, 0.6)]
    base = survival_closed_form(EngineState(500, 800, 1200), legs)
    plug = survival_closed_form(EngineState(500, 800, 1200, faults=[Fault("spark_plug", 1.0)]), legs)
    sens = survival_closed_form(EngineState(500, 800, 1200, faults=[Fault("sensor", 1.0)]), legs)
    assert 0.98 < plug / base < 1.0 and sens == base
