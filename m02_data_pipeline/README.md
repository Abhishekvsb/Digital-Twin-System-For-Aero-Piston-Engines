# M2 – Data Pipeline & Preprocessing

Cleans, resamples and normalises the time-series data, extracts features and stores history. Also holds the synthetic data generator used until real engine data is available.

| | |
|---|---|
| **Input** | Raw samples |
| **Output** | Clean time series, feature vectors |
| **Planned work** | Synthetic data generator (done), preprocessing (done), feature extraction (done), storage |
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
