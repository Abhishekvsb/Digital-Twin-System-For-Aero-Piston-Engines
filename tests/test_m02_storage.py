"""M2 storage (SQLite) and flight replay."""
import numpy as np
import pandas as pd

from storage import SIGNALS, FlightReplayer, FlightStore


def _flight(n=50, dt=0.1):
    t = np.arange(n) * dt
    df = pd.DataFrame({"time_s": t, "phase": ["cruise"] * n})
    for i, s in enumerate(SIGNALS):
        df[s] = i + t
    return df


def test_write_and_read_back_in_order():
    st = FlightStore()
    fid = st.create_flight("t", {"seed": 1})
    df = _flight()
    st.append(fid, df.iloc[25:])          # out of order on purpose
    st.append(fid, df.iloc[:25])
    back = st.query(fid)
    assert len(back) == 50
    assert np.allclose(back["time_s"], df["time_s"])
    assert np.allclose(back["rpm"], df["rpm"])
    assert (back["phase"] == "cruise").all()
    assert st.flights().loc[0, "meta"] == {"seed": 1}


def test_resent_batch_does_not_duplicate():
    st = FlightStore()
    fid = st.create_flight("t")
    df = _flight()
    st.append(fid, df)
    st.append(fid, df.iloc[10:20])
    assert len(st.query(fid)) == 50


def test_time_window_downsample_and_events():
    st = FlightStore()
    fid = st.create_flight("t")
    st.append(fid, _flight(100))          # 0..9.9 s
    w = st.query(fid, 2.0, 3.0, signals=["egt_c"])
    assert w["time_s"].min() == 2.0 and w["time_s"].max() == 3.0 and list(w.columns) == ["time_s", "phase", "egt_c"]
    ds = st.downsample(fid, 1.0, signals=["rpm"])
    assert len(ds) == 10 and (ds["rpm_max"] >= ds["rpm"]).all()
    st.add_event(fid, 4.2, "alarm", "EGT high")
    ev = st.events(fid)
    assert ev.loc[0, "kind"] == "alarm" and ev.loc[0, "time_s"] == 4.2


def test_replay_paces_with_fake_clock():
    st = FlightStore()
    fid = st.create_flight("t")
    st.append(fid, _flight(30, dt=1.0))   # 30 s of flight
    clock = {"t": 0.0}
    slept = []

    def sleep(s):
        slept.append(s)
        clock["t"] += s

    rows = list(FlightReplayer(st, fid, speed=10, start_s=5, chunk=7,
                               clock=lambda: clock["t"], sleep=sleep))
    assert rows[0]["time_s"] == 5.0 and rows[-1]["time_s"] == 29.0 and len(rows) == 25
    assert abs(clock["t"] - 2.4) < 1e-9       # 24 s of flight at 10x
    assert abs(sum(slept) - 2.4) < 1e-9


def test_replay_as_fast_as_possible_never_sleeps():
    st = FlightStore()
    fid = st.create_flight("t")
    st.append(fid, _flight(20))
    rows = list(FlightReplayer(st, fid, speed=None, sleep=lambda s: (_ for _ in ()).throw(AssertionError)))
    assert len(rows) == 20
