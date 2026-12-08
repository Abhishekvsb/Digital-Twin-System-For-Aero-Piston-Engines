# System Architecture

**Version:** 0.1 (draft)

---

## 1. Deployment View

The system runs in two places:

| Location | Modules | Why |
|---|---|---|
| **On board the UAV (edge)** | M1, M2 (light), M4, M5, M6, M9 | Detects faults even when the telemetry link is down |
| **Ground Control Station** | M2 (full), M3, M7, M8, M10 | Heavier models, history and operator display |

```mermaid
flowchart TB
    subgraph UAV["On board UAV (Edge)"]
        S[Engine Sensors / ECU] --> M1[M1 Data Acquisition]
        M1 --> M2a[M2 Preprocessing - light]
        M2a --> M4[M4 Digital Twin Core]
        M4 --> M5[M5 Health Monitoring]
        M5 --> M6[M6 Fault Diagnosis]
        M6 --> M9a[M9 Telemetry - Air]
        M5 --> M9a
    end

    subgraph GCS["Ground Control Station"]
        M9b[M9 Telemetry - Ground] --> M2b[M2 Data Pipeline & Storage]
        M2b --> M7[M7 Prognostics / RUL]
        M3[M3 Physics Engine Model] --> M7
        M7 --> M8[M8 Mission Reliability]
        M2b --> M8
        M8 --> M10[M10 Dashboard & Alerts]
        M2b --> M10
    end

    M9a -- encrypted, compressed link --> M9b
    M3 -. model parameters .-> M4
```

---

## 2. Data Flow (one processing cycle)

1. **Acquire:** M1 reads sensors and ECU values and timestamps them.
2. **Prepare:** M2 filters noise, fills short gaps and extracts features (moving averages, rates of change, FFT bands).
3. **Synchronise:** M4 runs the engine model at the same operating point and uses a Kalman filter to correct its state with the measurements.
4. **Compare:** M5 calculates the *residuals* (measured minus predicted) and updates the Health Index.
5. **Diagnose:** if the residuals cross the limits, M6 classifies the fault.
6. **Transmit:** M9 sends a compact health packet to the GCS.
7. **Predict:** M7 updates the RUL of components from the trend of their health indicators.
8. **Decide:** M8 combines the RUL, the active faults and the remaining mission profile into a mission success probability and a recommended action.
9. **Display:** M10 shows everything to the operator.

---

## 3. Module Interfaces

| Module | Input | Output |
|---|---|---|
| M1 Data Acquisition | Sensor signals, ECU CAN frames | Timestamped raw samples |
| M2 Data Pipeline | Raw samples | Clean time series, feature vectors, stored history |
| M3 Physics Model | Throttle, altitude, OAT, engine parameters | Expected engine states (EGT, CHT, MAP, fuel flow …) |
| M4 Digital Twin Core | Clean data + M3 model | Estimated full engine state, residuals |
| M5 Health Monitoring | Residuals, features | Health Index (0–100), anomaly flags |
| M6 Fault Diagnosis | Anomaly window, features | Fault class (F1–F8), confidence, top contributing parameters |
| M7 Prognostics | Health indicator history | RUL per component with confidence interval |
| M8 Mission Reliability | RUL, faults, mission plan | P(mission success), recommended action |
| M9 Telemetry | Health packets / commands | Encrypted, compressed link data |
| M10 Dashboard | All of the above | Operator display, alerts, reports |

---

## 4. Health Packet (draft)

Sent by the UAV to the GCS at 1 Hz:

```json
{
  "t": 1733640000.0,
  "rpm": 5210, "map": 33.1, "egt": 842, "cht": 98,
  "oil_t": 101, "oil_p": 3.6, "fuel_flow": 24.2, "boost": 1.21, "vib_rms": 0.54,
  "health_index": 93.4,
  "anomaly": false,
  "fault": null,
  "fault_conf": 0.0
}
```

---

## 5. Key Design Decisions

| Decision | Choice | Reason |
|---|---|---|
| Model type | Hybrid (physics + ML) | Physics generalises with little data; ML captures what physics misses |
| Where to detect faults | On board | Works through link loss; faster alerts |
| Where to run RUL / reliability | Ground | Needs long history and more compute |
| Initial training data | Synthetic + simulation | Real fault data is rare |
| Message format | MAVLink custom message / JSON for prototype | Fits existing UAV ground stations |
