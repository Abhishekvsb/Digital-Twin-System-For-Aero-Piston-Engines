"""
Synthetic data generator v2: physics-driven (module M2, uses M3).

Version 1 (synthetic_data_generator.py) adds hand-picked offsets to each
sensor. Version 2 runs the calibrated M3 engine model instead, so every
sensor value comes from the same physics and the sensors stay consistent
with each other:

  manifold pressure, air and fuel flow, power, EGT   -> mvem.operating_point
  engine speed (engine torque = propeller torque)    -> dynamics.EngineDynamics
  CHT, oil temperature, oil pressure                 -> thermal model (M3)

A fault is a slow change of a health factor of the model (1.0 = healthy),
not an offset on a sensor. The model then decides what every sensor does:

  F1 spark_plug         h_combustion -> 0.92, plus misfire spikes (rpm, vibration)
  F2 turbo_degradation  h_turbo      -> 0.75 (pressure ratio and compressor efficiency)
  F3 injector_clog      h_injector   -> 0.80 (less fuel delivered)
  F4 cooling_fault      h_cooling    -> 0.45 (radiator conductance)
  F5 oil_leak           h_oil_pump   -> 0.35 (oil pressure)
  F6 bearing_wear       friction x 1.6 (more heat into the oil) and vibration
  F8 sensor_drift       engine healthy, EGT sensor reads up to +90 C high

Every flight also gets its own mission and weather (seeded, reproducible):
cruise altitude 3000-6000 m, cruise length 1-4 h, cruise manifold pressure,
ISA temperature deviation -15..+20 C, and turbulence (airspeed and throttle
jitter). The 'true' health factors are saved with each flight, so later
modules (M4 estimation, M7 remaining useful life) can be scored against them.

Vibration has no physics model yet; it uses the v1 relation. Sensor noise
levels are the same as v1. All model parameters are the M3 assumptions;
none of this is validated against a real engine.

Usage:
    python generator_v2.py                                # healthy flight, random mission
    python generator_v2.py --fault turbo_degradation --onset 0.4 --plot
    python generator_v2.py --all --plot --dt 5            # every fault case, same mission
    python generator_v2.py --compare                      # results/generator_v2.md
"""

import argparse
import copy
import dataclasses
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "m03_physics_model"))

from dynamics import EngineDynamics  # noqa: E402
from mvem import INHG, isa, operating_point  # noqa: E402
import thermal  # noqa: E402

FAULTS = {
    "none": "Healthy engine",
    "spark_plug": "F1 Spark plug degradation / misfire",
    "turbo_degradation": "F2 Turbocharger degradation",
    "injector_clog": "F3 Fuel injector clogging",
    "cooling_fault": "F4 Cooling system degradation",
    "oil_leak": "F5 Oil system fault (pressure loss)",
    "bearing_wear": "F6 Bearing / crankshaft wear",
    "sensor_drift": "F8 EGT sensor drift",
}

# fault -> (health factor, value at severity 1)
FAULT_HEALTH = {
    "spark_plug": ("h_combustion", 0.92),
    "turbo_degradation": ("h_turbo", 0.75),
    "injector_clog": ("h_injector", 0.80),
    "cooling_fault": ("h_cooling", 0.45),
    "oil_leak": ("h_oil_pump", 0.35),
    "bearing_wear": ("h_friction", 1.60),
}
HEALTH_COLS = ["h_turbo", "h_injector", "h_combustion", "h_cooling", "h_oil_pump", "h_friction"]

NOISE = {"rpm": 15, "map_inhg": 0.2, "boost_bar": 0.01, "fuel_flow_lph": 0.3, "egt_c": 4,
         "cht_c": 0.8, "oil_temp_c": 0.5, "oil_press_bar": 0.05, "vib_rms_g": 0.03}

_MODEL = {}


def model():
    """Engine, thermal parameters and rpm table are built once and shared."""
    if not _MODEL:
        eng = EngineDynamics()
        _MODEL.update(eng=eng, tp=thermal.calibrate(eng, thermal.ThermalParams()),
                      rpm_tab=thermal.RpmTable(eng))
    return _MODEL


