"""
Decision support: continue, reduce power or return to base (module M8).

At any moment in a mission the twin compares a small set of options:

  continue          fly the rest of the plan as it is
  reduce power      fly the rest of the plan with the power capped (transits
                    take longer, the engine wears and heats less)
  return to base    stop the mission and fly home now
  return, low power fly home now at the lowest safe power

For each option it answers two questions:

1. Can the engine do it?  The calibrated M3 engine model (mean-value model,
   mvem.py) with the twin's current health factors finds the manifold
   pressure needed for each leg's power at that leg's altitude. A degraded
   turbocharger may not reach it (power shortfall). The M3 thermal model in
   steady state then gives the cylinder head and oil temperatures for that
   leg, with the current cooling health; above the Rotax 914 operating
   limits (CHT 135 C, oil 130 C) the engine is at extra risk (OVERTEMP_RATE).
2. How likely is it to end with the aircraft safely on the ground?  The
   Reliability Block Diagram of mission_reliability.py (wear-out from the M7
   band, active faults, random failures, dual ignition), plus the
   over-temperature block, over the option's legs.

The recommendation maximises expected value: the loiter hours the option
still delivers if it ends safely, minus the aircraft loss (in loiter hours,
AIRCRAFT_LOSS) times the probability that it does not. Every number in the
answer is shown, so the operator sees why.

Assumptions are listed in the constants below; none is Rotax or aircraft data.

Usage:
    python decision.py      # results/decision.md and decision.png
"""

import argparse
import copy
import os
import sys
from dataclasses import dataclass, replace

import numpy as np

import mission_reliability as mr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "m03_physics_model"))
import mvem  # noqa: E402
import thermal  # noqa: E402

RPM = 5500                 # constant-speed propeller holds rpm (MALE UAV assumption)
MAP_MAX = 39.9             # inHg, take-off boost limit (Rotax 914 manual value)
CHT_LIMIT = 135.0          # C, Rotax 914 cylinder head limit
OIL_LIMIT = 130.0          # C, Rotax 914 oil temperature limit
OVERTEMP_RATE = 0.25       # per hour above a limit, engine stop (assumption)
SHORTFALL_RATE = 0.05      # per hour flying a leg without the power it needs (assumption)
MIN_POWER = 0.45           # share of rated power needed to hold altitude on station (assumption)
LOW_POWER_CAP = 0.55       # 'reduce power' cap (assumption)
AIRCRAFT_LOSS = 300.0      # value of the aircraft in loiter hours (assumption)
IAS = {"climb": 33.0, "transit": 40.0, "loiter": 30.0, "descent": 45.0}   # m/s


@dataclass
class PlanLeg:
    hours: float
    power: float          # share of rated power
    alt_m: float
    kind: str             # climb / transit / loiter / descent
    value: float = 0.0    # loiter hours delivered by this leg


@dataclass
class Health:
    h_turbo: float = 1.0
    h_injector: float = 1.0
    h_combustion: float = 1.0
    h_cooling: float = 1.0


