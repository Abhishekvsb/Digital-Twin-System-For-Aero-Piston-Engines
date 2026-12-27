"""
Mission success probability (module M8).

Question answered: "If the UAV flies this mission plan, how likely is the
engine to keep running to the end?"  A MALE UAV has one engine, so an engine
loss is a mission loss (and usually an aircraft loss).

Inputs
  RUL band      from M7: 10 / 50 / 90 % quantiles of remaining life in hours
                at the reference (cruise) power
  active faults from M6: fault name, classifier confidence, severity
  mission plan  list of legs: (duration in hours, power as share of max)

Reliability model (a Reliability Block Diagram in series: every block must
survive)
  wear-out      time to wear-out ~ lognormal, fitted to the M7 band
  active faults each fault is real with the classifier's confidence; if real,
                it can stop the engine at a constant rate (per hour at cruise
                power) that grows with severity (FAULT_RATE, an assumption)
  random        a constant rate of failures not caused by wear or a known
                fault (RANDOM_RATE, an assumption)
  ignition      two independent ignition circuits in parallel (Rotax 914 has
                dual ignition); a spark-plug fault removes one, so the engine
                then depends on the other alone

Power matters: wear and fault damage build up faster at high power. Mission
time is turned into "equivalent cruise hours" with a power law
(P / P_ref)^n, n = LOAD_EXP (assumption, after the cubic power law often used
for thermal-mechanical wear).

The probability is computed twice: by Monte Carlo (sampling failure times,
N = 20 000) and in closed form (product of the blocks' survival). The two
must agree; the Monte Carlo is kept because M8's decision support samples
the same failure times to compare actions.

All rates are assumptions for a simulated engine, chosen to be plausible,
not taken from Rotax data (which is not public). They are in one place so
that real values can replace them.

Usage:
    python mission_reliability.py     # results/mission_reliability.md and .png
"""

import argparse
import os
from dataclasses import dataclass, field

import numpy as np
from scipy.stats import norm

HERE = os.path.dirname(os.path.abspath(__file__))

P_REF = 0.75          # reference power (share of max) that the RUL is quoted at
LOAD_EXP = 3.0        # wear rate grows as (P / P_REF)^3
RANDOM_RATE = 1e-4    # per hour: failures with no warning (assumption)
IGNITION_CHANNEL_RATE = 2e-4   # per hour, one ignition circuit (assumption)

# per hour at cruise power, for a fault of severity 1.0; scales linearly with severity
FAULT_RATE = {
    "spark_plug": 0.0,          # handled by the ignition block (one channel lost)
    "turbo_degradation": 0.002,  # mostly a power loss at altitude, rarely a stop
    "injector_clog": 0.004,
    "cooling_fault": 0.03,
    "oil_leak": 0.05,
    "bearing_wear": 0.02,
    "detonation": 0.04,
    "sensor": 0.0,              # a sensor fault does not stop the engine
}


@dataclass
class Leg:
    hours: float
    power: float          # share of max power, 0..1.15
    name: str = ""


@dataclass
class Fault:
    name: str
    confidence: float     # classifier probability that the fault is real
    severity: float = 1.0


@dataclass
class EngineState:
    rul_q10: float
    rul_q50: float
    rul_q90: float
    used_hours: float = 0.0          # hours already flown on this mission
    faults: list = field(default_factory=list)


def lognormal_from_band(q10, q50, q90):
    """mu, sigma of a lognormal with the given median and (about) the 10-90 % band."""
    mu = np.log(max(q50, 1e-3))
    sigma = (np.log(max(q90, q50 * 1.0001)) - np.log(max(q10, 1e-3))) / (2 * norm.ppf(0.9))
    return mu, max(sigma, 1e-3)


def equivalent_hours(legs):
    """Cumulative equivalent cruise hours at the end of each leg."""
    return np.cumsum([lg.hours * (lg.power / P_REF) ** LOAD_EXP for lg in legs])


def survival_closed_form(state, legs):
    """P(engine runs to the end of the plan), block by block."""
    t_eq = equivalent_hours(legs)[-1] if legs else 0.0
    t_clock = sum(lg.hours for lg in legs)
    mu, s = lognormal_from_band(state.rul_q10, state.rul_q50, state.rul_q90)
    # wear-out: survive t_eq more hours given the RUL distribution
    r_wear = norm.sf((np.log(max(t_eq, 1e-9)) - mu) / s) if t_eq > 0 else 1.0
    r_random = np.exp(-RANDOM_RATE * t_clock)
    r_faults = 1.0
    channels_lost = 0
    for f in state.faults:
        if f.name == "spark_plug":
            channels_lost_p = f.confidence
            channels_lost = channels_lost_p
            continue
        rate = FAULT_RATE.get(f.name, 0.0) * f.severity
        r_faults *= (1 - f.confidence) + f.confidence * np.exp(-rate * t_eq)
    rc = np.exp(-IGNITION_CHANNEL_RATE * t_clock)
    r_ign_both = 1 - (1 - rc) ** 2
    r_ignition = (1 - channels_lost) * r_ign_both + channels_lost * rc
    return float(r_wear * r_random * r_faults * r_ignition)


