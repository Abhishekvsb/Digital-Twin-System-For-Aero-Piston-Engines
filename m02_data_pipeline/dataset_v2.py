"""
Dataset v2: many physics-driven flights with mixed faults and sensor faults (module M2).

Built on generator_v2.py (the M3 engine model). Version 1 had one flight per
fault on one fixed mission. Dataset v2 has many flights, each with its own
mission and weather, and a scenario drawn at random:

  25 %  healthy
  35 %  one engine fault (F1-F6, F8)
  20 %  two engine faults at the same time, each with its own onset and severity
  20 %  a sensor fault (half of them on top of an engine fault)

Sensor faults (the engine is fine, the reading is not) are applied to the
recorded signals after the physics, as they would be in the aircraft:

  cht_stuck      CHT sensor freezes at its last good value
  oilp_dropout   oil pressure sensor reads 0 bar in short bursts, more often over time
  map_bias       manifold pressure sensor drifts low, up to -2 inHg
  rpm_noise      loose rpm pickup: noise grows to 10x normal

Fault onsets are drawn from 20-70 % of the flight and final severities from
0.3-1.0. Every flight stores the true health factors, the engine-fault label
(e.g. "turbo_degradation+oil_leak"), the sensor-fault label and the fault
severity, so M4-M7 can be trained and scored against ground truth.

Output: data/synthetic_v2/dataset/flight_NNNN.csv.gz (not committed, it is
reproducible from the seed) and manifest.csv (one row per flight).

Usage:
    python dataset_v2.py                     # 200 flights, 5 s samples
    python dataset_v2.py --flights 50 --dt 10
    python dataset_v2.py --report            # results/dataset_v2.md (superposition + sensor faults)
"""

import argparse
import os
from multiprocessing import Pool

import numpy as np
import pandas as pd

import generator_v2 as g

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE_FAULTS = [f for f in g.FAULTS if f != "none"]
SENSOR_FAULTS = {
    "cht_stuck": "CHT sensor stuck",
    "oilp_dropout": "Oil pressure sensor dropouts",
    "map_bias": "MAP sensor bias (drifts low)",
    "rpm_noise": "Noisy rpm pickup",
}


def apply_sensor_fault(df, kind, onset, severity, rng):
    """Corrupt one recorded signal after the physics. Returns (df, ramp)."""
    df = df.copy()
    n = len(df)
    k0 = int(onset * n)
    ramp = np.zeros(n)
    ramp[k0:] = np.linspace(0, severity, n - k0)
    if kind == "cht_stuck":
        df.loc[k0:, "cht_c"] = df["cht_c"].iloc[k0]
    elif kind == "oilp_dropout":
        burst_start = rng.random(n) < 0.01 * ramp
        drop = np.zeros(n, dtype=bool)
        for i in np.flatnonzero(burst_start):
            drop[i:i + rng.integers(1, 4)] = True
        df.loc[drop, "oil_press_bar"] = 0.0
    elif kind == "map_bias":
        df["map_inhg"] = df["map_inhg"] - 2.0 * ramp
    elif kind == "rpm_noise":
        df["rpm"] = df["rpm"] + rng.normal(0, 1, n) * g.NOISE["rpm"] * 9 * ramp
    else:
        raise ValueError(kind)
    return df, ramp


def draw_scenario(rng):
    """Random scenario: list of engine faults (name, onset, severity) and optional sensor fault."""
    u = rng.random()
    engine, sensor = [], None

    def one(name):
        return (name, float(rng.uniform(0.2, 0.7)), float(rng.uniform(0.3, 1.0)))

    if u < 0.25:
        pass
    elif u < 0.60:
        engine = [one(rng.choice(ENGINE_FAULTS))]
    elif u < 0.80:
        a, b = rng.choice(ENGINE_FAULTS, size=2, replace=False)
        engine = [one(a), one(b)]
    else:
        sensor = one(rng.choice(list(SENSOR_FAULTS)))
        if rng.random() < 0.5:
            engine = [one(rng.choice(ENGINE_FAULTS))]
    return engine, sensor


def make_flight(args):
    """One flight from its id: (flight id, seed0, dt) -> (DataFrame, manifest row)."""
    fid, seed0, dt = args
    seed = seed0 + fid
    rng = np.random.default_rng([seed, 99])
    engine, sensor = draw_scenario(rng)
    df = g.generate(engine or "none", dt=dt, seed=seed)
    df["sensor_fault"] = "none"
    if sensor:
        df, ramp = apply_sensor_fault(df, sensor[0], sensor[1], sensor[2], rng)
        df.loc[ramp > 0, "sensor_fault"] = sensor[0]
    df.insert(0, "flight_id", fid)
    row = {"flight_id": fid, "seed": seed, "minutes": round(len(df) * dt / 60, 1),
           "cruise_alt_m": round(df["altitude_m"].max()), "isa_dev_c": round(df["isa_dev_c"].iloc[0], 1),
           "engine_faults": "+".join(f[0] for f in engine) or "none",
           "onsets": ";".join(f"{f[1]:.2f}" for f in engine),
           "severities": ";".join(f"{f[2]:.2f}" for f in engine),
           "sensor_fault": sensor[0] if sensor else "none",
           "sensor_onset": round(sensor[1], 2) if sensor else "",
           "sensor_severity": round(sensor[2], 2) if sensor else ""}
    return df, row


