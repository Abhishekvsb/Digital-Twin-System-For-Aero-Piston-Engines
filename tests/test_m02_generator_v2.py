"""Generator v2: physics-driven synthetic flights (M2 using M3)."""
import numpy as np

import generator_v2 as g


def test_same_seed_same_flight_and_truth_columns():
    a = g.generate(dt=10.0, seed=3)
    b = g.generate(dt=10.0, seed=3)
    assert a.equals(b)
    for c in g.HEALTH_COLS + ["fault", "fault_severity", "isa_dev_c", "ias_ms"]:
        assert c in a.columns
    assert (a[g.HEALTH_COLS] == 1.0).all().all()


def test_missions_vary_between_seeds():
    alts = {round(g.generate(dt=20.0, seed=s)["altitude_m"].max()) for s in range(4)}
    assert len(alts) == 4
    for s in range(4):
        alt = g.generate(dt=20.0, seed=s)["altitude_m"].max()
        assert 3000 <= alt <= 6000


def test_health_factor_drifts_from_onset():
    df = g.generate("turbo_degradation", onset=0.5, severity=1.0, dt=10.0, seed=1)
    n = len(df)
    assert df["h_turbo"].iloc[: n // 2 - 1].eq(1.0).all()
    assert abs(df["h_turbo"].iloc[-1] - 0.75) < 1e-9


def _cruise_end(df):
    return df[df["phase"] == "cruise"].tail(30).mean(numeric_only=True)


def test_injector_clog_lowers_fuel_and_power_together():
    h = _cruise_end(g.generate(dt=10.0, seed=2))
    f = _cruise_end(g.generate("injector_clog", onset=0.3, dt=10.0, seed=2))
    assert f["fuel_flow_lph"] < h["fuel_flow_lph"] - 2
    assert f["power_kw"] < h["power_kw"] - 5


def test_bearing_wear_heats_the_oil_and_oil_leak_drops_pressure():
    h = _cruise_end(g.generate(dt=10.0, seed=2))
    b = _cruise_end(g.generate("bearing_wear", onset=0.3, dt=10.0, seed=2))
    o = _cruise_end(g.generate("oil_leak", onset=0.3, dt=10.0, seed=2))
    assert b["oil_temp_c"] > h["oil_temp_c"] + 0.5
    assert b["vib_rms_g"] > h["vib_rms_g"] + 0.8
    assert o["oil_press_bar"] < h["oil_press_bar"] - 1.5


def test_sensor_drift_leaves_engine_unchanged():
    h = _cruise_end(g.generate(dt=10.0, seed=2))
    s = _cruise_end(g.generate("sensor_drift", onset=0.3, dt=10.0, seed=2))
    assert s["egt_c"] > h["egt_c"] + 60
    assert abs(s["power_kw"] - h["power_kw"]) < 0.5
    assert np.isclose(s["h_turbo"], 1.0)


def test_two_faults_at_once_are_labelled_and_both_act():
    df = g.generate([("turbo_degradation", 0.3, 1.0), ("oil_leak", 0.5, 1.0)], dt=10.0, seed=2)
    assert "turbo_degradation+oil_leak" in set(df["fault"])
    assert abs(df["h_turbo"].iloc[-1] - 0.75) < 1e-9
    assert abs(df["h_oil_pump"].iloc[-1] - 0.35) < 1e-9


def test_dataset_v2_sensor_faults_touch_one_signal_only():
    import dataset_v2 as d
    base = g.generate(dt=10.0, seed=4)
    rng = np.random.default_rng(0)
    for kind, col in [("cht_stuck", "cht_c"), ("map_bias", "map_inhg"), ("rpm_noise", "rpm"),
                      ("oilp_dropout", "oil_press_bar")]:
        bad, ramp = d.apply_sensor_fault(base, kind, 0.3, 1.0, rng)
        others = [c for c in g.NOISE if c != col]
        assert bad[others].equals(base[others])
        assert not bad[col].equals(base[col])
        assert ramp[-1] == 1.0


def test_dataset_v2_scenarios_are_reproducible():
    import dataset_v2 as d
    a, ra = d.make_flight((5, 100, 20.0))
    b, rb = d.make_flight((5, 100, 20.0))
    assert ra == rb and a.equals(b)
    assert {"flight_id", "sensor_fault"} <= set(a.columns)
