# Changelog

## v1.0 – 31 Dec 2026

First complete version: all ten modules, end-to-end integration, a live ground-station dashboard, a 24-hour software-in-the-loop test and a final report against every requirement ([docs/final_report.md](docs/final_report.md)). All results come from simulated data.

### Day by day

| Date | Work |
|---|---|
| 5–8 Dec | Project README, requirements, system architecture, scaffold for the 10 modules, first synthetic data generator (M2) |
| 12–14 Dec | Data preprocessing and feature extraction (M2); baseline anomaly detector and Engine Health Index (M5) |
| 15 Dec | Phase 2 progress report |
| 16 Dec | CAN data acquisition and on-board ring buffer (M1); Random Forest fault classifier (M6); binary health packets and compression (M9) |
| 17 Dec | Alarm limits per flight phase (M5); AES-256-GCM encryption and store-and-forward link (M9) |
| 18 Dec | Mean-value engine model calibrated to Rotax 914 data (M3); unit tests and GitHub Actions |
| 19 Dec | Engine dynamics: turbo lag, manifold filling, shaft speed; thermal model (M3) |
| 20 Dec | Altitude study (M3); physics-driven data generator v2 (M2) |
| 21 Dec | 200-flight dataset with mixed and sensor faults; time-series storage and replay (M2) |
| 22 Dec | Physics-model residuals: the twin predicts every sensor; Extended Kalman Filter (M4) |
| 23 Dec | README restyle; in-flight health-factor estimation (M4); M5/M6 re-evaluated on harder data |
| 24 Dec | Per-alarm explanation (M6, NFR-09); detonation detection from high-rate vibration (F7) |
| 25 Dec | Run-to-failure fleet dataset; trend-based remaining-life baseline (M7) |
| 26 Dec | ML remaining-life model with calibrated uncertainty bands; prognostics evaluation (M7) |
| 27 Dec | Mission success probability; continue / reduce power / return-to-base advice (M8) |
| 28 Dec | 1,000-mission study of the advice (M8); end-to-end pipeline through all modules |
| 29–30 Dec | Dashboard server, operator display, alerts, mission view and live demo (M10); 24-hour software-in-the-loop test. Planned for 29–30 Dec, pushed late on 30 Dec |
| 31 Dec | Final report against every requirement; user guide; final README; v1.0 |

### Known open issues

- Sensor faults other than EGT drift: only 2 of 10 detected.
- The twin's health-factor alarm gave one false alarm in the 24 h test; it needs long-flight tuning.
- Remaining-life predictions: 28 % within ±10 % (NFR-05 not met).
- On-board cycle: 121 ms at the 99th percentile (NFR-02 target 100 ms); not tested on edge hardware.
- No real engine data; no hardware (CAN interface, radio, edge computer).
