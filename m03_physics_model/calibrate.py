"""
Calibrate and check the steady-state MVEM against published Rotax 914 data.

Two parameters are fitted, volumetric efficiency eta_v and indicated
efficiency eta_i, to five published values:
  * 84.5 kW at 5800 rpm, full boost        - Rotax 914 UL datasheet (2020)
  * 144 Nm at 4900 rpm, full boost          - Rotax 914 UL datasheet (2020)
  * 73.5 kW at 5500 rpm, max continuous     - operator manual value (100 hp)

  * fuel flow at take-off and at 65 % cruise - Swiss FOCA engine emissions
    data sheet for the Rotax 914 (0.0072 kg/s and 0.0042 kg/s)

A first version fitted eta_i only, with eta_v fixed at 0.85. It matched
power and torque within 1 % but needed eta_i = 0.49 (unrealistic for a
spark-ignition engine) and under-predicted fuel flow by 17-20 %. Fitting
fuel flow as well gives physically sensible values.

Checked, NOT fitted:
  * power versus altitude

Manifold pressure settings used: 39.9 inHg for take-off / full boost and
35.4 inHg for max continuous (Rotax 914 operating limits; still to be
confirmed against the operator's manual of the actual engine).

Usage:
    python calibrate.py              # writes results/ and calibration.json
"""

import argparse
import json
import os
from dataclasses import asdict, replace

import numpy as np
from scipy.optimize import brentq, minimize

from mvem import EngineParams, operating_point

HERE = os.path.dirname(os.path.abspath(__file__))
MAP_TO, MAP_MC = 39.9, 35.4

REFERENCE = [  # (label, rpm, MAP, quantity, value, source)
    ("Take-off power", 5800, MAP_TO, "power_kw", 84.5, "Rotax 914 UL datasheet"),
    ("Max torque", 4900, MAP_TO, "torque_nm", 144.0, "Rotax 914 UL datasheet"),
    ("Max continuous power", 5500, MAP_MC, "power_kw", 73.5, "Operator manual (100 hp)"),
]
FOCA_TO_KGH = 0.0072 * 3600      # 25.9 kg/h
FOCA_CR_KGH = 0.0042 * 3600      # 15.1 kg/h
CRUISE_RPM = 5000


def fit(base=EngineParams()):
    def cost(x):
        p = replace(base, eta_v=x[0], eta_i=x[1])
        c = sum(((operating_point(r, m, p=p)[q] - v) / v) ** 2 for _, r, m, q, v, _ in REFERENCE)
        c += ((operating_point(5800, MAP_TO, p=p)["fuel_flow_kgh"] - FOCA_TO_KGH) / FOCA_TO_KGH) ** 2
        try:
            m_cr = map_for_power(p, CRUISE_RPM, 0.65 * 84.5)
        except ValueError:
            return c + 1.0
        c += ((operating_point(CRUISE_RPM, m_cr, p=p)["fuel_flow_kgh"] - FOCA_CR_KGH) / FOCA_CR_KGH) ** 2
        return c
    res = minimize(cost, [0.9, 0.38], method="Nelder-Mead")
    return replace(base, eta_v=float(res.x[0]), eta_i=float(res.x[1]))


def map_for_power(p, rpm, power_kw):
    return brentq(lambda m: operating_point(rpm, m, p=p)["power_kw"] - power_kw, 15, MAP_TO)


