"""M4: online health-parameter estimation."""
import generator_v2 as g
from health_estimation import HealthEstimator, _flights

_EST = HealthEstimator()


def _end(fault):
    e = _EST.run(_flights(fault, 7, 2.0, mismatch=False), relative=False)
    return e[e["phase"] == "cruise"].iloc[-1]


def test_healthy_engine_reads_close_to_one():
    end = _end("none")
    for f in ("h_turbo", "h_injector", "h_cooling", "h_oil_pump"):
        assert abs(end[f] - 1) < 0.03, f


def test_each_fault_moves_its_own_factor():
    for fault, factor, true_end in [("turbo_degradation", "h_turbo", 0.78), ("injector_clog", "h_injector", 0.82),
                                    ("cooling_fault", "h_cooling", 0.52), ("oil_leak", "h_oil_pump", 0.43),
                                    ("bearing_wear", "h_friction", 1.53)]:
        end = _end(fault)
        assert abs(end[factor] - true_end) < 0.06, (fault, end[factor])


def test_oil_leak_leaves_other_factors_alone():
    end = _end("oil_leak")
    for f in ("h_turbo", "h_injector", "h_cooling"):
        assert abs(end[f] - 1) < 0.03, f
    assert set(g.HEALTH_COLS) >= {"h_turbo", "h_friction"}
