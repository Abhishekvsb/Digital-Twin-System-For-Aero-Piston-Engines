# M4 – Digital Twin Core & Synchronisation

Keeps the virtual engine in step with the real one and estimates states that are not measured directly.

| | |
|---|---|
| **Input** | Clean data, physics model |
| **Output** | Estimated engine state, residuals |
| **Planned work** | Model-based residuals (done), Extended Kalman Filter state estimation, online health-parameter estimation, hybrid physics-ML correction |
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