def random_mission(rng):
    """One flight plan and its weather. Phases as in v1/M3, values varied."""
    alt = float(rng.uniform(3000, 6000))
    cruise_min = float(rng.uniform(60, 240))
    cruise_map = float(rng.uniform(28.0, 32.0))
    return {
        "cruise_alt_m": alt,
        "isa_dev_c": float(rng.uniform(-15, 20)),
        "turbulence": float(rng.uniform(0.0, 1.0)),
        # (phase, minutes, MAP target inHg, target altitude m, IAS m/s, rpm limit)
        "phases": [("warmup", 5, 10.0, 0, 12, 5500),
                   ("takeoff", 2, 39.9, 300, 30, 5800),
                   ("climb", alt / 250.0, 35.4, alt, 35, 5500),
                   ("cruise", cruise_min, cruise_map, alt, float(rng.uniform(40, 50)), 5500),
                   ("descent", (alt - 500) / 225.0, 20.0, 500, 50, 5500),
                   ("landing", 3, 15.0, 0, 25, 5500)],
    }


def fault_specs(fault, onset=0.5, severity=1.0):
    """Normalise the fault argument to a list of (fault, onset, severity).
    fault may be a name from FAULTS or a list of (name, onset, severity)."""
    if isinstance(fault, str):
        return [] if fault == "none" else [(fault, onset, severity)]
    return [tuple(f) for f in fault if f[0] != "none"]


def health_paths(n, specs):
    """Health factor arrays: 1.0 until each fault's onset, then a linear drift
    to the fault value. Returns (health dict, ramp per fault)."""
    h = {c: np.ones(n) for c in HEALTH_COLS}
    ramps = {}
    for fault, onset, severity in specs:
        ramp = np.zeros(n)
        k0 = int(onset * n)
        ramp[k0:] = np.linspace(0, severity, n - k0)
        ramps[fault] = ramp
        if fault in FAULT_HEALTH:
            name, end = FAULT_HEALTH[fault]
            h[name] = h[name] * (1.0 + (end - 1.0) * ramp)
    return h, ramps


def _steady_rpm(eng, p, map_t, alt, oat_c, guess):
    """Engine torque = propeller torque, by bisection around a guess."""
    lo, hi = guess - 800.0, guess + 200.0
    for _ in range(18):
        mid = 0.5 * (lo + hi)
        surplus = operating_point(mid, map_t, alt, oat_c, p)["torque_nm"] - eng._prop(mid, alt)
        lo, hi = (mid, hi) if surplus > 0 else (lo, mid)
    return 0.5 * (lo + hi)


