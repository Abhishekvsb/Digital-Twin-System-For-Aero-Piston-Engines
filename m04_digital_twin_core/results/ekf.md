# M4 Extended Kalman Filter – Results

Thermal EKF (4 states: CHT, oil temperature, hidden heat into heads, hidden heat into oil), 1 s steps. Test engine deliberately differs from the twin's model (radiator -10 %, oil cooler +10 %, efficiency, friction; see residuals.py). 'True' values are the same flight without sensor noise.

**1. Accuracy on 5 healthy flights** (RMS error vs true value after the first 10 min, °C)

| Signal | Raw sensor | Twin without filter (open loop) | EKF |
|---|---|---|---|
| cht_c | 0.80 | 1.54 | 0.07 |
| oil_temp_c | 0.50 | 0.69 | 0.06 |

Compute time: 68 µs per step on this machine (NFR-02 allows 100 ms per cycle for all on-board inference).

Step size matters: at 5 s steps the 4-sigma reading check wrongly rejects good CHT readings in the climb, where the temperature moves a lot between steps, and the CHT error rises to 0.88 °C (flight 0). With a 6-sigma check it is 0.18 °C. The filter should run at 1 Hz or faster; M1 delivers 10 Hz.

**2. Oil temperature sensor lost for 40 min in cruise** (error during the outage, °C)

| Method | RMS error | Largest error |
|---|---|---|
| Hold the last reading | 0.86 | 1.09 |
| EKF (model carries on alone) | 0.02 | 0.05 |

Holding the last reading also freezes the sensor noise of that one sample, and any slow change. The EKF keeps running the model, corrected by everything it learnt before the outage, so it stays within a few hundredths of a degree here (in steady cruise; see the next case for changing conditions).

**3. Sensor faults while conditions change**

The CHT sensor sticks 2 min into the climb, while the heads are cooling down from take-off; the oil temperature sensor is lost 10 min before the descent, so its outage covers the descent.

| | Result |
|---|---|
| CHT sensor flagged as suspect | 13.8 min after it sticks |
| CHT error after it sticks: stuck reading / EKF | 21.2 / 4.7 °C RMS |
| Oil temperature error while lost: hold last / EKF | 1.1 / 0.2 °C RMS |

A stuck sensor cannot be seen while nothing changes. Here the heads cool slowly in the climb, and for the first minutes the filter partly believes the stuck reading: it raises its hidden heat term to explain it, and its CHT estimate is up to 17 °C too high before the sensor is flagged. After that the twin ignores the sensor, but keeps part of the wrongly learnt heat, so it stays about 3 °C high. Better: when a sensor is flagged, reset the hidden heat term to its value from before the fault (planned with the health-parameter estimation).

**4. Hidden heat term as a health signal** (radiator loses 55 % from 30 % of the flight)

| | Extra heat into the heads at end of cruise (kW) |
|---|---|
| Healthy engine (only model error) | +4.3 |
| Radiator fault | +42.1 |

The numbers are large because of the thermostat: in the healthy model a few degrees more CHT opens the radiator a lot more, so the filter needs a lot of extra heat to explain a hotter head. As a size it means little; as a signal it is clear, about 10 times the healthy value. The filter explains the hotter heads as extra heat it cannot account for. M4's next step turns these terms into named health factors (cooling, friction) with their own uncertainty.

![EKF](ekf.png)

**Limitations**

- Only the thermal part of the twin is filtered. rpm, MAP, fuel flow and EGT respond in seconds and are measured directly, so the twin uses them as inputs; their health is estimated in the next step (health-parameter estimation).
- Noise levels (R, Q) are tuned on synthetic data. Real sensors need their own values, best found from ground-run data.
- The test engine is the M3 model with changed parameters; a real engine has other kinds of model error.
- A slowly drifting sensor can be absorbed into the hidden heat terms instead of being rejected. Telling a drifting sensor from a real heat change needs a second, independent signal (the pattern across sensors, which M6 uses).
