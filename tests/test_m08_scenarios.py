"""M8: scenario study."""
import mission_reliability as mr
from scenario_study import rates, run, summary


def test_rates_scale_and_restore():
    before = (mr.RANDOM_RATE, mr.FAULT_RATE["oil_leak"])
    with rates(2.0):
        assert mr.RANDOM_RATE == 2 * before[0] and mr.FAULT_RATE["oil_leak"] == 2 * before[1]
    assert (mr.RANDOM_RATE, mr.FAULT_RATE["oil_leak"]) == before


def test_twin_beats_ignoring_it_and_oracle_bounds_it():
    df, full = run(n=150, seed=3)
    s = summary(df, full)
    lost = s.iloc[:, 0]
    assert lost["twin decision"] < lost["always continue"]
    assert lost["oracle"] <= lost["twin decision"] + 1.0
    assert s.loc["always continue", "missions aborted"] == 0
