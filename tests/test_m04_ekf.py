"""M4: thermal Extended Kalman Filter."""
import numpy as np

from ekf import ThermalEKF, flight_pair, open_loop


def _rms(a):
    return float(np.sqrt(np.nanmean(np.square(a))))


def test_ekf_beats_raw_sensor_and_open_loop_with_model_error():
    meas, true = flight_pair(seed=0, dt=2.0)         # the filter is meant to run at 1 Hz or faster
    est = ThermalEKF(2.0).run(meas)
    ol = open_loop(meas, 2.0)
    late = meas["time_s"] > 600
    e = _rms((est["cht_est"] - true["cht_c"])[late])
    assert e < _rms((meas["cht_c"] - true["cht_c"])[late])
    assert e < _rms((ol["cht_ol"] - true["cht_c"])[late])


def test_missing_readings_are_bridged_by_the_model():
    meas, true = flight_pair(seed=1, dt=5.0)
    m = meas.copy()
    lost = (m["phase"] == "cruise") & (m["time_s"] > m["time_s"].iloc[-1] * 0.5)
    m.loc[lost, "oil_temp_c"] = np.nan
    est = ThermalEKF(5.0).run(m)
    assert not est["oil_est"].isna().any()
    assert _rms((est["oil_est"] - true["oil_temp_c"])[lost]) < 1.0


def test_stuck_sensor_is_flagged():
    meas, _ = flight_pair(seed=2, dt=5.0)
    m = meas.copy()
    k = m.index[m["phase"] == "climb"][0] + 24        # 2 min into the climb
    m.loc[k:, "cht_c"] = m.loc[k, "cht_c"]
    est = ThermalEKF(5.0).run(m)
    assert est["cht_suspect"].any()
    assert not est.loc[:k, "cht_suspect"].any()


def test_hidden_heat_grows_with_radiator_fault():
    h, _ = flight_pair(seed=3, dt=5.0)
    f, _ = flight_pair("cooling_fault", seed=3, dt=5.0, onset=0.3)
    qh = ThermalEKF(5.0).run(h)["q_cyl_w"].iloc[-200:].mean()
    qf = ThermalEKF(5.0).run(f)["q_cyl_w"].iloc[-200:].mean()
    assert qf > qh + 5000
