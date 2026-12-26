# M7 Remaining-Life Prediction – Evaluation

40 test engines never used for training, 2,869 predictions (one after every flight). Metrics after Saxena et al. (PHM 2008). See evaluate_rul.py for the definitions.

| Metric | Trend baseline | ML model | Hybrid (trend below 100 h) |
|---|---|---|---|
| RMSE (h) | 297 | 149 | 155 |
| MAE (h) | 184 | 100 | 101 |
| late predictions | 35% | 49% | 46% |
| late by >20 % | 20% | 25% | 22% |
| alpha-lambda 25% | 25% | 75% | 75% |
| alpha-lambda 50% | 52% | 68% | 68% |
| alpha-lambda 75% | 57% | 42% | 42% |
| alpha-lambda 90% | 38% | 35% | 42% |
| relative accuracy | 0.67 | 0.76 | 0.77 |
| prognostic horizon (h, median) | 423 | 409 | 387 |
| prognostic horizon (share of life) | 41% | 41% | 39% |
| NFR-05 within ±10 % | 26% | 28% | 28% |

The switch point T = 100 h was chosen on the training engines, with ML predictions made out-of-fold (4 groups of engines), so the test engines played no part in it. Mean relative error on the training engines for each T: 0 h: 0.64, 100 h: 0.45, 150 h: 0.46, 200 h: 0.49, 250 h: 0.50, 300 h: 0.51, 400 h: 0.53, 500 h: 0.54, never: 0.55.

![Evaluation](evaluate_rul.png)

**What this means**

- Lowest RMSE: ML model (149 h, trend 297 h).
- Prognostic horizon (median): trend 423 h, ML 409 h, hybrid 387 h before failure. This is the warning time with predictions that can be trusted to within ±10 % of the engine's life, and the useful number for planning an engine change. All three are alike here (about 40 % of the engine's life): late in life every method gets close to the truth.
- Late predictions (more life promised than there is): trend 35%, ML 49%, hybrid 46%. For safety, maintenance should plan on the lower edge of the ML band: the 10 % quantile promised too much life in only 11% of predictions (median width of the margin it costs: 29% of the predicted RUL).
- The hybrid gains little: switching to the trend in the last 100 h helps at 90 % of life (alpha-lambda 35% → 42%) and costs a little elsewhere. The ML model alone is the simpler choice and is the default in the integrated twin.
- The trend method is better than ML at 75 % of life on alpha-lambda; ML wins clearly early in life, where the trend has almost nothing to extrapolate.
- NFR-05 (within ±10 % of true RUL): best 28%. **Not met**, and not close: even ±20 % (alpha-lambda) is reached by only 35-57 % of the predictions at 75 % and 90 % of life, because the remaining hours are small and a few tens of hours is already a large share. A realistic restatement would be an absolute bound late in life (e.g. within ±50 h in the last 300 h: 66% for the ML model here) plus the band coverage.

**Limitations**

- Simulated run-to-failure fleet with assumed wear shapes; real failure data would change all numbers.
- 40 test engines: a few engines move each percentage by 2.5 points.
- One end-of-life definition per part (a fixed health limit); real engines are removed on inspection findings and hours limits (TBO), not only on a health threshold.
