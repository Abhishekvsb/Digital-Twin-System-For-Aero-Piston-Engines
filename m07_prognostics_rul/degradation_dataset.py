"""
Run-to-failure degradation dataset (module M7).

To learn and test Remaining Useful Life (RUL) prediction we need engines that
wear out over many flights, with the true moment of failure known. Real
run-to-failure data from aero piston engines is not available, so this
script simulates a fleet.

Each engine flies missions until one of its parts reaches its failure limit.
Per part, wear follows a physically typical shape (all in flight hours):

  turbo       compressor efficiency loss, slowly accelerating   h = 1 - a t^1.4
  injector    deposit build-up, about linear                     h = 1 - a t
  cooling     radiator fouling, linear with random step events   h = 1 - a t - steps
  oil pump    wear, slow then accelerating                       h = 1 - a (e^(t/T) - 1)
  bearing     two-stage: nothing until a crack starts at a
              random time, then exponential friction growth      h = 1 + c (e^((t-t0)/T) - 1)

Spark plugs are left out: the M4 twin cannot observe their health (no torque
sensor), so their remaining life cannot be predicted from data; they stay on
scheduled replacement. A first version that included them had plugs end 75
of 100 engine lives, which hid every other part.

Every engine has its own rates (manufacturing spread), and every flight adds
wear in proportion to how hard it was: hot days and high cruise power wear
faster. A small random walk is added on top.

Failure limits are the health-factor values the M2 generator uses for a
fully developed fault (h_turbo 0.75, h_injector 0.80, h_cooling 0.45 ...).
The first part to cross its limit ends the engine's life; RUL at any flight
is the flight hours left until then.

What the twin would see: after each flight, the M4 online estimator gives
each health factor with an error. Its size per part is taken from the M4
health-estimation results (healthy-flight spread and end-of-flight error).

Output (not committed, rebuilt from the seed):
  data/synthetic_v2/rul/flights.csv   one row per (engine, flight)
  data/synthetic_v2/rul/engines.csv   one row per engine: life, failed part

Usage:
    python degradation_dataset.py            # 100 engines -> results/degradation_dataset.md
"""

import argparse
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DATA = os.path.join(HERE, "..", "data", "synthetic_v2", "rul")

PARTS = ["turbo", "injector", "cooling", "oil_pump", "bearing"]
FACTOR = {"turbo": "h_turbo", "injector": "h_injector", "cooling": "h_cooling", "oil_pump": "h_oil_pump",
          "bearing": "h_friction"}
LIMIT = {"turbo": 0.75, "injector": 0.80, "cooling": 0.45, "oil_pump": 0.35, "bearing": 1.60}
RISING = {"bearing"}                         # friction grows; all others fall
# observation error of the M4 estimate (1 sigma), from m04 results/health_estimation.md, rounded up
OBS_SD = {"turbo": 0.010, "injector": 0.015, "cooling": 0.012, "oil_pump": 0.006, "bearing": 0.040}
# median hours for each part to reach its limit on an average mission mix (assumed, see report)
MEDIAN_LIFE_H = {"turbo": 1300, "injector": 1500, "cooling": 1700, "oil_pump": 1900, "bearing": 1600}


def engine_params(rng):
    """Per-engine wear parameters (log-normal spread around the median lives)."""
    p = {}
    for part, med in MEDIAN_LIFE_H.items():
        life = med * rng.lognormal(0, 0.30)
        p[part] = {"life": life}
    p["bearing"]["t0"] = p["bearing"]["life"] * rng.uniform(0.4, 0.75)       # crack start
    p["cooling"]["step_rate"] = 1 / 600.0                                    # fouling events per hour
    p["bias"] = {part: rng.normal(0, OBS_SD[part] * 0.5) for part in PARTS}  # per-engine estimator bias
    return p


