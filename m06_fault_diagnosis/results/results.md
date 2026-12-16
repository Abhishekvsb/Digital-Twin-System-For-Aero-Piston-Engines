# M6 Fault Classifier – Results

Random Forest trained on 32 synthetic flights (random fault onset 25–60 %, final severity 0.3–1.0) and tested on 24 unseen flights (the 8 flights in `data/synthetic/` plus 16 new ones with different seeds).

Windows with a developed fault (severity ≥ 0.05) are labelled with the fault; windows before the fault starts are labelled healthy.

- **Overall accuracy: 99.8%** (10,646 test windows)
- **Accuracy on faulty windows only: 99.9%** (5,193 windows)
- Misclassified windows: 17

**Accuracy by how far the fault has developed** (faulty windows only)

| Fault severity | Windows | Accuracy |
|---|---|---|
| 0.05 – 0.15 | 758 | 99.2% |
| 0.15 – 0.30 | 1,127 | 100.0% |
| 0.30 – 1.00 | 3,308 | 100.0% |

| Class | Test windows | Recall | Mean confidence when right |
|---|---|---|---|
| Healthy | 5,453 | 99.8% | 0.96 |
| F1 Spark plug | 702 | 99.9% | 0.96 |
| F2 Turbo | 661 | 99.7% | 0.92 |
| F3 Injector | 874 | 100.0% | 0.97 |
| F4 Cooling | 774 | 99.9% | 0.99 |
| F5 Oil | 831 | 100.0% | 0.99 |
| F6 Bearing | 679 | 99.7% | 0.96 |
| F8 EGT sensor | 672 | 99.9% | 0.93 |

**Most common mistakes**

| True | Predicted as | Windows | Typical severity |
|---|---|---|---|
| Healthy | F8 EGT sensor | 10 | 0.00 |
| F6 Bearing | F1 Spark plug | 2 | 0.05 |
| F2 Turbo | Healthy | 2 | 0.05 |
| F4 Cooling | Healthy | 1 | 0.05 |
| F8 EGT sensor | F3 Injector | 1 | 0.91 |
| F1 Spark plug | F6 Bearing | 1 | 0.10 |

**Features the model relies on most**

| Feature | Importance |
|---|---|
| vib_rms_g (mean) | 16.8% |
| egt_c (mean) | 15.3% |
| oil_temp_c (mean) | 11.8% |
| cht_c (mean) | 11.1% |
| fuel_flow_lph (mean) | 10.9% |
| oil_press_bar (mean) | 10.4% |
| rpm (mean) | 8.1% |
| map_inhg (mean) | 6.5% |

![Confusion matrix](confusion_matrix.png)

![Feature importance](feature_importance.png)

**Limitations**

- Synthetic data with one clean fault at a time. Each fault has its own clear residual pattern, so these numbers are an upper bound; real engine data and simultaneous faults will score lower.
- Early-stage windows (severity below 0.05) are not scored here. They are M5's job: M6 runs after M5 has raised an alarm.
- Most mistakes on healthy windows are 'F8 EGT sensor drift': a slightly noisy EGT reading looks like the start of a drift. M5's alarm logic (3 abnormal windows in a row) filters most of these out before M6 is asked.
- F7 detonation needs high-rate vibration data and is not in this classifier yet.