def generate(fault="none", onset=0.5, severity=1.0, dt=1.0, seed=42, mission=None):
    """
    Generate one flight. fault is a name from FAULTS, or a list of
    (name, onset, severity) for several faults at once. Returns a DataFrame with the v1 columns plus the true
    health factors (h_*), ISA deviation and indicated airspeed.

    mission: from random_mission(); if None it is drawn from `seed`, so the
    same seed gives the same mission for every fault case.
    """
    m = model()
    eng, tp0, rpm_tab = m["eng"], m["tp"], m["rpm_tab"]
    rng_mission = np.random.default_rng(seed)
    mission = mission or random_mission(rng_mission)
    rng = np.random.default_rng(seed + 1000)

    plan = []
    alt0 = 0.0
    for phase, minutes, map_t, alt_t, ias, rpm_max in mission["phases"]:
        k = max(int(minutes * 60 / dt), 1)
        plan.append((phase, k, map_t, np.linspace(alt0, alt_t, k), ias, rpm_max))
        alt0 = alt_t
    n = sum(p[1] for p in plan)
    specs = fault_specs(fault, onset, severity)
    h, ramps = health_paths(n, specs)
    ramp = np.max(list(ramps.values()), axis=0) if ramps else np.zeros(n)
    zero = np.zeros(n)

    # turbulence: slowly varying airspeed and throttle disturbance (AR(1) noise)
    turb = mission["turbulence"]
    a = np.exp(-dt / 20.0)
    gust = np.zeros(n)
    jitter = np.zeros(n)
    for i in range(1, n):
        gust[i] = a * gust[i - 1] + np.sqrt(1 - a * a) * rng.normal(0, 3.0 * turb)
        jitter[i] = a * jitter[i - 1] + np.sqrt(1 - a * a) * rng.normal(0, 0.3 * turb)

    tp = copy.copy(tp0)
    base_p = eng.p
    t_cht = t_oil = 15.0 + mission["isa_dev_c"]       # cold engine at ground temperature
    egt_sensor = None
    rows = []
    i = 0
    for phase, k, map_t, alts, ias, rpm_max in plan:
        for j in range(k):
            alt = float(alts[j])
            oat = isa(alt)[1] - 273.15 + mission["isa_dev_c"]
            p = dataclasses.replace(base_p, h_turbo=h["h_turbo"][i], h_injector=h["h_injector"][i],
                                    h_combustion=h["h_combustion"][i],
                                    fmep_a=base_p.fmep_a * h["h_friction"][i])
            tp.h_cooling, tp.h_oil_pump = h["h_cooling"][i], h["h_oil_pump"][i]
            mt = float(np.clip(map_t + jitter[i], 10.0, 39.9))
            guess = rpm_tab(mt, alt)
            rpm = guess if ramp[i] == 0 else _steady_rpm(eng, p, mt, alt, oat, guess)
            rpm = min(rpm, rpm_max)
            op = operating_point(rpm, mt, alt, oat, p)
            v = max(ias + gust[i], 5.0)

            ua_c = thermal._ua(tp.ua_cool0, v) * tp.h_cooling * thermal.thermostat(t_cht, tp.t_open_cool)
            ua_o = thermal._ua(tp.ua_oil0, v) * thermal.thermostat(t_oil, tp.t_open_oil)
            x = tp.ua_co * (t_cht - t_oil)
            t_cht += dt / tp.c_cyl * (tp.f_cyl * op["fuel_power_kw"] * 1000 - ua_c * (t_cht - oat) - x)
            t_oil += dt / tp.c_oil * (tp.f_fric * op["friction_kw"] * 1000 + x - ua_o * (t_oil - oat))
            # thermocouple lag (about 5 s)
            egt_sensor = op["egt_c"] if egt_sensor is None else egt_sensor + min(dt / 5.0, 1.0) * (op["egt_c"] - egt_sensor)

            thr = float(np.clip((mt - 10.0) / (39.9 - 10.0), 0, 1))
            rows.append((i * dt, phase, thr, alt, oat, v, rpm, op["map_inhg"], op["map_inhg"] * INHG / 1e5,
                         op["fuel_flow_lph"], egt_sensor, t_cht, t_oil,
                         thermal.oil_pressure(rpm, t_oil, tp), op["power_kw"]))
            i += 1

    cols = ["time_s", "phase", "throttle", "altitude_m", "oat_c", "ias_ms", "rpm", "map_inhg", "boost_bar",
            "fuel_flow_lph", "egt_c", "cht_c", "oil_temp_c", "oil_press_bar", "power_kw"]
    df = pd.DataFrame(rows, columns=cols)

    # vibration: no physics model yet, v1 relation plus fault terms
    vib = 0.25 + 0.35 * df["rpm"].to_numpy() / 5500
    vib = vib + 1.5 * ramps.get("bearing_wear", zero) + 0.9 * ramps.get("spark_plug", zero)
    df["vib_rms_g"] = vib

    for c, sd in NOISE.items():
        df[c] = df[c] + rng.normal(0, sd, n)
    df["vib_rms_g"] = df["vib_rms_g"].abs()

    if "sensor_drift" in ramps:
        df["egt_c"] += 90 * ramps["sensor_drift"]
    if "spark_plug" in ramps:
        spikes = rng.random(n) < 0.02 * ramps["spark_plug"]
        df.loc[spikes, "rpm"] -= 250
        df.loc[spikes, "vib_rms_g"] += 1.2

    # label: the faults present at each sample, joined with "+" ("none" if healthy)
    label = np.full(n, "", dtype=object)
    for f, r in ramps.items():
        label = np.where(r > 0, np.where(label == "", f, label + "+" + f), label)
    df["fault"] = np.where(label == "", "none", label)
    df["fault_severity"] = ramp
    for c in HEALTH_COLS:
        df[c] = h[c]
    df["isa_dev_c"] = mission["isa_dev_c"]
    return df


SIGNAL_COLS = ["rpm", "map_inhg", "fuel_flow_lph", "egt_c", "cht_c", "oil_temp_c", "oil_press_bar",
               "vib_rms_g", "power_kw"]


def cruise_signature(dt=5.0, seed=7):
    """Change of each sensor at the end of cruise, faulty minus healthy, same mission and weather."""
    end = {}
    for fault in FAULTS:
        df = generate(fault, onset=0.3, severity=1.0, dt=dt, seed=seed)
        cr = df[df["phase"] == "cruise"].tail(int(300 / dt))   # last 5 min of cruise
        end[fault] = cr[SIGNAL_COLS].mean()
    healthy = end["none"]
    return pd.DataFrame({f: end[f] - healthy for f in FAULTS if f != "none"}).T, healthy


