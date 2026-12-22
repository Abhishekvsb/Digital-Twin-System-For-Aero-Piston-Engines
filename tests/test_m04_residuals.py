"""M4: physics twin residuals."""
import generator_v2 as g
from residuals import PhysicsTwin, RegressionBaseline, ResidualMonitor, plant

_TWIN = PhysicsTwin()


def _flight(fault="none", seed=1, mismatch=False):
    plant(mismatch)
    df = g.generate(fault, onset=0.3, severity=1.0, dt=10.0, seed=seed)
    g._MODEL.clear()
    return df


def test_twin_matches_a_healthy_engine_of_the_same_model():
    df = _flight()
    r = (df[["fuel_flow_lph", "egt_c", "cht_c", "oil_temp_c"]] - _TWIN.predict(df)[
        ["fuel_flow_lph", "egt_c", "cht_c", "oil_temp_c"]])
    cruise = r[df["phase"] == "cruise"].mean().abs()
    assert cruise["fuel_flow_lph"] < 0.5 and cruise["egt_c"] < 5
    assert cruise["cht_c"] < 2 and cruise["oil_temp_c"] < 2


def test_residuals_point_at_the_faulty_system():
    for fault, sensor, sign in [("oil_leak", "oil_press_bar", -1), ("injector_clog", "fuel_flow_lph", -1),
                                ("cooling_fault", "cht_c", 1), ("sensor_drift", "egt_c", 1)]:
        df = _flight(fault)
        r = (df[sensor] - _TWIN.predict(df)[sensor]).tail(30).mean()
        h = _flight()
        r0 = (h[sensor] - _TWIN.predict(h)[sensor]).tail(30).mean()
        assert sign * (r - r0) > 0, fault


def test_monitor_quiet_on_training_flights_and_alarms_on_oil_leak():
    healthy = [_flight(seed=s, mismatch=True) for s in range(3)]
    mon = ResidualMonitor(_TWIN).fit(healthy)
    assert not mon.alarms(healthy[0]).any().any()
    bad = _flight("oil_leak", seed=9, mismatch=True)
    al = mon.alarms(bad)
    assert al["oil_press_bar"].any()
    assert not al.loc[bad["fault_severity"] == 0].any().any()


def test_regression_baseline_fits():
    healthy = [_flight(seed=s) for s in range(3)]
    mon = ResidualMonitor(RegressionBaseline().fit(healthy)).fit(healthy)
    assert set(mon.limit.index) == set(mon.std.index)
