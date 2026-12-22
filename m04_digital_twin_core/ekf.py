"""
Extended Kalman Filter: keeps the thermal twin in step with the real engine (module M4).

The open-loop twin (residuals.py) integrates the thermal model on its own. Any
model error (a radiator a little better or worse than assumed) makes it drift
away from the real engine, and it has no way to come back. The Kalman filter
blends the model's prediction with the CHT and oil temperature sensors at
every step, weighted by how much each can be trusted.

State (4):
    T_cht   cylinder head temperature            (measured, noisy)
    T_oil   oil temperature                      (measured, noisy)
    q_cyl   extra heat into the heads, W         (hidden)
    q_oil   extra heat into the oil, W           (hidden)

The two hidden heat terms are 'random walk' states: they soak up whatever
the model gets wrong (or what a fault changes), and they are themselves a
health signal: a radiator that loses performance shows up as a growing q_cyl,
bearing friction as a growing q_oil. Online estimation of named health
factors (turbo, injector, cooling) builds on this next.

Model (same as M3 thermal.py, healthy parameters):
    C_cyl dT_cht = q_fuel_cyl + q_cyl - UA_cool(IAS, T_cht) (T_cht - T_amb) - UA_co (T_cht - T_oil)
    C_oil dT_oil = q_friction + q_oil + UA_co (T_cht - T_oil) - UA_oil(IAS, T_oil) (T_oil - T_amb)
Inputs each step: measured rpm and MAP, altitude, OAT, IAS (as in residuals.py).
Jacobian: finite differences (4x4, cheap).

Measurement handling:
  - a missing reading (NaN, e.g. a dropout) is simply skipped: the twin
    carries the estimate on its own model
  - each reading is checked before use: if it is more than GATE standard
    deviations from what the filter expects, it is rejected (not used)
  - a sensor rejected for SUSPECT_S seconds in a row is flagged as suspect
    (stuck, biased or broken) and stays flagged until it agrees again

Usage:
    python ekf.py       # results/ekf.md and results/ekf.png
"""

import argparse
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
for d in ("m02_data_pipeline", "m03_physics_model"):
    sys.path.insert(0, os.path.join(HERE, "..", d))

import generator_v2 as g  # noqa: E402
import thermal  # noqa: E402
from dynamics import EngineDynamics  # noqa: E402
from mvem import operating_point  # noqa: E402

GATE = 4.0           # reject a reading further than this many standard deviations
SUSPECT_S = 30.0     # seconds of rejection in a row before a sensor is flagged
MEAS = ["cht_c", "oil_temp_c"]


class ThermalEKF:
    def __init__(self, dt, r_std=(0.8, 0.5), q_temp=0.02, q_heat=15.0, eng=None):
        self.eng = eng or EngineDynamics()
        self.tp = thermal.calibrate(self.eng, thermal.ThermalParams())
        self.dt = dt
        self.R = np.diag(np.square(r_std))
        # process noise per step: small on temperatures, random walk on the heat terms
        self.Q = np.diag([q_temp ** 2 * dt, q_temp ** 2 * dt, q_heat ** 2 * dt, q_heat ** 2 * dt])
        self.x = None
        self.P = np.diag([4.0, 4.0, 500.0 ** 2, 300.0 ** 2])
        self.rejected_s = np.zeros(2)
        self.suspect = np.zeros(2, dtype=bool)

    def _f(self, x, u):
        tp, dt = self.tp, self.dt
        cht, oil, qc, qo = x
        q_fuel, q_fr, ias, oat = u
        ua_c = thermal._ua(tp.ua_cool0, ias) * thermal.thermostat(cht, tp.t_open_cool)
        ua_o = thermal._ua(tp.ua_oil0, ias) * thermal.thermostat(oil, tp.t_open_oil)
        xch = tp.ua_co * (cht - oil)
        return np.array([cht + dt / tp.c_cyl * (q_fuel + qc - ua_c * (cht - oat) - xch),
                         oil + dt / tp.c_oil * (q_fr + qo + xch - ua_o * (oil - oat)), qc, qo])

    def inputs(self, rpm, map_inhg, alt, oat, ias):
        op = operating_point(rpm, map_inhg, alt, oat, self.eng.p)
        return (self.tp.f_cyl * op["fuel_power_kw"] * 1000, self.tp.f_fric * op["friction_kw"] * 1000, ias, oat)

    def step(self, u, z):
        """u from inputs(); z = [cht, oil] (NaN = no reading). Returns state estimate."""
        if self.x is None:
            self.x = np.array([z[0], z[1], 0.0, 0.0])
            return self.x.copy()
        # predict
        x0 = self.x
        fx = self._f(x0, u)
        F = np.empty((4, 4))
        for j in range(4):
            h = 1e-3 if j < 2 else 1.0
            d = x0.copy()
            d[j] += h
            F[:, j] = (self._f(d, u) - fx) / h
        self.x = fx
        self.P = F @ self.P @ F.T + self.Q
        # update, one sensor at a time (H picks the temperature)
        for k in range(2):
            if np.isnan(z[k]):
                continue
            innov = z[k] - self.x[k]
            S = self.P[k, k] + self.R[k, k]
            if abs(innov) > GATE * np.sqrt(S):
                self.rejected_s[k] += self.dt
                if self.rejected_s[k] >= SUSPECT_S:
                    self.suspect[k] = True
                continue
            self.rejected_s[k] = 0.0
            self.suspect[k] = False
            K = self.P[:, k] / S
            self.x = self.x + K * innov
            self.P = self.P - np.outer(K, self.P[k, :])
        return self.x.copy()

    def run(self, df):
        """Filter a whole flight. Returns DataFrame of estimates and flags."""
        cols = [df[c].to_numpy() for c in ("rpm", "map_inhg", "altitude_m", "oat_c", "ias_ms")]
        z = df[MEAS].to_numpy()
        out = np.empty((len(df), 6))
        for i in range(len(df)):
            u = self.inputs(*(c[i] for c in cols))
            x = self.step(u, z[i])
            out[i] = (*x, *self.suspect)
        return pd.DataFrame(out, columns=["cht_est", "oil_est", "q_cyl_w", "q_oil_w", "cht_suspect",
                                          "oil_suspect"], index=df.index)


