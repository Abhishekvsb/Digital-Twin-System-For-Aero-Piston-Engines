# M7 – Prognostics & RUL Prediction

Predicts the Remaining Useful Life of key engine components.

| | |
|---|---|
| **Input** | Health indicator history |
| **Output** | RUL per component with confidence interval |
| **Planned work** | Run-to-failure dataset (done), trend-extrapolation baseline (done), ML model with uncertainty bands (done), evaluation against NFR-05 (done) |
| **Status** | 🟡 In progress |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Run-to-Failure Dataset

`degradation_dataset.py` simulates a fleet of 100 engines that fly missions (4–24 h, varying weather and power) until the first part reaches its failure limit. Each part wears in a typical way: turbo slowly accelerating, injector deposits linear, radiator fouling linear with sudden steps, oil pump accelerating, and bearings in two stages (nothing until a crack starts, then exponential). After every flight the dataset stores what the M4 twin would estimate: the true health plus an error sized from the M4 results.

```bash
cd m07_prognostics_rul
python degradation_dataset.py     # data/synthetic_v2/rul/ and results/degradation_dataset.md
```

| | |
|---|---|
| Engines / flights | 100 / 7,976 (60 engines for training, 40 for testing) |
| Engine life | 526 to 1,812 flight hours (median 1,041) |
| First part to fail | turbo 39, injector 21, cooling 20, bearing 13, oil pump 7 |

Spark plugs are left out: the twin cannot observe their health (no torque sensor), so they stay on scheduled replacement. A first version that included them had plugs end 75 of 100 engine lives, which hid every other part. Wear shapes and lives are assumptions, not fleet statistics. Details: [results/degradation_dataset.md](results/degradation_dataset.md).

---

## RUL Baseline: Trend Extrapolation

`rul_baseline.py` fits a trend to each part's health history after every flight and extends it to the part's failure limit; the earliest crossing is the engine's remaining useful life. The trend model per part (straight line, straight line over the last 300 h, or parabola) is chosen on the 60 training engines and scored on the 40 test engines.

```bash
python rul_baseline.py      # results/rul_baseline.md and rul_baseline.png
```

| Point in engine life | Mean error | Within ±10 % of true RUL (NFR-05) | Right part named |
|---|---|---|---|
| 25 % | 322 h | 12 % | 40 % |
| 50 % | 119 h | 35 % | 65 % |
| 75 % | 71 h | 32 % | 75 % |
| 90 % | 44 h | 22 % | 82 % |

The error in hours shrinks as wear becomes visible, but only 26 % of predictions meet the ±10 % target: **NFR-05 is not met by this baseline.** Bearings are the hardest case, because nothing changes until a crack starts. This is the reference the ML model has to beat. Details: [results/rul_baseline.md](results/rul_baseline.md).

---

## RUL with Machine Learning and Uncertainty Bands

`rul_ml.py` learns from the 60 training engines how health trends turn into remaining life. The features are the twin's health estimates per part (level, slopes over 100 h, 300 h and the whole history, curvature) and the trend baseline's time-to-limit. The model is gradient-boosted trees with quantile loss on log(RUL), giving a prediction and a 10–90 % band. The band is calibrated with a conformal step on held-out training engines.

```bash
python rul_ml.py        # results/rul_ml.md and rul_ml.png (about 1 minute)
```

| On 40 unseen engines | Trend baseline | ML model |
|---|---|---|
| Mean error | 139 h | 85 h |
| Within ±10 % of true RUL (NFR-05) | 26 % | 29 % |
| Within ±10 % at 25 % of life | 12 % | 40 % |
| True RUL inside the 10–90 % band | – | 78 % (target 80 %) |

Uncalibrated, the band held the true value only 44 % of the time, because the models were overconfident; the conformal step fixed that, at the cost of a wide band (about 70 % of the prediction). The ML model helps mostly early in life; later it is no better than the trend on the ±10 % measure. NFR-05 is still not met. Details: [results/rul_ml.md](results/rul_ml.md).

---

## Evaluation

`evaluate_rul.py` scores the trend baseline, the ML model and a hybrid (ML, switching to the trend in the last hours) on the 40 test engines with the standard prognostics metrics (Saxena et al., PHM 2008).

```bash
python evaluate_rul.py      # results/evaluate_rul.md and evaluate_rul.png (about 1 minute)
```

| On 40 unseen engines | Trend baseline | ML model | Hybrid |
|---|---|---|---|
| RMSE | 297 h | 149 h | 155 h |
| Alpha-lambda (±20 %) at 25 % / 50 % / 75 % / 90 % of life | 25 / 52 / 57 / 38 % | 75 / 68 / 42 / 35 % | 75 / 68 / 42 / 42 % |
| Prognostic horizon (median, ±10 % of life) | 423 h | 409 h | 387 h |
| Within ±10 % of true RUL (NFR-05) | 26 % | 28 % | 28 % |

The ML model halves the RMSE and is much better early in life; late in life the trend is as good or better. The hybrid gains too little to be worth it, so the ML model is the default. NFR-05 is **not met** and is not realistic as written: a few tens of hours late in life is already more than 10 %. The report suggests an absolute bound instead (within ±50 h in the last 300 h: 66 % for the ML model) and planning on the lower edge of the band, which promised too much life in only 11 % of predictions. Details: [results/evaluate_rul.md](results/evaluate_rul.md).
