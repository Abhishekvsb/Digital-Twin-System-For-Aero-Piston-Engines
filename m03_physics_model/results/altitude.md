# M3 Altitude Study – Results

Published reference: Rotax 914 Operator's Manual (as quoted on [rotax-owner.com](https://rotax-owner.com/en/912-914-technical-questions/9836-914-critical-altitude-max-mp-vs-throttle-position)): take-off manifold pressure is available up to **2450 m**, continuous manifold pressure up to **4875 m**.

**Critical altitude** (where the turbo can no longer hold the manifold pressure)

| Setting | Published | First model (fixed PR 2.6) | New model |
|---|---|---|---|
| Continuous, 35.4 inHg, 5500 rpm | 4875 m | 6175 m | 4875 m |
| Take-off, 39.9 inHg, 5800 rpm | 2450 m | 5300 m | 2866 m |

The new model is fitted to the continuous point only (turbo power limit 6.74 kW). The take-off point is a check it was not fitted to: the model says 2866 m against the published 2450 m (+416 m). The first model was +2850 m off.

**Power at max continuous settings vs altitude**

| Altitude (m) | First model (kW) | New model (kW) | New: MAP (inHg) | New: back-pressure / MAP | New: eta_v |
|---|---|---|---|---|---|
| 0 | 73.5 | 73.7 | 35.4 | 1.12 | 1.041 |
| 500 | 72.4 | 72.4 | 35.4 | 1.14 | 1.040 |
| 1000 | 71.3 | 71.1 | 35.4 | 1.15 | 1.039 |
| 1500 | 70.2 | 69.8 | 35.4 | 1.16 | 1.038 |
| 2000 | 69.1 | 68.5 | 35.4 | 1.17 | 1.037 |
| 2500 | 68.0 | 67.3 | 35.4 | 1.18 | 1.036 |
| 3000 | 66.9 | 66.1 | 35.4 | 1.20 | 1.035 |
| 3500 | 65.9 | 64.9 | 35.4 | 1.20 | 1.034 |
| 4000 | 64.8 | 63.7 | 35.4 | 1.21 | 1.033 |
| 4500 | 63.8 | 62.6 | 35.4 | 1.22 | 1.033 |
| 5000 | 62.8 | 61.0 | 35.0 | 1.22 | 1.032 |
| 5500 | 61.8 | 58.4 | 33.9 | 1.23 | 1.032 |
| 6000 | 60.8 | 55.8 | 32.8 | 1.23 | 1.032 |
| 6500 | 57.6 | 53.4 | 31.7 | 1.23 | 1.031 |
| 7000 | 53.4 | 51.0 | 30.7 | 1.23 | 1.031 |

Power lost from sea level to 4500 m (manifold pressure still held): first model 13.2%, new model 15.1%.

**Sea-level calibration with the new model** (eta_v0 = 1.053, eta_i = 0.406)

| Point | Published | Model | Error |
|---|---|---|---|
| Take-off power | 84.5 | 83.0 | -1.8% |
| Max torque | 144 | 144.0 | +0.0% |
| Max continuous power | 73.5 | 73.7 | +0.3% |

![Altitude](altitude.png)

**What this shows**

- The turbo limit now comes from published data instead of a guessed pressure ratio, and one fitted number predicts the other critical altitude; see the first table for how close.
- **The back-pressure idea was wrong for this engine.** Exhaust back-pressure relative to manifold pressure goes UP with altitude (1.12 at sea level, 1.22 at 4500 m): the turbine needs a larger expansion ratio to drive the compressor harder. So the exhaust side adds to the power loss at altitude instead of reducing it.
- **The 'power gap' was partly a misreading.** Rotax publishes where the manifold pressure is still available, not that the power stays constant. With no intercooler, hotter compressed air and higher back-pressure make a real turbo-normalised engine lose some power at constant manifold pressure too. How much can only be checked with measured power at altitude.

**Limitations**

- Compression ratio (9.0), turbine area and efficiencies are assumptions. A constant turbo power limit is a simplification of the real compressor and turbine maps, which are not published.
- The critical altitudes come from a forum quote of the Operator's Manual, not the manual itself. They need checking against the manual of the actual engine.
- No measured power at altitude to compare the power curve against; only the manifold pressure limits are checked.
