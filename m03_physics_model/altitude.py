"""
Altitude study: turbocharger power balance and exhaust back-pressure (module M3).

The first steady-state model (mvem.py) had two open issues at altitude:

  1. Its turbo limit was a fixed maximum pressure ratio (an assumption), so
     its critical altitude came from that guess, not from data.
  2. It lost about 17 % power by 6000 m while still holding manifold
     pressure, and it ignored the exhaust side completely.

Published reference (Rotax 914 Operator's Manual, as quoted on the
rotax-owner.com forum, ED3 p. 27): "Up to the stated critical flight
altitude the respective manifold pressure is available":
    take-off manifold pressure   up to 2450 m (8000 ft)
    continuous manifold pressure up to 4875 m (16000 ft)

This module replaces the fixed pressure-ratio limit with a turbocharger
power limit and adds the exhaust side through a turbo power balance:

  * Compressor power   W_c = m_air cp T_amb (PR^0.286 - 1) / eta_c
  * Turbo limit        the turbo can put at most W_MAX into the compressor
                       (turbine power with the waste gate closed / speed limit).
                       W_MAX is fitted to ONE published point (continuous,
                       4875 m); the take-off critical altitude (2450 m) is
                       then a check the model was not fitted to.
  * Turbine            flow through an effective nozzle area A_t (the waste
                       gate bypasses the rest); power
                       W_t = m_t cp_ex T_exh (1 - ER^-0.248) eta_t.
                       The waste gate opens until W_t = W_c, which sets the
                       exhaust back-pressure p_exh = ER x ambient pressure.
  * Back-pressure costs pumping work (p_exh - MAP) per cycle and leaves more
    hot residual gas in the cylinder, which lowers volumetric efficiency:
        eta_v = eta_v0 (r_c - (p_exh/MAP)^(1/gamma)) / (r_c - 1)

Fitted: eta_v0 and eta_i (same 5 published sea-level values as before), W_MAX.
Assumed: compression ratio 9.0, eta_t = 0.65, eta_c = 0.70, turbine area,
exhaust temperature at the turbine = model EGT.

Two earlier tries, kept here for the record: fitting only the
turbine nozzle area (a fixed nozzle gives the turbine MORE power at
altitude, so the turbo never ran out), and a compressor speed line through
both points (the two points need pressure ratio to RISE with flow, which
gave a nonsense line). Both critical altitudes need almost the same
compressor power (about 2.3-2.4 kW), which is why a power limit works.

Usage:
    python altitude.py      # writes results/altitude.md and .png, calibration_altitude.json
"""

import argparse
import json
import os
from dataclasses import asdict, dataclass, replace

import numpy as np
from scipy.optimize import brentq, minimize

from mvem import AFR_ST, CP_EXH, GAMMA, INHG, LHV, R_AIR, EngineParams, isa, lambda_for

HERE = os.path.dirname(os.path.abspath(__file__))
CP_AIR = 1005.0
K_C = (GAMMA - 1) / GAMMA
GAMMA_EX = 1.33
K_T = (GAMMA_EX - 1) / GAMMA_EX
CRIT_TO_M, CRIT_MC_M = 2450.0, 4875.0
MAP_TO, MAP_MC = 39.9, 35.4


@dataclass
class TurboParams:
    area_t_m2: float = 2e-4        # turbine effective nozzle area (assumed; ~1.1 back-pressure/MAP at sea level)
    eta_t: float = 0.65            # turbine efficiency (assumed)
    r_c: float = 9.0               # compression ratio (assumed)
    # Most power the turbo can put into the compressor, W (fitted to one critical altitude)
    w_max: float = 2500.0


def turbine_flow(er, p_amb, t_exh, area):
    """Mass flow through the turbine nozzle for expansion ratio er (compressible orifice)."""
    p3 = er * p_amb
    pr = max(1.0 / er, (2 / (GAMMA_EX + 1)) ** (GAMMA_EX / (GAMMA_EX - 1)))   # choked limit
    psi = np.sqrt(2 * GAMMA_EX / (GAMMA_EX - 1) * (pr ** (2 / GAMMA_EX) - pr ** ((GAMMA_EX + 1) / GAMMA_EX)))
    return area * p3 / np.sqrt(R_AIR * t_exh) * psi


