"""
Scenario study: does the decision support pay off? (module M8)

1,000 simulated missions reach the decision point (6 h on station in a 20 h
mission, 2 h from base). Each has a hidden TRUE engine state; the twin only
sees ESTIMATES of it, with the errors measured earlier in this project:

  true state      60 % healthy, 10 % worn (5-40 h of life left), 25 % a real
                  fault (cooling, oil leak, turbo, spark plug, bearing), 5 %
                  a sensor fault that the classifier mistakes for an engine fault
  twin estimate   health factors +/- 0.03 (M4), RUL band with the M7 spread
                  (lognormal, sigma 0.35, calibrated band), fault confidence
                  0.6-0.95 for real faults, 0.3-0.7 for the sensor false alarms
  truth model     the same reliability model, but each mission's true failure
                  rates are the assumed ones times a random factor between
                  0.5 and 2 (the twin's rates are not exactly right)

Four policies choose an option for every mission:
  always continue       ignore the twin
  abort on any alert    return to base whenever a fault is reported or the
                        predicted median RUL is under 50 h (a cautious rule)
  twin decision         decision.py (expected value)
  oracle                best option knowing the true state (upper bound)

Each choice is scored with the TRUE state: chance of losing the aircraft and
loiter hours delivered (expected values, so no extra sampling noise).

Usage:
    python scenario_study.py      # results/scenario_study.md and .png (about 1 minute)
"""

import argparse
import contextlib
import os
from functools import lru_cache

import numpy as np
import pandas as pd

import decision as dc
import mission_reliability as mr

HERE = os.path.dirname(os.path.abspath(__file__))
N_MISSIONS = 1000
RUL_SIGMA = 0.35
FAULTS = {  # name: (health factor seen by the M3 model, range of true values)
    "cooling_fault": ("h_cooling", (0.3, 0.8)),
    "oil_leak": (None, None),
    "turbo_degradation": ("h_turbo", (0.65, 0.9)),
    "spark_plug": ("h_combustion", (0.9, 0.95)),
    "bearing_wear": (None, None),
}
_CHECK = None


def check():
    global _CHECK
    if _CHECK is None:
        _CHECK = dc.EngineCheck()
    return _CHECK


@lru_cache(maxsize=None)
def _leg(hours, power, alt, kind, hcool, hturbo, hcomb):
    return check().leg(dc.PlanLeg(hours, power, alt, kind), dc.Health(h_turbo=hturbo, h_combustion=hcomb,
                                                                      h_cooling=hcool))


def _r(x):
    return round(float(x), 2)


@contextlib.contextmanager
def rates(scale):
    """Temporarily scale every failure rate (the truth differs from the twin's assumptions)."""
    saved = (dict(mr.FAULT_RATE), mr.RANDOM_RATE, mr.IGNITION_CHANNEL_RATE, dc.OVERTEMP_RATE, dc.SHORTFALL_RATE)
    try:
        for k in mr.FAULT_RATE:
            mr.FAULT_RATE[k] *= scale
        mr.RANDOM_RATE *= scale
        mr.IGNITION_CHANNEL_RATE *= scale
        dc.OVERTEMP_RATE *= scale
        dc.SHORTFALL_RATE *= scale
        yield
    finally:
        mr.FAULT_RATE.clear()
        mr.FAULT_RATE.update(saved[0])
        mr.RANDOM_RATE, mr.IGNITION_CHANNEL_RATE, dc.OVERTEMP_RATE, dc.SHORTFALL_RATE = saved[1:]


def p_safe(state, health, legs):
    """Same calculation as decision.evaluate, for one option (cached engine checks)."""
    chk = [_leg(_r(lg.hours), _r(lg.power), lg.alt_m, lg.kind, _r(health.h_cooling), _r(health.h_turbo),
                _r(health.h_combustion)) for lg in legs]
    p = mr.survival_closed_form(state, [mr.Leg(lg.hours, min(lg.power, 1.15)) for lg in legs])
    hot = sum(lg.hours for lg, c in zip(legs, chk) if c["over_limit"])
    short = sum(lg.hours for lg, c in zip(legs, chk) if c["shortfall_kw"] > 0.5)
    return p * np.exp(-dc.OVERTEMP_RATE * hot) * np.exp(-dc.SHORTFALL_RATE * short)


