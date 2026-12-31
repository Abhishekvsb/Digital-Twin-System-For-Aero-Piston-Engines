# Final Report – Results Against Every Requirement

**AI-Enabled Digital Twin for a Turbocharged Aero Piston Engine (Rotax 914-class) in a MALE UAV**
Author: Abhishek · December 2026

This report checks every requirement in [requirements.md](requirements.md) against what was built and measured. Each result links to the module result file where it was measured, with the method and the limitations. A ✅ means the target was met on the project's data; ⚠️ means partly met or met with a caveat; ❌ means not met.

> **Important.** All results come from **simulated data**. The engine model was calibrated to published Rotax 914 figures (within 2 %), but no real engine, flight or failure data was available. Nothing here has been validated on a real engine. The numbers show that the methods work on a realistic simulation, with a deliberate mismatch between the simulated engine and the twin's own model. They do not show how the system would perform in service.

---

## 1. Summary

| | Count |
|---|---|
| Functional requirements met | 12 of 13 (FR-01 partly: no 1 kHz vibration channel) |
| Non-functional requirements met | 6 of 10 (NFR-02 at the 99th percentile, NFR-03 for sensor faults, NFR-05 and NFR-10 not met) |
| Acceptance criteria met | 3 of 4 (criterion 2 not met for sensor faults) |
| Unit tests | 101, run on every push by GitHub Actions |

The full chain works end to end: CAN bus → on-board acquisition → encrypted telemetry → storage → physics-based Digital Twin → anomaly detection → fault diagnosis → remaining useful life → mission advice → live ground-station dashboard. It also runs for 24 hours without failure.

The clearest gaps are these:
- remaining-life accuracy (NFR-05, 28 % of predictions within ±10 % against a target of all of them)
- detection of sensor faults (2 of 10)
- occasional slow on-board cycles (99th percentile 121 ms against a 100 ms target)
- one false alarm from the twin's health-factor detector on a 24 h flight
- no test on edge hardware.

---

## 2. Functional requirements

| ID | Requirement | Result | |
|---|---|---|---|
| FR-01 | Acquire sensor data at ≥ 10 Hz (thermal/pressure) and ≥ 1 kHz (vibration) | 10 Hz acquisition from a simulated CAN bus with checksums and rolling counters; 914 of 915 corrupted frames rejected; a silent sensor box flagged stale within 0.4 s ([M1](../m01_data_acquisition/results/results.md)). Knock detection uses a simulated 40 kHz vibration signal ([M6 detonation](../m06_fault_diagnosis/results/detonation.md)), but **there is no 1 kHz vibration channel in the acquisition unit itself**. | ⚠️ |
| FR-02 | Timestamp, filter and buffer data on board if the link drops | Every sample timestamped and checked; 1 h ring buffer on board; store-and-forward link: **no data lost through a 5-minute dropout** ([M9](../m09_telemetry/results/secure_link.md)) | ✅ |
| FR-03 | Clean, resample, normalise; extract features | Spike removal, smoothing, healthy-data scaling, resampling, 1-minute residual features ([M2](../m02_data_pipeline/README.md)) | ✅ |
| FR-04 | Simulate engine behaviour for throttle, altitude and ambient | Mean-value engine model within 2 % of five published Rotax 914 values; dynamics, thermal model; turbo critical altitude within ~400 m of published figures ([M3](../m03_physics_model/results/results.md), [altitude](../m03_physics_model/results/altitude.md)) | ✅ |
| FR-05 | Synchronise the model with live data, estimate unmeasured states | Physics twin run beside the data; Kalman filter (CHT error 0.07 °C, oil temperature kept within 0.02 °C through a 40-min sensor outage); five wear factors estimated in flight ([M4](../m04_digital_twin_core/README.md)) | ✅ |
| FR-06 | Health Index (0–100) in real time | Engine Health Index every 30 s, alarm below 50, shown live ([M5](../m05_health_monitoring/README.md)) | ✅ |
| FR-07 | Detect anomalies, raise alerts with severity levels | Phase-aware detector on physics-twin residuals; alerts as info / warning / critical with banner and acknowledgement ([M5](../m05_health_monitoring/results/evaluation_v2.md), [M10](../m10_gcs_dashboard/README.md)) | ✅ |
| FR-08 | Classify the fault type (F1–F8) | Random Forest, 7 engine faults + 4 sensor faults, 89 % right on single faults; F7 detonation by a separate knock detector ([M6](../m05_health_monitoring/results/evaluation_v2.md)) | ✅ |
| FR-09 | Predict RUL of key components | Run-to-failure fleet of 100 simulated engines; ML model with calibrated 10–90 % band; RMSE 149 h ([M7](../m07_prognostics_rul/results/evaluate_rul.md)) | ✅ |
| FR-10 | Probability of mission completion, recommend an action | Reliability Block Diagram + Monte Carlo; continue / reduce power / return to base using the engine model. Over 1,000 simulated missions: 6.4 aircraft lost per 1,000 vs 46.8 without the twin ([M8](../m08_mission_reliability/results/scenario_study.md)) | ✅ |
| FR-11 | Transmit compressed health data to the GCS | Binary packets + compression, 1.1 kbps in the 24 h test ([M9](../m09_telemetry/results/results.md)) | ✅ |
| FR-12 | Dashboard with live parameters, health, faults, RUL, mission risk | Live operator display with all of these, plus a mission timeline ([M10](../m10_gcs_dashboard/README.md)) | ✅ |
| FR-13 | Log all data and alerts | SQLite flight store (24 h at 10 Hz written in about 6 s) and an SQLite alert log with acknowledgements ([M2 storage](../m02_data_pipeline/results/storage.md), [M10](../m10_gcs_dashboard/README.md)) | ✅ |

