<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0b1120,50:7c2d12,100:f97316&height=220&section=header&text=Aero%20Engine%20Digital%20Twin&fontSize=52&fontColor=ffffff&animation=fadeIn&desc=AI-Enabled%20Real-Time%20Health%20Monitoring%20%7C%20MALE%20UAVs&descAlignY=72" alt="Aero Engine Digital Twin banner" width="100%" />

[![Typing SVG](https://readme-typing-svg.demolab.com?font=JetBrains+Mono&size=19&duration=3000&pause=1000&color=F97316&center=true&vCenter=true&width=700&lines=Physics+model+%2B+AI+running+beside+the+real+engine;Detect+faults+before+limits+are+crossed;Predict+remaining+useful+life;Quantify+mission+risk+in+real+time)](https://git.io/typing-svg)

**AI-Enabled Real-Time Digital Twin System for Aero Piston Engines in MALE UAVs**

*Health Monitoring · Fault Prediction · Mission Reliability Enhancement*

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![NumPy](https://img.shields.io/badge/NumPy-013243?style=for-the-badge&logo=numpy&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-150458?style=for-the-badge&logo=pandas&logoColor=white)
![SciPy](https://img.shields.io/badge/SciPy-8CAAE6?style=for-the-badge&logo=scipy&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?style=for-the-badge&logo=scikitlearn&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)

[![Tests](https://github.com/Abhishekvsb/Digital-Twin-System-For-Aero-Piston-Engines/actions/workflows/tests.yml/badge.svg)](https://github.com/Abhishekvsb/Digital-Twin-System-For-Aero-Piston-Engines/actions/workflows/tests.yml)
![Modules](https://img.shields.io/badge/Modules-10-f97316)
![Engine](https://img.shields.io/badge/Engine-Rotax_914--class-0ea5e9)
![Data](https://img.shields.io/badge/Data-Synthetic_%2B_published_specs-orange)
![Release](https://img.shields.io/badge/v1.0-released_31_Dec_2026-8b5cf6)
![Tests](https://img.shields.io/badge/unit_tests-101-16a34a)

[Status](#-project-status) · [Results](#-results) · [Final report](docs/final_report.md) · [User guide](docs/user_guide.md) · [Architecture](#-system-architecture) · [Modules](#-ten-modules) · [Quick start](#-quick-start) · [Roadmap](#-roadmap)

</div>

---

## 📊 Project Status

**Last updated:** 31 Dec 2026 · **Current phase:** v1.0 – complete (all modules, 24 h test, final report)

| Module | Status | What exists now |
|---|---|---|
| Requirements & architecture | ✅ Done | [Requirements](docs/requirements.md), [architecture](docs/architecture.md) · 101 unit tests run on every push |
| M1 Data Acquisition | ✅ Done | CAN frame decoder, simulated engine CAN bus, on-board reader + ring buffer: 914/915 corrupted frames rejected, silent sensor flagged stale; 4.3 million frames handled in the 24 h test. Not done: real CAN interface and 1 kHz vibration channel (need hardware) |
| M2 Data Pipeline | ✅ Done | Synthetic data generator (7 faults), physics-driven generator v2, dataset v2 (200 flights, mixed and sensor faults), preprocessing, residual features, SQLite storage + flight replay (24 h at 10 Hz written in about 6 s) |
| M3 Physics Engine Model | ✅ Done | Mean-value engine model (within 2 % of published Rotax 914 data), dynamics, thermal model, turbo limit matching published critical altitudes within ~400 m. Not validated on a real engine (no data available) |
| M4 Digital Twin Core | ✅ Done | Physics twin predicts every sensor (35/35 faults vs 26/35 before), Kalman filter (CHT error 0.07 °C), in-flight wear estimates for turbo, injector, radiator, friction and oil pump (found at 2–9 % wear). Open issue: its health-factor alarm gave one false turbo alarm in the 24 h test |
| M5 Health Monitoring | ✅ Done | Anomaly detector + Engine Health Index with per-phase limits on physics-twin residuals: 34/35 single-fault and 18/18 two-fault flights detected, 0.09 % false alarms, none in 20 healthy hours of the 24 h test. Known gap: sensor faults only 2/10 |
| M6 Fault Diagnosis | ✅ Done | Random Forest on physics-twin residuals, 7 engine faults + 4 sensor faults: 89 % right on single faults; every alert explains itself (NFR-09); F7 detonation from 40 kHz vibration: light knock alarmed in 85 % of seconds, no false alarms (simulated). Not done: XGBoost / CNN-LSTM comparison |
| M7 Prognostics / RUL | ✅ Done | Run-to-failure dataset, trend baseline, ML model with calibrated bands, evaluation: RMSE 149 h (trend 297 h), prognostic horizon about 400 h; NFR-05 (±10 %) not met, 28 % ([evaluation](m07_prognostics_rul/results/evaluate_rul.md)) |
| M8 Mission Reliability | ✅ Done | Mission success probability (Reliability Block Diagram + Monte Carlo) and decision support (continue / reduce power / return to base). Over 1,000 simulated missions the twin's decisions lose 6.4 aircraft per 1,000 vs 46.8 ignoring it and 24.1 with an abort-on-any-alert rule, keeping 81 % of the mission ([study](m08_mission_reliability/results/scenario_study.md)). Failure rates are assumptions |
| M9 Telemetry | ✅ Done | Binary packets + compression, AES-256-GCM, store-and-forward link: no data lost through a 5-min dropout; 1.1 of 20 kbps and every tampered packet rejected in the 24 h test. Not done: MAVLink wrapping and real radio tests (need hardware) |
| M10 GCS Dashboard | ✅ Done | Live operator display (Server-Sent Events, alerts on screen within 1 s): Health Index, advice with every option, fault and RUL band, parameters against Rotax 914 limits, health factors, trends, mission timeline, alert banner with acknowledge and sound, SQLite alert log. `demo.py` runs the whole system live ([module](m10_gcs_dashboard/README.md)) |
| End-to-end integration | ✅ Done | Pipeline through every module, each using only the previous module's output ([results](integration/results/pipeline.md)), and a 24 h software-in-the-loop mission: alerts at the ground station in 0.5 s (99 % within 1.5 s), 1.1 kbps, no failure, memory flat; on-board cycle 36 ms median but 121 ms at the 99th percentile ([results](integration/results/sil_24h.md)) |

Every module folder has its own README with details, results and limitations. Final summary: [final report](docs/final_report.md) · day by day: [CHANGELOG](CHANGELOG.md) · earlier: [Phase 2 progress report](docs/progress_report_phase2.md).

### 🧭 Next Steps

**v1.0 is complete (31 Dec 2026).** Every module is built, connected end to end, tested for 24 hours and checked against every requirement in the [final report](docs/final_report.md). To try it, follow the [user guide](docs/user_guide.md) or run `python m10_gcs_dashboard/demo.py`.

What would come next, in order of value:

| Next | Why |
|---|---|
| Validate on real engine data (test cell, then flights) | Every result so far is from simulation |
| Sensor-consistency checks before data cleaning | Only 2 of 10 sensor faults are detected today |
| Long-flight tuning of the twin's health-factor alarm | One false alarm in the 24 h test |
| Run on an edge computer (e.g. Jetson / ARM) | NFR-10 untested; on-board 99th percentile 121 ms vs 100 ms |
| Retrain diagnosis and remaining life on real faults and maintenance records | Both are trained on simulated faults and wear |
| Real CAN interface, MAVLink and radio | M1 and M9 use simulated links |

---

## 🛩️ Mission overview

Medium-Altitude Long-Endurance (MALE) UAVs commonly use turbocharged aero piston engines (Rotax 914/915-class) that run for 20+ hours per mission. A single engine failure in flight usually means loss of the mission and often of the aircraft.

This project builds a **real-time Digital Twin** of the engine: a virtual replica that runs beside the physical engine, is fed continuously by live sensor telemetry, and uses **physics-based models + AI/ML** to:

- 🔍 monitor engine health in real time
- ⚠️ detect anomalies and diagnose faults early
- ⏳ predict the Remaining Useful Life (RUL) of critical components
- 🎯 estimate mission reliability and support go / no-go and in-flight decisions

| Current practice | Limitation | What the twin adds |
|---|---|---|
| Fixed-interval maintenance | Parts replaced too early or fail before schedule | Wear estimate per part (condition-based maintenance) |
| Threshold alarms (EGT, CHT, oil pressure) | Alerts come late, after the fault has developed | Residuals against a physics model catch small changes early |
| Post-flight log analysis | No in-flight decision support | Live health index, fault name and confidence at the ground station |
| No mission-level risk estimate | Operator cannot judge if the engine can finish the mission | Probability of mission success and recommended action |

---

## 🏆 Results

All results below come from **synthetic data** (simulated flights, calibrated to published Rotax 914 figures). Nothing has been validated on a real engine; each module README lists its assumptions and limitations. The [final report](docs/final_report.md) checks every requirement.

<div align="center">

![Faults](https://img.shields.io/badge/Faults_detected_by_twin-35%2F35-16a34a?style=for-the-badge)
![Model](https://img.shields.io/badge/Engine_model_error-%E2%89%A42%25-0ea5e9?style=for-the-badge)
![Bandwidth](https://img.shields.io/badge/Telemetry-1.1_of_20_kbps-8b5cf6?style=for-the-badge)
![Alerts](https://img.shields.io/badge/Alert_to_ground-0.5_s-f97316?style=for-the-badge)
![24h](https://img.shields.io/badge/24_h_mission-no_failure-16a34a?style=for-the-badge)
![Encryption](https://img.shields.io/badge/Link-AES--256--GCM-334155?style=for-the-badge)

</div>

| Area | Result |
|---|---|
| Physics engine model (M3) | Within 2 % of published Rotax 914 power and fuel data; turbo limit matches published critical altitudes within ~400 m |
| Digital twin residuals (M4) | 35 of 35 faulty test flights detected, against 26 of 35 for the earlier regression model; alarm limits 5–10x tighter |
| Kalman filter (M4) | Cylinder head temperature error 0.07 °C vs 0.80 °C for the raw sensor; lost sensors bridged, stuck sensor flagged |
| Health monitoring (M5) | On the harder 200-flight dataset: 34 of 35 single-fault and 18 of 18 two-fault test flights detected, 0.09 % false alarms |
| Fault diagnosis (M6) | 89 % of single faults named right on the harder dataset, and one of two simultaneous faults in 93 % (99.8 % on the easier first dataset) |
| Remaining life (M7) | ML model with calibrated 10–90 % band: RMSE 149 h vs 297 h for trend extrapolation; about 400 h of reliable warning; only 28 % within ±10 % (NFR-05 not met) |
| Mission advice (M8) | Over 1,000 simulated missions: 6.4 aircraft lost per 1,000 following the twin, 46.8 ignoring it, 24.1 aborting on any alarm; 81 % of mission time kept |
| Telemetry (M9) | 1.1 kbps of the 20 kbps budget in the 24 h test; no data lost through a 5-minute link dropout; every tampered packet rejected |
| Dashboard (M10) | Live operator display; alerts on screen in 0.5 s median (99 % within 1.5 s) from the on-board alert |
| End to end | One flight through every module on its own outputs; a slow radiator failure found 99 min earlier by the twin's health factor than by the alarm system |
| 24 h test | 24 h simulated mission without failure, memory flat, no M5 false alarm in 20 healthy hours; on-board cycle 36 ms median, 121 ms at the 99th percentile |
| Storage (M2) | 24 h of 10 Hz data written in about 6 s; any 10-minute window read back in about 20 ms |

---

## 🧩 System Architecture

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
    classDef edge fill:#0c4a6e,stroke:#38bdf8,color:#fff;
    classDef twin fill:#164e63,stroke:#22d3ee,color:#fff;
    classDef ai fill:#312e81,stroke:#818cf8,color:#fff;
    classDef ops fill:#1e293b,stroke:#94a3b8,color:#fff;
    class A,B,C edge;
    class D,E,F twin;
    class G,H,I ai;
    class J,K ops;
```

**Data flow:** sensors → on-board acquisition (M1) → secure telemetry (M9) → data pipeline (M2) → Digital Twin core (M4, using the physics model M3) → health monitoring (M5) → fault diagnosis (M6) and remaining-life prediction (M7) → mission reliability (M8) → ground station dashboard (M10).

---

## 🔧 Ten modules

| # | Module | Purpose | Planned techniques (original plan) |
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

**What was actually built** in each module (often simpler than the original plan, and why) is in the module's README and in the [final report](docs/final_report.md).

**Engine parameters monitored:** EGT, CHT, coolant and oil temperature, oil pressure, rpm, manifold pressure, throttle, power, fuel flow, boost, vibration, altitude, outside air temperature, airspeed.

**Faults targeted:** spark plug misfire (F1) · turbocharger wear (F2) · injector clogging (F3) · cooling degradation (F4) · oil system faults (F5) · bearing / crankshaft wear (F6) · detonation (F7) · sensor faults and drift (F8).

---

## 🚀 Quick start

```bash
git clone https://github.com/Abhishekvsb/Digital-Twin-System-For-Aero-Piston-Engines.git
cd Digital-Twin-System-For-Aero-Piston-Engines
pip install -r requirements.txt

pytest -q                                         # run all unit tests

python m03_physics_model/calibrate.py             # calibrate the physics engine model
python m02_data_pipeline/generator_v2.py --plot   # simulate a flight with the physics model
python m04_digital_twin_core/residuals.py         # digital twin vs the regression baseline
python m04_digital_twin_core/ekf.py               # Kalman filter study
python integration/pipeline.py                    # one flight through all modules (about 1.5 min the first time)
python integration/sil_24h.py                     # 24-hour simulated mission test (about 3 min)
python m10_gcs_dashboard/demo.py                  # live dashboard in the browser
```

Full instructions, the dashboard explained, and how real data would go in: [docs/user_guide.md](docs/user_guide.md).

Requires Python 3.10 or newer. Each script writes its results (Markdown + plots) into the module's `results/` folder.

---

## 🗂️ Repository structure

```text
Digital-Twin-System-For-Aero-Piston-Engines/
├── docs/                     # requirements, architecture, final report, user guide
├── data/                     # sample datasets (large data is regenerated, not committed)
├── m01_data_acquisition/     # CAN frames, simulated engine bus, on-board reader
├── m02_data_pipeline/        # data generators, preprocessing, features, storage + replay
├── m03_physics_model/        # mean-value engine model, dynamics, thermal, altitude
├── m04_digital_twin_core/    # residuals, Kalman filter, health-factor estimation
├── m05_health_monitoring/    # anomaly detection, engine health index, phase-aware limits
├── m06_fault_diagnosis/      # fault classifier, per-alarm explanation, detonation
├── m07_prognostics_rul/      # run-to-failure data, remaining useful life, evaluation
├── m08_mission_reliability/  # mission success probability, decision support, scenario study
├── m09_telemetry/            # binary packets, compression, encryption, link simulator
├── m10_gcs_dashboard/        # dashboard server, operator display, alerts, live demo
├── integration/              # end-to-end pipeline, 24-hour software-in-the-loop test
├── tests/                    # unit tests, run on every push by GitHub Actions
├── CHANGELOG.md              # day-by-day work and open issues
├── requirements.txt
└── README.md
```

---

## 📅 Roadmap

| Phase | Work | Modules | Status |
|---|---|---|---|
| Phase 1 | Requirements, literature survey, data collection plan | — | ✅ Done |
| Phase 2 | Data acquisition and pipeline setup | M1, M2, M9 | ✅ Done (refined as later modules need) |
| Phase 3 | Physics-based engine model and Digital Twin core | M3, M4 | ✅ Done |
| Phase 4 | AI models for anomaly detection, fault diagnosis and RUL | M5, M6, M7 | ✅ Done |
| Phase 5 | Mission reliability and decision support | M8 | ✅ Done |
| Phase 6 | Dashboard, integration and software-in-the-loop validation | M10, Testing | ✅ Done |
| Phase 7 | Final report, user guide, v1.0 | All | ✅ Done (31 Dec 2026) |
| Next | Real engine data, edge hardware, real links | All | ⚪ Not started |

---

## 🧪 Tech stack

| Layer | Used in v1.0 | For real hardware / a fleet |
|---|---|---|
| Language | Python | C/C++ for embedded parts |
| Modelling | NumPy, SciPy (mean-value engine model, thermal model) | MATLAB/Simulink, FMI/FMU |
| AI / ML | scikit-learn | PyTorch / TensorFlow, XGBoost |
| Storage | SQLite | InfluxDB / TimescaleDB for a fleet |
| Communication | Simulated CAN bus, binary packets, AES-256-GCM | CAN, MAVLink |
| Visualisation | Matplotlib (reports); HTML/JS dashboard with Server-Sent Events (M10) | Grafana for a fleet |
| Testing | pytest, GitHub Actions | Hardware-in-the-loop |

---

## ⚠️ Limitations

- All data is **synthetic**. The physics model is calibrated to published Rotax 914 figures, not to measurements from a real engine.
- Fault effects come from the model's health factors; real faults may look different.
- No hardware-in-the-loop or flight test has been done.
- Failure rates used for the mission advice (M8) are assumptions; no public Rotax 914 reliability data exists.
- Known gaps: sensor faults 2/10, remaining life within ±10 % only 28 %, on-board 99th percentile 121 ms, one false alarm from the health-factor detector in 24 h, edge hardware untested.
- Each module README lists its own assumptions; the [final report](docs/final_report.md) lists every requirement and open issue.

---

## 👤 Developer

**Abhishek**

[![GitHub](https://img.shields.io/badge/GitHub-Abhishekvsb-181717?style=for-the-badge&logo=github)](https://github.com/Abhishekvsb)

## 📄 License

To be decided.

<div align="center">

**AERO ENGINE DIGITAL TWIN · MALE UAV · RESEARCH PROTOTYPE**

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0b1120,100:f97316&height=100&section=footer" width="100%" alt="footer" />

</div>
