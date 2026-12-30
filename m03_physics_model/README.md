# M3 – Physics-Based Engine Model

Thermodynamic and mechanical model of the engine: combustion, turbocharger, cooling and lubrication.

| | |
|---|---|
| **Input** | Throttle, altitude, outside air temperature |
| **Output** | Expected engine states |
| **Planned work** | Steady-state mean-value model (done), engine dynamics (done), thermal model (done), altitude study (done), validation on real data |
| **Status** | ✅ Done for this project. Not done: validation on real engine data (none available; checked against published Rotax 914 figures only) |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Mean-Value Engine Model (steady state)

`mvem.py` models a Rotax 914-class engine (4 cylinders, 1211 cm³, turbocharged, waste gate, no intercooler) by its average behaviour over each engine cycle. For an operating point (rpm, manifold pressure target, altitude, outside air temperature) it calculates:

1. **Ambient air** from the ISA standard atmosphere.
2. **Turbocharger:** the waste gate holds the manifold pressure target until the compressor reaches its maximum pressure ratio; compressed air gets hotter (isentropic relation, 70 % efficiency).
3. **Air flow** into the cylinders from manifold pressure, temperature and volumetric efficiency.
4. **Fuel flow** from air flow and mixture (richer at high boost, for cooling).
5. **Power and torque** from fuel energy × indicated efficiency, minus friction.
6. **EGT** from a simple exhaust energy balance.

It also has three **health factors** (turbo, injector, combustion; 1.0 = healthy) that the Digital Twin (M4) will estimate later to tell which part of the engine is wearing.

```bash
cd m03_physics_model
python calibrate.py         # fits the model, writes calibration.json and results/
```

## Calibration

Two parameters are fitted (volumetric efficiency 1.04, indicated efficiency 0.40) to five published values:

