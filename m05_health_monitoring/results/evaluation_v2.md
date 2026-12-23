# M5 / M6 Re-evaluation on Dataset v2 – Results

Dataset v2: 200 flights with their own missions and weather, single faults, two faults at once and sensor faults; 5 s samples. Flights 0-119 train, 120-199 test (80 flights never seen in training). The test engine differs from the twin's model.

## M5 anomaly detection

Same phase-aware detector, same alarm rule (3 abnormal 30 s windows in a row); only the 'expected healthy value' changes. Fault flights count as detected if an alarm comes once the fault is developed (severity 0.3 or more; sensor faults from their start).

| | Regression residuals (old) | Physics-twin residuals (new) |
|---|---|---|
| False-alarm rate (healthy windows) | 0.06% | 0.09% |
| Flights with a false alarm in their healthy part | 10 of 80 | 9 of 80 |
| Flights detected: single faults | 31 of 35 | 34 of 35 |
| Flights detected: mixed faults | 16 of 18 | 18 of 18 |
| Flights detected: sensor faults | 3 of 10 | 2 of 10 |

For comparison, on version 1 data the old detector had 0.1 % false alarms and found 7 of 7 faults.

## M6 fault classifier

Share of test windows where the top answer is right (healthy windows: answer 'none'). For two faults at once: is the top answer one of them, and are both among the top two answers.

| | Old: trained on v1, regression residuals | New: trained on v2, twin residuals |
|---|---|---|
| Single engine fault | 12.1% | 88.9% |
| Healthy windows named 'none' | 18.2% | 93.3% |
| Sensor fault (old model has no such class) | 0.0% | 72.0% |
| Two faults: top answer is one of them | 30.8% | 92.9% |
| Two faults: both in the top two | 7.7% | 49.8% |

On version 1 data the old classifier scored 99.8 %.

**New classifier, per class** (test windows, top answer right)

| Class | Windows | Right |
|---|---|---|
| bearing_wear | 1,377 | 82.2% |
| cooling_fault | 366 | 68.3% |
| injector_clog | 728 | 87.4% |
| oil_leak | 1,183 | 99.7% |
| sensor:cht_stuck | 269 | 97.4% |
| sensor:map_bias | 519 | 84.2% |
| sensor:oilp_dropout | 164 | 1.2% |
| sensor:rpm_noise | 937 | 70.3% |
| sensor_drift | 1,097 | 99.0% |
| spark_plug | 1,677 | 92.5% |
| turbo_degradation | 691 | 71.6% |

**Most common mistakes (new classifier)**

| True | Answered | Windows |
|---|---|---|
| none | sensor:rpm_noise | 433 |
| none | cooling_fault | 385 |
| sensor:rpm_noise | none | 257 |
| bearing_wear | spark_plug | 245 |
| none | turbo_degradation | 150 |
| sensor:oilp_dropout | none | 147 |

## What this means

- **M5 holds up.** On the harder data the detector still finds most faults with very few false alarms. The physics twin finds a few more (34 vs 31 single-fault flights, 18 vs 16 two-fault flights) at the same false-alarm level.
- **M6 trained on v1 data collapses on v2** (single-fault accuracy 12% instead of 99.8 %): it learnt the hand-made v1 fault patterns, which the physics model does not reproduce, and the regression residuals shift with every new mission. Re-trained on v2 with twin residuals it reaches 89%. The v2 numbers are the honest ones to quote.
- **Two faults at once:** never seen in training, yet the top answer is one of the two in 93% of windows; both are in the top two in only 50%. Naming both needs a multi-label model; meanwhile M4's health factors show each part's wear separately.
- **Sensor faults expose a preprocessing problem.** M5 catches only a few sensor-fault flights, and M6 almost never recognises oil-pressure dropouts. The M2 cleaning step removes short spikes and smooths noise, so it erases exactly these faults before the models see them (the spike count is kept, but one sensor's dropouts barely move it). Fix planned: run sensor checks (dropout, stuck, noise level) on the raw data before cleaning; the M4 Kalman filter already flags stuck sensors.
- Most remaining mistakes are healthy windows named as a fault (noisy rpm, cooling, turbo). M6 only runs after M5 has raised an alarm, which filters most of these out.

## Limitations

- Still synthetic data from the same physics family as the twin (with deliberate parameter errors). Real engine data will be harder again.
- One test set of 80 flights; the numbers move by a few percent with another split.
- F7 detonation is not in this data yet (planned with high-rate vibration).
