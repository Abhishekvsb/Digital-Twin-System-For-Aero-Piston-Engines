# M4 Model-Based Residuals – Results

The physics twin (M3 model) replaces the M2 regression as the 'expected healthy value'. Both get the same 20 healthy training flights and are tested on 20 new healthy flights and 35 faulty flights (7 faults x 5), all from generator v2 with their own missions and weather. The test engine differs from the twin's model (efficiency, friction, coolers, oil pump; see residuals.py).

| | Physics twin | Regression (M2) |
|---|---|---|
| False-alarm rate, healthy test flights (share of samples) | 0.01 % | 0.00 % |
| Healthy test flights with any false alarm | 3 of 20 | 2 of 20 |
| Faulty flights detected | 35 of 35 | 26 of 35 |

**Per fault: flights detected and median fault severity when the first alarm came** (0 = fault just started, 1 = full severity; lower is earlier)

| Fault | Twin: detected | Twin: severity at alarm | Twin: first sensor | Regression: detected | Regression: severity at alarm |
|---|---|---|---|---|---|
| F1 Spark plug degradation / misfire | 5/5 | 0.06 | vib_rms_g | 5/5 | 0.07 |
| F2 Turbocharger degradation | 5/5 | 0.48 | egt_c | 0/5 | nan |
| F3 Fuel injector clogging | 5/5 | 0.20 | fuel_flow_lph | 5/5 | 0.49 |
| F4 Cooling system degradation | 5/5 | 0.79 | cht_c | 1/5 | 1.00 |
| F5 Oil system fault (pressure loss) | 5/5 | 0.14 | oil_press_bar | 5/5 | 0.66 |
| F6 Bearing / crankshaft wear | 5/5 | 0.04 | vib_rms_g | 5/5 | 0.04 |
| F8 EGT sensor drift | 5/5 | 0.13 | egt_c | 5/5 | 0.44 |

Check with a perfect model (test engine = twin): false alarms 0.00 %, 35 of 35 faults detected. With the deliberate model error above the twin still works, because healthy flights of the same engine teach it the residual offsets.

**Alarm limits** (how far the 1-minute mean of a sensor may stray from the expected value, in sensor units)

| Sensor | Twin | Regression |
|---|---|---|
| rpm | ±58.0 | ±658.3 |
| map_inhg | ±0.44 | ±0.43 |
| boost_bar | ±0.03 | ±0.03 |
| fuel_flow_lph | ±0.99 | ±5.20 |
| egt_c | ±11.7 | ±40.9 |
| cht_c | ±9.2 | ±52.8 |
| oil_temp_c | ±4.6 | ±47.2 |
| oil_press_bar | ±0.36 | ±1.55 |
| vib_rms_g | ±0.06 | ±0.06 |

![Residuals on a healthy flight](residuals.png)

The plot shows the healthy test flight that comes closest to the regression's limits. The regression's 'expected' values drift in descent, where this mission differs from its training flights. The twin stays near zero except for a CHT bump at take-off: that is the deliberate radiator error of the test engine, largest at full power. That bump sets the twin's CHT limit, so per-phase limits (as in M5) would make the twin tighter still in cruise.

**What this means**

- The regression only knows the missions it was trained on. On a new mission or weather its 'expected' temperatures are off by more than the faults it should find, so its alarm limits must be wide, and small faults hide under them. The physics twin follows altitude, outside air temperature and airspeed by itself, so its residuals stay close to sensor noise and its limits can be tight. Result: all 35 faults found, the turbo fault (0 of 5 before) and the cooling fault (1 of 5 before) included, and most faults are found at a much lower severity.
- False alarms are not better: 3 of 20 healthy test flights had at least one short false alarm with the twin, 2 of 20 with the regression. The limits come from only 20 healthy flights; M5 adds per-phase limits and persistence checks on top of these residuals.
- Bearing wear and spark plug faults are found first by vibration, which still uses the v1 relation, so those two rows say little about the twin.
- The residual pattern already points at the fault (first sensor column): this is the input M5/M6 will use from now on (re-evaluation planned 23 Dec).

**Limitations**

- The test engine is the M3 model with changed parameters, not a real engine. A real engine has model errors of other kinds (shapes, not just sizes), so real residuals will be larger.
- The twin uses the throttle (MAP command), phase, airspeed and outside air temperature; on the UAV these come from the autopilot and air data system, which are assumed correct here.
- Vibration still uses the v1 relation, so the twin adds nothing for vibration yet.
- Limits come from 20 healthy flights; more healthy hours would give better limits.
