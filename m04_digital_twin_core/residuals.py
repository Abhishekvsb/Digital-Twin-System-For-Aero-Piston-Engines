"""
Model-based residuals: the physics twin predicts what each sensor should read (module M4).

Until now M2 (feature_extraction.py) predicted the healthy sensor values with
a linear regression on throttle, altitude and outside air temperature, fitted
on a few healthy flights. That works on the missions it was trained on, but
it has no idea of physics: a hotter day, a different cruise altitude or a
different airspeed are outside what it has seen.

M4 replaces it with the calibrated M3 engine model running next to the real
engine. Each sample it takes what the twin knows about how the engine is being
flown (pilot / autopilot MAP command, phase, altitude, outside air temperature,
airspeed, measured rpm and MAP) and predicts:

  rpm          propeller load balance at the commanded MAP (governor limit)
  MAP, boost   commanded MAP, capped by what a healthy turbo can deliver here
  fuel flow    mean-value engine model at the measured rpm and MAP
  EGT          same, through a 5 s thermocouple lag
  CHT, oil T   thermal model integrated alongside the flight
  oil pressure pump model at the measured rpm and oil temperature
  vibration    v1 relation (no physics model yet)

residual = measured - predicted, then scaled by the mean and spread of the
residuals on healthy flights (z-score). A healthy engine stays near 0.

Honest test setup: if the test flights came from exactly the same model as
the twin, the residuals would be pure sensor noise and the result would be
far too good. So the test 'engine' (the plant) is deliberately different
from the twin: +3 % indicated efficiency, -2 % volumetric efficiency, +8 %
friction, radiator -10 %, oil cooler +10 %, oil pump +5 %. The twin does not
know this; it only sees healthy flights of that engine to learn the residual
offsets, as it would on a new engine.

Comparison with the regression model on the same flights:
  - 20 healthy training flights, 20 healthy test flights (new missions and weather)
  - 7 faults x 5 flights, fault from 30 % of the flight, full severity at the end
  - alarm when the 1-minute mean of any residual passes its limit; limits are set
    from the training flights (1.2 x the largest healthy value), the same rule for both

Usage:
    python residuals.py        # writes results/residuals.md and results/residuals.png
"""

import argparse
import copy
import dataclasses
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
for d in ("m02_data_pipeline", "m03_physics_model"):
    sys.path.insert(0, os.path.join(HERE, "..", d))

import generator_v2 as g  # noqa: E402
import thermal  # noqa: E402
from dynamics import EngineDynamics  # noqa: E402
from mvem import INHG, operating_point  # noqa: E402

SENSORS = ["rpm", "map_inhg", "boost_bar", "fuel_flow_lph", "egt_c", "cht_c", "oil_temp_c",
           "oil_press_bar", "vib_rms_g"]
RPM_LIMIT = {"takeoff": 5800.0}


