# Requirements Specification

**Project:** Digital Twin System for Aero Piston Engines (MALE UAV)
**Phase:** 1 – Requirements & Planning
**Version:** 0.1 (draft)

---

## 1. Scope

The system monitors a turbocharged, four-stroke aero piston engine (Rotax 914-class) installed on a MALE UAV. It creates a real-time Digital Twin of the engine to monitor its health, predict faults and estimate mission reliability, both on board (edge) and at the Ground Control Station (GCS).

---

## 2. Functional Requirements

| ID | Requirement | Module |
|---|---|---|
| FR-01 | Acquire engine sensor data at ≥ 10 Hz (thermal/pressure) and ≥ 1 kHz (vibration) | M1 |
| FR-02 | Timestamp, filter and buffer data on board if the link drops | M1, M9 |
| FR-03 | Clean, resample and normalise incoming data; extract features | M2 |
| FR-04 | Simulate engine behaviour for a given throttle, altitude and ambient condition | M3 |
| FR-05 | Synchronise the engine model with live data and estimate unmeasured states | M4 |
| FR-06 | Compute an engine Health Index (0–100) in real time | M5 |
| FR-07 | Detect anomalies and raise alerts with severity levels | M5 |
| FR-08 | Classify the detected fault type (see Section 5) | M6 |
| FR-09 | Predict Remaining Useful Life (RUL) of key components | M7 |
| FR-10 | Estimate probability of mission completion and recommend an action | M8 |
| FR-11 | Transmit compressed health data to the GCS over the telemetry link | M9 |
| FR-12 | Show live parameters, health, faults, RUL and mission risk on a dashboard | M10 |
| FR-13 | Log all data and alerts for post-flight analysis | M2, M10 |

---

## 3. Non-Functional Requirements

| ID | Category | Target |
|---|---|---|
| NFR-01 | End-to-end latency (sensor → alert at GCS) | ≤ 2 s |
| NFR-02 | On-board inference time per cycle | ≤ 100 ms |
| NFR-03 | Fault detection accuracy | ≥ 95 % |
| NFR-04 | False-alarm rate | ≤ 2 % |
| NFR-05 | RUL prediction error | ≤ 10 % of actual RUL |
| NFR-06 | Telemetry bandwidth for health data | ≤ 20 kbps |
| NFR-07 | Continuous operation | ≥ 24 h missions |
| NFR-08 | Security | Encrypted telemetry (AES-256) |
| NFR-09 | Explainability | Every fault alert shows top contributing parameters |
| NFR-10 | Edge hardware | Runs on embedded GPU / ARM board (e.g., NVIDIA Jetson) |

---

## 4. Monitored Engine Parameters

Ranges are approximate values for a Rotax 914-class engine and will be checked against the engine's operator manual before use.

| Parameter | Unit | Normal Range | Warning / Limit |
|---|---|---|---|
| Engine speed (RPM) | rpm | 4,800 – 5,500 (cruise) | > 5,800 (max, 5 min) |
| Manifold pressure (MAP) | inHg | 28 – 35 | > 39 |
| Exhaust Gas Temp (EGT) | °C | 750 – 880 | > 950 |
| Cylinder Head Temp (CHT) | °C | 75 – 110 | > 135 |
| Oil temperature | °C | 90 – 110 | < 50 or > 130 |
| Oil pressure | bar | 2.0 – 5.0 | < 0.8 or > 7.0 |
| Fuel flow | L/h | 18 – 27 | deviation > 15 % from model |
| Fuel pressure | bar | 0.25 – 0.40 | < 0.15 |
| Turbo boost | bar | 1.0 – 1.35 | > 1.40 |
| Vibration (RMS) | g | 0.2 – 1.0 | > 2.0 |
| Altitude / OAT / IAS | m / °C / km/h | flight envelope | — |

---

## 5. Target Faults and Their Signatures

| # | Fault | Main Indicators |
|---|---|---|
| F1 | Spark plug degradation / misfire | ↑ vibration, ↓ RPM stability, EGT spread between cylinders |
| F2 | Turbocharger degradation | ↓ boost, ↓ MAP at same throttle, ↑ EGT |
| F3 | Fuel injector clogging | ↓ fuel flow, ↑ EGT (lean mixture), ↓ power |
| F4 | Cooling system degradation | ↑ CHT, ↑ coolant temp, slow recovery after climb |
| F5 | Oil system fault | ↓ oil pressure, ↑ oil temperature |
| F6 | Bearing / crankshaft wear | ↑ vibration at specific frequencies, ↑ oil temperature |
| F7 | Detonation | High-frequency vibration spikes, ↑ CHT |
| F8 | Sensor fault / drift | One parameter disagrees with the model while all others are normal |

---

## 6. Data Requirements

- **Normal operation data:** ground runs and flights across the full throttle and altitude range.
- **Fault data:** test-bench fault injection plus synthetic fault data from the simulator.
- **Maintenance records:** component replacement history, for RUL labels.
- **Initial phase:** synthetic data from `m02_data_pipeline/synthetic_data_generator.py`, until real engine data is available.

---

## 7. Assumptions and Constraints

- The UAV has a CAN / serial interface to the engine ECU.
- Telemetry bandwidth is limited and may drop out; on-board processing must keep working when it does.
- Real fault data is rare, so models are first trained on simulated and synthetic data and fine-tuned later.
- Edge hardware power budget is ≤ 15 W.

---

## 8. Acceptance Criteria

1. Digital Twin outputs track measured parameters within ± 5 % in normal operation.
2. All 8 target faults are detected in validation data with ≥ 95 % accuracy.
3. Alerts reach the GCS dashboard within 2 s.
4. A full 24-hour simulated mission runs without system failure.
