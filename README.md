# AI-Enabled Real-Time Digital Twin System for Aero Piston Engines in MALE UAVs

> Health Monitoring · Fault Prediction · Mission Reliability Enhancement

![Status](https://img.shields.io/badge/status-planning-blue)
![Domain](https://img.shields.io/badge/domain-aerospace%20%7C%20UAV-informational)
![AI](https://img.shields.io/badge/AI-ML%20%7C%20Deep%20Learning-orange)

---

## Project Status

**Last updated:** 22 Dec 2026 · **Current phase:** Phase 3 – Physics engine model, Digital Twin core & AI models

| Module | Status | What exists now |
|---|---|---|
| Requirements & architecture | ✅ Done | [Requirements](docs/requirements.md), [architecture](docs/architecture.md) · 62 unit tests run on every push |
| M1 Data Acquisition | 🟡 In progress | CAN frame decoder, simulated engine CAN bus, on-board reader + ring buffer: 914/915 corrupted frames rejected, silent sensor flagged stale |
| M2 Data Pipeline | 🟡 In progress | Synthetic data generator (7 faults), physics-driven generator v2, dataset v2 (200 flights, mixed and sensor faults), preprocessing, residual features, SQLite storage + flight replay (24 h at 10 Hz written in about 6 s) |
| M3 Physics Engine Model | 🟡 In progress | Mean-value engine model (within 2 % of published Rotax 914 data), dynamics, thermal model, turbo limit matching published critical altitudes within ~400 m |
| M4 Digital Twin Core | 🟡 In progress | Physics twin predicts every sensor: 35/35 faults detected vs 26/35 with the old regression. Kalman filter keeps the twin in step: CHT error 0.07 °C vs 0.80 °C raw, bridges lost sensors, flags a stuck sensor (synthetic data) |
| M5 Health Monitoring | 🟡 In progress | Anomaly detector + Engine Health Index with alarm limits per flight phase: 7/7 faults detected, 0.1 % false alarms (synthetic data) |
| M6 Fault Diagnosis | 🟡 In progress | Random Forest classifier: names 7 fault types, 99.8 % window accuracy on unseen synthetic flights |
| M7 Prognostics / RUL | ⚪ Planned | — |
| M8 Mission Reliability | ⚪ Planned | — |
| M9 Telemetry | 🟡 In progress | Binary packets + compression (1.56 of 20 kbps), AES-256-GCM encryption, store-and-forward link simulator: no data lost through a 5-min dropout |
| M10 GCS Dashboard | ⚪ Planned | — |

Full details: [Phase 2 progress report](docs/progress_report_phase2.md)

## Next Steps

| When | Work |
|---|---|
| 15–18 Dec | M1 CAN data acquisition · M6 fault classifier · M5 phase-aware alarm limits · M9 telemetry packets and encryption · M3 physics engine model · unit tests + CI |
| 19–21 Dec | M3 engine dynamics and thermal model · physics-based data generator (mixed faults) · data storage and replay |
| 22–24 Dec | M4 Digital Twin core (Kalman filter, online health estimation) · re-test M5/M6 on harder data · detonation fault (F7) |
| 25–28 Dec | M7 Remaining Useful Life prediction · M8 mission success probability and decision support · end-to-end integration |
| 29–31 Dec | M10 live dashboard · 24-hour simulated mission test · final report and v1.0 |

---

## 1. Overview

Medium-Altitude Long-Endurance (MALE) UAVs commonly use aero piston engines (e.g., Rotax 914/915-class turbocharged engines) that run for 20+ hours per mission. A single engine failure in flight usually means loss of the mission and often of the aircraft.

This project builds a **real-time Digital Twin** of the aero piston engine: a virtual replica that runs alongside the physical engine, is fed continuously by live sensor telemetry, and uses **physics-based models + AI/ML** to:

- Monitor engine health in real time
- Detect anomalies and diagnose faults early
- Predict Remaining Useful Life (RUL) of critical components
- Estimate mission reliability and support go / no-go and in-flight decisions

---

## 2. Problem Statement

| Current Practice | Limitation |
|---|---|
| Fixed-interval (time-based) maintenance | Parts replaced too early or fail before schedule |
| Threshold-based alarms (EGT, CHT, oil pressure limits) | Alerts come late, after the fault has developed |
| Post-flight manual log analysis | No in-flight decision support |
| No mission-level risk estimate | Operators cannot judge if the engine can safely finish the mission |

**Goal:** move from *reactive* to *predictive* maintenance and give operators a quantified, real-time view of engine health and mission risk.

---

## 3. Objectives

1. Acquire and stream real-time engine data from onboard sensors / ECU.
2. Build a physics-based engine model calibrated to the real engine.
3. Synchronise the model with live data to form a Digital Twin.
4. Detect anomalies and classify faults using ML/DL models.
5. Predict RUL of key components (spark plugs, turbocharger, bearings, cylinders, fuel system).
6. Compute mission reliability and recommend actions (continue / reduce power / RTB).
7. Visualise everything in a Ground Control Station (GCS) dashboard.

---

## 4. System Architecture

```mermaid
flowchart LR
    A[Aero Piston Engine<br/>Sensors + ECU] --> B[M1: Data Acquisition<br/>& Edge Processing]
    B --> C[M9: Telemetry Link<br/>UAV ↔ GCS]
    C --> D[M2: Data Pipeline<br/>& Preprocessing]
    D --> E[M4: Digital Twin Core<br/>State Sync]
    F[M3: Physics-Based<br/>Engine Model] --> E
    E --> G[M5: Health Monitoring<br/>& Anomaly Detection]
    G --> H[M6: Fault Diagnosis]
    G --> I[M7: Prognostics / RUL]
    H --> J[M8: Mission Reliability<br/>& Decision Support]
    I --> J
    J --> K[M10: GCS Dashboard<br/>& Alerts]
    E --> K
```

---

## 5. Modules

The project is divided into **10 modules**.

| # | Module | Purpose | Key Techniques / Tools |
|---|---|---|---|
| M1 | **Sensor Data Acquisition & Edge Processing** | Collect engine parameters from sensors / ECU onboard the UAV | CAN bus, ARINC-825, MAVLink, edge filtering, Jetson / embedded Linux |
| M2 | **Data Pipeline & Preprocessing** | Clean, synchronise, normalise and store time-series data; feature extraction | Kafka / MQTT, InfluxDB / TimescaleDB, FFT, wavelet features, Pandas |
| M3 | **Physics-Based Engine Model** | Thermodynamic & mechanical model of the engine (combustion, turbocharger, cooling, lubrication) | Mean-Value Engine Model (MVEM), MATLAB/Simulink, Python, GT-Suite (optional) |
| M4 | **Digital Twin Core & Synchronisation** | Keep the virtual engine in step with the real one; estimate hidden states | Extended / Unscented Kalman Filter, model calibration, hybrid physics-ML |
| M5 | **Health Monitoring & Anomaly Detection** | Compute health indicators and flag abnormal behaviour in real time | Autoencoders, Isolation Forest, LSTM residual analysis |
| M6 | **Fault Diagnosis & Classification** | Identify the type and location of the fault | CNN / LSTM classifiers, XGBoost, SHAP for explainability |
| M7 | **Prognostics & RUL Prediction** | Predict remaining useful life of components | LSTM / GRU / Transformer, Bayesian methods, particle filters |
| M8 | **Mission Reliability & Decision Support** | Estimate probability of completing the mission; recommend actions | Reliability Block Diagrams, Bayesian Networks, Monte Carlo simulation |
| M9 | **Telemetry & Communication** | Secure, low-bandwidth link between UAV and ground | MAVLink, data compression, AES encryption, store-and-forward |
| M10 | **GCS Dashboard & Alerting** | Live visualisation of engine state, health, faults, RUL and mission risk | React / Grafana, WebSockets, 3D engine view (Three.js / Unity) |

### Cross-cutting: Testing, Validation & Simulation
- Software-in-the-Loop (SIL) and Hardware-in-the-Loop (HIL) testing
- Fault injection with synthetic and simulated data
- Model accuracy, latency and false-alarm benchmarks

---

## 6. Engine Parameters Monitored

| Category | Parameters |
|---|---|
| Thermal | Exhaust Gas Temperature (EGT), Cylinder Head Temperature (CHT), coolant temperature |
| Lubrication | Oil pressure, oil temperature |
| Performance | RPM, Manifold Absolute Pressure (MAP), throttle position, power output |
| Fuel | Fuel flow, fuel pressure, mixture / lambda |
| Turbocharger | Boost pressure, turbo speed, wastegate position |
| Mechanical | Vibration (accelerometers), crankshaft / bearing signals |
| Ignition | Spark timing, misfire indicators |
| Environment | Altitude, outside air temperature, airspeed |

---

## 7. Faults Targeted

- Spark plug degradation / misfire
- Turbocharger wear and boost loss
- Fuel injector clogging / fuel system faults
- Cooling system degradation (overheating)
- Oil system faults (pressure loss, contamination)
- Bearing and crankshaft wear (vibration-based)
- Detonation / abnormal combustion
- Sensor faults and drift

---

## 8. Technology Stack (Planned)

| Layer | Technologies |
|---|---|
| Languages | Python, C/C++, MATLAB |
| Modelling | MATLAB/Simulink, Python (SciPy, FMI/FMU) |
| AI/ML | PyTorch / TensorFlow, Scikit-learn, XGBoost |
| Streaming & Storage | MQTT / Kafka, InfluxDB / TimescaleDB |
| Communication | MAVLink, CAN |
| Visualisation | React, Grafana, Three.js |
| Deployment | Docker, NVIDIA Jetson (edge), Linux |

---

## 9. Planned Repository Structure

```
├── docs/                  # Design documents, diagrams, reports
├── data/                  # Sample / synthetic datasets
├── m01_data_acquisition/
├── m02_data_pipeline/
├── m03_physics_model/
├── m04_digital_twin_core/
├── m05_health_monitoring/
├── m06_fault_diagnosis/
├── m07_prognostics_rul/
├── m08_mission_reliability/
├── m09_telemetry/
├── m10_gcs_dashboard/
├── tests/                 # SIL / HIL / unit tests
└── README.md
```

> Latest progress: see [docs/progress_report_phase2.md](docs/progress_report_phase2.md).

---

## 10. Roadmap

| Phase | Work | Modules | Status |
|---|---|---|---|
| Phase 1 | Requirements, literature survey, data collection plan | — | ✅ Done |
| Phase 2 | Data acquisition and pipeline setup | M1, M2, M9 | 🟡 In progress |
| Phase 3 | Physics-based engine model and Digital Twin core | M3, M4 | ⚪ Planned |
| Phase 4 | AI models for anomaly detection, fault diagnosis and RUL | M5, M6, M7 | 🟡 Started (M5 baseline) |
| Phase 5 | Mission reliability and decision support | M8 | ⚪ Planned |
| Phase 6 | Dashboard, integration and SIL/HIL validation | M10, Testing | ⚪ Planned |

---

## 11. Expected Outcomes

- Early fault detection before limits are exceeded
- Accurate RUL prediction for condition-based maintenance
- Higher mission success rate and lower risk of in-flight engine failure
- Lower maintenance cost and downtime
- Real-time, explainable decision support for UAV operators

---

## 12. Applications

- Military and civil MALE UAV fleets
- General aviation piston engines
- Engine test benches and maintenance (MRO) centres

---

## 13. License

To be decided.

## 14. Contributors

To be added.
