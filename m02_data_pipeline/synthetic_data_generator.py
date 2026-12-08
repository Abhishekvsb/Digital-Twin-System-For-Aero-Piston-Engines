"""
Synthetic engine data generator for a Rotax 914-class aero piston engine.

Generates time-series sensor data for a simple MALE UAV mission profile
(warm-up, take-off, climb, cruise, descent) and can inject faults that
develop gradually. The data is used to build and test the health
monitoring and fault diagnosis modules until real engine data is available.

The relationships are simplified, physics-inspired approximations, not a
validated engine model (that is the job of module M3).

Usage:
    python synthetic_data_generator.py                      # healthy flight
    python synthetic_data_generator.py --fault turbo_degradation --onset 0.4
    python synthetic_data_generator.py --all --plot         # every fault case
"""

import argparse
import os

import numpy as np
import pandas as pd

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

# Mission profile: (phase, duration in minutes, throttle 0-1, target altitude m)
MISSION = [
    ("warmup", 5, 0.25, 0),
    ("takeoff", 2, 1.00, 300),
    ("climb", 20, 0.90, 5000),
    ("cruise", 180, 0.82, 5000),
    ("descent", 20, 0.40, 500),
    ("landing", 3, 0.25, 0),
]


def build_profile(dt):
    """Return per-sample throttle, altitude and phase name."""
    throttle, altitude, phase = [], [], []
    alt = 0.0
    for name, minutes, thr, alt_target in MISSION:
        n = int(minutes * 60 / dt)
        alt_path = np.linspace(alt, alt_target, n)
        throttle += [thr] * n
        altitude += list(alt_path)
        phase += [name] * n
        alt = alt_target
    return np.array(throttle), np.array(altitude), np.array(phase)


def first_order_lag(x, tau, dt):
    """Smooth a signal so values respond like a real thermal/mechanical system."""
    y = np.empty_like(x)
    y[0] = x[0]
    a = dt / (tau + dt)
    for i in range(1, len(x)):
        y[i] = y[i - 1] + a * (x[i] - y[i - 1])
    return y