def _engine(rpm, map_pa, p_amb, T_amb, p3, p, tp):
    pr = max(map_pa / p_amb, 1.0)
    T_man = T_amb * (1 + (pr ** K_C - 1) / (p.eta_c * p.h_turbo)) if pr > 1 else T_amb
    ratio = max(p3 / map_pa, 0.5)
    eta_v = p.eta_v * (tp.r_c - ratio ** (1 / GAMMA)) / (tp.r_c - 1)
    m_air = eta_v * map_pa / (R_AIR * T_man) * p.displacement_m3 * rpm / 120
    lam = lambda_for(map_pa / INHG) / p.h_injector
    m_fuel = m_air / (AFR_ST * lam)
    burn = min(1.0, lam)
    p_ind = p.eta_i * p.h_combustion * m_fuel * LHV * burn
    fmep = p.fmep_a + p.fmep_b * rpm / 1000 + p.fmep_c * (rpm / 1000) ** 2
    pmep = p3 - map_pa
    p_loss = (fmep + pmep) * p.displacement_m3 * rpm / 120
    p_brake = p_ind - p_loss
    q_exh = p.exhaust_heat_frac * m_fuel * LHV * burn
    t_exh = T_man + q_exh / ((m_air + m_fuel) * CP_EXH)
    w_c = m_air * CP_AIR * T_amb * (pr ** K_C - 1) / (p.eta_c * p.h_turbo)
    return dict(pr=pr, T_man=T_man, eta_v=eta_v, m_air=m_air, m_fuel=m_fuel, lam=lam,
                p_brake=p_brake, t_exh=t_exh, w_c=w_c, m_ex=m_air + m_fuel)


def _solve_exhaust(rpm, map_pa, p_amb, T_amb, p, tp, check_compressor=True):
    """Back-pressure for a MAP; returns (engine dict, ER, waste gate open fraction) or None if
    the turbo cannot supply this MAP even with the waste gate closed."""
    p3 = 1.05 * p_amb
    for _ in range(30):
        e = _engine(rpm, map_pa, p_amb, T_amb, p3, p, tp)
        if check_compressor and e["w_c"] > tp.w_max * p.h_turbo:
            return None
        if e["w_c"] <= 0:
            er, x = 1.02, 0.0
        else:
            def w_t(er):
                m_t = min(turbine_flow(er, p_amb, e["t_exh"], tp.area_t_m2), e["m_ex"])
                return m_t * CP_EXH * e["t_exh"] * (1 - er ** -K_T) * tp.eta_t
            f = lambda er: turbine_flow(er, p_amb, e["t_exh"], tp.area_t_m2) - e["m_ex"]   # noqa: E731
            if f(50.0) < 0:
                return None          # turbine far too small: cannot pass the exhaust flow
            er_closed = brentq(f, 1.0001, 50.0)
            if w_t(er_closed) < e["w_c"]:
                return None
            er = brentq(lambda er: w_t(er) - e["w_c"], 1.0001, er_closed)
            x = turbine_flow(er, p_amb, e["t_exh"], tp.area_t_m2) / e["m_ex"]
        new = er * p_amb
        if abs(new - p3) < 10:
            break
        p3 = 0.5 * p3 + 0.5 * new
    return e, er, x


def operating_point_alt(rpm, map_target_inhg, alt_m=0.0, p=EngineParams(), tp=TurboParams()):
    p_amb, T_amb = isa(alt_m)
    target = map_target_inhg * INHG
    sol = _solve_exhaust(rpm, target, p_amb, T_amb, p, tp)
    limited = sol is None
    if limited:        # highest MAP the turbo can deliver
        lo, hi = p_amb, target
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if _solve_exhaust(rpm, mid, p_amb, T_amb, p, tp) else (lo, mid)
        target = lo
        sol = (_solve_exhaust(rpm, target, p_amb, T_amb, p, tp)
               or _solve_exhaust(rpm, target, p_amb, T_amb, p, tp, check_compressor=False))
    e, er, x = sol
    omega = rpm * 2 * np.pi / 60
    return {"map_inhg": target / INHG, "map_limited": limited, "power_kw": e["p_brake"] / 1000,
            "torque_nm": e["p_brake"] / omega, "fuel_flow_kgh": e["m_fuel"] * 3600,
            "eta_v": e["eta_v"], "back_pressure_ratio": er * p_amb / target, "waste_gate_turbine_share": x,
            "egt_c": e["t_exh"] - 273.15, "manifold_temp_c": e["T_man"] - 273.15}


def critical_altitude(rpm, map_inhg, p, tp):
    if operating_point_alt(rpm, map_inhg, 0, p, tp)["map_limited"]:
        return 0.0
    if not operating_point_alt(rpm, map_inhg, 11000, p, tp)["map_limited"]:
        return 11000.0
    return brentq(lambda a: (operating_point_alt(rpm, map_inhg, a, p, tp)["map_inhg"] - (map_inhg - 0.05)),
                  0, 11000, xtol=5)


