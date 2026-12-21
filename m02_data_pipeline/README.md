# M2 – Data Pipeline & Preprocessing

Cleans, resamples and normalises the time-series data, extracts features and stores history. Also holds the synthetic data generator used until real engine data is available.

| | |
|---|---|
| **Input** | Raw samples |
| **Output** | Clean time series, feature vectors |
| **Planned work** | Synthetic data generator (done), physics-driven generator v2 (done), dataset v2 with mixed and sensor faults (done), preprocessing (done), feature extraction (done), storage + replay (done) |
| **Status** | 🟡 In progress |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Synthetic Data Generator

`synthetic_data_generator.py` generates engine sensor data for a full MALE UAV flight (warm-up, take-off, climb, 3 h cruise, descent, landing). It can also inject a fault that starts at a chosen point and gets worse gradually.

Real fault data is rare, so this data is used to build and test modules M5 (anomaly detection) and M6 (fault diagnosis) until real engine data is available.

**Fault cases:** `none`, `spark_plug`, `turbo_degradation`, `injector_clog`, `cooling_fault`, `oil_leak`, `bearing_wear`, `sensor_drift`

```bash
pip install -r requirements.txt
cd m02_data_pipeline

python synthetic_data_generator.py                                   # healthy flight
python synthetic_data_generator.py --fault oil_leak --onset 0.4 --plot
python synthetic_data_generator.py --all --plot --dt 5 --onset 0.4    # all cases
```

**Output:** one CSV per flight in `data/synthetic/` with columns
`time_s, phase, throttle, altitude_m, oat_c, rpm, map_inhg, boost_bar, fuel_flow_lph, egt_c, cht_c, oil_temp_c, oil_press_bar, vib_rms_g, fault, fault_severity`

Example: turbocharger degradation starting at 40 % of the flight. Boost pressure falls and EGT rises.

![Turbo degradation](../data/synthetic/flight_turbo_degradation.png)

> These are simplified, physics-inspired relationships, not a validated engine model. The validated model is the job of M3.

---

## Generator v2 (physics-driven)

`generator_v2.py` replaces the hand-picked sensor offsets of version 1 with the calibrated M3 engine model (mean-value engine model, propeller load balance, thermal model). A fault is now a slow change of a **health factor** of the model (for example `h_turbo` from 1.0 to 0.75), and the model decides how every sensor reacts, so the sensors stay consistent with each other.

Each flight also gets its own mission and weather from its seed: cruise altitude 3000–6000 m, cruise length 1–4 h, cruise power, ISA temperature deviation −15 to +20 °C and turbulence. The true health factors are saved in every flight (`h_turbo, h_injector, h_combustion, h_cooling, h_oil_pump, h_friction`), so later modules can be scored against them.

```bash
cd m02_data_pipeline
python generator_v2.py --fault injector_clog --onset 0.4 --plot   # one flight
python generator_v2.py --all --dt 5                               # every fault, same mission
python generator_v2.py --compare                                  # results/generator_v2.md
```

Output columns: the v1 columns plus `ias_ms, power_kw, h_*, isa_dev_c`. Results, fault signatures and limitations: [results/generator_v2.md](results/generator_v2.md).

Main findings: rpm hardly changes in cruise because the propeller governor holds it, so power loss shows in fuel flow and EGT instead; a worn turbo only loses manifold pressure high up or at climb power; bearing wear heats the oil; the thermostat hides most of a radiator loss in cold cruise. The model has no EGT peak near stoichiometric, so the EGT sign for a lean (clogged) injector must be checked on real data.

---

## Dataset v2 (mixed faults and sensor faults)

`dataset_v2.py` builds many flights with generator v2, each with its own mission and weather and a random scenario: healthy (25 %), one engine fault (35 %), two engine faults at once (20 %) or a sensor fault (20 %, half of them on top of an engine fault). Sensor faults corrupt one recorded signal while the engine stays healthy: stuck CHT sensor, oil pressure dropouts, MAP sensor bias, noisy rpm pickup. Each flight keeps the true health factors and labels (`fault`, `sensor_fault`, `fault_severity`).

