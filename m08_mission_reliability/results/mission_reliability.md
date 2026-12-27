# M8 Mission Success Probability – Results

20-hour ISR mission: climb at full power, 2 h transit each way at 75 %, loiter at 55 %, descent. Engine reliability as a series Reliability Block Diagram (wear-out from the M7 band, active faults from M6, random failures, dual ignition in parallel). Monte Carlo with 100,000 samples and the closed form.

| Scenario | P(success), Monte Carlo [95 % CI] | P(success), closed form |
|---|---|---|
| Healthy engine, mid-life | 99.79% [99.76% – 99.81%] | 99.80% |
| Worn engine, about 15 h left | 75.45% [75.18% – 75.71%] | 75.39% |
| Cooling fault (80 % sure, severity 0.6) | 85.27% [85.05% – 85.49%] | 85.42% |
| Oil leak (90 % sure, severity 0.5) | 77.91% [77.65% – 78.16%] | 78.15% |
| Spark plug fault (one ignition circuit) | 99.42% [99.37% – 99.46%] | 99.44% |

The 20 h mission counts as 11.0 equivalent cruise hours: the long low-power loiter wears the engine less than cruise does.

**Check:** over 30 random engine states and mission plans, Monte Carlo and closed form differ by at most 0.46% (those checks use 20,000 samples each, whose sampling error is about ±0.7 % at worst).

![Mission reliability](mission_reliability.png)

**Is the wear-out block honest?** On the 40 M7 test engines, after every flight, the M7 band gives a probability that the engine lasts another 100 h. Grouped by that probability, against what really happened (2,869 predictions):

| Predicted P(lasts 100 h) | Predictions | Mean predicted | Really lasted |
|---|---|---|---|
| 0% – 50% | 292 | 17.4% | 11.6% |
| 50% – 80% | 110 | 64.4% | 63.6% |
| 80% – 90% | 45 | 85.4% | 80.0% |
| 90% – 95% | 47 | 92.7% | 89.4% |
| 95% – 99% | 64 | 97.4% | 96.9% |
| 99% – 100% | 2311 | 100.0% | 100.0% |

Brier score 0.022 (0 is perfect; always predicting the average rate would give 0.097). The probabilities are close to what happened, slightly optimistic in the middle groups (a few points), so the wear-out block can be trusted for go / no-go decisions; the other blocks cannot be checked this way, because their rates are assumptions.

**Assumptions (all in one place in mission_reliability.py)**

- Random engine stops: 0.0001 per hour; one ignition circuit: 0.0002 per hour.
- Engine-stopping rate of an active fault at severity 1 and cruise power, per hour: turbo_degradation 0.002, injector_clog 0.004, cooling_fault 0.03, oil_leak 0.05, bearing_wear 0.02, detonation 0.04. Linear in severity.
- Wear and fault damage scale with (power / 75%)^3.
- The RUL band from M7 is read as a lognormal distribution (median and 10-90 % band).

**Limitations**

- None of the rates comes from real Rotax 914 data (not public). They set the scale of the answers; the ranking of scenarios and the effect of power are more trustworthy than the absolute numbers.
- Blocks are treated as independent; in a real engine an oil leak also speeds up bearing wear.
- The decision support (continue, reduce power, return to base) is the next step.