| Point | Published | Model | Error | Source |
|---|---|---|---|---|
| Take-off power, 5800 rpm | 84.5 kW | 83.5 kW | −1.2 % | [Rotax 914 UL datasheet](https://flyrotax.com/assets/files/914-UL_Datasheet_2020.pdf) |
| Max torque, 4900 rpm | 144 Nm | 143.4 Nm | −0.4 % | Rotax 914 UL datasheet |
| Max continuous power, 5500 rpm | 73.5 kW | 73.5 kW | 0.0 % | Operator manual (100 hp) |
| Take-off fuel flow | 25.9 kg/h | 26.4 kg/h | +1.8 % | [FOCA emissions data sheet](https://www.bazl.admin.ch/dam/de/sd-web/yg0hzbcJTFyX/p004foca_rotax914.pdf) |
| 65 % cruise fuel flow | 15.1 kg/h | 14.8 kg/h | −1.9 % | FOCA emissions data sheet |

![Calibration](results/mvem_calibration.png)

Full results: [results/results.md](results/results.md)

## Open issues

- **Power falls with altitude** (about 17 % by 6000 m at max continuous settings) although the turbo still holds manifold pressure. Without an intercooler the compressed air gets hotter as the pressure ratio rises, and the model leaves out the lower exhaust back-pressure at altitude. Update 20 Dec: see the altitude study below.
- **No torque peak.** The real engine's torque peaks at 4900 rpm; with a constant volumetric efficiency the model's torque keeps rising at lower rpm.
- **Every value is fitted.** With only five published numbers there is no independent check yet. Real test-bench data is needed, and the manifold pressure settings (39.9 / 35.4 inHg) must be confirmed against the engine's operator manual.

---

## Engine dynamics

`dynamics.py` adds three states that change over time on top of the steady-state model, so the Digital Twin knows how the engine gets from one operating point to the next:

1. **Turbo pressure ratio**, which lags behind demand (slower at low power, when there is little exhaust energy to spin the turbo).
2. **Manifold pressure**, which fills through the cylinders (about 0.1 s).
3. **Engine speed**, from shaft inertia and propeller load.

```bash
python dynamics.py          # throttle-step simulations, writes results/dynamics.md
```

| Throttle step (sea level) | Manifold pressure settles (90 %) | rpm settles (90 %) |
|---|---|---|
| Low power → take-off | 1.9 s (0.1 s without turbo lag) | 1.5 s |
| Cruise → take-off | 2.5 s | 2.8 s |
| Take-off → cruise | 0.07 s | 0.7 s |

![Throttle step](results/dynamics_step.png)

**Found:** at 4000 m, full throttle with a fixed-pitch propeller overspeeds the engine to about 6400 rpm (limit 5800): thin air unloads the propeller while the turbo still gives full boost. The UAV needs a constant-speed propeller or an rpm limit at altitude.

**Assumed, not measured:** manifold volume, shaft inertia, turbo time constants, throttle-to-pressure map and fixed-pitch propeller. Full list: [results/dynamics.md](results/dynamics.md).

---

## Thermal model (CHT, oil temperature, oil pressure)

`thermal.py` adds the temperatures, which change over minutes and show cooling and lubrication faults (F4, F5):

- **Two heat masses:** cylinder heads with coolant (CHT) and oil. Heat in from fuel energy and friction, heat out through the radiator and oil cooler, whose performance grows with airspeed.
- **Thermostats** bypass the radiator and oil cooler when the engine is cold.
- **Oil pressure** from the pump, rising with rpm and falling as hot oil gets thinner, capped by the relief valve.
- **Health factors** for the radiator (F4) and oil pump (F5).

```bash
python thermal.py           # full-mission simulation, writes results/thermal.md
```

Healthy mission: CHT peaks at 116 °C at take-off (limit 135) and settles at 88 °C in cruise; oil settles at 95 °C and 3.9 bar.

![Thermal mission](results/thermal_mission.png)

**Finding:** in cold cruise at 5000 m the thermostat hides a radiator that has lost 40 % of its performance: CHT rises only 5 °C, so a fixed CHT limit would not catch F4. The Digital Twin needs to estimate how hard the cooling system is working, not just compare CHT with a limit.

**Assumed, not measured:** heat capacities, heat shares, cooler sizes (calibrated to mid-range normal temperatures, not to Rotax data), thermostat settings and airspeeds. Full results: [results/thermal.md](results/thermal.md)

---

## Altitude study

`altitude.py` revisits the power loss at altitude with a published reference: the Rotax 914 Operator's Manual (as quoted on [rotax-owner.com](https://rotax-owner.com/en/912-914-technical-questions/9836-914-critical-altitude-max-mp-vs-throttle-position)) says take-off manifold pressure is available up to **2450 m** and continuous manifold pressure up to **4875 m**.

It replaces the guessed turbo limit with a **turbo power limit** and adds the **exhaust side**: a turbine power balance sets the exhaust back-pressure, which costs pumping work and leaves more residual gas in the cylinders.

```bash
python altitude.py          # writes results/altitude.md and calibration_altitude.json
```

| Critical altitude | Published | First model | New model |
|---|---|---|---|
| Continuous (35.4 inHg) | 4875 m | 6175 m | 4875 m (fitted) |
| Take-off (39.9 inHg) | 2450 m | 5300 m | **2866 m** (not fitted, +416 m) |

![Altitude](results/altitude.png)

**What changed in our understanding**

- One fitted number (the turbo power limit) now predicts the other critical altitude to within about 400 m; the first model was 2850 m off.
- **The back-pressure idea was wrong:** back-pressure relative to manifold pressure goes *up* with altitude (1.12 → 1.22), so it adds to the power loss.
- **The "power gap" was partly a misreading:** Rotax publishes where the *manifold pressure* is still available, not that the power stays constant. Without an intercooler, a turbo-normalised engine loses some power at constant manifold pressure (about 15 % by 4500 m in the model). Only measured power at altitude can say how much is real.

Two tries that did not work are described at the top of `altitude.py`. Assumptions: compression ratio 9.0, turbine size and efficiencies.
