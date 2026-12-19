"""
Thermal model: cylinder head temperature, oil temperature, oil pressure (module M3).

Temperatures change over minutes, not seconds, so they are what the
health monitor sees most clearly when cooling or lubrication goes wrong
(faults F4 and F5). Two lumped heat masses:

  Cylinder heads + coolant (CHT)
      C_cyl dT_cht/dt = f_cyl * Q_fuel
                        - UA_cool(v, rho) * (T_cht - T_amb)
                        - UA_co * (T_cht - T_oil)
  Oil (oil temperature)
      C_oil dT_oil/dt = f_fric * P_friction + UA_co * (T_cht - T_oil)
                        - UA_oil(v, rho) * (T_oil - T_amb)

  Radiator and oil cooler conductance grow with the cooling air mass flow,
  which is set by the INDICATED airspeed (rho * true airspeed = rho0 * IAS):
      UA(IAS) = UA_0 * (IAS / V_REF) ** 0.8

  Thermostats: below their opening temperature the radiator and the oil
  cooler are mostly bypassed, so the engine stays warm in cold, fast cruise.

  Oil pressure from the pump: proportional to rpm and to the square root of
  oil viscosity (thin, hot oil -> lower pressure), capped by the relief valve:
      p_oil = min(P_RELIEF, k * rpm * sqrt(mu(T_oil) / mu(100 C)))

Calibration: UA_0 (radiator) and UA_0 (oil cooler) are solved so that a
max-continuous-power climb at sea level, ISA, 35 m/s IAS (the hardest
cooling case) gives CHT = 110 C and oil temperature = 105 C (inside the
normal ranges in docs/requirements.md); k so that oil pressure is 3.6 bar
at 5500 rpm and 100 C oil. Heat capacities, heat shares and
the viscosity slope are assumptions. These are NOT measured Rotax values.

Health factors (1.0 = healthy): h_cooling scales the radiator (F4),
h_oil_pump scales oil pressure (F5 oil loss / pump wear).

Usage:
    python thermal.py        # full-mission simulation, writes results/thermal.*
"""

import argparse
import os
from dataclasses import dataclass

import numpy as np

from dynamics import EngineDynamics
from mvem import isa, operating_point

HERE = os.path.dirname(os.path.abspath(__file__))
V_REF = 35.0

# Same phases and durations as the synthetic data generator. Per phase:
# (phase, minutes, manifold pressure target inHg, target altitude m, IAS m/s, rpm limit)
# MAP, IAS and rpm limits are assumed typical settings, not from a flight manual.
MISSION = [("warmup", 5, 10.0, 0, 12, 5500), ("takeoff", 2, 39.9, 300, 30, 5800),
           ("climb", 20, 35.4, 5000, 35, 5500), ("cruise", 180, 30.0, 5000, 45, 5500),
           ("descent", 20, 20.0, 500, 50, 5500), ("landing", 3, 15.0, 0, 25, 5500)]


@dataclass
class ThermalParams:
    c_cyl: float = 80e3          # J/K, heads, coolant, cylinders (assumed; ~2 min time constant)
    c_oil: float = 50e3          # J/K, oil, crankcase, gearbox (assumed; ~5 min time constant)
    f_cyl: float = 0.25          # share of fuel energy into the heads/coolant (assumed)
    f_fric: float = 0.8          # share of friction power ending in the oil (assumed)
    ua_co: float = 30.0          # W/K, heads <-> oil (assumed)
    visc_slope: float = 0.025    # viscosity ~ exp(slope * (100 - T)) (assumed, multigrade oil)
    p_relief: float = 6.0        # bar, relief valve (assumed)
    t_open_cool: float = 80.0    # C, coolant thermostat starts to open (assumed)
    t_open_oil: float = 85.0     # C, oil cooler bypass starts to close (assumed)
    ua_cool0: float = 0.0        # calibrated
    ua_oil0: float = 0.0         # calibrated
    k_oil: float = 0.0           # calibrated
    h_cooling: float = 1.0
    h_oil_pump: float = 1.0


def _ua(ua0, ias):
    return ua0 * (max(ias, 1.0) / V_REF) ** 0.8


def calibrate(eng, tp=ThermalParams(), cht=110.0, oil=105.0, oil_p=3.6):
    op = operating_point(5500, 35.4, 0, p=eng.p)
    t_amb = 15.0
    q_cyl = tp.f_cyl * op["fuel_power_kw"] * 1000
    q_fr = tp.f_fric * op["friction_kw"] * 1000
    tp.ua_cool0 = (q_cyl - tp.ua_co * (cht - oil)) / (cht - t_amb)
    tp.ua_oil0 = (q_fr + tp.ua_co * (cht - oil)) / (oil - t_amb)
    tp.k_oil = oil_p / 5500          # at 100 C oil (viscosity factor 1)
    return tp


def thermostat(temp, t_open, band=15.0, closed=0.1):
    """Radiator / oil-cooler bypass: mostly closed when cold, fully open above t_open + band."""
    return float(np.clip((temp - t_open) / band, closed, 1.0))