class PhysicsTwin:
    """Healthy M3 model, run sample by sample next to the measured data."""

    def __init__(self):
        self.eng = EngineDynamics()
        self.tp = thermal.calibrate(self.eng, thermal.ThermalParams())
        self.rpm_tab = thermal.RpmTable(self.eng)

    def predict(self, df):
        """Expected healthy sensor values for a whole flight (DataFrame in, DataFrame out)."""
        p, tp = self.eng.p, self.tp
        dt = float(df["time_s"].iloc[1] - df["time_s"].iloc[0])
        n = len(df)
        out = np.empty((n, len(SENSORS)))
        cht, oil = float(df["cht_c"].iloc[0]), float(df["oil_temp_c"].iloc[0])   # start from the sensors
        egt = None
        cols = [df[c].to_numpy() for c in ("throttle", "altitude_m", "oat_c", "ias_ms", "rpm", "map_inhg",
                                           "oil_temp_c")]
        phase = df["phase"].to_numpy()
        for i in range(n):
            thr, alt, oat, ias, rpm_m, map_m, oil_m = (c[i] for c in cols)
            map_cmd = 10.0 + thr * (39.9 - 10.0)                     # MAP command from the throttle
            map_exp = operating_point(5500, map_cmd, alt, oat, p)["map_inhg"]
            rpm_exp = min(self.rpm_tab(map_exp, alt), RPM_LIMIT.get(phase[i], 5500.0))
            op = operating_point(rpm_m, map_m, alt, oat, p)
            egt = op["egt_c"] if egt is None else egt + min(dt / 5.0, 1.0) * (op["egt_c"] - egt)
            ua_c = thermal._ua(tp.ua_cool0, ias) * thermal.thermostat(cht, tp.t_open_cool)
            ua_o = thermal._ua(tp.ua_oil0, ias) * thermal.thermostat(oil, tp.t_open_oil)
            x = tp.ua_co * (cht - oil)
            cht += dt / tp.c_cyl * (tp.f_cyl * op["fuel_power_kw"] * 1000 - ua_c * (cht - oat) - x)
            oil += dt / tp.c_oil * (tp.f_fric * op["friction_kw"] * 1000 + x - ua_o * (oil - oat))
            out[i] = (rpm_exp, map_exp, map_exp * INHG / 1e5, op["fuel_flow_lph"], egt, cht, oil,
                      thermal.oil_pressure(rpm_m, oil_m, tp), 0.25 + 0.35 * rpm_m / 5500)
        return pd.DataFrame(out, columns=SENSORS, index=df.index)


class RegressionBaseline:
    """The M2 expected-value model (linear regression on operating conditions), for comparison."""

    def __init__(self):
        from feature_extraction import context_matrix
        self.ctx = context_matrix

    def fit(self, flights):
        X = np.vstack([self.ctx(d) for d in flights])
        Y = pd.concat(flights)[SENSORS].to_numpy()
        self.coef, *_ = np.linalg.lstsq(X, Y, rcond=None)
        return self

    def predict(self, df):
        return pd.DataFrame(self.ctx(df) @ self.coef, columns=SENSORS, index=df.index)


class ResidualMonitor:
    """Scales residuals with healthy statistics and sets one alarm limit per sensor."""

    def __init__(self, model, window_s=60.0, margin=1.2):
        self.model, self.window_s, self.margin = model, window_s, margin

    def raw(self, df):
        return df[SENSORS] - self.model.predict(df)

    def fit(self, healthy):
        r = pd.concat([self.raw(d) for d in healthy])
        self.mean, self.std = r.mean(), r.std().replace(0, 1.0)
        peak = pd.concat([self.zmean(d).abs().max() for d in healthy], axis=1).max(axis=1)
        self.limit = self.margin * peak
        return self

    def zmean(self, df):
        """1-minute rolling mean of the z-scored residuals."""
        dt = float(df["time_s"].iloc[1] - df["time_s"].iloc[0])
        z = (self.raw(df) - self.mean) / self.std
        return z.rolling(max(int(self.window_s / dt), 1), min_periods=1).mean()

    def alarms(self, df):
        """Boolean DataFrame: which sensor is over its limit at each sample."""
        return self.zmean(df).abs() > self.limit


def plant(mismatch=True):
    """Set the engine the test flights come from. mismatch=True: differs from the twin."""
    g._MODEL.clear()
    if not mismatch:
        return g.model()
    base = EngineDynamics()
    p = dataclasses.replace(base.p, eta_i=base.p.eta_i * 1.03, eta_v=base.p.eta_v * 0.98,
                            fmep_a=base.p.fmep_a * 1.08)
    eng = EngineDynamics(p)
    tp = thermal.calibrate(base, thermal.ThermalParams())       # thermal model of the nominal engine ...
    tp = copy.copy(tp)
    tp.ua_cool0 *= 0.90                                         # ... with a different radiator,
    tp.ua_oil0 *= 1.10                                          # oil cooler
    tp.k_oil *= 1.05                                            # and oil pump
    g._MODEL.update(eng=eng, tp=tp, rpm_tab=thermal.RpmTable(eng))
    return g._MODEL


