# M5 – Health Monitoring & Anomaly Detection

Calculates the engine Health Index and flags abnormal behaviour in real time.

| | |
|---|---|
| **Input** | Residuals, features |
| **Output** | Health Index (0–100), anomaly flags |
| **Planned work** | Autoencoder, Isolation Forest, LSTM residual model |
| **Status** | ✅ Done. Built instead of the planned list: robust Mahalanobis detector with phase-aware limits and physics-twin residuals; Isolation Forest compared. Not done: autoencoder / LSTM. Known gap: sensor faults only 2/10 detected |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Baseline Anomaly Detector

`anomaly_detection.py` learns what a **healthy** engine looks like and raises an alarm when the engine stops looking healthy. It never sees fault data during training, so it can also catch faults it has never seen.

**How it works**
1. Features come from M2: residuals (measured minus expected value) for each sensor, in 1-minute windows.
2. Two scores are combined:
   - **Robust Mahalanobis distance** (Minimum Covariance Determinant): how far the whole engine state is from healthy, given how the sensors normally move together.
   - **Largest single-feature deviation**: catches one sensor going wrong early and names it (*top sensor*). This gives the operator an explanation.
3. The combined score becomes a **Health Index from 0 to 100** (100 = healthy, below 50 = alarm), smoothed over about 2 minutes.
4. An alarm is raised only after 3 windows in a row below the threshold, to avoid one-off false alarms.

**Why not Isolation Forest?** It was tried first and is kept in the results for comparison. An Isolation Forest cannot rate a value outside its training range as more abnormal than the most extreme healthy value it saw, so the large residuals caused by faults were "capped", and it detected almost nothing.

```bash
cd m05_health_monitoring
python anomaly_detection.py        # writes results/results.md and results/health_index.png
```

**Current result (synthetic data):** all 7 faults detected, 5–11 min after they start, with an overall false alarm rate of 1.6 %. See [results/results.md](results/results.md).

---

## Alarm Limits per Flight Phase

Almost all false alarms of the baseline come from **take-off and climb**, where the engine changes power quickly and healthy residuals are larger than in cruise. `phase_limits.py` keeps the same detector but learns the alarm limits separately for three groups of flight phases: *power change* (warm-up, take-off, climb), *cruise*, and *descent* (descent, landing). A phase may only **widen** the whole-flight limits, never tighten them.

```bash
python phase_limits.py             # writes results/phase_limits.md and results/phase_limits.png
```

**Result** (same 8 healthy training flights for both versions, same 8 test flights):

| | One limit | Limits per phase |
|---|---|---|
| False alarm rate | 1.8 % | **0.1 %** |
| False alarms in take-off + climb | 30 of 352 windows | 1 of 352 windows |
| Faults detected | 7 of 7 | 7 of 7 |
| Detection delay | — | unchanged |

![Phase limits](results/phase_limits.png)

**What this does not show yet:** the test faults all start in cruise, so the detection delay does not change. A fault that starts during take-off or climb would be caught later with the wider limits; that case still has to be tested. A first try that also gave cruise its own tighter limits moved the false alarms into cruise, which is why phases may only widen the limits. Full results: [results/phase_limits.md](results/phase_limits.md)

---

## Re-evaluation on Dataset v2 (harder data)

`evaluate_v2.py` re-tests M5 and M6 on the 200-flight dataset v2 (own mission and weather per flight, physics-based faults, two faults at once, sensor faults; test engine deliberately different from the twin's model). Flights 0–119 train, 120–199 test.

```bash
cd m05_health_monitoring
python evaluate_v2.py      # about 2 minutes; results/evaluation_v2.md
```

| On 80 unseen flights | Old (regression residuals, M6 trained on v1) | New (physics-twin residuals, M6 trained on v2) |
|---|---|---|
| M5: single-fault flights detected | 31 of 35 | 34 of 35 |
| M5: two-fault flights detected | 16 of 18 | 18 of 18 |
| M5: false-alarm rate (healthy windows) | 0.06 % | 0.09 % |
| M6: single engine fault named right | 12 % | 89 % |
| M6: two faults, top answer is one of them | 31 % | 93 % |
| M6: sensor fault named right | — (no class) | 72 % |

The earlier 99.8 % (M6) was measured on easy version 1 data and does not hold on v2; the v2 numbers are the honest ones. Weak spot found: the M2 cleaning step removes the short dropouts and noise that sensor faults produce, so M5 catches only 2 of 10 sensor-fault flights. Sensor checks will move before cleaning. Details: [results/evaluation_v2.md](results/evaluation_v2.md).