def oil_pressure(rpm, t_oil, tp):
    visc = np.exp(tp.visc_slope * (100.0 - t_oil))
    return min(tp.p_relief, tp.k_oil * rpm * np.sqrt(visc)) * tp.h_oil_pump


class RpmTable:
    """Steady rpm on a (MAP, altitude) grid; engine speed settles in seconds,
    temperatures in minutes, so quasi-steady rpm is enough here."""

    def __init__(self, eng):
        self.maps, self.alts = np.arange(15, 40.01, 0.5), np.arange(0, 6001, 500)
        self.tab = np.array([[eng.steady_rpm(m, a) for a in self.alts] for m in self.maps])

    def __call__(self, m, a):
        i = np.clip(np.interp(m, self.maps, np.arange(len(self.maps))), 0, len(self.maps) - 1.001)
        j = np.clip(np.interp(a, self.alts, np.arange(len(self.alts))), 0, len(self.alts) - 1.001)
        i0, j0 = int(i), int(j)
        di, dj = i - i0, j - j0
        t = self.tab
        return ((1 - di) * (1 - dj) * t[i0, j0] + di * (1 - dj) * t[i0 + 1, j0]
                + (1 - di) * dj * t[i0, j0 + 1] + di * dj * t[i0 + 1, j0 + 1])