def shape(part, t, p):
    """Health factor after t hours of average wear (before steps and noise)."""
    q, lim = p[part], LIMIT[part]
    drop = 1 - lim if part not in RISING else lim - 1
    life = q["life"]
    if part == "turbo":
        x = drop * (t / life) ** 1.4
    elif part == "oil_pump":
        T = life / 2.0
        x = drop * (np.exp(t / T) - 1) / (np.exp(life / T) - 1)
    elif part == "bearing":
        t0, T = q["t0"], (life - q["t0"]) / 2.5
        x = drop * np.where(t > t0, (np.exp((t - t0) / T) - 1) / (np.exp((life - t0) / T) - 1), 0.0)
    else:
        x = drop * t / life
    return 1 + x if part in RISING else 1 - x


def mission(rng):
    """One mission: duration and how hard it is on the engine."""
    hours = float(rng.choice([4, 8, 12, 16, 20, 24], p=[0.1, 0.2, 0.25, 0.2, 0.15, 0.1]) * rng.uniform(0.85, 1.1))
    isa_dev = float(rng.uniform(-15, 20))
    power = float(rng.uniform(0.70, 0.90))                    # share of max continuous power in cruise
    severity = (1 + 0.012 * isa_dev) * (power / 0.8) ** 2      # hot and high-power flights wear faster
    return hours, isa_dev, power, severity


def simulate_engine(eid, seed, max_hours=6000):
    rng = np.random.default_rng([seed, eid])
    p = engine_params(rng)
    t_eff = 0.0                                # wear-equivalent hours
    hours = 0.0
    steps_cool = 0.0
    walk = {part: 0.0 for part in PARTS}
    rows = []
    flight = 0
    while hours < max_hours:
        dur, isa, power, sev = mission(rng)
        t_eff += dur * sev
        hours += dur
        flight += 1
        if rng.random() < dur * p["cooling"]["step_rate"]:
            steps_cool += rng.uniform(0.01, 0.04)
        true = {}
        for part in PARTS:
            walk[part] += rng.normal(0, 0.0015 * np.sqrt(dur / 10))
            h = shape(part, t_eff, p) + walk[part] - (steps_cool if part == "cooling" else 0.0)
            true[part] = h
        row = {"engine": eid, "flight": flight, "hours": round(hours, 2), "flight_hours": round(dur, 2),
               "isa_dev_c": round(isa, 1), "cruise_power": round(power, 3), "wear_rate": round(sev, 3)}
        for part in PARTS:
            row[f"{FACTOR[part]}_true"] = true[part]
            row[f"{FACTOR[part]}_est"] = true[part] + p["bias"][part] + rng.normal(0, OBS_SD[part])
            row[f"{FACTOR[part]}_sd"] = OBS_SD[part]
        rows.append(row)
        failed = [part for part in PARTS
                  if (true[part] >= LIMIT[part] if part in RISING else true[part] <= LIMIT[part])]
        if failed:
            break
    df = pd.DataFrame(rows)
    life = df["hours"].iloc[-1]
    df["rul_hours"] = life - df["hours"]
    df["failed_part"] = failed[0] if failed else "none"
    return df


def build(n_engines=100, seed=7, out=None):
    flights = pd.concat([simulate_engine(e, seed) for e in range(n_engines)], ignore_index=True)
    engines = flights.groupby("engine").agg(life_hours=("hours", "max"), flights=("flight", "max"),
                                            failed_part=("failed_part", "first"),
                                            mean_wear_rate=("wear_rate", "mean")).reset_index()
    engines["split"] = np.where(engines["engine"] < int(0.6 * n_engines), "train", "test")
    if out:
        os.makedirs(out, exist_ok=True)
        flights.round(5).to_csv(os.path.join(out, "flights.csv"), index=False)
        engines.to_csv(os.path.join(out, "engines.csv"), index=False)
    return flights, engines