def evaluate(monitor, healthy_test, faulty):
    fa = np.mean([monitor.alarms(d).any(axis=1).mean() for d in healthy_test])
    flights_with_fa = sum(monitor.alarms(d).any(axis=1).any() for d in healthy_test)
    rows = []
    for fault, d in faulty:
        al = monitor.alarms(d)
        after = d["fault_severity"] > 0
        hit = al[after].any(axis=1)
        if hit.any():
            k = hit.idxmax()
            first = al.loc[k]
            rows.append((fault, True, d.loc[k, "fault_severity"], ", ".join(first[first].index)))
        else:
            rows.append((fault, False, np.nan, ""))
    det = pd.DataFrame(rows, columns=["fault", "detected", "severity_at_alarm", "first_sensors"])
    return fa, flights_with_fa, det


def run(dt=5.0, n_train=20, n_test=20, per_fault=5, mismatch=True):
    plant(mismatch)
    train = [g.generate(dt=dt, seed=s) for s in range(n_train)]
    test = [g.generate(dt=dt, seed=100 + s) for s in range(n_test)]
    faulty = [(f, g.generate(f, onset=0.3, severity=1.0, dt=dt, seed=200 + 10 * j + k))
              for j, f in enumerate(f for f in g.FAULTS if f != "none") for k in range(per_fault)]
    g._MODEL.clear()
    twin = ResidualMonitor(PhysicsTwin()).fit(train)
    reg = ResidualMonitor(RegressionBaseline().fit(train)).fit(train)
    return {"twin": (twin, *evaluate(twin, test, faulty)),
            "regression": (reg, *evaluate(reg, test, faulty)),
            "train": train, "test": test, "faulty": faulty}