def simulate_mission(eng, tp, rpm_tab, dt=1.0, faults=None):
    """faults: list of (start_s, attribute, value) applied to a copy of tp."""
    import copy
    tp = copy.copy(tp)
    faults = sorted(faults or [])
    rows = []
    alt = 0.0
    t_cht = t_oil = 15.0                 # cold engine
    t = 0.0
    for phase, minutes, m, alt_target, v, max_rpm in MISSION:
        n = int(minutes * 60 / dt)
        alts = np.linspace(alt, alt_target, n)
        for k in range(n):
            while faults and faults[0][0] <= t:
                _, attr, val = faults.pop(0)
                setattr(tp, attr, val)
            a = alts[k]
            T_amb = isa(a)[1]
            rpm = min(rpm_tab(m, a), max_rpm)          # governor / pilot keeps rpm at the limit
            op = operating_point(rpm, m, a, p=eng.p)
            ua_c = _ua(tp.ua_cool0, v) * tp.h_cooling * thermostat(t_cht, tp.t_open_cool)
            ua_o = _ua(tp.ua_oil0, v) * thermostat(t_oil, tp.t_open_oil)
            ta = T_amb - 273.15
            q_cyl = tp.f_cyl * op["fuel_power_kw"] * 1000
            q_fr = tp.f_fric * op["friction_kw"] * 1000
            x = tp.ua_co * (t_cht - t_oil)
            t_cht += dt / tp.c_cyl * (q_cyl - ua_c * (t_cht - ta) - x)
            t_oil += dt / tp.c_oil * (q_fr + x - ua_o * (t_oil - ta))
            rows.append((t, phase, a, m, rpm, op["map_inhg"], op["power_kw"], op["egt_c"],
                         t_cht, t_oil, oil_pressure(rpm, t_oil, tp)))
            t += dt
        alt = alt_target
    import pandas as pd
    return pd.DataFrame(rows, columns=["time_s", "phase", "altitude_m", "map_target_inhg", "rpm", "map_inhg",
                                       "power_kw", "egt_c", "cht_c", "oil_temp_c", "oil_press_bar"])


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    eng = EngineDynamics()
    tp = calibrate(eng)
    rpm_tab = RpmTable(eng)
    healthy = simulate_mission(eng, tp, rpm_tab)
    onset = 0.4 * healthy["time_s"].iloc[-1]
    cooling = simulate_mission(eng, tp, rpm_tab, faults=[(onset, "h_cooling", 0.6)])
    oil = simulate_mission(eng, tp, rpm_tab, faults=[(onset, "h_oil_pump", 0.5)])

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(4, 1, figsize=(11, 10), sharex=True)
    m = healthy["time_s"] / 60
    axes[0].plot(m, healthy["altitude_m"], color="#718096")
    axes[0].set_ylabel("Altitude (m)")
    for ax, key, lab, lim in [(axes[1], "cht_c", "CHT (°C)", 135), (axes[2], "oil_temp_c", "Oil temp (°C)", 130),
                              (axes[3], "oil_press_bar", "Oil pressure (bar)", 0.8)]:
        ax.plot(m, healthy[key], color="#2b6cb0", label="healthy")
        ax.plot(m, cooling[key], color="#c53030", ls="--", label="F4 radiator at 60 % from 40 % of flight")
        ax.plot(m, oil[key], color="#d69e2e", ls=":", label="F5 oil pump at 50 % from 40 % of flight")
        ax.axhline(lim, color="#718096", ls=":", lw=1)
        ax.set_ylabel(lab)
    for ax in axes:
        ax.grid(alpha=0.3)
    axes[1].legend(fontsize=8)
    axes[0].set_title("Thermal model over the full mission (dotted grey = limit from docs/requirements.md)")
    axes[-1].set_xlabel("Time (min)")
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "thermal_mission.png"), dpi=100)
    plt.close(fig)

    def phase_end(df):
        return df.groupby("phase", sort=False).tail(1).set_index("phase")

    he = phase_end(healthy)
    t95 = {}
    for key in ("cht_c", "oil_temp_c"):
        w = healthy[healthy["phase"].isin(["warmup", "takeoff", "climb", "cruise"])]
        y = w[key].to_numpy()
        target = he.loc["cruise", key]
        t95[key] = w["time_s"].to_numpy()[np.argmax(y >= 15 + 0.95 * (target - 15))] / 60
    md = ["# M3 Thermal Model – Results", "",
          "Full mission (same profile as the synthetic data generator: warm-up, take-off, 20 min climb to "
          "5000 m, 3 h cruise, descent, landing) starting from a cold engine at 15 °C.", "",
          "Per phase the model gets an assumed manifold pressure, indicated airspeed and rpm limit "
          "(see `MISSION` in thermal.py).", "",
          "**Calibration** (assumed targets, not measured Rotax values): a max-continuous climb at sea level and "
          f"35 m/s → CHT 110 °C, oil 105 °C; oil pressure 3.6 bar at 5500 rpm with 100 °C oil. "
          f"Radiator UA = {tp.ua_cool0:.0f} W/K, oil cooler UA = {tp.ua_oil0:.0f} W/K at 35 m/s.", "",
          "**Healthy engine, value at the end of each phase**", "",
          "| Phase | Altitude (m) | rpm | Power (kW) | CHT (°C) | Oil temp (°C) | Oil pressure (bar) |",
          "|---|---|---|---|---|---|---|"]
    for ph, r in he.iterrows():
        md.append(f"| {ph} | {r['altitude_m']:.0f} | {r['rpm']:.0f} | {r['power_kw']:.1f} | {r['cht_c']:.0f} | "
                  f"{r['oil_temp_c']:.0f} | {r['oil_press_bar']:.2f} |")
    md += ["", f"- Peak CHT {healthy['cht_c'].max():.0f} °C (limit 135), peak oil temperature "
           f"{healthy['oil_temp_c'].max():.0f} °C (limit 130), lowest oil pressure after warm-up "
           f"{healthy.loc[healthy['time_s'] > 300, 'oil_press_bar'].min():.2f} bar (limit 0.8).",
           f"- Time from cold start to 95 % of cruise temperature: CHT {t95['cht_c']:.0f} min, oil {t95['oil_temp_c']:.0f} min.",
           "", "**Fault cases** (start at 40 % of the flight, in cruise)", "",
           "| Case | CHT at end (°C) | Oil temp at end (°C) | Oil pressure at end (bar) | First limit crossed |",
           "|---|---|---|---|---|"]
    for name, df in [("Healthy", healthy), ("F4 radiator at 60 %", cooling), ("F5 oil pump at 50 %", oil)]:
        end = df.iloc[-60 * 30]          # end of cruise (30 min before landing)
        cross = []
        for key, lim, above in [("cht_c", 135, True), ("oil_temp_c", 130, True), ("oil_press_bar", 0.8, False)]:
            bad = df[(df[key] > lim) if above else ((df[key] < lim) & (df["time_s"] > 300))]
            if len(bad):
                cross.append(f"{key} at {bad['time_s'].iloc[0] / 60:.0f} min")
        md.append(f"| {name} | {end['cht_c']:.0f} | {end['oil_temp_c']:.0f} | {end['oil_press_bar']:.2f} | "
                  f"{', '.join(cross) or 'none'} |")
    md += ["", "**Finding:** in cold cruise at 5000 m the thermostat is only partly open, so it hides a radiator "
           "that has lost 40 % of its performance: CHT rises only "
           f"{cooling.iloc[-60 * 30]['cht_c'] - healthy.iloc[-60 * 30]['cht_c']:.0f} °C. A fixed CHT limit will "
           "not catch F4 in cruise. The Digital Twin has to look at how far the thermostat must open (or at "
           "CHT during climb), which is the kind of hidden state M4 is meant to estimate."]
    md += ["", "![Thermal mission](thermal_mission.png)", "",
           "**Limitations**", "",
           "- Heat capacities, heat shares, cooler conductances and the oil viscosity slope are assumptions. "
           "The calibration targets are mid-range normal values, not measurements. Real temperatures from "
           "a test bench or flight log are needed to fit them.",
           "- One CHT for the whole engine. Real engines have one per cylinder, and the spread between "
           "cylinders is itself a fault sign (F1).",
           "- Engine speed is quasi-steady here (it settles in seconds, temperatures in minutes); rpm is "
           "capped per phase to stand in for a governor or pilot.",
           "- Faults are applied as a sudden step here, to show their effect clearly; the data generator "
           "built on this model will make them develop gradually.",
           "- The model's lowest power setting is well above a real ground idle (see dynamics.md), so the "
           "warm-up runs hotter than a real one.",
           "- Airspeed per phase is assumed. The thermostats are simple linear bypass valves."]
    with open(os.path.join(args.out, "thermal.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md[:40]))


if __name__ == "__main__":
    main()