def make_mission(rng):
    """Returns (true state, true health, twin's state, twin's health, kind)."""
    u = rng.random()
    rul = rng.uniform(300, 1500)
    true_h, faults_true, faults_seen = dc.Health(), [], []
    kind = "healthy"
    if u < 0.10:
        kind, rul = "worn", rng.uniform(5, 40)
    elif u < 0.35:
        name = rng.choice(list(FAULTS))
        kind = name
        sev = rng.uniform(0.3, 1.0)
        attr, rng_h = FAULTS[name]
        if attr:
            v = rng.uniform(*rng_h)
            setattr(true_h, attr, v)
            sev = (1 - v) / (1 - rng_h[0]) if name != "spark_plug" else 1.0
        faults_true = [mr.Fault(name, 1.0, sev)]
        faults_seen = [mr.Fault(name, rng.uniform(0.6, 0.95), float(np.clip(sev + rng.normal(0, 0.1), 0.05, 1)))]
    elif u < 0.40:
        kind = "sensor false alarm"
        faults_seen = [mr.Fault(rng.choice(["cooling_fault", "oil_leak"]), rng.uniform(0.3, 0.7), rng.uniform(0.2, 0.6))]
    true_state = mr.EngineState(rul * 0.99, rul, rul * 1.01, faults=faults_true)
    est = rul * np.exp(rng.normal(0, RUL_SIGMA * 0.6))
    k = np.exp(1.2816 * RUL_SIGMA)
    seen_state = mr.EngineState(est / k, est, est * k, faults=faults_seen)
    seen_h = dc.Health(**{a: float(np.clip(getattr(true_h, a) + rng.normal(0, 0.03), 0.2, 1.05))
                          for a in ("h_turbo", "h_injector", "h_combustion", "h_cooling")})
    if kind == "sensor false alarm":
        seen_h.h_cooling = float(np.clip(1 - rng.uniform(0.0, 0.15), 0.2, 1.0))
    return true_state, true_h, seen_state, seen_h, kind


def run(n=N_MISSIONS, seed=11, loss=dc.AIRCRAFT_LOSS):
    rng = np.random.default_rng(seed)
    remaining = dc.isr_from()
    opts = dc.options(remaining, 2.0)
    value = {k: sum(lg.value for lg in v) for k, v in opts.items()}
    rows = []
    for i in range(n):
        ts, th, ss, sh, kind = make_mission(rng)
        scale = float(np.exp(rng.uniform(np.log(0.5), np.log(2.0))))
        seen = {k: p_safe(ss, sh, legs) for k, legs in opts.items()}
        with rates(scale):
            truth = {k: p_safe(ts, th, legs) for k, legs in opts.items()}
        twin = max(opts, key=lambda k: seen[k] * value[k] - (1 - seen[k]) * loss)
        alert = bool(ss.faults) or ss.rul_q50 < 50
        choice = {"always continue": "continue", "abort on any alert": "return to base" if alert else "continue",
                  "twin decision": twin,
                  "oracle": max(opts, key=lambda k: truth[k] * value[k] - (1 - truth[k]) * loss)}
        for pol, c in choice.items():
            rows.append({"mission": i, "kind": kind, "policy": pol, "option": c, "p_loss": 1 - truth[c],
                         "loiter_h": truth[c] * value[c], "aborted": value[c] == 0,
                         "continue_safe": truth["continue"] > 0.995})
    return pd.DataFrame(rows), value["continue"]


def summary(df, full):
    g = df.groupby("policy", sort=False)
    out = pd.DataFrame({"aircraft lost per 1,000 missions": g["p_loss"].mean() * 1000,
                        "loiter hours delivered (share of plan)": g["loiter_h"].mean() / full,
                        "missions aborted": g["aborted"].mean(),
                        "aborts that were not needed": g.apply(lambda d: (d["aborted"] & d["continue_safe"]).mean()
                                                                / max(d["aborted"].mean(), 1e-9), include_groups=False)})
    return out