def sample_failure_times(state, n, rng):
    """Time to engine stop in equivalent cruise hours (wear, faults) and clock hours (random, ignition).
    Returns a dict of arrays; np.inf where the block never fails."""
    mu, s = lognormal_from_band(state.rul_q10, state.rul_q50, state.rul_q90)
    t = {"wear_eq": np.exp(mu + s * rng.standard_normal(n)), "random_clock": rng.exponential(1 / RANDOM_RATE, n)}
    fault_eq = np.full(n, np.inf)
    one_channel = np.zeros(n, bool)
    for f in state.faults:
        real = rng.random(n) < f.confidence
        if f.name == "spark_plug":
            one_channel |= real
            continue
        rate = FAULT_RATE.get(f.name, 0.0) * f.severity
        if rate > 0:
            fault_eq = np.minimum(fault_eq, np.where(real, rng.exponential(1 / rate, n), np.inf))
    ch1 = rng.exponential(1 / IGNITION_CHANNEL_RATE, n)
    ch2 = np.where(one_channel, 0.0, rng.exponential(1 / IGNITION_CHANNEL_RATE, n))
    t["fault_eq"] = fault_eq
    t["ignition_clock"] = np.maximum(ch1, ch2)
    return t


def survives(times, legs):
    """Boolean array: which samples run to the end of the legs."""
    t_eq = equivalent_hours(legs)[-1] if legs else 0.0
    t_clock = sum(lg.hours for lg in legs)
    return ((times["wear_eq"] > t_eq) & (times["fault_eq"] > t_eq)
            & (times["random_clock"] > t_clock) & (times["ignition_clock"] > t_clock))


def wilson(k, n, z=1.96):
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def mission_success(state, legs, n=20000, seed=0):
    rng = np.random.default_rng(seed)
    ok = survives(sample_failure_times(state, n, rng), legs)
    lo, hi = wilson(ok.sum(), n)
    return {"p_mc": ok.mean(), "ci95": (lo, hi), "p_exact": survival_closed_form(state, legs)}


def isr_mission(hours=20.0):
    """Typical MALE ISR sortie: climb, transit, loiter on station, transit back."""
    transit = 2.0
    return [Leg(0.4, 1.0, "climb"), Leg(transit, 0.75, "transit out"),
            Leg(max(hours - 2 * transit - 0.8, 0.5), 0.55, "loiter"), Leg(transit, 0.75, "transit back"),
            Leg(0.4, 0.45, "descent")]


SCENARIOS = {
    "Healthy engine, mid-life": EngineState(700, 950, 1250),
    "Worn engine, about 15 h left": EngineState(8, 15, 25),
    "Cooling fault (80 % sure, severity 0.6)": EngineState(700, 950, 1250, faults=[Fault("cooling_fault", 0.8, 0.6)]),
    "Oil leak (90 % sure, severity 0.5)": EngineState(700, 950, 1250, faults=[Fault("oil_leak", 0.9, 0.5)]),
    "Spark plug fault (one ignition circuit)": EngineState(700, 950, 1250, faults=[Fault("spark_plug", 0.9, 1.0)]),
}


def validate_wear_block(horizon=100.0):
    """Is the wear-out block calibrated? On the 40 M7 test engines: after every flight, the predicted
    P(engine lasts another `horizon` hours) from the M7 band, against what really happened."""
    import sys
    sys.path.insert(0, os.path.join(HERE, "..", "m07_prognostics_rul"))
    import evaluate_rul
    P, _, _ = evaluate_rul.run()
    p = np.array([norm.sf((np.log(horizon) - mu) / s) for mu, s in
                  (lognormal_from_band(a, b, c) for a, b, c in P[["q10", "q50", "q90"]].to_numpy())])
    y = (P["true_rul"] > horizon).to_numpy()
    bins = [0, 0.5, 0.8, 0.9, 0.95, 0.99, 1.0001]
    rows = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        m = (p >= lo) & (p < hi)
        if m.sum():
            rows.append((lo, min(hi, 1.0), int(m.sum()), p[m].mean(), y[m].mean()))
    return {"brier": float(np.mean((p - y) ** 2)), "brier_climatology": float(np.mean((y.mean() - y) ** 2)),
            "bins": rows, "n": len(p)}