def open_loop(df, dt):
    """The twin without correction: integrate the model from the first reading (as residuals.py)."""
    f = ThermalEKF(dt)
    cols = [df[c].to_numpy() for c in ("rpm", "map_inhg", "altitude_m", "oat_c", "ias_ms")]
    x = np.array([df["cht_c"].iloc[0], df["oil_temp_c"].iloc[0], 0.0, 0.0])
    out = np.empty((len(df), 2))
    for i in range(len(df)):
        if i:
            x = f._f(x, f.inputs(*(c[i] for c in cols)))
        out[i] = x[:2]
    return pd.DataFrame(out, columns=["cht_ol", "oil_ol"], index=df.index)


def flight_pair(fault="none", seed=5, dt=1.0, mismatch=True, **kw):
    """(measured, true) for one flight: the true values are the same flight without sensor noise."""
    import residuals
    residuals.plant(mismatch)
    meas = g.generate(fault, dt=dt, seed=seed, **kw)
    saved = dict(g.NOISE)
    g.NOISE.update({k: 0.0 for k in g.NOISE})
    try:
        true = g.generate(fault, dt=dt, seed=seed, **kw)
    finally:
        g.NOISE.update(saved)
        g._MODEL.clear()
    return meas, true


def rms(a):
    return float(np.sqrt(np.nanmean(np.square(a))))