def build(n_flights=200, seed0=10_000, dt=5.0, out=None, workers=None):
    """Generate the dataset. Writes CSVs if out is given; returns (flights, manifest)."""
    jobs = [(i, seed0, dt) for i in range(n_flights)]
    with Pool(workers or min(8, os.cpu_count() or 1)) as pool:
        res = pool.map(make_flight, jobs)
    flights = [r[0] for r in res]
    manifest = pd.DataFrame([r[1] for r in res])
    if out:
        os.makedirs(out, exist_ok=True)
        for df in flights:
            df.round(3).to_csv(os.path.join(out, f"flight_{df['flight_id'].iloc[0]:04d}.csv.gz"), index=False)
        manifest.to_csv(os.path.join(out, "manifest.csv"), index=False)
    return flights, manifest


SIGNALS = ["fuel_flow_lph", "egt_c", "cht_c", "oil_temp_c", "oil_press_bar", "vib_rms_g", "power_kw"]


def _cruise_end(df, dt):
    return df[df["phase"] == "cruise"].tail(int(300 / dt))[SIGNALS].mean()


def superposition(dt=5.0, seed=7):
    """Is a double fault the sum of the two single faults? Same mission, onset 0.3, full severity."""
    healthy = _cruise_end(g.generate(dt=dt, seed=seed), dt)
    single = {f: _cruise_end(g.generate(f, onset=0.3, dt=dt, seed=seed), dt) - healthy for f in ENGINE_FAULTS}
    pairs = [("turbo_degradation", "injector_clog"), ("injector_clog", "spark_plug"),
             ("turbo_degradation", "spark_plug"), ("cooling_fault", "bearing_wear"),
             ("oil_leak", "bearing_wear"), ("turbo_degradation", "cooling_fault")]
    rows = []
    for a, b in pairs:
        both = _cruise_end(g.generate([(a, 0.3, 1.0), (b, 0.3, 1.0)], dt=dt, seed=seed), dt) - healthy
        summ = single[a] + single[b]
        worst = max(SIGNALS, key=lambda c: abs(both[c] - summ[c]))
        rows.append({"pair": f"{a} + {b}", "signal": worst, "sum_of_singles": summ[worst],
                     "double_fault": both[worst], "power_sum": summ["power_kw"], "power_both": both["power_kw"]})
    return pd.DataFrame(rows)