---

## 3. Non-functional requirements

| ID | Target | Measured | |
|---|---|---|---|
| NFR-01 | Sensor → alert at GCS ≤ 2 s | 0.53 s median, 1.48 s 99th percentile, worst 1.77 s over 2,879 cycles of the 24 h test. The first design missed it in 38 % of cycles; it was fixed by sending alerts at once and pushing to the dashboard every 0.25 s ([SIL](../integration/results/sil_24h.md)) | ✅ |
| NFR-02 | On-board inference ≤ 100 ms per cycle | 36 ms median, but 121 ms at the 99th percentile (worst 194 ms) on a shared cloud machine ([SIL](../integration/results/sil_24h.md)) | ❌ (median met) |
| NFR-03 | Fault detection ≥ 95 % | Engine faults: 34/35 single-fault flights (97 %) and 18/18 two-fault flights (100 %) on the harder 200-flight dataset; 35/35 in the M4 study. **Sensor faults: 2/10** ([M5](../m05_health_monitoring/results/evaluation_v2.md)) | ⚠️ engine faults met, sensor faults not |
| NFR-04 | False alarms ≤ 2 % | M5: 0.09 % of healthy windows on 200 flights; none in 20 healthy hours of the 24 h test. The twin's health-factor detector: one false alarm in 24 h (open issue) | ⚠️ |
| NFR-05 | RUL error ≤ 10 % of actual RUL | 28 % of predictions within ±10 % (trend baseline 26 %). The target is unrealistic early in life; the report suggests an absolute bound late in life instead ([M7](../m07_prognostics_rul/results/evaluate_rul.md)) | ❌ |
| NFR-06 | Telemetry ≤ 20 kbps | 1.1 kbps (sensor batches + health packets, encrypted, with resends) | ✅ |
| NFR-07 | ≥ 24 h continuous operation | 24 h mission processed without error, memory flat ([SIL](../integration/results/sil_24h.md)) | ✅ |
| NFR-08 | AES-256 encrypted telemetry | AES-256-GCM with counter nonces and replay protection; 17/17 tampered packets rejected in the 24 h test ([M9](../m09_telemetry/results/secure_link.md)) | ✅ |
| NFR-09 | Every alert shows its top contributing parameters | Every alert names its main deviating sensor; the per-alarm explanation puts the right sensor group first in 98 % of alerts on average ([M6 explain](../m06_fault_diagnosis/results/explain.md)) | ✅ |
| NFR-10 | Runs on embedded edge hardware (e.g. Jetson) | **Not tested**: no hardware. Everything runs in plain Python with numpy/scikit-learn, which is available on ARM boards, but timing on such a board is unknown | ❌ |

---

## 4. Acceptance criteria