def report(out, dt=1.0):
    os.makedirs(out, exist_ok=True)
    md = ["# M4 Extended Kalman Filter – Results", "",
          f"Thermal EKF (4 states: CHT, oil temperature, hidden heat into heads, hidden heat into oil), {dt:.0f} s "
          "steps. Test engine deliberately differs from the twin's model (radiator -10 %, oil cooler +10 %, "
          "efficiency, friction; see residuals.py). 'True' values are the same flight without sensor noise.", ""]

    # 1) accuracy on healthy flights
    rows = []
    t_step = []
    for seed in range(5):
        meas, true = flight_pair(seed=seed, dt=dt)
        t0 = time.perf_counter()
        est = ThermalEKF(dt).run(meas)
        t_step.append((time.perf_counter() - t0) / len(meas))
        ol = open_loop(meas, dt)
        after = meas["time_s"] > 600
        for s, e, o in [("cht_c", "cht_est", "cht_ol"), ("oil_temp_c", "oil_est", "oil_ol")]:
            rows.append({"seed": seed, "sensor": s, "raw": rms((meas[s] - true[s])[after]),
                         "open_loop": rms((ol[o] - true[s])[after]), "ekf": rms((est[e] - true[s])[after])})
        if seed == 0:
            ex_meas, ex_true, ex_est, ex_ol = meas, true, est, ol
    acc = pd.DataFrame(rows).groupby("sensor")[["raw", "open_loop", "ekf"]].mean()
    md += ["**1. Accuracy on 5 healthy flights** (RMS error vs true value after the first 10 min, °C)", "",
           "| Signal | Raw sensor | Twin without filter (open loop) | EKF |", "|---|---|---|---|"]
    for s, r in acc.iterrows():
        md.append(f"| {s} | {r['raw']:.2f} | {r['open_loop']:.2f} | {r['ekf']:.2f} |")
    global GATE
    m5, t5 = flight_pair(seed=0, dt=5.0)
    late5 = m5["time_s"] > 600
    e5 = {}
    for gate in (4.0, 6.0):
        GATE, saved = gate, GATE
        e5[gate] = rms((ThermalEKF(5.0).run(m5)["cht_est"] - t5["cht_c"])[late5])
        GATE = saved
    md += ["", f"Compute time: {1e6 * np.mean(t_step):.0f} µs per step on this machine "
           "(NFR-02 allows 100 ms per cycle for all on-board inference).", "",
           f"Step size matters: at 5 s steps the {GATE:.0f}-sigma reading check wrongly rejects good CHT readings "
           f"in the climb, where the temperature moves a lot between steps, and the CHT error rises to "
           f"{e5[4.0]:.2f} °C (flight 0). With a 6-sigma check it is {e5[6.0]:.2f} °C. The filter should run at "
           "1 Hz or faster; M1 delivers 10 Hz.", ""]

    # 2) oil temperature sensor lost for 40 min in cruise
    meas, true = flight_pair(seed=1, dt=dt)
    t_cr = meas.loc[meas["phase"] == "cruise", "time_s"]
    a, b = t_cr.iloc[0] + 1800, t_cr.iloc[0] + 1800 + 2400
    lost = (meas["time_s"] >= a) & (meas["time_s"] < b)
    m2 = meas.copy()
    m2.loc[lost, "oil_temp_c"] = np.nan
    est = ThermalEKF(dt).run(m2)
    hold = m2["oil_temp_c"].ffill()
    md += ["**2. Oil temperature sensor lost for 40 min in cruise** (error during the outage, °C)", "",
           "| Method | RMS error | Largest error |", "|---|---|---|",
           f"| Hold the last reading | {rms((hold - true['oil_temp_c'])[lost]):.2f} | "
           f"{(hold - true['oil_temp_c'])[lost].abs().max():.2f} |",
           f"| EKF (model carries on alone) | {rms((est['oil_est'] - true['oil_temp_c'])[lost]):.2f} | "
           f"{(est['oil_est'] - true['oil_temp_c'])[lost].abs().max():.2f} |", "",
           "Holding the last reading also freezes the sensor noise of that one sample, and any slow change. "
           "The EKF keeps running the model, corrected by everything it learnt before the outage, so it "
           "stays within a few hundredths of a degree here (in steady cruise; see the next case for "
           "changing conditions).", ""]

    # 3) stuck CHT sensor, and oil sensor lost across the descent
    meas, true = flight_pair(seed=2, dt=dt)
    t_de = meas.loc[meas["phase"] == "descent", "time_s"].iloc[0]
    t_cl = meas.loc[meas["phase"] == "climb", "time_s"].iloc[0]
    k_stuck = meas.index[meas["time_s"] >= t_cl + 120][0]
    m3 = meas.copy()
    m3.loc[k_stuck:, "cht_c"] = meas.loc[k_stuck, "cht_c"]
    lost = meas["time_s"] >= t_de - 600
    m3.loc[lost, "oil_temp_c"] = np.nan
    est3 = ThermalEKF(dt).run(m3)
    true3 = true
    flag = est3.index[est3["cht_suspect"] > 0]
    t_flag = (meas.loc[flag[0], "time_s"] - meas.loc[k_stuck, "time_s"]) / 60 if len(flag) else np.nan
    after_stuck = meas.index >= k_stuck
    k_flag = flag[0] if len(flag) else meas.index[-1]
    pre_err = (est3["cht_est"] - true["cht_c"]).loc[k_stuck:k_flag].abs().max()
    post_err = (est3["cht_est"] - true["cht_c"]).loc[k_flag:].mean()
    hold = m3["oil_temp_c"].ffill()
    md += ["**3. Sensor faults while conditions change**", "",
           "The CHT sensor sticks 2 min into the climb, while the heads are cooling down from take-off; the "
           "oil temperature sensor is lost 10 min before the descent, so its outage covers the descent.", "",
           "| | Result |", "|---|---|",
           f"| CHT sensor flagged as suspect | {t_flag:.1f} min after it sticks |"
           if len(flag) else "| CHT sensor flagged as suspect | not flagged |",
           f"| CHT error after it sticks: stuck reading / EKF | "
           f"{rms((m3['cht_c'] - true['cht_c'])[after_stuck]):.1f} / "
           f"{rms((est3['cht_est'] - true['cht_c'])[after_stuck]):.1f} °C RMS |",
           f"| Oil temperature error while lost: hold last / EKF | "
           f"{rms((hold - true['oil_temp_c'])[lost]):.1f} / "
           f"{rms((est3['oil_est'] - true['oil_temp_c'])[lost]):.1f} °C RMS |", "",
           "A stuck sensor cannot be seen while nothing changes. Here the heads cool slowly in the climb, "
           "and for the first minutes the filter partly believes the stuck reading: it raises its hidden "
           "heat term to explain it, and its CHT estimate is up to "
           f"{pre_err:.0f} °C too high before the sensor is flagged. After that the twin ignores the sensor, "
           f"but keeps part of the wrongly learnt heat, so it stays about {post_err:.0f} °C high. Better: "
           "when a sensor is flagged, reset the hidden heat term to its value from before the fault "
           "(planned with the health-parameter estimation).", ""]

    # 4) hidden heat terms as a health signal: radiator fault
    meas, true = flight_pair("cooling_fault", seed=3, dt=dt, onset=0.3)
    est4 = ThermalEKF(dt).run(meas)
    h_meas, _ = flight_pair(seed=3, dt=dt)
    est_h = ThermalEKF(dt).run(h_meas)
    cr = meas["phase"] == "cruise"
    q_end = est4.loc[cr, "q_cyl_w"].tail(600).mean()
    q_h = est_h.loc[cr, "q_cyl_w"].tail(600).mean()
    md += ["**4. Hidden heat term as a health signal** (radiator loses 55 % from 30 % of the flight)", "",
           "| | Extra heat into the heads at end of cruise (kW) |", "|---|---|",
           f"| Healthy engine (only model error) | {q_h / 1000:+.1f} |",
           f"| Radiator fault | {q_end / 1000:+.1f} |", "",
           "The numbers are large because of the thermostat: in the healthy model a few degrees more CHT "
           "opens the radiator a lot more, so the filter needs a lot of extra heat to explain a hotter head. "
           "As a size it means little; as a signal it is clear, about 10 times the healthy value. "
           "The filter explains the hotter heads as extra heat it cannot account for. M4's next step turns "
           "these terms into named health factors (cooling, friction) with their own uncertainty.", ""]

    # plot
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(3, 1, figsize=(11, 9), sharex=True)
    mins = m3["time_s"] / 60
    axes[0].plot(mins, m3["cht_c"], color="#a0aec0", lw=0.5, label="CHT sensor (sticks)")
    axes[0].plot(mins, true3["cht_c"], color="#2f855a", lw=1.2, label="true CHT")
    axes[0].plot(mins, est3["cht_est"], color="#2b6cb0", lw=1, ls="--", label="EKF estimate")
    if len(flag):
        axes[0].axvline(meas.loc[flag[0], "time_s"] / 60, color="#c53030", ls=":", label="flagged suspect")
    axes[1].plot(mins, m3["oil_temp_c"], color="#a0aec0", lw=0.5, label="oil temp sensor (lost)")
    axes[1].plot(mins, true3["oil_temp_c"], color="#2f855a", lw=1.2, label="true")
    axes[1].plot(mins, est3["oil_est"], color="#2b6cb0", lw=1, ls="--", label="EKF estimate")
    m4 = meas["time_s"] / 60
    axes[2].plot(m4, est_h["q_cyl_w"], color="#2b6cb0", lw=1, label="healthy engine")
    axes[2].plot(m4, est4["q_cyl_w"], color="#c53030", lw=1, label="radiator fault from 30 %")
    axes[0].set_ylabel("CHT (°C)")
    axes[1].set_ylabel("Oil temp (°C)")
    axes[2].set_ylabel("Hidden heat into\nheads (W)")
    for ax in axes:
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8, loc="lower left")
    axes[0].set_title("EKF: CHT sensor sticks in the climb, oil sensor lost before the descent (top two); hidden heat term (bottom)")
    axes[-1].set_xlabel("Time (min)")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "ekf.png"), dpi=100)
    plt.close(fig)

    md += ["![EKF](ekf.png)", "", "**Limitations**", "",
           "- Only the thermal part of the twin is filtered. rpm, MAP, fuel flow and EGT respond in seconds "
           "and are measured directly, so the twin uses them as inputs; their health is estimated in the next "
           "step (health-parameter estimation).",
           "- Noise levels (R, Q) are tuned on synthetic data. Real sensors need their own values, best "
           "found from ground-run data.",
           "- The test engine is the M3 model with changed parameters; a real engine has other kinds of "
           "model error.",
           "- A slowly drifting sensor can be absorbed into the hidden heat terms instead of being rejected. "
           "Telling a drifting sensor from a real heat change needs a second, independent signal (the "
           "pattern across sensors, which M6 uses)."]
    with open(os.path.join(out, "ekf.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    ap.add_argument("--dt", type=float, default=1.0)
    args = ap.parse_args()
    report(args.out, args.dt)


if __name__ == "__main__":
    main()