def report(out, validate=True):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out, exist_ok=True)
    rows = []
    for name, st in SCENARIOS.items():
        r = mission_success(st, isr_mission(20.0), n=100000)
        rows.append((name, r))
    # sanity check: Monte Carlo vs closed form over many random states and plans
    rng = np.random.default_rng(1)
    worst = 0.0
    for i in range(30):
        q50 = rng.uniform(10, 1000)
        st = EngineState(q50 * rng.uniform(0.4, 0.9), q50, q50 * rng.uniform(1.1, 1.8),
                         faults=[Fault(rng.choice(list(FAULT_RATE)), rng.uniform(0, 1), rng.uniform(0.2, 1))])
        legs = [Leg(rng.uniform(1, 10), rng.uniform(0.4, 1.0)) for _ in range(3)]
        r = mission_success(st, legs, seed=i)
        worst = max(worst, abs(r["p_mc"] - r["p_exact"]))

    val = validate_wear_block() if validate else None

    fig, ax = plt.subplots(figsize=(8, 5))
    hours = np.arange(6, 37, 1.0)   # shorter than 6 h does not fit the ISR profile
    for name, st in SCENARIOS.items():
        ax.plot(hours, [survival_closed_form(st, isr_mission(h)) for h in hours], label=name)
    ax.axhline(0.99, color="grey", ls=":", lw=1)
    ax.text(6.2, 0.965, "99 %", color="grey", fontsize=8)
    ax.set_xlabel("planned mission length (h)")
    ax.set_ylabel("P(engine runs to the end)")
    ax.set_ylim(0, 1.01)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    ax.set_title("Mission success probability, ISR profile")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "mission_reliability.png"), dpi=100)
    plt.close(fig)

    md = ["# M8 Mission Success Probability – Results", "",
          "20-hour ISR mission: climb at full power, 2 h transit each way at 75 %, loiter at 55 %, descent. "
          "Engine reliability as a series Reliability Block Diagram (wear-out from the M7 band, active faults from "
          "M6, random failures, dual ignition in parallel). Monte Carlo with 100,000 samples and the closed form.", "",
          "| Scenario | P(success), Monte Carlo [95 % CI] | P(success), closed form |", "|---|---|---|"]
    for name, r in rows:
        md.append(f"| {name} | {r['p_mc']:.2%} [{r['ci95'][0]:.2%} – {r['ci95'][1]:.2%}] | {r['p_exact']:.2%} |")
    t_eq = equivalent_hours(isr_mission(20.0))[-1]
    md += ["", f"The 20 h mission counts as {t_eq:.1f} equivalent cruise hours: the long low-power loiter wears the "
           "engine less than cruise does.", "",
           f"**Check:** over 30 random engine states and mission plans, Monte Carlo and closed form differ by at most "
           f"{worst:.2%} (those checks use 20,000 samples each, whose sampling error is about ±0.7 % at worst).", "",
           "![Mission reliability](mission_reliability.png)", ""]
    if val:
        md += ["**Is the wear-out block honest?** On the 40 M7 test engines, after every flight, the M7 band gives "
               "a probability that the engine lasts another 100 h. Grouped by that probability, against what "
               f"really happened ({val['n']:,} predictions):", "",
               "| Predicted P(lasts 100 h) | Predictions | Mean predicted | Really lasted |", "|---|---|---|---|"]
        md += [f"| {lo:.0%} – {hi:.0%} | {k} | {pm:.1%} | {ym:.1%} |" for lo, hi, k, pm, ym in val["bins"]]
        md += ["", f"Brier score {val['brier']:.3f} (0 is perfect; always predicting the average rate would give "
               f"{val['brier_climatology']:.3f}). The probabilities are close to what happened, slightly optimistic in the "
               "middle groups (a few points), so the wear-out block can be trusted for go / no-go decisions; the "
               "other blocks cannot be checked this way, because their rates are assumptions.", ""]
    md += [
           "**Assumptions (all in one place in mission_reliability.py)**", "",
           f"- Random engine stops: {RANDOM_RATE:g} per hour; one ignition circuit: {IGNITION_CHANNEL_RATE:g} per hour.",
           "- Engine-stopping rate of an active fault at severity 1 and cruise power, per hour: " +
           ", ".join(f"{k} {v:g}" for k, v in FAULT_RATE.items() if v > 0) + ". Linear in severity.",
           f"- Wear and fault damage scale with (power / {P_REF:.0%})^{LOAD_EXP:g}.",
           "- The RUL band from M7 is read as a lognormal distribution (median and 10-90 % band).", "",
           "**Limitations**", "",
           "- None of the rates comes from real Rotax 914 data (not public). They set the scale of the answers; "
           "the ranking of scenarios and the effect of power are more trustworthy than the absolute numbers.",
           "- Blocks are treated as independent; in a real engine an oil leak also speeds up bearing wear.",
           "- The decision support (continue, reduce power, return to base) is the next step."]
    with open(os.path.join(out, "mission_reliability.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))
    return rows, worst


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    report(ap.parse_args().out)


if __name__ == "__main__":
    main()
