# M7 RUL with Machine Learning and Uncertainty – Results

Gradient-boosted trees with quantile loss on log(RUL), features from the twin's health estimates and the trend extrapolation (see rul_ml.py). Trained on 60 engines (4,407 flights), tested on 40 unseen engines.

| Point in life | Baseline: mean error (h) | ML: mean error (h) | Baseline: within ±10 % | ML: within ±10 % | True RUL inside the ML 10-90 % band | Band width (share of prediction) |
|---|---|---|---|---|---|---|
| 25% | 322 | 136 | 12% | 40% | 80% | 63% |
| 50% | 119 | 100 | 35% | 32% | 82% | 65% |
| 75% | 71 | 66 | 32% | 25% | 70% | 65% |
| 90% | 44 | 39 | 22% | 18% | 78% | 104% |
| **all** | **139** | **85** | **26%** | **29%** | **78%** | **69%** |

Over every test flight (not only the checkpoints) the true RUL falls inside the calibrated band 78% of the time (target 80 %).

**Calibrating the band:** straight from the quantile models, the 10-90 % band held the true RUL only 44% of the time: the models were overconfident, probably because flights of one engine are very alike and the models learn them too well. A conformal step fixes this: the training engines are split into 4 groups, each group is predicted by models trained on the other three, and the band is widened (by a factor of 1.22 on each side) until it covers 80 % of those held-out cases.

![RUL ML](rul_ml.png)

**What this means**

- The ML model reduces the mean error of the baseline (139 h → 85 h) and puts more predictions within ±10 % (26% → 29%). NFR-05 (all predictions within ±10 %) is still not met; on this data it may not be reachable early in life, when the wear that will end the engine has hardly started.
- The gain is all early in life (25 %: within ±10 % rises from 12 % to 40 %). From mid-life on the ML model is no better than the trend baseline on the ±10 % measure (slightly worse), while its error in hours is a little smaller. A sensible combination: ML early, trend extrapolation once a clear trend exists; to be tested in the evaluation step.
- The calibrated band is wide (about 70 % of the prediction from end to end). That is the honest uncertainty with 60 training engines and noisy health estimates.
- The band is the more useful output for maintenance planning: it says 'between X and Y hours' and, after calibration, can be trusted to hold the true value about as often as it promises.
- Final evaluation (prognostic horizon, alpha-lambda accuracy) follows in the next step.

**Limitations**

- Trained and tested on simulated run-to-failure data; the model has learnt the assumed wear shapes. Real fleets need real failure histories, which are rare: transfer from simulation is an open question.
- The three quantile models are trained separately; the band is forced to stay ordered. The conformal widening is one factor for all points in life, so the band is too wide at some points and too narrow at others (see the coverage column).
- Only 60 training engines. The original plan named LSTM/GRU networks; with this little data a tree model on hand-made trend features is the safer choice, and it needs no deep-learning library.
