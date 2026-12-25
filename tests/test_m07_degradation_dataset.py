"""M7: run-to-failure degradation dataset."""
import numpy as np

import degradation_dataset as dd


def test_each_engine_runs_until_one_part_crosses_its_limit():
    flights, engines = dd.build(12, seed=3)
    for e, d in flights.groupby("engine"):
        part = d["failed_part"].iloc[0]
        assert part in dd.PARTS
        col = f"{dd.FACTOR[part]}_true"
        last, before = d[col].iloc[-1], d[col].iloc[:-1]
        if part in dd.RISING:
            assert last >= dd.LIMIT[part] and (before < dd.LIMIT[part]).all()
        else:
            assert last <= dd.LIMIT[part] and (before > dd.LIMIT[part]).all()
        assert d["rul_hours"].iloc[-1] == 0 and (np.diff(d["rul_hours"]) < 0).all()
    assert set(engines["split"]) == {"train", "test"}


def test_reproducible_and_estimates_are_noisy_truth():
    a, _ = dd.build(5, seed=1)
    b, _ = dd.build(5, seed=1)
    assert a.equals(b)
    err = a["h_turbo_est"] - a["h_turbo_true"]
    assert 0.003 < err.std() < 0.03


def test_wear_shapes_start_healthy_and_reach_the_limit_at_life():
    rng = np.random.default_rng(0)
    p = dd.engine_params(rng)
    for part in dd.PARTS:
        assert abs(dd.shape(part, 0.0, p) - 1.0) < 1e-12
        assert abs(dd.shape(part, p[part]["life"], p) - dd.LIMIT[part]) < 1e-9