class EngineCheck:
    """Leg feasibility with the M3 model and the current health factors."""

    def __init__(self):
        from dynamics import load_params
        self.p0 = load_params()
        self.tp0 = thermal.calibrate(_Eng(self.p0), thermal.ThermalParams())
        # rated (take-off) power: max continuous power at sea level is 87 % of it (73.5 of 84.5 kW for the 914)
        self.rated_kw = mvem.operating_point(RPM, 35.4, 0.0, p=self.p0)["power_kw"] / 0.87

    def leg(self, leg, health, isa_dev=0.0):
        p = replace(self.p0, h_turbo=health.h_turbo, h_injector=health.h_injector, h_combustion=health.h_combustion)
        need = leg.power * self.rated_kw
        oat = mvem.isa(leg.alt_m)[1] - 273.15 + isa_dev
        best = mvem.operating_point(RPM, MAP_MAX, leg.alt_m, oat, p=p)
        if best["power_kw"] < need:
            op, short = best, need - best["power_kw"]
        else:
            lo, hi = 10.0, MAP_MAX
            for _ in range(40):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if mvem.operating_point(RPM, mid, leg.alt_m, oat, p=p)["power_kw"] < need else (lo, mid)
            op, short = mvem.operating_point(RPM, hi, leg.alt_m, oat, p=p), 0.0
        cht, oil = self.steady_temps(op, IAS[leg.kind], oat, health.h_cooling)
        return {"power_kw": op["power_kw"], "need_kw": need, "shortfall_kw": short, "map_inhg": op["map_inhg"],
                "cht_c": cht, "oil_c": oil, "over_limit": cht > CHT_LIMIT or oil > OIL_LIMIT}

    def steady_temps(self, op, ias, ta, h_cooling):
        """Steady CHT and oil temperature (thermostats fully open; below their range the real engine is cooler
        than this but then far from the limits)."""
        tp = self.tp0
        q_cyl = tp.f_cyl * op["fuel_power_kw"] * 1000
        q_fr = tp.f_fric * op["friction_kw"] * 1000
        uc = thermal._ua(tp.ua_cool0, ias) * h_cooling
        uo = thermal._ua(tp.ua_oil0, ias)
        a = np.array([[uc + tp.ua_co, -tp.ua_co], [-tp.ua_co, uo + tp.ua_co]])
        b = np.array([q_cyl + uc * ta, q_fr + uo * ta])
        cht, oil = np.linalg.solve(a, b)
        # below the thermostats' range the real engine regulates to about their opening temperature
        return max(float(cht), tp.t_open_cool), max(float(oil), tp.t_open_oil)


class _Eng:
    def __init__(self, p):
        self.p = p


def options(remaining, hours_to_base, base_alt=0.0):
    """The options from the current point. remaining: rest of the plan (ends at base)."""
    cruise_alt = remaining[0].alt_m if remaining else 3000.0
    out = {"continue": remaining}
    capped = []
    for lg in remaining:
        if lg.kind in ("transit", "loiter") and lg.power > LOW_POWER_CAP:
            pw = max(LOW_POWER_CAP, MIN_POWER)
            stretch = (lg.power / pw) ** (1 / 3) if lg.kind == "transit" else 1.0   # speed ~ power^(1/3)
            capped.append(replace(lg, power=pw, hours=lg.hours * stretch))
        else:
            capped.append(lg)
    out["reduce power"] = capped
    descent = PlanLeg(0.4, 0.40, (cruise_alt + base_alt) / 2, "descent")
    out["return to base"] = [PlanLeg(hours_to_base, 0.75, cruise_alt, "transit"), descent]
    out["return, low power"] = [PlanLeg(hours_to_base * (0.75 / MIN_POWER) ** (1 / 3), MIN_POWER, cruise_alt,
                                        "transit"), descent]
    return out


def evaluate(state, health, remaining, hours_to_base, check, isa_dev=0.0):
    """Score every option. Returns (rows, recommended name)."""
    rows = []
    for name, legs in options(remaining, hours_to_base).items():
        lg_checks = [check.leg(lg, health, isa_dev) for lg in legs]
        p_engine = mr.survival_closed_form(state, [mr.Leg(lg.hours, min(lg.power, 1.15)) for lg in legs])
        hot_h = sum(lg.hours for lg, c in zip(legs, lg_checks) if c["over_limit"])
        short_h = sum(lg.hours for lg, c in zip(legs, lg_checks) if c["shortfall_kw"] > 0.5)
        p_safe = p_engine * np.exp(-OVERTEMP_RATE * hot_h) * np.exp(-SHORTFALL_RATE * short_h)
        value = sum(lg.value for lg in legs)
        rows.append({"option": name, "p_safe": p_safe, "loiter_h": value, "hours": sum(lg.hours for lg in legs),
                     "max_cht": max(c["cht_c"] for c in lg_checks), "max_oil": max(c["oil_c"] for c in lg_checks),
                     "hot_h": hot_h, "short_h": short_h,
                     "expected": p_safe * value - (1 - p_safe) * AIRCRAFT_LOSS})
    best = max(rows, key=lambda r: r["expected"])["option"]
    return rows, best


