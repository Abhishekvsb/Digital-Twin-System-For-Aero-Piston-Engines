"""Re-evaluation helpers on dataset v2 (labels, twin adapter, mixed-fault scoring)."""
import numpy as np
import pandas as pd

import generator_v2 as g
from evaluate_v2 import TwinExpected, label_column, score_m6, windows_kind


def test_labels_combine_engine_and_sensor_faults():
    df = pd.DataFrame({"fault": ["none", "oil_leak", "none", "a+b"],
                       "sensor_fault": ["none", "none", "cht_stuck", "map_bias"]})
    assert list(label_column(df)) == ["none", "oil_leak", "sensor:cht_stuck", "a+b+sensor:map_bias"]
    assert [windows_kind(x) for x in ["none", "oil_leak", "sensor:cht_stuck", "a+b"]] == \
        ["healthy", "single", "sensor", "mixed"]


def test_twin_adapter_gives_named_residual_columns():
    healthy = [g.generate(dt=20.0, seed=s) for s in (1, 2)]
    r = TwinExpected(healthy).residuals(healthy[0])
    assert list(r.columns) == [f"r_{c}" for c in ["rpm", "map_inhg", "boost_bar", "fuel_flow_lph", "egt_c",
                                                   "cht_c", "oil_temp_c", "oil_press_bar", "vib_rms_g"]]
    assert abs(r["r_egt_c"].mean()) < 0.5


def test_mixed_scoring_counts_one_and_both():
    f = pd.DataFrame({"fault": ["a+b", "a+b", "c"], "kind": ["mixed", "mixed", "single"]})
    classes = np.array(["a", "b", "c", "none"])
    proba = np.array([[0.6, 0.3, 0.1, 0.0],     # a then b: one and both
                      [0.1, 0.0, 0.5, 0.4],     # c then none: neither
                      [0.0, 0.1, 0.8, 0.1]])    # c: right
    out, _ = score_m6(f, classes, proba)
    assert out["mixed_one"] == 0.5 and out["mixed_both"] == 0.5 and out["single"] == 1.0
