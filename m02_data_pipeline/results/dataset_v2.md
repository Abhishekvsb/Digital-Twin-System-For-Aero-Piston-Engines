# M2 Dataset v2 – Results

200 flights from the physics-driven generator v2, 5 s samples, 651 flight hours, 469,026 samples (44 % of samples come after a fault onset). Every flight has its own mission and weather.

**Scenarios**

| Scenario | Flights |
|---|---|
| healthy | 48 |
| one engine fault | 74 |
| two engine faults | 38 |
| sensor fault only | 24 |
| sensor fault + engine fault | 16 |

**Flights containing each fault**

| Fault | Flights |
|---|---|
| F1 Spark plug degradation / misfire | 27 |
| F2 Turbocharger degradation | 25 |
| F3 Fuel injector clogging | 28 |
| F4 Cooling system degradation | 19 |
| F5 Oil system fault (pressure loss) | 24 |
| F6 Bearing / crankshaft wear | 20 |
| F8 EGT sensor drift | 23 |
| CHT sensor stuck (sensor) | 9 |
| Oil pressure sensor dropouts (sensor) | 8 |
| MAP sensor bias (drifts low) (sensor) | 10 |
| Noisy rpm pickup (sensor) | 13 |

| Mission spread | min | mean | max |
|---|---|---|---|
| Flight length (min) | 102 | 195 | 290 |
| Cruise altitude (m) | 3003 | 4426 | 5999 |
| ISA deviation (°C) | -15 | 3 | 20 |

**Do two faults simply add up?** Change at the end of cruise vs a healthy flight on the same mission; the signal where the double fault differs most from the sum of the two single faults:

| Faults together | Signal | Sum of singles | Double fault | Power, sum of singles (kW) | Power, double fault (kW) |
|---|---|---|---|---|---|
| turbo_degradation + injector_clog | power_kw | -15.25 | -14.73 | -15.3 | -14.7 |
| injector_clog + spark_plug | power_kw | -16.06 | -15.56 | -16.1 | -15.6 |
| turbo_degradation + spark_plug | power_kw | -9.93 | -9.61 | -9.9 | -9.6 |
| cooling_fault + bearing_wear | cht_c | +6.40 | +6.41 | -2.8 | -2.8 |
| oil_leak + bearing_wear | oil_press_bar | -2.26 | -2.23 | -2.8 | -2.8 |
| turbo_degradation + cooling_fault | cht_c | +5.96 | +5.64 | -4.6 | -4.6 |

In this model two faults add up closely: the largest gap is 5 % of the change. Faults in different systems (cooling + bearing, oil + bearing) add up almost exactly. Faults acting on the same combustion (turbo, injector, spark plug) lose slightly less power together than the sum, because each one shifts the operating point the other acts on. Even when signatures add up, a classifier trained only on single faults has never seen the combined pattern, so it may name only one of them. M6 will be re-trained and re-scored on this dataset (planned 23 Dec) and should be able to name more than one fault.

![Sensor faults](dataset_v2_sensor_faults.png)

Sensor faults change one reading while every other sensor and the physics stay healthy. That is how the Digital Twin can tell them apart from engine faults: an engine fault moves several sensors in a pattern the model predicts, a sensor fault breaks that pattern.

**Limitations**

- All physics assumptions of M3 and generator v2 apply. Nothing is validated on a real engine.
- Fault progressions are linear in time; real wear can be faster or step-like.
- Scenario shares and fault sizes are design choices, not real fault statistics. Real fleets see far more healthy hours, so detection rates measured here will be optimistic for false alarms.
- The CSV files are not committed; `python dataset_v2.py` rebuilds exactly the same dataset.
