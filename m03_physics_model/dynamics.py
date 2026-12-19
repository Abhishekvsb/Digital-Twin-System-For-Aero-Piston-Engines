"""
Engine dynamics: turbo lag, manifold filling and engine speed (module M3).

The steady-state model (mvem.py) says where the engine ends up. A Digital
Twin running next to the real engine also has to know how it gets there,
otherwise every throttle change looks like a fault for a few seconds
(that is exactly where the M5 false alarms came from).

Three states, integrated in time (explicit Euler, 10 ms step):

  1. Turbo pressure ratio PR_t. The turbo needs exhaust energy to spin up,
     so the pressure ratio it can deliver follows the demanded one with a
     time constant that is long at low power (little exhaust energy) and
     short at high power:   tau_turbo = TAU_T_FAST + TAU_T_SLOW * (1 - power fraction)
  2. Manifold pressure MAP. The manifold volume fills and empties through
     the cylinders:          tau_man = V_man / (eta_v * V_d * rpm / 120)
     MAP follows min(throttle target, PR_t * ambient pressure).
  3. Engine speed. Shaft inertia J driven by engine torque against the
     propeller load:         J d(omega)/dt = T_engine - T_prop
     T_prop = k * (rho / rho0) * rpm^2 (fixed-pitch propeller), with k set so
     the engine holds 5500 rpm at max continuous manifold pressure.

Values that are ASSUMED (no published data): manifold volume, shaft inertia,
turbo time constants, throttle-to-MAP map. They are typical for this
engine size and are listed in the results so they can be replaced once
test-bench data exists.

Usage:
    python dynamics.py        # throttle-step simulations, writes results/dynamics.*
"""

import argparse
import json
import os
from dataclasses import dataclass

import numpy as np

from mvem import INHG, EngineParams, isa, operating_point

HERE = os.path.dirname(os.path.abspath(__file__))


@dataclass
class DynParams:
    v_manifold_m3: float = 2.0e-3      # intake manifold + plenum volume (assumed)
    inertia_kgm2: float = 0.15         # engine + gearbox + propeller, at the crankshaft (assumed)
    tau_t_fast: float = 0.8            # turbo time constant at full power, s (assumed)
    tau_t_slow: float = 2.5            # extra time constant at idle, s (assumed)
    map_idle_inhg: float = 15.0        # manifold pressure at closed throttle
    map_full_inhg: float = 39.9        # take-off manifold pressure
    rpm_mc: float = 5500.0             # propeller load set so 35.4 inHg holds this rpm
    map_mc_inhg: float = 35.4


def throttle_to_map(thr, d):
    return d.map_idle_inhg + np.clip(thr, 0, 1) * (d.map_full_inhg - d.map_idle_inhg)


def load_params():
    path = os.path.join(HERE, "calibration.json")
    with open(path) as fh:
        return EngineParams(**json.load(fh))


class EngineDynamics:
    def __init__(self, p=None, d=DynParams()):
        self.p, self.d = p or load_params(), d
        self.k_prop = operating_point(d.rpm_mc, d.map_mc_inhg, p=self.p)["torque_nm"] / d.rpm_mc ** 2
        self.p_rated = operating_point(5800, d.map_full_inhg, p=self.p)["power_kw"]

    def steady_rpm(self, map_inhg, alt=0.0):
        """rpm where engine torque equals propeller torque (bisection)."""
        lo, hi = 1500.0, 6500.0
        for _ in range(50):
            mid = (lo + hi) / 2
            surplus = operating_point(mid, map_inhg, alt, p=self.p)["torque_nm"] - self._prop(mid, alt)
            lo, hi = (mid, hi) if surplus > 0 else (lo, mid)
        return mid

    def _prop(self, rpm, alt):
        rho = isa(alt)[0] / (287.05 * isa(alt)[1])
        return self.k_prop * rpm ** 2 * rho / 1.225

    def simulate(self, throttle, alt=0.0, dt=0.01, turbo_lag=True, start=None):
        """throttle: array (one value per dt). Returns dict of arrays."""
        p_amb = isa(alt)[0]
        n = len(throttle)
        out = {k: np.empty(n) for k in ("t", "rpm", "map_inhg", "pr_turbo", "power_kw", "fuel_flow_kgh", "egt_c")}
        m0 = throttle_to_map(throttle[0], self.d)
        rpm = start or self.steady_rpm(m0, alt)
        pr_t = max(m0 * INHG / p_amb, 1.0)
        map_pa = m0 * INHG
        frac = operating_point(rpm, m0, alt, p=self.p)["power_kw"] / self.p_rated
        for i in range(n):
            target = throttle_to_map(throttle[i], self.d) * INHG
            pr_dem = min(max(target / p_amb, 1.0), self.p.pr_max * self.p.h_turbo)
            if turbo_lag:
                tau_t = self.d.tau_t_fast + self.d.tau_t_slow * (1 - np.clip(frac, 0, 1))
                pr_t += dt / tau_t * (pr_dem - pr_t)
            else:
                pr_t = pr_dem
            supply = min(target, pr_t * p_amb)
            tau_m = self.d.v_manifold_m3 / (self.p.eta_v * self.p.displacement_m3 * rpm / 120)
            map_pa += min(dt / tau_m, 1.0) * (supply - map_pa)
            op = operating_point(rpm, map_pa / INHG, alt, p=self.p)
            frac = op["power_kw"] / self.p_rated
            omega_dot = (op["torque_nm"] - self._prop(rpm, alt)) / self.d.inertia_kgm2
            rpm += omega_dot * dt * 60 / (2 * np.pi)
            for k, v in (("t", i * dt), ("rpm", rpm), ("map_inhg", map_pa / INHG), ("pr_turbo", pr_t),
                         ("power_kw", op["power_kw"]), ("fuel_flow_kgh", op["fuel_flow_kgh"]),
                         ("egt_c", op["egt_c"])):
                out[k][i] = v
        return out


