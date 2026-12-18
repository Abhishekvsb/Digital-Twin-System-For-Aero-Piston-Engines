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
