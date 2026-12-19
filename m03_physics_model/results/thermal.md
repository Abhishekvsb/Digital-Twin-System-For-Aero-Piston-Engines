# M3 Thermal Model – Results

Full mission (same profile as the synthetic data generator: warm-up, take-off, 20 min climb to 5000 m, 3 h cruise, descent, landing) starting from a cold engine at 15 °C.

Per phase the model gets an assumed manifold pressure, indicated airspeed and rpm limit (see `MISSION` in thermal.py).

**Calibration** (assumed targets, not measured Rotax values): a max-continuous climb at sea level and 35 m/s → CHT 110 °C, oil 105 °C; oil pressure 3.6 bar at 5500 rpm with 100 °C oil. Radiator UA = 644 W/K, oil cooler UA = 165 W/K at 35 m/s.

**Healthy engine, value at the end of each phase**

| Phase | Altitude (m) | rpm | Power (kW) | CHT (°C) | Oil temp (°C) | Oil pressure (bar) |
|---|---|---|---|---|---|---|
| warmup | 0 | 3510 | 10.2 | 55 | 51 | 4.26 |
| takeoff | 300 | 5770 | 82.5 | 116 | 89 | 4.33 |
| climb | 5000 | 5500 | 62.8 | 92 | 97 | 3.75 |
| cruise | 5000 | 5500 | 54.9 | 88 | 95 | 3.85 |
| descent | 500 | 4269 | 32.7 | 87 | 92 | 3.08 |
| landing | 0 | 3510 | 19.1 | 87 | 94 | 2.49 |

- Peak CHT 116 °C (limit 135), peak oil temperature 100 °C (limit 130), lowest oil pressure after warm-up 2.49 bar (limit 0.8).
- Time from cold start to 95 % of cruise temperature: CHT 6 min, oil 7 min.

**Fault cases** (start at 40 % of the flight, in cruise)

| Case | CHT at end (°C) | Oil temp at end (°C) | Oil pressure at end (bar) | First limit crossed |
|---|---|---|---|---|
| Healthy | 88 | 95 | 3.85 | none |
| F4 radiator at 60 % | 93 | 95 | 3.85 | none |
| F5 oil pump at 50 % | 88 | 95 | 1.93 | none |

**Finding:** in cold cruise at 5000 m the thermostat is only partly open, so it hides a radiator that has lost 40 % of its performance: CHT rises only 5 °C. A fixed CHT limit will not catch F4 in cruise. The Digital Twin has to look at how far the thermostat must open (or at CHT during climb), which is the kind of hidden state M4 is meant to estimate.

![Thermal mission](thermal_mission.png)

**Limitations**

- Heat capacities, heat shares, cooler conductances and the oil viscosity slope are assumptions. The calibration targets are mid-range normal values, not measurements. Real temperatures from a test bench or flight log are needed to fit them.
- One CHT for the whole engine. Real engines have one per cylinder, and the spread between cylinders is itself a fault sign (F1).
- Engine speed is quasi-steady here (it settles in seconds, temperatures in minutes); rpm is capped per phase to stand in for a governor or pilot.
- The model's lowest power setting is well above a real ground idle (see dynamics.md), so the warm-up runs hotter than a real one.
- Airspeed per phase is assumed. The thermostats are simple linear bypass valves.
