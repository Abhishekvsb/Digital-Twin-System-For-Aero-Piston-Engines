# M6 – Fault Diagnosis & Classification

Identifies which fault (F1–F8) is happening and explains why.

| | |
|---|---|
| **Input** | Anomaly window, features |
| **Output** | Fault class, confidence, top contributing parameters |
| **Planned work** | Random Forest classifier (done), per-alarm explanation, comparison with XGBoost / CNN-LSTM, re-test on harder physics-based data |
| **Status** | 🟡 In progress – baseline classifier done |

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
