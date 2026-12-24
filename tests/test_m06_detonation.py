"""F7 detonation: knock sensor simulation and knock-window detector."""
import numpy as np
from scipy import signal

import detonation as d


def test_knock_rings_near_the_chamber_resonance():
    assert 6500 < d.F_KNOCK < 7500
    _, xh, *_ = d.simulate(1.0, 5500, seed=1)
    _, xk, *_ = d.simulate(1.0, 5500, 0.5, 8.0, seed=1)
    f, ph = signal.welch(xh, d.FS, nperseg=2048)
    _, pk = signal.welch(xk, d.FS, nperseg=2048)
    band = (f > 6000) & (f < 8000)
    low = f < 3000
    assert pk[band].sum() > 5 * ph[band].sum()          # knock adds power in the band ...
    assert pk[low].sum() < 1.5 * ph[low].sum()          # ... not at the firing harmonics


def test_detector_quiet_when_healthy_and_alarms_on_moderate_knock():
    det = d.KnockDetector()
    _, xh, fh, ch, _ = d.simulate(4.0, 5000, seed=2)
    det.learn(xh, fh, ch, 5000)
    _, x0, f0, c0, _ = d.simulate(4.0, 5000, seed=3)
    _, flag0 = det.detect(x0, f0, c0, 5000)
    assert (d.per_second(f0, flag0, 4) <= d.ALARM_RATE).all()
    _, x1, f1, c1, kn = d.simulate(4.0, 5000, 0.25, 6.0, seed=4)
    _, flag1 = det.detect(x1, f1, c1, 5000)
    assert flag1[kn].mean() > 0.6
    assert (d.per_second(f1, flag1, 4) > d.ALARM_RATE).all()


def test_band_pass_beats_broadband():
    _, xh, fh, ch, _ = d.simulate(4.0, 5500, seed=5)
    _, x, f, c, kn = d.simulate(4.0, 5500, 0.25, 4.0, seed=6)
    rates = []
    for filtered in (True, False):
        det = d.KnockDetector(filtered=filtered).learn(xh, fh, ch, 5500)
        rates.append(det.detect(x, f, c, 5500)[1][kn].mean())
    assert rates[0] > rates[1] + 0.2
    assert np.isfinite(rates).all()