def report(out, n_engines=100):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out, exist_ok=True)
    flights, engines = build(n_engines, out=OUT_DATA)

    fig, axes = plt.subplots(3, 2, figsize=(11, 10), sharex=True)
    axes.ravel()[-1].axis("off")
    for ax, part in zip(axes.ravel(), PARTS):
        col = FACTOR[part]
        for e in range(8):
            d = flights[flights["engine"] == e]
            ax.plot(d["hours"], d[f"{col}_est"], ".", ms=2, alpha=0.5)
            ax.plot(d["hours"], d[f"{col}_true"], lw=0.9, color="#2d3748", alpha=0.6)
        ax.axhline(LIMIT[part], color="#c53030", ls="--", lw=1)
        ax.set_title(f"{part} ({col}), failure limit {LIMIT[part]}", fontsize=9)
        ax.grid(alpha=0.3)
    axes[-1][0].set_xlabel("flight hours")
    axes[-2][1].set_xlabel("flight hours")
    axes[-2][1].xaxis.set_tick_params(labelbottom=True)
    fig.suptitle("8 engines: true health (lines) and what the twin estimates after each flight (dots)", fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "degradation_dataset.png"), dpi=100)
    plt.close(fig)

    counts = engines["failed_part"].value_counts()
    life = engines["life_hours"]
    corr = np.corrcoef(engines["mean_wear_rate"], life)[0, 1]
    md = ["# M7 Run-to-Failure Dataset – Results", "",
          f"{n_engines} simulated engines flown until the first part reaches its failure limit: "
          f"{len(flights):,} flights, {flights['flight_hours'].sum():,.0f} flight hours in total. "
          f"Engines 0-{int(0.6 * n_engines) - 1} are for training, the rest for testing.", "",
          "| Engine life (flight hours) | Value |", "|---|---|",
          f"| Shortest | {life.min():.0f} |", f"| Median | {life.median():.0f} |", f"| Longest | {life.max():.0f} |",
          f"| Flights per engine (median) | {engines['flights'].median():.0f} |", "",
          "The median part lives are assumptions. The fleet is run to failure without any maintenance "
          "(no cleaning, no part replaced), so lives are shorter than a maintained engine's. For testing RUL "
          "methods the spread between engines matters more than the level.", "",
          "**Which part failed first**", "", "| Part | Engines | Failure limit | Median life assumed (h) |",
          "|---|---|---|---|"]
    for part in PARTS:
        md.append(f"| {part} | {counts.get(part, 0)} | {FACTOR[part]} {'≥' if part in RISING else '≤'} "
                  f"{LIMIT[part]} | {MEDIAN_LIFE_H[part]} |")
    md += ["", "**What the twin sees** (error of the M4 estimate after each flight, 1 sigma, plus a fixed per-engine "
           "bias of up to about half of it)", "", "| Part | Error |", "|---|---|"]
    md += [f"| {part} | {OBS_SD[part]:.3f} |" for part in PARTS]
    wr = flights["wear_rate"]
    md += ["", f"One flight on a hot day at high power wears the engine up to {wr.max() / wr.min():.1f} times faster "
           "than a cool, low-power one. Over an engine's whole life the mission mix averages out (correlation "
           f"between an engine's average wear rate and its life: {corr:.2f}), so the spread between engines comes "
           "mostly from the parts themselves. A RUL method therefore has to learn each engine's own wear speed "
           "from its health history.", "", "![Degradation](degradation_dataset.png)", "",
           "**Limitations**", "",
           "- Wear shapes, median lives and spreads are assumptions chosen to be typical for these parts, not "
           "fleet statistics. They decide the numbers a RUL method can reach.",
           "- Parts wear independently. In a real engine a failing cooling system, for example, speeds up other wear.",
           "- Spark plugs are not in the dataset (not observable by the twin); they stay on scheduled replacement.",
           "- No maintenance actions (cleaning, replacing plugs). These reset a part's health and will be added "
           "if the decision support (M8) needs them.",
           "- The twin's estimate is modelled as truth plus noise and a bias; the full M4 estimator is not run "
           "on every one of these flights (it would take hours). Its error sizes come from the M4 results."]
    with open(os.path.join(out, "degradation_dataset.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engines", type=int, default=100)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()
    report(args.out, args.engines)


if __name__ == "__main__":
    main()