def why(rows, best):
    r = {x["option"]: x for x in rows}[best]
    c = {x["option"]: x for x in rows}["continue"]
    if best == "continue":
        return f"engine can finish the plan with {c['p_safe']:.1%} chance of a safe landing"
    reasons = []
    if c["hot_h"] > 0:
        reasons.append(f"continuing runs above the temperature limits for {c['hot_h']:.1f} h "
                       f"(CHT up to {c['max_cht']:.0f} °C)")
    if c["short_h"] > 0:
        reasons.append(f"the engine cannot give the planned power for {c['short_h']:.1f} h")
    reasons.append(f"safe-landing chance {c['p_safe']:.1%} if continuing vs {r['p_safe']:.1%} with '{best}'")
    return "; ".join(reasons)


def isr_from(hours_done=6.0, total=20.0, alt=4500.0):
    """Rest of a 20 h ISR mission after `hours_done` on station (station 2 h from base)."""
    loiter_left = total - 4.8 - hours_done
    return [PlanLeg(loiter_left, 0.55, alt, "loiter", value=loiter_left), PlanLeg(2.0, 0.75, alt, "transit"),
            PlanLeg(0.4, 0.40, alt / 2, "descent")]


HEALTHY_BAND = (700, 950, 1250)
SCENARIOS = [
    ("Healthy engine", mr.EngineState(*HEALTHY_BAND), Health()),
    ("Cooling degraded (radiator 45 %), fault 90 % sure", mr.EngineState(*HEALTHY_BAND, faults=[mr.Fault(
        "cooling_fault", 0.9, 0.55)]), Health(h_cooling=0.45)),
    ("Oil leak, 90 % sure", mr.EngineState(*HEALTHY_BAND, faults=[mr.Fault("oil_leak", 0.9, 0.65)]), Health()),
    ("Turbo degraded (75 %), fault 90 % sure", mr.EngineState(*HEALTHY_BAND, faults=[mr.Fault(
        "turbo_degradation", 0.9, 0.25)]), Health(h_turbo=0.75)),
    ("Worn engine, about 12 h of life left", mr.EngineState(7, 12, 20), Health()),
    ("Spark plug fault (one ignition circuit)", mr.EngineState(*HEALTHY_BAND, faults=[mr.Fault(
        "spark_plug", 0.9)]), Health(h_combustion=0.92)),
]