def plot_sensor_faults(path, dt=5.0, seed=11):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    base = g.generate(dt=dt, seed=seed)
    col = {"cht_stuck": ("cht_c", "CHT (°C)"), "oilp_dropout": ("oil_press_bar", "Oil pressure (bar)"),
           "map_bias": ("map_inhg", "MAP (inHg)"), "rpm_noise": ("rpm", "RPM")}
    fig, axes = plt.subplots(4, 1, figsize=(11, 9), sharex=True)
    m = base["time_s"] / 60
    for ax, kind in zip(axes, SENSOR_FAULTS):
        bad, _ = apply_sensor_fault(base, kind, 0.35, 1.0, np.random.default_rng(1))
        c, lab = col[kind]
        ax.plot(m, base[c], lw=0.6, color="#2b6cb0", label="true value")
        ax.plot(m, bad[c], lw=0.9, color="#c53030", label=SENSOR_FAULTS[kind])
        ax.set_ylabel(lab, fontsize=9)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8, loc="lower left")
    axes[0].set_title("Sensor faults in dataset v2 (onset at 35 % of the flight)")
    axes[-1].set_xlabel("Time (min)")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def report(out, n_flights=200, dt=5.0):
    os.makedirs(out, exist_ok=True)
    flights, man = build(n_flights, dt=dt)
    plot_sensor_faults(os.path.join(out, "dataset_v2_sensor_faults.png"))
    sp = superposition(dt)

    def kind(r):
        n_eng = 0 if r["engine_faults"] == "none" else r["engine_faults"].count("+") + 1
        if r["sensor_fault"] != "none":
            return "sensor fault + engine fault" if n_eng else "sensor fault only"
        return {0: "healthy", 1: "one engine fault", 2: "two engine faults"}[n_eng]

    man["scenario"] = man.apply(kind, axis=1)
    samples = sum(len(f) for f in flights)
    faulty = sum(((f["fault"] != "none") | (f["sensor_fault"] != "none")).sum() for f in flights)
    hours = man["minutes"].sum() / 60
    md = ["# M2 Dataset v2 – Results", "",
          f"{n_flights} flights from the physics-driven generator v2, {dt:.0f} s samples, "
          f"{hours:.0f} flight hours, {samples:,} samples ({100 * faulty / samples:.0f} % of samples come after "
          "a fault onset). Every flight has its own mission and weather.", "",
          "**Scenarios**", "", "| Scenario | Flights |", "|---|---|"]
    for s in ["healthy", "one engine fault", "two engine faults", "sensor fault only", "sensor fault + engine fault"]:
        md.append(f"| {s} | {(man['scenario'] == s).sum()} |")
    counts = {f: man["engine_faults"].str.split("+").apply(lambda x: f in x).sum() for f in ENGINE_FAULTS}
    md += ["", "**Flights containing each fault**", "", "| Fault | Flights |", "|---|---|"]
    md += [f"| {g.FAULTS[f]} | {c} |" for f, c in counts.items()]
    md += [f"| {v} (sensor) | {(man['sensor_fault'] == k).sum()} |" for k, v in SENSOR_FAULTS.items()]
    md += ["", "| Mission spread | min | mean | max |", "|---|---|---|---|"]
    for c, lab in [("minutes", "Flight length (min)"), ("cruise_alt_m", "Cruise altitude (m)"),
                   ("isa_dev_c", "ISA deviation (°C)")]:
        md.append(f"| {lab} | {man[c].min():.0f} | {man[c].mean():.0f} | {man[c].max():.0f} |")
    md += ["", "**Do two faults simply add up?** Change at the end of cruise vs a healthy flight on the same "
           "mission; the signal where the double fault differs most from the sum of the two single faults:", "",
           "| Faults together | Signal | Sum of singles | Double fault | Power, sum of singles (kW) | "
           "Power, double fault (kW) |", "|---|---|---|---|---|---|"]
    for _, r in sp.iterrows():
        md.append(f"| {r['pair']} | {r['signal']} | {r['sum_of_singles']:+.2f} | {r['double_fault']:+.2f} | "
                  f"{r['power_sum']:+.1f} | {r['power_both']:+.1f} |")
    gap = (sp["double_fault"] - sp["sum_of_singles"]).abs() / sp["sum_of_singles"].abs()
    md += ["", f"In this model two faults add up closely: the largest gap is {100 * gap.max():.0f} % of the "
           "change. Faults in different systems (cooling + bearing, oil + bearing) add up almost exactly. "
           "Faults acting on the same combustion (turbo, injector, spark plug) lose slightly less power together "
           "than the sum, because each one shifts the operating point the other acts on. Even when "
           "signatures add up, a classifier trained only on single faults has never seen the combined "
           "pattern, so it may name only one of them. M6 will be re-trained and re-scored on this "
           "dataset (planned 23 Dec) and should be able to name more than one fault.", "",
           "![Sensor faults](dataset_v2_sensor_faults.png)", "",
           "Sensor faults change one reading while every other sensor and the physics stay healthy. That is "
           "how the Digital Twin can tell them apart from engine faults: an engine fault moves several "
           "sensors in a pattern the model predicts, a sensor fault breaks that pattern.", "",
           "**Limitations**", "",
           "- All physics assumptions of M3 and generator v2 apply. Nothing is validated on a real engine.",
           "- Fault progressions are linear in time; real wear can be faster or step-like.",
           "- Scenario shares and fault sizes are design choices, not real fault statistics. Real fleets "
           "see far more healthy hours, so detection rates measured here will be optimistic for false alarms.",
           "- The CSV files are not committed; `python dataset_v2.py` rebuilds exactly the same dataset."]
    with open(os.path.join(out, "dataset_v2.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--flights", type=int, default=200)
    ap.add_argument("--dt", type=float, default=5.0)
    ap.add_argument("--seed", type=int, default=10_000)
    ap.add_argument("--report", action="store_true", help="write results/dataset_v2.md")
    ap.add_argument("--out", default=os.path.join(HERE, "..", "data", "synthetic_v2", "dataset"))
    args = ap.parse_args()
    if args.report:
        report(os.path.join(HERE, "results"), args.flights, args.dt)
        return
    _, man = build(args.flights, args.seed, args.dt, out=args.out)
    print(f"{len(man)} flights written to {args.out}")
    print(man["engine_faults"].value_counts().head(10).to_string())


if __name__ == "__main__":
    main()