def settle_time(t, y, frac=0.9):
    """Time for y to cover `frac` of its total change."""
    y0, y1 = y[0], y[-1]
    if abs(y1 - y0) < 1e-9:
        return 0.0
    done = (y - y0) / (y1 - y0) >= frac
    return float(t[np.argmax(done)])


def step(thr0, thr1, seconds=25, t_step=2.0, dt=0.01):
    n = int(seconds / dt)
    thr = np.full(n, thr0)
    thr[int(t_step / dt):] = thr1
    return thr


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    eng = EngineDynamics()
    cases = [("Low power → take-off, sea level", 0.0, 1.0, 0),
             ("Cruise → take-off, sea level", 0.6, 1.0, 0),
             ("Take-off → cruise, sea level", 1.0, 0.6, 0),
             ("Low power → take-off, 4000 m", 0.0, 1.0, 4000)]
    rows, sims = [], []
    for name, a, b, alt in cases:
        thr = step(a, b)
        lag = eng.simulate(thr, alt)
        nolag = eng.simulate(thr, alt, turbo_lag=False)
        t = lag["t"] - 2.0
        m = t >= 0
        rows.append((name, settle_time(t[m], lag["map_inhg"][m]), settle_time(t[m], nolag["map_inhg"][m]),
                     settle_time(t[m], lag["rpm"][m]), lag["rpm"][0], lag["rpm"][-1],
                     lag["power_kw"][0], lag["power_kw"][-1]))
        sims.append((name, t, lag, nolag))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(3, 1, figsize=(10, 8), sharex=True)
    name, t, lag, nolag = sims[0]
    for ax, key, lab in zip(axes, ("map_inhg", "rpm", "power_kw"),
                            ("Manifold pressure (inHg)", "Engine speed (rpm)", "Power (kW)")):
        ax.plot(t, lag[key], color="#2b6cb0", label="with turbo lag")
        ax.plot(t, nolag[key], color="#718096", ls="--", label="no turbo lag (manifold + inertia only)")
        ax.set_ylabel(lab)
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8)
    axes[0].set_title(f"Throttle step: {name} at t = 0 s")
    axes[-1].set_xlabel("Time after throttle step (s)")
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "dynamics_step.png"), dpi=100)
    plt.close(fig)

    d = eng.d
    md = ["# M3 Engine Dynamics – Results", "",
          "Throttle steps simulated with the calibrated mean-value model plus three dynamic states "
          "(turbo pressure ratio, manifold pressure, engine speed). Times are how long the value takes to "
          "cover 90 % of its change after the throttle moves. \"Low power\" is the closed-throttle setting "
          "of the model (15 inHg), not ground idle.", "",
          "| Throttle step | MAP 90 % time | MAP 90 % time without turbo lag | rpm 90 % time | rpm before → after | Power before → after |",
          "|---|---|---|---|---|---|"]
    for name, tm, tn, tr, r0, r1, p0, p1 in rows:
        md.append(f"| {name} | {tm:.2f} s | {tn:.2f} s | {tr:.2f} s | {r0:.0f} → {r1:.0f} | {p0:.1f} → {p1:.1f} kW |")
    over = [r for r in rows if r[5] > 5800]
    if over:
        md += ["", f"**Overspeed found:** at 4000 m full throttle drives the engine to {over[0][5]:.0f} rpm, above the "
               "5800 rpm limit. With a fixed-pitch propeller the thinner air unloads the propeller while the turbo "
               "still delivers full manifold pressure. A real UAV needs a constant-speed propeller or an rpm limit "
               "on the throttle at altitude; the model makes this visible, but does not model the fix yet."]
    md += ["", "![Step response](dynamics_step.png)", "",
           "**Assumed values (no published data; replace with test-bench data)**", "",
           "| Parameter | Value |", "|---|---|",
           f"| Manifold + plenum volume | {d.v_manifold_m3 * 1000:.1f} L |",
           f"| Shaft inertia at the crankshaft (engine, gearbox, propeller) | {d.inertia_kgm2} kg m² |",
           f"| Turbo time constant | {d.tau_t_fast} s at full power, up to {d.tau_t_fast + d.tau_t_slow} s at idle |",
           f"| Throttle → manifold pressure | linear, {d.map_idle_inhg} inHg closed to {d.map_full_inhg} inHg open |",
           "| Propeller | fixed pitch, load ∝ rpm² × air density, holds 5500 rpm at 35.4 inHg |", "",
           "**What this means for the Digital Twin**", "",
           "- After a large throttle change the engine needs a few seconds to settle. During that time the "
           "steady-state model is wrong by design, which is why the steady-state residuals in M5 jumped at "
           "take-off. The Digital Twin core (M4) will run this dynamic model instead, so the expected values "
           "move with the engine.", "",
           "**Limitations**", "",
           "- The turbo is a first-order lag, not a turbine/compressor power balance; turbo speed is not modelled.",
           "- Fixed-pitch propeller. A constant-speed propeller would hold rpm and change the rpm response completely.",
           "- The closed-throttle setting gives about 3500 rpm, well above a real ground idle; friction at low "
           "rpm and closed-throttle airflow are not calibrated.",
           "- No measured transient data to compare against yet; the time constants are assumptions.",
           "- Temperatures (CHT, oil) are not dynamic yet; they come with the thermal model (next push)."]
    with open(os.path.join(args.out, "dynamics.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md[:12]))


if __name__ == "__main__":
    main()