def report(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out, exist_ok=True)
    check = EngineCheck()
    remaining = isr_from()
    md = ["# M8 Decision Support – Results", "",
          "Decision point: 6 h on station in a 20 h ISR mission at 4,500 m, 2 h flight from base, ISA day. "
          f"Rest of the plan: {remaining[0].hours:.1f} h loiter at 55 % power, 2 h transit home at 75 %, descent. "
          f"Aircraft loss counted as {AIRCRAFT_LOSS:.0f} loiter hours.", "",
          "| Scenario | Option | P(safe landing) | Loiter h still flown | Max CHT (°C) | Max oil (°C) | "
          "Expected value | |", "|---|---|---|---|---|---|---|---|"]
    picks = []
    for name, st, hl in SCENARIOS:
        rows, best = evaluate(st, hl, remaining, 2.0, check)
        picks.append((name, best, why(rows, best)))
        for i, r in enumerate(rows):
            md.append(f"| {name if i == 0 else ''} | {r['option']} | {r['p_safe']:.2%} | {r['loiter_h']:.1f} | "
                      f"{r['max_cht']:.0f} | {r['max_oil']:.0f} | {r['expected']:.1f} | "
                      f"{'**recommended**' if r['option'] == best else ''} |")
    md += ["", "**Recommendations and why**", ""]
    md += [f"- **{n}:** {b.upper()}: {w}." for n, b, w in picks]

    # decision map: RUL left vs cooling health
    ruls = np.array([5, 8, 12, 16, 20, 30, 50, 100, 300])
    hcs = np.array([1.0, 0.8, 0.7, 0.6, 0.5, 0.45, 0.4, 0.35, 0.3])
    names = ["continue", "reduce power", "return to base", "return, low power"]
    grid = np.zeros((len(hcs), len(ruls)), int)
    for i, hc in enumerate(hcs):
        for j, q in enumerate(ruls):
            sev = 1 - hc
            st = mr.EngineState(q * 0.6, q, q * 1.6, faults=[mr.Fault("cooling_fault", 0.9, sev)] if hc < 1 else [])
            grid[i, j] = names.index(evaluate(st, Health(h_cooling=hc), remaining, 2.0, check)[1])
    fig, ax = plt.subplots(figsize=(8, 5))
    cmap = matplotlib.colors.ListedColormap(["#38a169", "#d69e2e", "#e53e3e", "#9b2c2c"])
    ax.imshow(grid, cmap=cmap, vmin=-0.5, vmax=3.5, aspect="auto")
    ax.set_xticks(range(len(ruls)), [str(r) for r in ruls])
    ax.set_yticks(range(len(hcs)), [f"{h:.0%}" for h in hcs])
    ax.set_xlabel("predicted remaining life, median (h)")
    ax.set_ylabel("radiator health (twin estimate)")
    ax.set_title("Recommendation 6 h into a 20 h mission")
    for k, n in enumerate(names):
        ax.plot([], [], "s", color=cmap(k), label=n, ms=10)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "decision.png"), dpi=100)
    plt.close(fig)

    md += ["", "![Decision map](decision.png)", "",
           "The map repeats the decision for many combinations of remaining life and radiator health (cooling "
           "fault 90 % sure). Green: continue; amber: reduce power; red: return to base; dark red: return at low "
           "power. At 30 % radiator health the engine overheats even at low power, so the faster flight home at "
           "normal power is the better of two bad options. Below about 12 h of life a low-power return beats "
           "staying on station even with a healthy radiator.", "",
           "**Assumptions (constants in decision.py)**", "",
           f"- Constant-speed propeller at {RPM} rpm; rated power = Rotax 914 take-off power, so max continuous "
           f"is 87 % of it. Holding altitude on station needs at least {MIN_POWER:.0%}; 'reduce power' caps "
           f"transit and loiter at {LOW_POWER_CAP:.0%}; airspeed grows with power^(1/3).",
           f"- Above CHT {CHT_LIMIT:.0f} °C or oil {OIL_LIMIT:.0f} °C (Rotax 914 limits) the engine stops at "
           f"{OVERTEMP_RATE} per hour; flying a leg without the power it needs costs {SHORTFALL_RATE} per hour.",
           f"- The aircraft is worth {AIRCRAFT_LOSS:.0f} loiter hours. A cheaper aircraft (or a more valuable "
           "mission) moves the map towards 'continue'.", "",
           "**Limitations**", "",
           "- Steady-state temperatures per leg; the transient after a power change (minutes) is ignored.",
           "- Temperatures below the thermostat range are shown as the thermostat opening temperature (80 °C "
           "CHT, 85 °C oil): the model does not regulate them in steady state.",
           "- The options are a fixed short list; diverting to another airfield or changing altitude is not "
           "considered yet.",
           "- The rates and the aircraft value are assumptions; the method, not the numbers, is the result."]
    with open(os.path.join(out, "decision.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))
    return picks


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    report(ap.parse_args().out)


if __name__ == "__main__":
    main()
