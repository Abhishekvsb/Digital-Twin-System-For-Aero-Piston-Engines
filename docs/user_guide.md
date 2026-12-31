# User Guide

How to install, run and read the Aero Engine Digital Twin (v1.0).

---

## 1. Install

Requirements: Python 3.10 or newer, about 1 GB of free memory, no GPU, no internet once the packages are installed.

```bash
git clone https://github.com/Abhishekvsb/Digital-Twin-System-For-Aero-Piston-Engines.git
cd Digital-Twin-System-For-Aero-Piston-Engines
pip install -r requirements.txt
pytest -q                     # 101 tests, about 1 minute; all should pass
```

---

## 2. See the whole system in five minutes

### Live dashboard demo

```bash
python m10_gcs_dashboard/demo.py
```

This flies one simulated flight with a failing radiator through every module and opens the ground-station dashboard in your browser at <http://localhost:8050>. The first run trains the models (about 1 minute) and caches them in `integration/.cache/`. Later runs start in about 20 seconds.

Other flights:

```bash
python m10_gcs_dashboard/demo.py --fault oil_leak --speed 300
python m10_gcs_dashboard/demo.py --fault none                 # healthy engine
python m10_gcs_dashboard/demo.py --check --fault oil_leak     # no browser: prints the alerts
```

Faults you can choose: `none`, `cooling_fault`, `oil_leak`, `turbo_degradation`, `injector_clog`, `bearing_wear`, `spark_plug`.

### Reading the dashboard

| Panel | What it tells you |
|---|---|
| Top bar | Flight, phase, altitude, airspeed, flight time; replay speed (10×, 60×, 300×) and pause |
| Alert banner | Appears for every warning or critical alert until you press **Acknowledge**. **Sound on** adds a tone for new alerts. Acknowledgements are logged. |
| Mission | The flight's phases as flown, where you are now (white line) and where each alert happened (triangles) |
| Engine health | Health Index 0–100 (alarm below 50), the sensor that deviates most, and the last 30 minutes |
| Advice | Continue / reduce power / return to base / return at low power, why, and every option's chance of a safe landing |
| Diagnosis and remaining life | Fault name, confidence, which detector found it, and the remaining useful life with its 10–90 % band |
| Engine parameters | Live values; a tile turns red above its Rotax 914 limit |
| Twin health factors | The twin's estimate of turbo, injectors, radiator, friction and oil pump condition (1.00 = as new; amber beyond 5 %, red beyond 10 %) |
| Trends | CHT, oil temperature, EGT and oil pressure over 30 minutes, with limits as dashed red lines |
| Events | Every alarm, diagnosis and advice with its flight time |

### One flight through every module, as a report

```bash
python integration/pipeline.py                        # 4 demo flights -> integration/results/pipeline.md
python integration/pipeline.py --fault bearing_wear   # one flight
```

### The 24-hour test

```bash
python integration/sil_24h.py                         # about 3 minutes -> integration/results/sil_24h.md
python integration/sil_24h.py --hours 2 --fault-hour 1
```

---

## 3. Run each module on its own

Every script writes a Markdown report and plots into its module's `results/` folder. Each module README explains the method, the results and the limitations.

| Module | Script | What it does |
|---|---|---|
| M1 | `m01_data_acquisition/acquisition.py` | Simulated CAN bus with lost and damaged frames, read into a 10 Hz buffer |
| M2 | `m02_data_pipeline/generator_v2.py --plot` | Simulate a flight with the physics model (any fault, any mission) |
| M2 | `m02_data_pipeline/dataset_v2.py` | The 200-flight dataset with mixed and sensor faults |
| M2 | `m02_data_pipeline/storage.py` | SQLite storage and flight replay |
| M3 | `m03_physics_model/calibrate.py`, `dynamics.py`, `thermal.py`, `altitude.py` | Engine model: calibration, transients, temperatures, altitude |
| M4 | `m04_digital_twin_core/residuals.py`, `ekf.py`, `health_estimation.py` | Twin vs regression, Kalman filter, in-flight wear estimates |
| M5 | `m05_health_monitoring/evaluate_v2.py` | Anomaly detection and fault classification on the 200-flight dataset |
| M6 | `m06_fault_diagnosis/explain.py`, `detonation.py` | Per-alarm explanation; knock detection |
| M7 | `m07_prognostics_rul/rul_ml.py`, `evaluate_rul.py` | Remaining-life model and its evaluation |
| M8 | `m08_mission_reliability/mission_reliability.py`, `decision.py`, `scenario_study.py` | Mission success probability, advice, 1,000-mission study |
| M9 | `m09_telemetry/health_packet.py`, `secure_link.py` | Packets and compression; encryption and the lossy link |
| M10 | `m10_gcs_dashboard/server.py`, `bench_server.py` | Dashboard server; its speed check |

---

## 4. Use your own data

The system was built on simulated data; this is how real data would go in.

1. **Sensor data:** a flight is a table with one row per sample. It needs `time_s`, the nine engine signals (`rpm`, `map_inhg`, `boost_bar`, `fuel_flow_lph`, `egt_c`, `cht_c`, `oil_temp_c`, `oil_press_bar`, `vib_rms_g`) and the air data (`phase`, `throttle`, `altitude_m`, `oat_c`, `ias_ms`). On the aircraft, M1's frame table (`m01_data_acquisition/can_frames.py`) must be matched to the real ECU's CAN messages.
2. **Engine model:** put the engine's own test-cell or flight figures into `m03_physics_model/calibrate.py` and re-run it. The calibration is saved in `calibration.json`.
3. **Healthy baseline:** the twin learns its residual offsets and alarm limits from healthy flights of the same engine (M4, M5). Give it at least 20 healthy flights covering the usual missions and weather.
4. **Fault models:** the classifier (M6) and the remaining-life model (M7) are trained on simulated faults and failures. With real labelled faults and maintenance records, retrain them; until then their outputs are indications, not certified diagnoses.
5. **Failure rates:** the mission advice (M8) uses assumed failure rates in `mission_reliability.py` and `decision.py`. Replace them with fleet data.

---

## 5. Troubleshooting

| Problem | Fix |
|---|---|
| `Address already in use` when starting the dashboard | Another program uses port 8050: add `--port 8051` |
| Dashboard shows "reconnecting" | The server stopped; start `demo.py` again |
| The first run of `pipeline.py` or `demo.py` is slow | It trains the models once (about 1 minute); later runs use `integration/.cache/` |
| Results differ slightly after changing a model | Delete `integration/.cache/` so the models are trained again |
| No sound on alerts | Browsers only allow sound after a click: press **Sound on** |

---

## 6. What the results mean, and what they don't

All results come from simulated data, with an engine model calibrated to published Rotax 914 figures. They show that the methods work, not how the system would perform on a real engine. See the [final report](final_report.md) for every requirement, what was met and what was not, and the open issues.