```bash
python dataset_v2.py                 # 200 flights (about 650 flight hours) -> data/synthetic_v2/dataset/
python dataset_v2.py --report        # results/dataset_v2.md
```

The CSVs are not committed; the same seed rebuilds the same dataset. In this model two faults add up to within about 5 % of the sum of the single faults, but a classifier trained only on single faults has never seen the combined pattern. M6 will be re-trained on this data. Details: [results/dataset_v2.md](results/dataset_v2.md).

---

## Storage and Replay

`storage.py` keeps every flight at the ground station in one SQLite file (`FlightStore`): a flights table, a samples table (one row per sample, stored in time order), and an events table for alarms and fault onsets. Batches can be appended as M9 BATCH packets arrive; a re-sent packet replaces its rows instead of duplicating them. `FlightReplayer` plays a stored flight back sample by sample at real time, faster (e.g. 60x), or as fast as possible, so every later module can be tested on stored flights as if they were live.

```bash
python storage.py        # study: 24 h at 10 Hz and the 200-flight dataset v2 -> results/storage.md
```

```python
from storage import FlightStore, FlightReplayer
store = FlightStore("flights.db")
fid = store.create_flight("test flight", {"aircraft": "UAV-01"})
store.append(fid, df)                       # DataFrame with time_s and sensor columns
store.query(fid, 600, 1200)                 # 10 min window
for sample in FlightReplayer(store, fid, speed=60):
    ...                                     # one hour of flight per minute
```

Result: a 24 h mission at 10 Hz (864,000 samples) is written thousands of times faster than the link delivers it, and any 10 min window reads back in about 20 ms. SQLite was chosen over the InfluxDB / TimescaleDB of the original plan because one ground station does not need a database server; a fleet would. Details: [results/storage.md](results/storage.md).

---

## Preprocessing

`preprocessing.py` prepares the flight data for the AI models:

1. **Load** every `flight_*.csv` from `data/synthetic/`.
2. **Remove spikes** with a rolling-median filter. Each spike is still counted in a `spike_count` column, because frequent spikes are a fault sign (for example, a spark plug misfire).
3. **Smooth** sensor noise with an exponential moving average.
4. **Scale** every sensor using statistics from **healthy data only**. A healthy engine then reads close to 0, and a faulty one stands out clearly.
5. **Cut into windows**: 1-minute windows (12 samples × 5 s) with 50 % overlap, which the models will use as input.

```bash
python preprocessing.py                  # writes data/processed/
python preprocessing.py --window 24 --step 12
```

Output: cleaned and scaled flights plus `scaler.json` in `data/processed/` (generated locally, not committed).

---

## Feature Extraction

`feature_extraction.py` turns the cleaned flights into features that the AI models can learn from.

**Residuals.** A healthy engine's readings can be predicted from how it is being flown (throttle, altitude, outside air temperature). A simple *expected-value model* is fitted on healthy data, and each sensor is then described by its **residual**:

```
residual = measured value − expected value     (in units of healthy standard deviation)
```

A healthy engine gives residuals close to 0. A fault moves particular residuals, and which ones move tells us which fault it is. This is a simple, data-driven stand-in for the physics-based Digital Twin that M3/M4 will provide later.

**Per 1-minute window:** the mean, standard deviation and slope (trend) of each of the 9 sensor residuals, plus the number of spikes. That gives **28 features** per window.

```bash
python feature_extraction.py      # writes data/processed/features.csv
```

**Fault signatures found in the synthetic data** (late-stage fault, residual mean in healthy standard deviations):

| Fault | Strongest residuals |
|---|---|
| F1 Spark plug | vibration +39, EGT +9 |
| F2 Turbocharger | boost −26, MAP −25 |
| F3 Injector clogging | EGT +25, fuel flow −16 |
| F4 Cooling | CHT +56, oil temp +37 |
| F5 Oil system | oil pressure −71, oil temp +49 |
| F6 Bearing wear | vibration +65, oil temp +25 |
| F8 EGT sensor drift | EGT +28 only (fuel flow normal, unlike F3) |

Each fault has a different pattern, so the features carry enough information for M5 (anomaly detection) and M6 (fault classification).
