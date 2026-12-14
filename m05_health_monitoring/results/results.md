# M5 Baseline Anomaly Detection – Results

Detector (robust Mahalanobis distance + largest single-feature deviation) trained on 3 healthy synthetic flights; tested on 8 unseen synthetic flights (fault starts at 40 % of the flight and grows gradually).

- Faults detected: 7 of 7
- Overall detection rate (severity ≥ 0.3): 100.0%
- Overall false alarm rate (all healthy windows): 1.6%
- Isolation Forest, for comparison: 0.0% detection, 0.1% false alarms

| Case                                | Detected   | Delay (min)   | Severity at detection   | Top sensor    | Detection rate (severity ≥ 0.3)   | False alarm rate   | Isolation Forest (severity ≥ 0.3)   |
|:------------------------------------|:-----------|:--------------|:------------------------|:--------------|:----------------------------------|:-------------------|:------------------------------------|
| F6 Bearing / crankshaft wear        | Yes        | 4.9           | 0.03                    | vib_rms_g     | 100.0%                            | 2.7%               | 0.0%                                |
| F4 Cooling system degradation       | Yes        | 7.4           | 0.05                    | cht_c         | 100.0%                            | 2.2%               | 0.0%                                |
| F3 Fuel injector clogging           | Yes        | 8.4           | 0.06                    | egt_c         | 100.0%                            | 1.6%               | 0.0%                                |
| Healthy engine                      | —          | —             | —                       | —             | —                                 | 0.9%               | —                                   |
| F5 Oil system fault (pressure loss) | Yes        | 5.4           | 0.04                    | oil_press_bar | 100.0%                            | 2.2%               | 0.0%                                |
| F8 EGT sensor drift                 | Yes        | 5.9           | 0.04                    | egt_c         | 100.0%                            | 0.5%               | 0.0%                                |
| F1 Spark plug degradation / misfire | Yes        | 6.4           | 0.04                    | vib_rms_g     | 100.0%                            | 1.6%               | 0.0%                                |
| F2 Turbocharger degradation         | Yes        | 11.4          | 0.08                    | egt_c         | 100.0%                            | 2.2%               | 0.0%                                |

*Severity* runs from 0 (fault just started) to 1 (end of flight). *Top sensor* is the feature that contributed most when the alarm was raised.

**Note:** this is synthetic data with clean, single faults, so these numbers are an upper bound. Real engine data will be noisier and results will be lower.

![Health Index](health_index.png)
