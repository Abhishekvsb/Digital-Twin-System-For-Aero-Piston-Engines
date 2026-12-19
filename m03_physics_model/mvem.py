"""
Mean-Value Engine Model (MVEM), steady state (module M3).

A mean-value model describes the engine by its average behaviour over a
whole cycle, not crank angle by crank angle. That is detailed enough for
a Digital Twin running in real time and simple enough to calibrate with
the few numbers an engine maker publishes.

Engine: Rotax 914-class, 4-cylinder, 4-stroke, 1211.2 cm3, turbocharged,
waste gate controlled, no intercooler.

Steady-state chain for one operating point (rpm, manifold pressure target,
altitude, outside air temperature):

  1. Ambient   : pressure and temperature from the ISA standard atmosphere
                 (OAT can be given instead of ISA temperature).
  2. Turbo     : the waste gate holds the manifold pressure (MAP) target as
                 long as the compressor can make it; above the critical
                 altitude MAP = PR_MAX x ambient pressure.
                 Compressor outlet temperature from the isentropic
                 relation with efficiency ETA_C (no intercooler).
  3. Air flow  : m_air = eta_v * rho_manifold * V_d * rpm / 120
  4. Fuel flow : m_fuel = m_air / (AFR_stoich * lambda), lambda from the
                 power setting (rich at take-off for cooling).
  5. Power     : indicated power = eta_i * m_fuel * LHV
                 friction power from an FMEP(rpm) correlation
                 brake power = indicated - friction, torque = P / omega
  6. EGT       : simple energy balance on the exhaust (fraction of fuel
                 energy that leaves as exhaust heat).

Calibration (calibrate.py): eta_v and eta_i are fitted to published power,
torque and fuel-flow data; everything else is a stated assumption, so
each parameter keeps a physical meaning.
"""

from dataclasses import dataclass

import numpy as np

R_AIR = 287.05          # J/(kg K)
GAMMA = 1.4
INHG = 3386.39          # Pa per inHg
LHV = 43.0e6            # J/kg, gasoline / AVGAS
AFR_ST = 14.7
CP_EXH = 1150.0         # J/(kg K)


def isa(alt_m):
    """ISA pressure (Pa) and temperature (K) up to 11 km."""
    T = 288.15 - 0.0065 * alt_m
    p = 101325.0 * (T / 288.15) ** 5.25588
    return p, T


@dataclass
class EngineParams:
    displacement_m3: float = 1211.2e-6
    eta_v: float = 1.0              # volumetric efficiency (calibrated)
    eta_i: float = 0.40             # indicated efficiency (calibrated)
    eta_c: float = 0.70             # compressor isentropic efficiency (assumed)
    pr_max: float = 2.6             # largest compressor pressure ratio (assumed)
    fmep_a: float = 97e3            # friction mean effective pressure, Pa:
    fmep_b: float = 15e3            #   a + b*(rpm/1000) + c*(rpm/1000)^2
    fmep_c: float = 5e3             #   (typical small SI engine correlation)
    exhaust_heat_frac: float = 0.33  # share of fuel energy leaving with the exhaust
    # health factors used later by the Digital Twin (1.0 = healthy)
    h_turbo: float = 1.0            # scales pr_max and eta_c
    h_injector: float = 1.0         # scales fuel delivered
    h_combustion: float = 1.0       # scales eta_i


def lambda_for(map_inhg):
    """Mixture richness used by the carburettor/ECU: rich at high boost."""
    return float(np.interp(map_inhg, [28.0, 35.4, 39.9], [0.98, 0.93, 0.82]))


def operating_point(rpm, map_target_inhg, alt_m=0.0, oat_c=None, p=EngineParams()):
    """Steady-state engine values for one operating point. Returns a dict."""
    p_amb, T_isa = isa(alt_m)
    T_amb = T_isa if oat_c is None else oat_c + 273.15

    pr_max = p.pr_max * p.h_turbo
    map_pa = min(map_target_inhg * INHG, pr_max * p_amb)
    pr = max(map_pa / p_amb, 1.0)
    eta_c = p.eta_c * p.h_turbo
    T_man = T_amb * (1 + (pr ** ((GAMMA - 1) / GAMMA) - 1) / eta_c) if pr > 1.0 else T_amb

    rho = map_pa / (R_AIR * T_man)
    m_air = p.eta_v * rho * p.displacement_m3 * rpm / 120.0
    lam = lambda_for(map_pa / INHG) / p.h_injector          # less fuel -> leaner
    m_fuel = m_air / (AFR_ST * lam)

    # Rich mixtures waste fuel: only the part that can burn gives work
    burn = min(1.0, lam)
    p_ind = p.eta_i * p.h_combustion * m_fuel * LHV * burn
    fmep = p.fmep_a + p.fmep_b * rpm / 1000 + p.fmep_c * (rpm / 1000) ** 2
    p_fric = fmep * p.displacement_m3 * rpm / 120.0
    p_brake = p_ind - p_fric
    omega = rpm * 2 * np.pi / 60

    q_exh = p.exhaust_heat_frac * m_fuel * LHV * burn
    egt = T_man + q_exh / ((m_air + m_fuel) * CP_EXH) - 273.15

    return {
        "rpm": rpm, "alt_m": alt_m, "map_inhg": map_pa / INHG, "pressure_ratio": pr,
        "manifold_temp_c": T_man - 273.15, "air_flow_kgh": m_air * 3600,
        "fuel_flow_kgh": m_fuel * 3600, "fuel_flow_lph": m_fuel * 3600 / 0.74,
        "lambda": lam, "power_kw": p_brake / 1000, "torque_nm": p_brake / omega,
        "bsfc_g_kwh": m_fuel * 3.6e9 / p_brake if p_brake > 0 else np.nan,
        "egt_c": egt, "friction_kw": p_fric / 1000, "fuel_power_kw": m_fuel * LHV / 1000,
        "map_limited": map_pa < map_target_inhg * INHG - 1,
    }
