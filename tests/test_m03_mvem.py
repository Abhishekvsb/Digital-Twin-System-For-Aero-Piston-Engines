"""M3: mean-value engine model physics and calibration."""
import json
import os
from dataclasses import replace

import pytest

from mvem import EngineParams, isa, operating_point

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.join(HERE, "..", "m03_physics_model", "calibration.json")


@pytest.fixture(scope="module")
def params():
    with open(CAL) as fh:
        return EngineParams(**json.load(fh))


def test_isa_sea_level_and_5000_m():
    p0, t0 = isa(0)
    assert p0 == pytest.approx(101325) and t0 == pytest.approx(288.15)
    p5, t5 = isa(5000)
    assert p5 == pytest.approx(54020, rel=0.01) and t5 == pytest.approx(255.65)


@pytest.mark.parametrize("rpm, map_inhg, key, published", [
    (5800, 39.9, "power_kw", 84.5),
    (4900, 39.9, "torque_nm", 144.0),
    (5500, 35.4, "power_kw", 73.5),
])
def test_calibrated_model_matches_published_data(params, rpm, map_inhg, key, published):
    assert operating_point(rpm, map_inhg, p=params)[key] == pytest.approx(published, rel=0.02)


def test_more_boost_gives_more_power(params):
    low = operating_point(5000, 30, p=params)["power_kw"]
    high = operating_point(5000, 38, p=params)["power_kw"]
    assert high > low


def test_turbo_limits_map_above_critical_altitude(params):
    sea = operating_point(5500, 35.4, 0, p=params)
    high = operating_point(5500, 35.4, 8000, p=params)
    assert not sea["map_limited"] and high["map_limited"]
    assert high["map_inhg"] < 35.4 and high["power_kw"] < sea["power_kw"]


def test_worn_turbo_loses_power_at_altitude(params):
    healthy = operating_point(5500, 35.4, 6000, p=params)
    worn = operating_point(5500, 35.4, 6000, p=replace(params, h_turbo=0.8))
    assert worn["power_kw"] < healthy["power_kw"]


def test_clogged_injector_runs_lean_and_hot(params):
    healthy = operating_point(5000, 32, p=params)
    clogged = operating_point(5000, 32, p=replace(params, h_injector=0.85))
    assert clogged["fuel_flow_kgh"] < healthy["fuel_flow_kgh"]
    assert clogged["lambda"] > healthy["lambda"]


def test_dynamics_settle_to_steady_state_and_turbo_lag_slows_boost():
    from dynamics import EngineDynamics, settle_time, step
    eng = EngineDynamics()
    thr = step(0.0, 1.0, seconds=15)
    lag, nolag = eng.simulate(thr), eng.simulate(thr, turbo_lag=False)
    assert lag["map_inhg"][-1] == pytest.approx(39.9, abs=0.05)
    assert lag["rpm"][-1] == pytest.approx(eng.steady_rpm(39.9), abs=5)
    t = lag["t"] - 2.0
    m = t >= 0
    assert settle_time(t[m], lag["map_inhg"][m]) > 3 * settle_time(t[m], nolag["map_inhg"][m])


def test_thermal_model_calibration_and_fault_effects():
    from dynamics import EngineDynamics
    from thermal import ThermalParams, calibrate, oil_pressure
    eng = EngineDynamics()
    tp = calibrate(eng, ThermalParams())
    assert tp.ua_cool0 > 0 and tp.ua_oil0 > 0
    assert oil_pressure(5500, 100.0, tp) == pytest.approx(3.6)
    assert oil_pressure(5500, 120.0, tp) < 3.6 < oil_pressure(5500, 80.0, tp)
    tp.h_oil_pump = 0.5
    assert oil_pressure(5500, 100.0, tp) == pytest.approx(1.8)


def test_altitude_model_turbo_limit_and_back_pressure():
    import json
    from altitude import EngineParams as EP, TurboParams, operating_point_alt
    cal = json.load(open(os.path.join(HERE, "..", "m03_physics_model", "calibration_altitude.json")))
    p, tp = EP(**cal["engine"]), TurboParams(**cal["turbo"])
    sea = operating_point_alt(5500, 35.4, 0, p, tp)
    assert sea["power_kw"] == pytest.approx(73.5, rel=0.02) and not sea["map_limited"]
    assert operating_point_alt(5500, 35.4, 4500, p, tp)["map_inhg"] == pytest.approx(35.4, abs=0.3)
    high = operating_point_alt(5500, 35.4, 6000, p, tp)
    assert high["map_limited"] and high["map_inhg"] < 34
    assert high["back_pressure_ratio"] > sea["back_pressure_ratio"]
