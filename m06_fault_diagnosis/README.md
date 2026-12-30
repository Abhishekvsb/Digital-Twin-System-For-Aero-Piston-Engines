# M6 – Fault Diagnosis & Classification

Identifies which fault (F1–F8) is happening and explains why.

| | |
|---|---|
| **Input** | Anomaly window, features |
| **Output** | Fault class, confidence, top contributing parameters |
| **Planned work** | Random Forest classifier (done), per-alarm explanation, comparison with XGBoost / CNN-LSTM, re-test on harder physics-based data |
| **Status** | ✅ Done (Random Forest, per-alarm explanation, re-test on physics-based data, detonation). Not done: comparison with XGBoost / CNN-LSTM |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Fault Classifier

`fault_classifier.py` names the fault once M5 has flagged that something is wrong.

**How it works**
1. Input: the same 1-minute residual features as M5 (measured minus expected value for 9 sensors: mean, variation and trend, plus spike count; 28 features).
2. A **Random Forest** (300 trees) picks one of 8 classes: healthy, F1 spark plug, F2 turbo, F3 injector, F4 cooling, F5 oil system, F6 bearing, F8 EGT sensor drift.
3. The class probability is used as the **confidence** shown to the operator.
4. Feature importance shows which residuals the model relies on.

**Data:** trained on 32 synthetic flights (4 per class) with a random fault onset (25–60 % of the flight) and severity (0.3–1.0). Tested on 24 flights it never saw: the 8 in `data/synthetic/` and 16 new ones.

```bash
cd m06_fault_diagnosis
python fault_classifier.py      # writes results/
```

## Results

| | |
|---|---|
| Overall accuracy (10,646 test windows) | 99.8 % |
| Accuracy on faulty windows | 99.9 % |
| Accuracy on early faults (severity 0.05–0.15) | 99.2 % |
| Healthy windows wrongly given a fault | 10 of 5,453 (0.2 %), all as "F8 EGT sensor drift" |

![Confusion matrix](results/confusion_matrix.png)

The model relies mostly on the **average residual** of each sensor (vibration, EGT, oil temperature, CHT, fuel flow, oil pressure). Each fault moves a different combination of them, which is why it can tell them apart.

Full results: [results/results.md](results/results.md)

## Limitations

- **Synthetic data, one clean fault at a time.** Each fault has its own clear pattern, so these numbers are an upper bound. Real engine data and simultaneous faults will score lower; the re-test on harder physics-based data is planned for 23 Dec.
- Windows before a fault reaches severity 0.05 are not scored; finding a fault that early is M5's job.
- F7 detonation needs high-rate vibration data and is not included yet.

---

## Re-evaluation on Dataset v2 (harder data)

[`evaluate_v2.py`](../m05_health_monitoring/evaluate_v2.py) (in M5) re-tests M5 and M6 on the 200-flight dataset v2 (own mission and weather per flight, physics-based faults, two faults at once, sensor faults; test engine deliberately different from the twin's model). Flights 0–119 train, 120–199 test.

```bash
cd m05_health_monitoring        # the script lives in M5
python evaluate_v2.py      # about 2 minutes; results/evaluation_v2.md
```

| On 80 unseen flights | Old (regression residuals, M6 trained on v1) | New (physics-twin residuals, M6 trained on v2) |
|---|---|---|
| M5: single-fault flights detected | 31 of 35 | 34 of 35 |
| M5: two-fault flights detected | 16 of 18 | 18 of 18 |
| M5: false-alarm rate (healthy windows) | 0.06 % | 0.09 % |
| M6: single engine fault named right | 12 % | 89 % |
| M6: two faults, top answer is one of them | 31 % | 93 % |
| M6: sensor fault named right | — (no class) | 72 % |

The earlier 99.8 % (M6) was measured on easy version 1 data and does not hold on v2; the v2 numbers are the honest ones. Weak spot found: the M2 cleaning step removes the short dropouts and noise that sensor faults produce, so M5 catches only 2 of 10 sensor-fault flights. Sensor checks will move before cleaning. Details: [results/evaluation_v2.md](../m05_health_monitoring/results/evaluation_v2.md).

---

## Per-Alarm Explanation (NFR-09)

`explain.py` gives every fault alert its top contributing sensors, in two ways:

1. **What is off:** each sensor's distance from what the physics twin expects, in its own units and as a share of its alarm limit, plus a note when the reading's scatter is unusual (a stuck sensor has almost none).
2. **Why this fault:** occlusion attribution. One sensor at a time is replaced by healthy values, and the drop in the chosen fault's probability is that sensor's share.

```bash
cd m06_fault_diagnosis
python explain.py        # about 2 minutes; results/explain.md
```

Example alert:

```text
ALERT t+02:57 | oil_leak (confidence 0.96) | oil pressure 1.04 bar below expected, 2.9x limit (100 %); ...
ALERT t+03:35 | sensor:cht_stuck (confidence 0.93) | CHT 0.19 °C above expected, 0.0x limit, scatter 0.3x normal (100 %); ...
```

Checked against physics on unseen dataset v2 flights: the top contributor is a sensor that the fault must move in 98 % of alerts on average (turbo: 77 %, all others 99–100 %). Explaining one alert takes about 0.2 s, or 0.3 ms each when explained in batches. Details and limitations: [results/explain.md](results/explain.md).

---

## F7 Detonation (knock) from high-rate vibration

Knock lasts about a millisecond per event, so the 1-minute features cannot see it. `detonation.py` simulates a 40 kHz knock sensor on the cylinder head: knock rings at the combustion chamber's resonance, about 7 kHz from Draper's formula for the 79.5 mm bore. It detects knock firing by firing, the way an engine control unit does: band-pass 5.5–8.5 kHz, knock intensity in a window just after top dead centre against a reference window before combustion, a limit at 3x the cylinder's healthy median, and an alarm when more than 2 % of the firings in one second knock.

```bash
cd m06_fault_diagnosis
python detonation.py      # results/detonation.md and detonation.png
```

| Knock level (share of cycles) | Seconds with alarm | Same steps without the band-pass filter |
|---|---|---|
| none | 0 % | 0 % |
| light (10 %) | 85 % | 0 % |
| moderate (25 %) | 100 % | 100 % |
| heavy (50 %) | 100 % | 100 % |

It processes one second of signal in about 2 ms, and only the 1 Hz knock rate goes to the ground station. The first limit setting gave false alarms in 12 % of healthy seconds; it was re-tuned on separate runs and tested on fresh ones. The signals are simulated: the band and the limit must be set on a real engine on a test bench. Details: [results/detonation.md](results/detonation.md).
