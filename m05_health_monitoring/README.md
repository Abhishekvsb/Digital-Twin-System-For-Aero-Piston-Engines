# M5 – Health Monitoring & Anomaly Detection

Calculates the engine Health Index and flags abnormal behaviour in real time.

| | |
|---|---|
| **Input** | Residuals, features |
| **Output** | Health Index (0–100), anomaly flags |
| **Planned work** | Autoencoder, Isolation Forest, LSTM residual model |
| **Status** | 🟡 In progress – baseline detector done |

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