def plot(df, path, title=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cols = [("altitude_m", "Altitude (m)"), ("rpm", "RPM"), ("map_inhg", "MAP (inHg)"), ("egt_c", "EGT (°C)"),
            ("cht_c", "CHT (°C)"), ("oil_temp_c", "Oil temp (°C)"), ("oil_press_bar", "Oil pressure (bar)")]
    fig, axes = plt.subplots(len(cols), 1, figsize=(11, 13), sharex=True)
    minutes = df["time_s"] / 60
    onset = df.index[df["fault"] != "none"]
    for ax, (c, label) in zip(axes, cols):
        ax.plot(minutes, df[c], lw=0.6, color="#2b6cb0")
        ax.set_ylabel(label, fontsize=9)
        ax.grid(alpha=0.3)
        if len(onset):
            ax.axvline(minutes[onset[0]], color="#c53030", ls="--", lw=1)
    fault = df["fault"].iloc[-1]
    axes[0].set_title(title or f"Generator v2 (physics-driven) – {FAULTS[fault]}"
                      + ("  (red line = fault onset)" if len(onset) else ""))
    axes[-1].set_xlabel("Time (min)")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def compare(out):
    os.makedirs(out, exist_ok=True)
    sig, healthy = cruise_signature()
    rng = np.random.default_rng(7)
    mission = random_mission(rng)
    flights = [generate(seed=s, dt=5.0) for s in range(20)]
    stats = pd.DataFrame([{"cruise_alt": f["altitude_m"].max(), "isa_dev": f["isa_dev_c"].iloc[0],
                           "minutes": f["time_s"].iloc[-1] / 60,
                           "cht_max": f["cht_c"].max(), "oil_t_max": f["oil_temp_c"].max(),
                           "egt_max": f["egt_c"].max(),
                           "oil_p_min": f.loc[f["time_s"] > 300, "oil_press_bar"].min()} for f in flights])
    df = generate("turbo_degradation", onset=0.3, dt=5.0, seed=7)
    plot(df, os.path.join(out, "generator_v2_turbo.png"))

    units = {"rpm": "rpm", "map_inhg": "inHg", "fuel_flow_lph": "L/h", "egt_c": "°C", "cht_c": "°C",
             "oil_temp_c": "°C", "oil_press_bar": "bar", "vib_rms_g": "g", "power_kw": "kW"}
    md = ["# M2 Generator v2 – Results", "",
          "Every sensor value now comes from the calibrated M3 model (mean-value engine model, propeller "
          "load balance, thermal model). A fault is a slow change of a health factor, and the model decides "
          "how each sensor reacts.", "",
          f"**Test mission** (seed 7): cruise at {mission['cruise_alt_m']:.0f} m, ISA "
          f"{mission['isa_dev_c']:+.0f} °C, fault from 30 % of the flight, full severity at the end.", "",
          "**Healthy values, last 5 min of cruise:** " + ", ".join(
              f"{c} {healthy[c]:.1f} {units[c]}" if c != "oil_press_bar" else f"{c} {healthy[c]:.2f} bar"
              for c in SIGNAL_COLS), "",
          "**Fault signature: change at the end of cruise, faulty minus healthy (same mission and weather)**", "",
          "| Fault | " + " | ".join(f"{c} ({units[c]})" for c in SIGNAL_COLS) + " |",
          "|---|" + "---|" * len(SIGNAL_COLS)]
    for f, r in sig.iterrows():
        md.append(f"| {f} | " + " | ".join(
            f"{r[c]:+.2f}" if c in ("oil_press_bar", "vib_rms_g") else f"{r[c]:+.1f}" for c in SIGNAL_COLS) + " |")
    eng = model()["eng"]
    worn = dataclasses.replace(eng.p, h_turbo=0.75)
    turbo = [(a, operating_point(5500, 35.4, a, p=eng.p)["map_inhg"], operating_point(5500, 35.4, a, p=worn)["map_inhg"])
             for a in (0, 2000, 4000, 5000)]
    md += ["", "Notes on the table:", "",
           "- rpm hardly moves because the propeller governor / rpm limit holds 5500 rpm in cruise. The power "
           "loss shows up as lower power and fuel flow instead.",
           "- **Coupled sensors.** A clogged injector makes the mixture leaner: power, fuel flow and EGT all "
           "change from one cause, which in v1 were three unrelated offsets. Caution: the model has no EGT "
           "peak near stoichiometric, so its EGT falls when leaner. A real engine's EGT first rises a little, "
           "then falls. M4/M6 must not rely on the sign of this EGT change until it is checked on real data.",
           "- **Faults that depend on where the engine is flying.** A worn turbo (h_turbo 0.75) does not change "
           "cruise manifold pressure here, because the turbo has spare capacity; it only shows as hotter "
           "intake air, higher EGT and less fuel. At climb power it cannot reach the target at altitude "
           "(climb MAP target 35.4 inHg, 5500 rpm):", "",
           "| Altitude (m) | MAP healthy (inHg) | MAP worn turbo (inHg) |", "|---|---|---|"]
    md += [f"| {a} | {h1:.1f} | {h2:.1f} |" for a, h1, h2 in turbo]
    md += ["", "- **Faults that show up in another system.** Bearing wear adds friction, the friction heat goes "
           "into the oil, so oil temperature rises and power falls with no change to the cooling system.",
           "- **Masking by the thermostat.** In cold cruise the coolant thermostat is not fully open, so most "
           "of a 55 % radiator loss is hidden: CHT rises only a few degrees (see M3 thermal results).",
           "", "**Variety: 20 healthy flights, random mission and weather**", "",
           "| | min | mean | max |", "|---|---|---|---|"]
    for c, lab in [("cruise_alt", "Cruise altitude (m)"), ("isa_dev", "ISA deviation (°C)"),
                   ("minutes", "Flight length (min)"), ("cht_max", "Peak CHT (°C)"),
                   ("oil_t_max", "Peak oil temp (°C)"), ("egt_max", "Peak EGT (°C)"),
                   ("oil_p_min", "Lowest oil pressure after warm-up (bar)")]:
        md.append(f"| {lab} | {stats[c].min():.1f} | {stats[c].mean():.1f} | {stats[c].max():.1f} |")
    over = int((stats["cht_max"] > 135).sum() + (stats["oil_t_max"] > 130).sum())
    md += ["", f"Healthy flights crossing a CHT or oil temperature limit: {over} of {len(stats)} flights. "
           "Hot days (ISA +20 °C) raise peak temperatures, which is exactly why the health monitor must not "
           "use fixed limits alone.", "",
           "![Turbo degradation, generator v2](generator_v2_turbo.png)", "",
           "**Limitations**", "",
           "- Everything rests on the M3 assumptions (heat capacities, friction, turbo limit). Nothing is "
           "validated against a real engine.",
           "- The simple turbo limit of the M3 base model is used here (pressure-ratio cap), not the fitted "
           "turbo power limit from the altitude study.",
           "- Engine speed is quasi-steady (rpm settles in seconds); fast transients come from M3 dynamics, "
           "not from this generator.",
           "- Vibration still uses the v1 relation, and F1 misfire spikes are added the v1 way. A vibration "
           "model is planned (F7 detonation work).",
           "- One fault per flight. Mixed faults and sensor faults are the next step (dataset v2)."]
    with open(os.path.join(out, "generator_v2.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fault", default="none", choices=FAULTS.keys())
    ap.add_argument("--onset", type=float, default=0.5)
    ap.add_argument("--severity", type=float, default=1.0)
    ap.add_argument("--dt", type=float, default=1.0, help="sample period (s)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--all", action="store_true", help="every fault case, same mission")
    ap.add_argument("--plot", action="store_true")
    ap.add_argument("--compare", action="store_true", help="write results/generator_v2.md")
    ap.add_argument("--out", default=os.path.join(HERE, "..", "data", "synthetic_v2"))
    args = ap.parse_args()
    if args.compare:
        compare(os.path.join(HERE, "results"))
        return
    os.makedirs(args.out, exist_ok=True)
    for fault in (FAULTS if args.all else [args.fault]):
        df = generate(fault, args.onset, args.severity, args.dt, args.seed)
        path = os.path.join(args.out, f"flight_{fault}.csv")
        df.round(3).to_csv(path, index=False)
        msg = f"{path}: {len(df)} samples"
        if args.plot:
            plot(df, path.replace(".csv", ".png"))
            msg += ", plot written"
        print(msg)


if __name__ == "__main__":
    main()