def report(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out, exist_ok=True)
    df, full = run()
    s = summary(df, full)
    by_kind = df.pivot_table(index="kind", columns="policy", values="p_loss", aggfunc="mean", sort=False) * 1000
    by_kind = by_kind[list(s.index)]
    counts = df[df["policy"] == "oracle"]["kind"].value_counts()
    sens = []
    for loss in (100, 300, 1000):
        d2, _ = run(loss=loss)
        r = summary(d2, full).loc["twin decision"]
        sens.append((loss, r.iloc[0], r.iloc[1], r.iloc[2]))
    twin_opts = df[df["policy"] == "twin decision"].groupby("kind")["option"].agg(
        lambda x: ", ".join(f"{k} {v:.0%}" for k, v in x.value_counts(normalize=True).items()))

    fig, ax = plt.subplots(figsize=(7, 5))
    colors = {"always continue": "#e53e3e", "abort on any alert": "#d69e2e", "twin decision": "#2b6cb0",
              "oracle": "#38a169"}
    for pol, r in s.iterrows():
        ax.scatter(r.iloc[1] * 100, r.iloc[0], s=120, color=colors[pol], label=pol, zorder=3)
    ax.set_xlabel("loiter hours delivered (% of plan)")
    ax.set_ylabel("aircraft lost per 1,000 missions")
    ax.set_title("Safety vs mission value, 1,000 simulated missions")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(out, "scenario_study.png"), dpi=100)
    plt.close(fig)

    tw, ac, ab, orc = (s.loc[k] for k in ("twin decision", "always continue", "abort on any alert", "oracle"))
    md = ["# M8 Scenario Study – Results", "",
          f"{N_MISSIONS:,} simulated missions at the decision point (6 h on station in a 20 h mission, 2 h from base). "
          "Hidden true engine states; the twin sees estimates with the errors measured in M4, M6 and M7; the true "
          "failure rates differ from the twin's by a factor of 0.5–2 per mission. See scenario_study.py.", "",
          "Missions by true state: " + ", ".join(f"{k} {v}" for k, v in counts.items()) + ".", "",
          "| Policy | Aircraft lost per 1,000 missions | Loiter hours delivered | Missions aborted | "
          "Aborts that were not needed |", "|---|---|---|---|---|"]
    for pol, r in s.iterrows():
        md.append(f"| {pol} | {r.iloc[0]:.1f} | {r.iloc[1]:.1%} | {r.iloc[2]:.1%} | {r.iloc[3]:.0%} |")
    md += ["", "Aircraft lost per 1,000 missions, by true engine state:", "",
           "| True state | " + " | ".join(by_kind.columns) + " |", "|---|" + "---|" * len(by_kind.columns)]
    for k, r in by_kind.iterrows():
        md.append(f"| {k} | " + " | ".join(f"{v:.1f}" for v in r) + " |")
    md += ["", "What the twin chose, by true state:", "", "| True state | Twin decisions |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in twin_opts.items()]
    md += ["", "![Scenario study](scenario_study.png)", "",
           "**Sensitivity to the aircraft value** (twin decision):", "",
           "| Aircraft value (loiter hours) | Lost per 1,000 | Loiter hours delivered | Aborted |", "|---|---|---|---|"]
    md += [f"| {lv} | {a:.1f} | {b:.1%} | {c:.1%} |" for lv, a, b, c in sens]
    md += ["", "**What this means**", "",
           f"- The twin cuts aircraft losses from {ac.iloc[0]:.1f} to {tw.iloc[0]:.1f} per 1,000 missions compared "
           f"with ignoring it, while delivering {tw.iloc[1]:.0%} of the planned loiter hours "
           f"(ignoring it: {ac.iloc[1]:.0%}).",
           f"- The cautious rule (abort on any alert) loses {ab.iloc[0]:.1f} per 1,000 and delivers {ab.iloc[1]:.0%}: "
           f"it aborts {ab.iloc[2]:.0%} of missions, and {ab.iloc[3]:.0%} of those aborts were not needed. The "
           "twin can tell a spark plug fault or a mildly worn turbo (fly on, perhaps at lower power) from an oil "
           "leak (go home).",
           f"- The oracle, which knows the true state, loses {orc.iloc[0]:.1f} per 1,000: the gap to the twin is the "
           "price of estimation errors and wrong rate assumptions.",
           "- A higher aircraft value makes the twin more cautious, as it should.",
           "- Where the twin is weakest: (1) spark plug faults. The lower combustion efficiency leaves the engine "
           "just short of 75 % power at 4,500 m for the transit home, and whether it is short lies within the "
           "health estimate's error (±0.03), so the twin sometimes continues when it should reduce power. "
           "(2) Sensor false alarms: the twin believes the misclassified fault and returns in about half of them. "
           "Checking sensors before the classifier (a known follow-up from M5/M6) would remove most of these.", "",
           "**Limitations**", "",
           "- The truth is simulated with the same kind of reliability model as the twin's (with different rates); "
           "a real fleet would include failure modes neither model knows.",
           "- The fleet is enriched with problems (40 % of missions have a fault, a worn engine or a false alarm, "
           "far more than a real fleet), so the absolute loss numbers are high; the comparison between policies is "
           "the result.",
           "- One decision point per mission; in flight the twin would decide again every minute as estimates change.",
           "- The shares of faults and the estimate errors are assumptions taken from the earlier modules' results "
           "on simulated data."]
    with open(os.path.join(out, "scenario_study.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    report(ap.parse_args().out)


if __name__ == "__main__":
    main()
