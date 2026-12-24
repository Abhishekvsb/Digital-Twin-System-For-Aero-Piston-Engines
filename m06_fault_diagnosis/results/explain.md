# M6 Per-Alarm Explanation – Results

NFR-09: every fault alert shows its top contributing parameters. Each alert gets (1) how far each sensor is from what the physics twin expects, in its own units, and (2) how much each sensor pushed the classifier to this fault (occlusion: replace one sensor's features by healthy values and see how much the fault's probability drops).

Tested on 1,502 correctly classified faulty windows from the 80 unseen dataset v2 flights (at most 150 per class).

**Example alerts** (as they would reach the ground station)

```text
ALERT t+02:57 | oil_leak (confidence 0.96) | oil pressure 1.04 bar below expected, 2.9x limit (100 %); manifold pressure 0.02 inHg below expected, 0.0x limit (0 %)
ALERT t+03:33 | turbo_degradation (confidence 0.58) | fuel flow 0.21 L/h below expected, 0.2x limit (51 %); EGT 7.28 °C above expected, 0.7x limit (45 %); boost 0.01 bar below expected, 0.2x limit (4 %)
ALERT t+01:55 | cooling_fault (confidence 0.97) | CHT 0.93 °C above expected, 0.1x limit (99 %); oil temperature 0.08 °C above expected, 0.0x limit (1 %); EGT 0.32 °C below expected, 0.0x limit (0 %)
ALERT t+03:35 | sensor:cht_stuck (confidence 0.93) | CHT 0.19 °C above expected, 0.0x limit, scatter 0.3x normal (100 %); oil pressure 0.01 bar above expected, 0.0x limit (0 %)
```

**Does the explanation point at the right sensor?** (sensor physics says must move for that fault)

| Fault | Windows | Top contributor is right | Right one in top 2 | Most common top contributor | Largest twin deviation is right |
|---|---|---|---|---|---|
| bearing_wear | 150 | 100% | 100% | vibration | 100% |
| cooling_fault | 150 | 100% | 100% | CHT | 10% |
| injector_clog | 150 | 100% | 100% | fuel flow | 90% |
| oil_leak | 150 | 100% | 100% | oil pressure | 97% |
| sensor:cht_stuck | 150 | 100% | 100% | CHT | 9% |
| sensor:map_bias | 150 | 99% | 99% | manifold pressure | 99% |
| sensor:oilp_dropout | 2 | 100% | 100% | oil pressure | 100% |
| sensor:rpm_noise | 150 | 100% | 100% | rpm | 46% |
| sensor_drift | 150 | 100% | 100% | EGT | 100% |
| spark_plug | 150 | 100% | 100% | vibration | 100% |
| turbo_degradation | 150 | 77% | 82% | EGT | 77% |

Average over classes: top contributor right in 98% of alerts.

Why both explanations are needed: the twin's deviation (last column) alone points at the right sensor for most faults, but not for two cases. A slow radiator fault in cold cruise moves CHT only a little, because the thermostat hides it (see M3). A stuck sensor reads a plausible value; only its scatter vanishes. The classifier picks these up from the variation and trend features, so the alert names the sensor and says what is odd about it (for example "scatter 0.3x normal" for the stuck CHT sensor above).

Oil-pressure dropouts have only 2 windows: the M2 cleaning step removes most of them before the classifier sees them (found in the v2 re-evaluation; fix planned).

**Which sensors the classifier relies on overall** (mean contribution over all explained alerts)

| Sensor | Mean contribution |
|---|---|
| CHT | 0.171 |
| vibration | 0.159 |
| EGT | 0.148 |
| fuel flow | 0.124 |
| oil pressure | 0.099 |
| rpm | 0.092 |
| manifold pressure | 0.091 |
| oil temperature | 0.074 |
| boost | 0.003 |
| spike count | 0.001 |

**Cost:** 174 ms to explain one alert on its own, 0.25 ms per alert when many are explained in one batch (this machine). Alerts come at most a few per minute, so this fits easily within the 2 s end-to-end budget (NFR-01).

**Limitations**

- Occlusion replaces one sensor at a time. When two sensors carry the same information (fuel flow and EGT for an injector fault), each alone looks less important than both together, so shares can understate either one.
- 'Right sensor' is judged against a hand-written list of what physics says each fault must move; it checks plausibility, not the full truth.
- Synthetic data; real alerts need review by an engine expert before the explanations can be trusted.
- SHAP (from the original plan) would give finer per-feature values; occlusion per sensor was chosen because it needs no extra library and answers the operator's question directly.
