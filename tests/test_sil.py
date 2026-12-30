"""24 h software-in-the-loop test: mission builder and memory probe."""
import sil_24h as sil


def test_long_mission_lasts_the_requested_hours():
    m = sil.long_mission(24, seed=1)
    minutes = sum(p[1] for p in m["phases"])
    assert abs(minutes - 24 * 60) < 1e-6
    assert [p[0] for p in m["phases"]] == ["warmup", "takeoff", "climb", "cruise", "descent", "landing"]


def test_designs_and_memory_probe():
    assert set(sil.DESIGNS) == {"first design", "event-driven"}
    assert sil.DESIGNS["event-driven"][2] < sil.DESIGNS["first design"][2]
    assert sil.rss_mb() > 10