def generate(fault="none", onset=0.5, severity=1.0, dt=1.0, seed=42):
    """
    Generate one flight.

    fault    : key from FAULTS
    onset    : fraction of the flight (0-1) when the fault starts
    severity : 0-1, how bad the fault gets by the end of the flight
    dt       : sample period in seconds
    """
    rng = np.random.default_rng(seed)
    thr, alt, phase = build_profile(dt)
    n = len(thr)
    t = np.arange(n) * dt

    # Ambient conditions (standard atmosphere approximation)
    oat = 15.0 - 0.0065 * alt                                  # deg C
    p_amb = 29.92 * (1 - 2.25577e-5 * alt) ** 5.25588          # inHg

    # Healthy engine response (steady-state targets)
    rpm_t = 1800 + 3700 * thr
    boost_t = 1.0 + 0.35 * np.clip((thr - 0.5) / 0.5, 0, 1)    # bar, turbo holds MAP
    map_t = np.minimum(p_amb + 10 * thr, 29.92 * boost_t)
    fuel_t = 6 + 26 * thr ** 1.3                               # L/h
    egt_t = 600 + 280 * thr + 0.004 * alt                      # deg C
    cht_t = 65 + 45 * thr - 0.3 * (15 - oat) * 0.2             # deg C
    oil_t_t = 80 + 25 * thr                                    # deg C
    oil_p_t = 1.5 + 2.5 * (rpm_t / 5500)                       # bar
    vib_t = 0.25 + 0.35 * (rpm_t / 5500)                       # g RMS

    # Fault progression: 0 before onset, ramps to `severity` at the end
    k0 = int(onset * n)
    f = np.zeros(n)
    if fault != "none":
        f[k0:] = np.linspace(0, severity, n - k0)

    if fault == "spark_plug":
        rpm_t = rpm_t - 120 * f
        vib_t = vib_t + 0.9 * f
        egt_t = egt_t + 30 * f
    elif fault == "turbo_degradation":
        boost_t = boost_t - 0.25 * f
        map_t = map_t - 6 * f
        egt_t = egt_t + 60 * f
        rpm_t = rpm_t - 150 * f
    elif fault == "injector_clog":
        fuel_t = fuel_t * (1 - 0.25 * f)
        egt_t = egt_t + 80 * f
        rpm_t = rpm_t - 100 * f
    elif fault == "cooling_fault":
        cht_t = cht_t + 35 * f
        oil_t_t = oil_t_t + 15 * f
    elif fault == "oil_leak":
        oil_p_t = oil_p_t - 2.8 * f
        oil_t_t = oil_t_t + 20 * f
    elif fault == "bearing_wear":
        vib_t = vib_t + 1.5 * f
        oil_t_t = oil_t_t + 10 * f

    # Dynamics: thermal values change slowly, mechanical ones quickly
    rpm = first_order_lag(rpm_t, 3, dt)
    boost = first_order_lag(boost_t, 5, dt)
    map_ = first_order_lag(map_t, 4, dt)
    fuel = first_order_lag(fuel_t, 3, dt)
    egt = first_order_lag(egt_t, 20, dt)
    cht = first_order_lag(cht_t, 120, dt)
    oil_t = first_order_lag(oil_t_t, 300, dt)
    oil_p = first_order_lag(oil_p_t, 10, dt)
    vib = first_order_lag(vib_t, 2, dt)

    # Sensor noise
    def noisy(x, sd):
        return x + rng.normal(0, sd, n)

    data = {
        "time_s": t,
        "phase": phase,
        "throttle": thr,
        "altitude_m": alt,
        "oat_c": oat,
        "rpm": noisy(rpm, 15),
        "map_inhg": noisy(map_, 0.2),
        "boost_bar": noisy(boost, 0.01),
        "fuel_flow_lph": noisy(fuel, 0.3),
        "egt_c": noisy(egt, 4),
        "cht_c": noisy(cht, 0.8),
        "oil_temp_c": noisy(oil_t, 0.5),
        "oil_press_bar": noisy(oil_p, 0.05),
        "vib_rms_g": np.abs(noisy(vib, 0.03)),
    }

    if fault == "sensor_drift":            # the engine is fine, the sensor is not
        data["egt_c"] = data["egt_c"] + 90 * f

    if fault == "spark_plug":              # occasional misfire spikes
        spikes = (rng.random(n) < 0.02 * f)
        data["rpm"] = data["rpm"] - spikes * 250
        data["vib_rms_g"] = data["vib_rms_g"] + spikes * 1.2

    df = pd.DataFrame(data)
    df["fault"] = np.where(f > 0, fault, "none")
    df["fault_severity"] = f
    return df


def plot(df, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cols = [("rpm", "RPM"), ("egt_c", "EGT (°C)"), ("cht_c", "CHT (°C)"),
            ("oil_press_bar", "Oil pressure (bar)"), ("boost_bar", "Boost (bar)"),
            ("vib_rms_g", "Vibration (g RMS)")]
    fig, axes = plt.subplots(len(cols), 1, figsize=(11, 12), sharex=True)
    minutes = df["time_s"] / 60
    onset = df.index[df["fault"] != "none"]
    for ax, (c, label) in zip(axes, cols):
        ax.plot(minutes, df[c], lw=0.6, color="#2b6cb0")
        ax.set_ylabel(label, fontsize=9)
        ax.grid(alpha=0.3)
        if len(onset):
            ax.axvline(minutes[onset[0]], color="#c53030", ls="--", lw=1)
    fault = df["fault"].iloc[-1]
    axes[0].set_title(f"Synthetic engine data – {FAULTS[fault]}"
                      + ("  (red line = fault onset)" if len(onset) else ""))
    axes[-1].set_xlabel("Time (min)")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fault", default="none", choices=FAULTS.keys())
    ap.add_argument("--onset", type=float, default=0.5)
    ap.add_argument("--severity", type=float, default=1.0)
    ap.add_argument("--dt", type=float, default=1.0, help="sample period (s)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--all", action="store_true", help="generate every fault case")
    ap.add_argument("--plot", action="store_true")
    ap.add_argument("--out", default="../data/synthetic")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    cases = FAULTS.keys() if args.all else [args.fault]
    for i, fault in enumerate(cases):
        df = generate(fault, args.onset, args.severity, args.dt, args.seed + i)
        path = os.path.join(args.out, f"flight_{fault}.csv")
        df.round(3).to_csv(path, index=False)
        msg = f"{path}: {len(df)} samples"
        if args.plot:
            png = path.replace(".csv", ".png")
            plot(df, png)
            msg += f", plot {png}"
        print(msg)


if __name__ == "__main__":
    main()