def plots(p, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rpm = np.linspace(3500, 5800, 60)
    fig, (a1, a2, a3) = plt.subplots(1, 3, figsize=(14, 4.2))
    for m, ls, lab in [(MAP_TO, "-", f"full boost ({MAP_TO} inHg)"), (MAP_MC, "--", f"max continuous ({MAP_MC} inHg)")]:
        pts = [operating_point(r, m, p=p) for r in rpm]
        a1.plot(rpm, [x["power_kw"] for x in pts], ls, color="#2b6cb0", label=lab)
        a2.plot(rpm, [x["torque_nm"] for x in pts], ls, color="#2b6cb0", label=lab)
    for lab, r, m, q, v, _ in REFERENCE:
        (a1 if q == "power_kw" else a2).plot(r, v, "o", color="#c53030")
    a1.set(title="Power (red = published data)", xlabel="rpm", ylabel="kW")
    a2.set(title="Torque", xlabel="rpm", ylabel="Nm")
    alt = np.linspace(0, 7000, 71)
    pw = [operating_point(5500, MAP_MC, a, p=p) for a in alt]
    a3.plot(alt, [x["power_kw"] for x in pw], color="#2b6cb0", label="model, 5500 rpm, 35.4 inHg target")
    a3.axhline(73.5, color="#c53030", ls=":", label="73.5 kW (max continuous)")
    a3.set(title="Power vs altitude (ISA)", xlabel="altitude (m)", ylabel="kW")
    for a in (a1, a2, a3):
        a.grid(alpha=0.3)
        a.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "mvem_calibration.png"), dpi=100)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    p = fit()
    with open(os.path.join(HERE, "calibration.json"), "w") as fh:
        json.dump(asdict(p), fh, indent=2)

    rows = []
    for lab, r, m, q, v, src in REFERENCE:
        got = operating_point(r, m, p=p)[q]
        rows.append((lab, f"{r} rpm, {m} inHg", f"{v:g}", f"{got:.1f}", f"{(got - v) / v:+.1%}", src, "fitted"))
    to = operating_point(5800, MAP_TO, p=p)
    rows.append(("Take-off fuel flow (kg/h)", f"5800 rpm, {MAP_TO} inHg", f"{FOCA_TO_KGH:.1f}",
                 f"{to['fuel_flow_kgh']:.1f}", f"{(to['fuel_flow_kgh'] - FOCA_TO_KGH) / FOCA_TO_KGH:+.1%}",
                 "FOCA emissions data", "fitted"))
    m_cr = map_for_power(p, CRUISE_RPM, 0.65 * 84.5)
    cr = operating_point(CRUISE_RPM, m_cr, p=p)
    rows.append(("65 % cruise fuel flow (kg/h)", f"{CRUISE_RPM} rpm, {m_cr:.1f} inHg", f"{FOCA_CR_KGH:.1f}",
                 f"{cr['fuel_flow_kgh']:.1f}", f"{(cr['fuel_flow_kgh'] - FOCA_CR_KGH) / FOCA_CR_KGH:+.1%}",
                 "FOCA emissions data", "fitted"))

    alt = np.arange(0, 7001, 500)
    alt_rows = [operating_point(5500, MAP_MC, a, p=p) for a in alt]
    crit = next((a for a, x in zip(alt, alt_rows) if x["map_limited"]), None)
    p0 = alt_rows[0]["power_kw"]
    loss_at_crit = next(((p0 - x["power_kw"]) / p0 for a, x in zip(alt, alt_rows) if a == crit - 500), None)

    plots(p, args.out)
    md = ["# M3 Mean-Value Engine Model – Calibration", "",
          f"Two parameters are fitted to five published values: volumetric efficiency **eta_v = {p.eta_v:.3f}** "
          f"and indicated efficiency **eta_i = {p.eta_i:.3f}**. Compressor efficiency ({p.eta_c}), maximum "
          f"compressor pressure ratio ({p.pr_max}), friction and mixture settings are assumptions (see README).", "",
          "A first version fitted eta_i only, with eta_v fixed at 0.85. It matched power and torque within 1 % "
          "but needed eta_i = 0.49, which is unrealistic for a spark-ignition engine, and under-predicted fuel "
          "flow by 17–20 %. Adding the fuel-flow data to the fit fixed both.", "",
          "| Point | Condition | Published | Model | Error | Source | Use |", "|---|---|---|---|---|---|---|"]
    md += ["| " + " | ".join(r) + " |" for r in rows]
    md += ["", f"BSFC: take-off {to['bsfc_g_kwh']:.0f} g/kWh, 65 % cruise {cr['bsfc_g_kwh']:.0f} g/kWh. "
           f"EGT: take-off {to['egt_c']:.0f} °C, cruise {cr['egt_c']:.0f} °C.", "",
           "**Power versus altitude** (5500 rpm, 35.4 inHg target, ISA)", "",
           "| Altitude (m) | MAP (inHg) | Manifold air temp (°C) | Power (kW) | Change from sea level |",
           "|---|---|---|---|---|"]
    md += [f"| {a} | {x['map_inhg']:.1f} | {x['manifold_temp_c']:.0f} | {x['power_kw']:.1f} | "
           f"{(x['power_kw'] - p0) / p0:+.1%} |" for a, x in zip(alt, alt_rows)]
    md += ["", "![Calibration](mvem_calibration.png)", "",
           "**Open issues (honest assessment)**", "",
           f"- **Power falls with altitude even while the turbo still holds manifold pressure** "
           f"(about {loss_at_crit:.0%} lost by {crit - 500} m). The model compresses thinner air to the "
           "same pressure; without an intercooler the compressed air gets hotter as the pressure ratio "
           "rises, so less air mass fits in the cylinders. A real engine also gains from the lower exhaust "
           "back-pressure at altitude, which the model leaves out. A compressor map and an exhaust "
           "back-pressure model are planned for 20 Dec to check how much of this loss is real.",
           f"- The critical altitude ({crit} m here) comes straight from the assumed maximum pressure "
           "ratio, not from data.",
           f"- eta_v comes out slightly above 1 ({p.eta_v:.2f}). Intake tuning can do this, but it probably also "
           "absorbs errors in the assumed manifold temperature and mixture settings. With only five data "
           "points, every value is fitted and there is no independent check yet; real test-bench data is needed.",
           "- The model's torque keeps rising as rpm falls, while the real engine's torque peaks at 4900 rpm. "
           "A constant volumetric efficiency cannot make that peak; below about 4500 rpm the model "
           "over-predicts torque. An rpm-dependent eta_v needs a published torque curve to fit.",
           "- The fuel-flow data come from the FOCA emissions data sheet, which gives fuel flow for standard "
           "power settings but not the rpm and manifold pressure; the cruise rpm (5000) is our assumption.",
           "- Steady state only. Turbo lag, manifold filling and temperatures over time come next (19 Dec)."]
    path = os.path.join(args.out, "results.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md[:30]))


if __name__ == "__main__":
    main()
