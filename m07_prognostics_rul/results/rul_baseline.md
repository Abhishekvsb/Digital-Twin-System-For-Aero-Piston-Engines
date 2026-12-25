# M7 RUL Baseline (trend extrapolation) – Results

Each part's health history is fitted with a trend and extended to its failure limit; the earliest crossing is the engine's RUL. Trend model per part chosen on the 60 training engines, scores on the 40 test engines.

**Trend model chosen per part** (mean error of that part's time-to-limit on training engines where it failed, hours)

| Part | linear-all | linear-recent | quadratic | Chosen |
|---|---|---|---|---|
| turbo | 305 | 210 | 168 | quadratic |
| injector | 60 | 108 | 601 | linear-all |
| cooling | 81 | 85 | 508 | linear-all |
| oil_pump | 766 | 505 | 112 | quadratic |
| bearing | 2333 | 1644 | 1024 | quadratic |

**Engine RUL on test engines** (chosen models)

| Point in life | Mean error (h) | Median relative error | Within ±10 % (NFR-05) | Right part named |
|---|---|---|---|---|
| 25% | 322 | 47% | 12% | 40% |
| 50% | 119 | 18% | 35% | 65% |
| 75% | 71 | 17% | 32% | 75% |
| 90% | 44 | 27% | 22% | 82% |

**Same, with one trend model for all parts** (share within ±10 %, all checkpoints together)

| Model | Within ±10 % | Mean error (h) |
|---|---|---|
| linear-all | 16% | 145 |
| linear-recent | 25% | 124 |
| quadratic | 19% | 180 |
| chosen per part | 26% | 139 |

![RUL baseline](rul_baseline.png)

**What this means**

- The error in hours shrinks as the wear trend becomes clear (mean 322 h at 25 % of life, 44 h at 90 %). Measured against NFR-05 it is far from enough: only 26% of all predictions are within ±10 % of the true RUL (28% at 75–90 % of life). Near the end the target is strict: 10 % of 100 h left is 10 h, about one flight.
- Choosing the trend model per part gives the most predictions within ±10 %, but a slightly larger mean error than 'linear-recent' for all parts, probably because a parabola fitted on a short early history can bend the wrong way.
- Bearings are the hardest case: nothing changes until a crack starts, so no trend can see the failure coming until the friction starts to rise.
- Naming the part that will fail first is easier than predicting when: the right part is named in most cases from mid-life on.
- The next step adds an ML model trained on the training engines' whole histories, with uncertainty bands, and must beat these numbers.

**Limitations**

- Run-to-failure data is simulated (see degradation_dataset.md); real wear may follow other shapes.
- Future missions are assumed to be like past ones (RUL in flight hours at average wear).
- 'No trend towards the limit' is reported as more than 3000 h; the operator sees 'no wear detected' rather than a number.
