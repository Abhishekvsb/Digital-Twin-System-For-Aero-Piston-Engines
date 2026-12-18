# M3 Mean-Value Engine Model – Calibration

Two parameters are fitted to five published values: volumetric efficiency **eta_v = 1.037** and indicated efficiency **eta_i = 0.403**. Compressor efficiency (0.7), maximum compressor pressure ratio (2.6), friction and mixture settings are assumptions (see README).

A first version fitted eta_i only, with eta_v fixed at 0.85. It matched power and torque within 1 % but needed eta_i = 0.49, which is unrealistic for a spark-ignition engine, and under-predicted fuel flow by 17–20 %. Adding the fuel-flow data to the fit fixed both.

| Point | Condition | Published | Model | Error | Source | Use |
|---|---|---|---|---|---|---|
| Take-off power | 5800 rpm, 39.9 inHg | 84.5 | 83.5 | -1.2% | Rotax 914 UL datasheet | fitted |
| Max torque | 4900 rpm, 39.9 inHg | 144 | 143.4 | -0.4% | Rotax 914 UL datasheet | fitted |
| Max continuous power | 5500 rpm, 35.4 inHg | 73.5 | 73.5 | +0.0% | Operator manual (100 hp) | fitted |
| Take-off fuel flow (kg/h) | 5800 rpm, 39.9 inHg | 25.9 | 26.4 | +1.8% | FOCA emissions data | fitted |
| 65 % cruise fuel flow (kg/h) | 5000 rpm, 27.7 inHg | 15.1 | 14.8 | -1.9% | FOCA emissions data | fitted |

BSFC: take-off 316 g/kWh, 65 % cruise 270 g/kWh. EGT: take-off 825 °C, cruise 800 °C.

**Power versus altitude** (5500 rpm, 35.4 inHg target, ISA)

| Altitude (m) | MAP (inHg) | Manifold air temp (°C) | Power (kW) | Change from sea level |
|---|---|---|---|---|
| 0 | 35.4 | 35 | 73.5 | +0.0% |
| 500 | 35.4 | 39 | 72.4 | -1.5% |
| 1000 | 35.4 | 43 | 71.3 | -3.1% |
| 1500 | 35.4 | 47 | 70.2 | -4.6% |
| 2000 | 35.4 | 51 | 69.1 | -6.1% |
| 2500 | 35.4 | 55 | 68.0 | -7.5% |
| 3000 | 35.4 | 59 | 66.9 | -9.0% |
| 3500 | 35.4 | 63 | 65.9 | -10.4% |
| 4000 | 35.4 | 67 | 64.8 | -11.8% |
| 4500 | 35.4 | 72 | 63.8 | -13.2% |
| 5000 | 35.4 | 76 | 62.8 | -14.6% |
| 5500 | 35.4 | 80 | 61.8 | -15.9% |
| 6000 | 35.4 | 85 | 60.8 | -17.3% |
| 6500 | 33.8 | 83 | 57.6 | -21.6% |
| 7000 | 31.5 | 78 | 53.4 | -27.3% |

![Calibration](mvem_calibration.png)

**Open issues (honest assessment)**

- **Power falls with altitude even while the turbo still holds manifold pressure** (about 17% lost by 6000 m). The model compresses thinner air to the same pressure; without an intercooler the compressed air gets hotter as the pressure ratio rises, so less air mass fits in the cylinders. A real engine also gains from the lower exhaust back-pressure at altitude, which the model leaves out. A compressor map and an exhaust back-pressure model are planned for 20 Dec to check how much of this loss is real.
- The critical altitude (6500 m here) comes straight from the assumed maximum pressure ratio, not from data.
- eta_v comes out slightly above 1 (1.04). Intake tuning can do this, but it probably also absorbs errors in the assumed manifold temperature and mixture settings. With only five data points, every value is fitted and there is no independent check yet; real test-bench data is needed.
- The model's torque keeps rising as rpm falls, while the real engine's torque peaks at 4900 rpm. A constant volumetric efficiency cannot make that peak; below about 4500 rpm the model over-predicts torque. An rpm-dependent eta_v needs a published torque curve to fit.
- The fuel-flow data come from the FOCA emissions data sheet, which gives fuel flow for standard power settings but not the rpm and manifold pressure; the cruise rpm (5000) is our assumption.
- Steady state only. Turbo lag, manifold filling and temperatures over time come next (19 Dec).
