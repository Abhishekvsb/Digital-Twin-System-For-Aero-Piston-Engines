# M4 – Digital Twin Core & Synchronisation

Keeps the virtual engine in step with the real one and estimates states that are not measured directly.

| | |
|---|---|
| **Input** | Clean data, physics model |
| **Output** | Estimated engine state, residuals |
| **Planned work** | Model-based residuals (done), Extended Kalman Filter state estimation (done), online health-parameter estimation, hybrid physics-ML correction |
| **Status** | 🟡 In progress |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Model-Based Residuals

`residuals.py` runs the calibrated M3 engine model next to the real engine. From how the engine is being flown (MAP command, phase, altitude, outside air temperature, airspeed, measured rpm and MAP) it predicts what every sensor should read on a healthy engine: rpm, MAP and boost, fuel flow, EGT, CHT, oil temperature and oil pressure. The difference, measured minus predicted, is the **residual**. A healthy engine stays near zero; a fault moves the residuals of the systems it affects.

This replaces the linear-regression "expected value" model from M2, which only knows the missions it was trained on.

```bash
cd m04_digital_twin_core
python residuals.py      # comparison with the M2 regression -> results/residuals.md
```

**Fair test:** the test engine is deliberately not the same as the twin's model (+3 % efficiency, +8 % friction, radiator −10 %, oil cooler +10 %, oil pump +5 %), and 20 healthy flights of that engine are used to learn the residual offsets and the alarm limits.

| On 20 new healthy flights and 35 faulty flights | Physics twin | Regression (M2) |
|---|---|---|
| Faulty flights detected | 35 of 35 | 26 of 35 |
| Turbo degradation detected | 5 of 5 | 0 of 5 |
| Alarm limit, CHT / oil temperature | ±9 / ±5 °C | ±53 / ±47 °C |
| Healthy flights with a short false alarm | 3 of 20 | 2 of 20 |

The twin's limits are 5–10 times tighter because it follows altitude, weather and airspeed by itself. False alarms are not better yet; M5 will add per-phase limits and persistence on top of these residuals. Details and limitations: [results/residuals.md](results/residuals.md).

---

## Extended Kalman Filter

`ekf.py` keeps the thermal part of the twin in step with the real engine. Without correction, the twin's model error makes it drift away from the engine. The filter blends the model's prediction with the CHT and oil temperature sensors every step, weighted by how much each can be trusted. It has 4 states: CHT, oil temperature, and two **hidden** heat terms that absorb what the model gets wrong, or what a fault changes.

```bash
python ekf.py        # results/ekf.md and results/ekf.png
```

| Result (synthetic flights, test engine differs from the model) | |
|---|---|
| CHT error: raw sensor / twin without filter / EKF | 0.80 / 1.54 / 0.07 °C RMS |
| Oil temperature sensor lost for 40 min: hold last reading / EKF | 0.86 / 0.02 °C RMS |
| CHT sensor stuck in the climb | flagged as suspect after 14 min, then ignored |
| Hidden heat into the heads, radiator fault vs healthy | about 10x larger |
| Compute time | about 70 µs per step |

Found along the way: a stuck sensor misleads the filter until it is flagged (the hidden heat term learns the wrong value), and at 5 s steps the reading check rejects good readings in the climb, so the filter must run at 1 Hz or faster. Details and limitations: [results/ekf.md](results/ekf.md).
