# M5 – Health Monitoring & Anomaly Detection

Calculates the engine Health Index and flags abnormal behaviour in real time.

| | |
|---|---|
| **Input** | Residuals, features |
| **Output** | Health Index (0–100), anomaly flags |
| **Planned work** | Autoencoder, Isolation Forest, LSTM residual model |
| **Status** | 🟡 In progress – baseline detector and phase-aware limits done |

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
