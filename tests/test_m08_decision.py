"""M8: decision support."""
import mission_reliability as mr
from decision import EngineCheck, Health, PlanLeg, evaluate, isr_from, options

CHECK = EngineCheck()
BAND = (700, 950, 1250)


def test_healthy_engine_meets_power_and_stays_cool():
    c = CHECK.leg(PlanLeg(1, 0.75, 4500, "transit"), Health())
    assert c["shortfall_kw"] == 0 and not c["over_limit"]
    weak = CHECK.leg(PlanLeg(1, 0.75, 4500, "transit"), Health(h_turbo=0.75))
    assert weak["shortfall_kw"] > 0
    hot = CHECK.leg(PlanLeg(1, 0.75, 4500, "transit"), Health(h_cooling=0.45))
    assert hot["cht_c"] > c["cht_c"] and hot["over_limit"]


def test_options_cut_power_and_return_has_no_loiter():
    opts = options(isr_from(), 2.0)
    assert set(opts) == {"continue", "reduce power", "return to base", "return, low power"}
    assert max(lg.power for lg in opts["reduce power"]) <= 0.55
    assert sum(lg.value for lg in opts["return to base"]) == 0


def test_recommendations_follow_the_risk():
    rem = isr_from()
    assert evaluate(mr.EngineState(*BAND), Health(), rem, 2.0, CHECK)[1] == "continue"
    st = mr.EngineState(*BAND, faults=[mr.Fault("cooling_fault", 0.9, 0.55)])
    assert evaluate(st, Health(h_cooling=0.45), rem, 2.0, CHECK)[1].startswith("return")
    st = mr.EngineState(*BAND, faults=[mr.Fault("turbo_degradation", 0.9, 0.25)])
    assert evaluate(st, Health(h_turbo=0.75), rem, 2.0, CHECK)[1] == "reduce power"