| # | Criterion | Result | |
|---|---|---|---|
| 1 | Twin tracks measured parameters within ± 5 % in normal operation | On healthy flights the 1-minute twin residuals stay within ±58 rpm (about 1 %), ±0.44 inHg MAP (about 1.5 %), ±12 °C EGT (about 1.5 %), ±9 °C CHT and ±5 °C oil temperature, with a deliberately mismatched engine ([M4](../m04_digital_twin_core/results/residuals.md)) | ✅ (simulated) |
| 2 | All 8 faults detected with ≥ 95 % accuracy | F1–F7 engine faults: 34/35 and 18/18 flights detected, 35/35 in the M4 study, detonation found in 85–100 % of knock seconds. **F8 sensor faults: EGT drift 5/5, but other sensor faults 2/10** | ❌ for F8 |
| 3 | Alerts reach the dashboard within 2 s | 99 % within 1.48 s, worst 1.77 s | ✅ |
| 4 | 24 h simulated mission without failure | Done, memory flat | ✅ |

---

## 5. What was learned along the way

These are the findings that changed the design. Each is documented in its module.

- **Physics beats regression for "expected value".** With physics-twin residuals, 35 of 35 faults were detected against 26 of 35 for a regression baseline. The alarm limits became up to 10 times tighter (CHT ±9 °C vs ±53 °C) ([M4](../m04_digital_twin_core/results/residuals.md)).
- **Harder data cut classification sharply at first.** The first classifier scored 99.8 % on version 1 data but only 12 % on the physics-based data. Retrained on twin residuals, it scores 89 % ([M5/M6](../m05_health_monitoring/results/evaluation_v2.md)).
- **A slow radiator failure hides from the alarm system.** The thermostat compensates, so the alarm comes late. The twin's radiator health factor sees the failure 99 minutes earlier, so both detectors are now used ([integration](../integration/results/pipeline.md)).
- **The alert path needed redesigning.** A "next packet, next screen refresh" design missed the 2 s target. Event-driven sending fixed it ([SIL](../integration/results/sil_24h.md)).
- **Remaining life is hard to predict early.** ML halves the error of trend extrapolation but cannot reach ±10 % early in life ([M7](../m07_prognostics_rul/results/evaluate_rul.md)).
- **Mission advice pays off even with imperfect estimates.** It cut simulated losses about 7 times compared with ignoring the twin, while keeping 81 % of the mission time ([M8](../m08_mission_reliability/results/scenario_study.md)).

---

## 6. Limitations and open issues

1. **Simulated data only.** The engine model, the faults, the wear curves and the failure rates are all simulated or assumed. Real engine runs, flight data and maintenance records are needed to validate every number here.
2. **Failure rates in M8 are assumptions.** No public Rotax 914 reliability data exists. The ranking of options is more trustworthy than the absolute probabilities.
3. **Sensor faults** other than EGT drift are poorly detected (2/10). Sensor-consistency checks before the M2 cleaning step would help, because the cleaning currently smooths away some sensor-fault signs.
4. **The twin's health-factor detector** was tuned on 2–4 h flights. It gave one false turbo alarm in the 24 h test and needs a long-flight false-alarm study and a wider or time-averaged threshold.
5. **NFR-05 (RUL ±10 %)** is not met and probably not meaningful early in life. A restated target is proposed in the M7 report.
6. **No hardware.** There is no real CAN interface, radio, 1 kHz vibration sensor or edge computer, and on-board timings come from a cloud machine.
7. **Replay dashboard.** The dashboard replays flights already processed by the pipeline. The live timing was measured separately in the 24 h test.
8. **Not built from the original plan:** autoencoder / LSTM detectors, XGBoost / CNN-LSTM classifier comparison, hybrid physics-ML correction, MAVLink wrapping. The methods built instead are described in each module.

---

## 7. How to reproduce

```bash
pip install -r requirements.txt
pytest -q                                          # 101 tests
python integration/pipeline.py                    # one flight through all modules
python integration/sil_24h.py                      # the 24 h test (about 3 minutes)
python m10_gcs_dashboard/demo.py                   # live dashboard in the browser
```

Every module's README lists its own scripts; each script writes its results (Markdown and plots) to the module's `results/` folder.
