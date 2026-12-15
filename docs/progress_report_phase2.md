# Progress Report – Phase 2

**Project:** Digital Twin System for Aero Piston Engines (MALE UAV)
**Period covered:** Phase 1 (Requirements & Planning) and Phase 2 (Data Pipeline + first health model)

---

## 1. Summary

- Phase 1 is complete: requirements, architecture and project structure are in place.
- The M2 data pipeline works end to end: synthetic data → preprocessing → features.
- The first health-monitoring model (M5) detects all 7 simulated faults within 5–11 minutes of onset, with a 1.6 % false alarm rate.
- All results so far use **synthetic data**. Real engine data is the main dependency for the next phases.

---

## 2. Work Completed

| Item | Module | Output |
|---|---|---|
| Requirements specification | — | [docs/requirements.md](requirements.md) |
| System architecture | — | [docs/architecture.md](architecture.md) |
| Project structure for 10 modules | all | module folders + READMEs |
| Synthetic engine data generator (7 fault types) | M2 | `m02_data_pipeline/synthetic_data_generator.py` |
| Preprocessing (spike removal, smoothing, scaling, windowing) | M2 | `m02_data_pipeline/preprocessing.py` |
| Feature extraction (residuals vs. expected values, 28 features) | M2 | `m02_data_pipeline/feature_extraction.py` |
| Baseline anomaly detector + Engine Health Index | M5 | `m05_health_monitoring/anomaly_detection.py` |

---

## 3. Results

**Test setup:** the detector was trained on 3 healthy synthetic flights and tested on 8 unseen flights (1 healthy and 7 with faults). Each fault starts at 40 % of the flight and grows gradually.

| Metric | Result | Target (requirements.md) | Status |
|---|---|---|---|
| Faults detected | 7 of 7 | all 8 target faults* | ✅ for faults simulated so far |
| Detection rate (severity ≥ 0.3) | 100 % | ≥ 95 % (NFR-03) | ✅ |
| False alarm rate | 1.6 % | ≤ 2 % (NFR-04) | ✅ |
| Time from fault onset to alarm | 5–11 min | — | early-stage detection (severity ≤ 0.08) |
| Explainability (top sensor named) | Yes | NFR-09 | ✅ |

\* F7 (detonation) is not simulated yet. It needs high-frequency vibration data.

| Fault | Delay to alarm (min) | Top sensor |
|---|---|---|
| F1 Spark plug / misfire | 6.4 | vibration |
| F2 Turbocharger degradation | 11.4 | EGT |
| F3 Fuel injector clogging | 8.4 | EGT |
| F4 Cooling degradation | 7.4 | CHT |
| F5 Oil system fault | 5.4 | oil pressure |
| F6 Bearing wear | 4.9 | vibration |
| F8 EGT sensor drift | 5.9 | EGT |

Full results and the Health Index plot: [m05_health_monitoring/results/results.md](../m05_health_monitoring/results/results.md)

---

## 4. Findings

1. **Isolation Forest was not suitable here.** It was the first model tried and caught almost no faults. It cannot rate a value outside its training range as more abnormal than the most extreme healthy value it saw. A robust Mahalanobis distance, combined with a largest-single-deviation check, solved this.
2. **Residuals work better than raw sensor values.** Comparing each sensor with its expected value for the current throttle and altitude removes the effect of the flight phase, so the faults stand out clearly.
3. **Each fault has its own signature.** For example, injector clogging and EGT sensor drift both raise EGT, but only the injector fault also lowers fuel flow. This is a good sign for fault classification (M6).

---

## 5. Limitations

- **Synthetic data only.** The faults are clean and occur one at a time, so these results are an upper bound. Real engine data will be noisier, and accuracy will be lower.
- **Most false alarms come from take-off.** 27 of the 28 false-alarm windows happen during take-off and the first minutes of the climb, when the engine changes state fastest (the other one is during descent). Phase-aware thresholds should remove most of them.
- **The expected-value model is a simple regression.** It will be replaced by the physics-based model (M3) and the Digital Twin core (M4).
- **F7 detonation is not covered yet.**

---

## 6. Next Steps

| Step | Module |
|---|---|
| Fault classification: identify *which* fault, not just that one exists | M6 |
| Phase-aware alarm thresholds to remove take-off false alarms | M5 |
| First physics-based engine model (Mean-Value Engine Model) | M3 |
| Add more flight profiles, ambient conditions and mixed faults to the generator | M2 |
| Identify a source of real engine data (test bench or flight logs) | — |