def plot(res, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    # the healthy test flight the regression handles worst
    reg, twin = res["regression"][0], res["twin"][0]
    worst = max(res["test"], key=lambda d: (reg.zmean(d).abs() / reg.limit).max().max())
    fig, axes = plt.subplots(3, 1, figsize=(11, 8), sharex=True)
    m = worst["time_s"] / 60
    for ax, s in zip(axes, ["cht_c", "oil_temp_c", "egt_c"]):
        for mon, lab, col in [(reg, "regression", "#d69e2e"), (twin, "physics twin", "#2b6cb0")]:
            ax.plot(m, mon.zmean(worst)[s] / mon.limit[s], color=col, lw=0.9, label=lab)
        ax.axhline(1, color="#c53030", ls=":", lw=1)
        ax.axhline(-1, color="#c53030", ls=":", lw=1)
        ax.set_ylabel(f"{s}\nresidual / limit", fontsize=9)
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8)
    axes[0].set_title(f"Healthy test flight (cruise {worst['altitude_m'].max():.0f} m, ISA "
                      f"{worst['isa_dev_c'].iloc[0]:+.0f} °C): residuals scaled to the alarm limit (red dotted)")
    axes[-1].set_xlabel("Time (min)")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def report(out):
    os.makedirs(out, exist_ok=True)
    res = run()
    same = run(mismatch=False)
    plot(res, os.path.join(out, "residuals.png"))
    md = ["# M4 Model-Based Residuals – Results", "",
          "The physics twin (M3 model) replaces the M2 regression as the 'expected healthy value'. Both get "
          "the same 20 healthy training flights and are tested on 20 new healthy flights and 35 faulty "
          "flights (7 faults x 5), all from generator v2 with their own missions and weather. The test engine "
          "differs from the twin's model (efficiency, friction, coolers, oil pump; see residuals.py).", "",
          "| | Physics twin | Regression (M2) |", "|---|---|---|"]
    tw, rg = res["twin"], res["regression"]
    md.append(f"| False-alarm rate, healthy test flights (share of samples) | {100 * tw[1]:.2f} % | {100 * rg[1]:.2f} % |")
    md.append(f"| Healthy test flights with any false alarm | {tw[2]} of 20 | {rg[2]} of 20 |")
    md.append(f"| Faulty flights detected | {tw[3]['detected'].sum()} of 35 | {rg[3]['detected'].sum()} of 35 |")
    md += ["", "**Per fault: flights detected and median fault severity when the first alarm came** "
           "(0 = fault just started, 1 = full severity; lower is earlier)", "",
           "| Fault | Twin: detected | Twin: severity at alarm | Twin: first sensor | Regression: detected | "
           "Regression: severity at alarm |", "|---|---|---|---|---|---|"]
    for f in [f for f in g.FAULTS if f != "none"]:
        a, b = tw[3][tw[3]["fault"] == f], rg[3][rg[3]["fault"] == f]
        sens = a["first_sensors"][a["detected"]].str.split(", ").explode().mode()
        md.append(f"| {g.FAULTS[f]} | {a['detected'].sum()}/5 | {a['severity_at_alarm'].median():.2f} | "
                  f"{sens.iloc[0] if len(sens) else '–'} | {b['detected'].sum()}/5 | "
                  f"{b['severity_at_alarm'].median():.2f} |")
    st = same["twin"]
    md += ["", f"Check with a perfect model (test engine = twin): false alarms {100 * st[1]:.2f} %, "
           f"{st[3]['detected'].sum()} of 35 faults detected. With the deliberate model error above the "
           "twin still works, because healthy flights of the same engine teach it the residual offsets.", "",
           "**Alarm limits** (how far the 1-minute mean of a sensor may stray from the expected value, "
           "in sensor units)", "",
           "| Sensor | Twin | Regression |", "|---|---|---|"]
    for s in SENSORS:
        a, b = tw[0].limit[s] * tw[0].std[s], rg[0].limit[s] * rg[0].std[s]
        md.append(f"| {s} | ±{a:.2f} | ±{b:.2f} |" if a < 1 else f"| {s} | ±{a:.1f} | ±{b:.1f} |")
    md += ["", "![Residuals on a healthy flight](residuals.png)", "",
           "The plot shows the healthy test flight that comes closest to the regression's limits. The "
           "regression's 'expected' values drift in descent, where this mission differs from its training "
           "flights. The twin stays near zero except for a CHT bump at take-off: that is the deliberate "
           "radiator error of the test engine, largest at full power. That bump sets the twin's CHT limit, so "
           "per-phase limits (as in M5) would make the twin tighter still in cruise.", "",
           "**What this means**", "",
           "- The regression only knows the missions it was trained on. On a new mission or weather its "
           "'expected' temperatures are off by more than the faults it should find, so its alarm limits must "
           "be wide, and small faults hide under them. The physics twin follows altitude, outside air "
           "temperature and airspeed by itself, so its residuals stay close to sensor noise and its limits "
           "can be tight. Result: all 35 faults found, the turbo fault (0 of 5 before) and the cooling fault "
           "(1 of 5 before) included, and most faults are found at a much lower severity.",
           f"- False alarms are not better: {tw[2]} of 20 healthy test flights had at least one short "
           f"false alarm with the twin, {rg[2]} of 20 with the regression. The limits come from only 20 "
           "healthy flights; M5 adds per-phase limits and persistence checks on top of these residuals.",
           "- Bearing wear and spark plug faults are found first by vibration, which still uses the v1 "
           "relation, so those two rows say little about the twin.",
           "- The residual pattern already points at the fault (first sensor column): this is the input M5/M6 "
           "will use from now on (re-evaluation planned 23 Dec).", "",
           "**Limitations**", "",
           "- The test engine is the M3 model with changed parameters, not a real engine. A real engine has "
           "model errors of other kinds (shapes, not just sizes), so real residuals will be larger.",
           "- The twin uses the throttle (MAP command), phase, airspeed and outside air temperature; on the "
           "UAV these come from the autopilot and air data system, which are assumed correct here.",
           "- Vibration still uses the v1 relation, so the twin adds nothing for vibration yet.",
           "- Limits come from 20 healthy flights; more healthy hours would give better limits."]
    with open(os.path.join(out, "residuals.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    report(ap.parse_args().out)


if __name__ == "__main__":
    main()