def fit_all():
    from calibrate import CRUISE_RPM, FOCA_CR_KGH, FOCA_TO_KGH, REFERENCE
    base = json.load(open(os.path.join(HERE, "calibration.json")))
    p0 = EngineParams(**base)
    tp = TurboParams(w_max=1e9)            # no turbo limit while fitting at sea level

    def map_for_power(p, rpm, kw):
        return brentq(lambda m: operating_point_alt(rpm, m, 0, p, tp)["power_kw"] - kw, 15, MAP_TO)

    def cost(x):
        p = replace(p0, eta_v=x[0], eta_i=x[1])
        c = sum(((operating_point_alt(r, m, 0, p, tp)[q] - v) / v) ** 2 for _, r, m, q, v, _ in REFERENCE)
        c += ((operating_point_alt(5800, MAP_TO, 0, p, tp)["fuel_flow_kgh"] - FOCA_TO_KGH) / FOCA_TO_KGH) ** 2
        try:
            m = map_for_power(p, CRUISE_RPM, 0.65 * 84.5)
        except ValueError:
            return c + 1
        return c + ((operating_point_alt(CRUISE_RPM, m, 0, p, tp)["fuel_flow_kgh"] - FOCA_CR_KGH) / FOCA_CR_KGH) ** 2

    r = minimize(cost, [p0.eta_v, p0.eta_i], method="Nelder-Mead", options={"xatol": 1e-4, "fatol": 1e-8})
    p0 = replace(p0, eta_v=float(r.x[0]), eta_i=float(r.x[1]))
    # Turbo power limit from the CONTINUOUS critical altitude only
    p_amb, T_amb = isa(CRIT_MC_M)
    e, _, _ = _solve_exhaust(5500, MAP_MC * INHG, p_amb, T_amb, p0, tp, check_compressor=False)
    w = brentq(lambda w: critical_altitude(5500, MAP_MC, p0, replace(tp, w_max=w)) - CRIT_MC_M,
               0.7 * e["w_c"], 1.5 * e["w_c"], xtol=1.0)
    tp = replace(tp, w_max=float(w))
    pts = None
    return p0, tp, pts


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    from calibrate import CRUISE_RPM, FOCA_CR_KGH, FOCA_TO_KGH, REFERENCE
    from mvem import operating_point

    old = EngineParams(**json.load(open(os.path.join(HERE, "calibration.json"))))
    p, tp, pts = fit_all()
    with open(os.path.join(HERE, "calibration_altitude.json"), "w") as fh:
        json.dump({"engine": asdict(p), "turbo": asdict(tp)}, fh, indent=2)

    crit_mc = critical_altitude(5500, MAP_MC, p, tp)
    crit_to = critical_altitude(5800, MAP_TO, p, tp)
    old_mc = next(a for a in range(0, 12001, 25) if operating_point(5500, MAP_MC, a, p=old)["map_limited"])
    old_to = next(a for a in range(0, 12001, 25) if operating_point(5800, MAP_TO, a, p=old)["map_limited"])

    alts = np.arange(0, 7001, 500)
    new_rows = [operating_point_alt(5500, MAP_MC, a, p, tp) for a in alts]
    old_rows = [operating_point(5500, MAP_MC, a, p=old) for a in alts]

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.3))
    a1.plot(alts, [r["power_kw"] for r in old_rows], "--", color="#718096", label="first model (fixed PR limit, no exhaust side)")
    a1.plot(alts, [r["power_kw"] for r in new_rows], color="#2b6cb0", label="turbo power balance + back-pressure")
    a1.axvline(CRIT_MC_M, color="#c53030", ls=":", label="published continuous critical altitude")
    a1.set(title="Power at max continuous (5500 rpm, 35.4 inHg)", xlabel="Altitude (m)", ylabel="kW")
    a2.plot(alts, [r["map_inhg"] for r in new_rows], color="#2b6cb0", label="35.4 inHg target, 5500 rpm")
    to_rows = [operating_point_alt(5800, MAP_TO, a, p, tp) for a in alts]
    a2.plot(alts, [r["map_inhg"] for r in to_rows], color="#d69e2e", label="39.9 inHg target, 5800 rpm")
    a2.axvline(CRIT_MC_M, color="#c53030", ls=":")
    a2.axvline(CRIT_TO_M, color="#c53030", ls="--", label="published take-off critical altitude")
    a2.set(title="Manifold pressure the turbo can hold", xlabel="Altitude (m)", ylabel="inHg")
    for a in (a1, a2):
        a.grid(alpha=0.3)
        a.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "altitude.png"), dpi=100)
    plt.close(fig)

    p0n, p0o = new_rows[0]["power_kw"], old_rows[0]["power_kw"]
    i_mc = int(np.argmin(abs(alts - 4500)))
    cal = []
    for lab, r, m, q, v, _ in REFERENCE:
        got = operating_point_alt(r, m, 0, p, tp)[q]
        cal.append(f"| {lab} | {v:g} | {got:.1f} | {(got - v) / v:+.1%} |")
    md = ["# M3 Altitude Study – Results", "",
          "Published reference: Rotax 914 Operator's Manual (as quoted on "
          "[rotax-owner.com](https://rotax-owner.com/en/912-914-technical-questions/9836-914-critical-altitude-max-mp-vs-throttle-position)): "
          "take-off manifold pressure is available up to **2450 m**, continuous manifold pressure up to **4875 m**.", "",
          "**Critical altitude** (where the turbo can no longer hold the manifold pressure)", "",
          "| Setting | Published | First model (fixed PR 2.6) | New model |", "|---|---|---|---|",
          f"| Continuous, 35.4 inHg, 5500 rpm | 4875 m | {old_mc} m | {crit_mc:.0f} m |",
          f"| Take-off, 39.9 inHg, 5800 rpm | 2450 m | {old_to} m | {crit_to:.0f} m |", "",
          "The new model is fitted to the continuous point only (turbo power limit "
          f"{tp.w_max / 1000:.2f} kW). The take-off point is a check it was not fitted to: the model says "
          f"{crit_to:.0f} m against the published 2450 m ({crit_to - CRIT_TO_M:+.0f} m). The first model was "
          f"{old_to - CRIT_TO_M:+.0f} m off.", "",
          "**Power at max continuous settings vs altitude**", "",
          "| Altitude (m) | First model (kW) | New model (kW) | New: MAP (inHg) | New: back-pressure / MAP | New: eta_v |",
          "|---|---|---|---|---|---|"]
    for a, o, n in zip(alts, old_rows, new_rows):
        md.append(f"| {a} | {o['power_kw']:.1f} | {n['power_kw']:.1f} | {n['map_inhg']:.1f} | "
                  f"{n['back_pressure_ratio']:.2f} | {n['eta_v']:.3f} |")
    md += ["", f"Power lost from sea level to 4500 m (manifold pressure still held): first model "
           f"{(p0o - old_rows[i_mc]['power_kw']) / p0o:.1%}, new model {(p0n - new_rows[i_mc]['power_kw']) / p0n:.1%}.", "",
           "**Sea-level calibration with the new model** (eta_v0 = "
           f"{p.eta_v:.3f}, eta_i = {p.eta_i:.3f})", "",
           "| Point | Published | Model | Error |", "|---|---|---|---|"] + cal
    bp0, bp45 = new_rows[0]["back_pressure_ratio"], new_rows[i_mc]["back_pressure_ratio"]
    md += ["", "![Altitude](altitude.png)", "", "**What this shows**", "",
           "- The turbo limit now comes from published data instead of a guessed pressure ratio, and one fitted "
           "number predicts the other critical altitude; see the first table for how close.",
           f"- **The back-pressure idea was wrong for this engine.** Exhaust back-pressure relative to manifold "
           f"pressure goes UP with altitude ({bp0:.2f} at sea level, {bp45:.2f} at 4500 m): the turbine needs a larger "
           "expansion ratio to drive the compressor harder. So the exhaust side adds to the power loss at "
           "altitude instead of reducing it.",
           "- **The 'power gap' was partly a misreading.** Rotax publishes where the manifold pressure is still "
           "available, not that the power stays constant. With no intercooler, hotter compressed air and higher "
           "back-pressure make a real turbo-normalised engine lose some power at constant manifold pressure too. "
           "How much can only be checked with measured power at altitude.",
           "", "**Limitations**", "",
           "- Compression ratio (9.0), turbine area and efficiencies are assumptions. A constant turbo power limit "
           "is a simplification of the real compressor and turbine maps, which are not published.",
           "- The critical altitudes come from a forum quote of the Operator's Manual, not the manual itself. "
           "They need checking against the manual of the actual engine.",
           "- No measured power at altitude to compare the power curve against; only the manifold pressure "
           "limits are checked."]
    with open(os.path.join(args.out, "altitude.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
