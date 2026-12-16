"""
Fault classification (module M6).

M5 says THAT something is wrong; M6 says WHAT is wrong. It takes the same
1-minute residual features from M2 and names the fault class:

    none, F1 spark plug, F2 turbo, F3 injector, F4 cooling,
    F5 oil system, F6 bearing, F8 EGT sensor drift

Model: Random Forest (scikit-learn). It handles features on different
scales, gives a probability for every class (used as the confidence), and
shows which features it relies on. XGBoost and deep models (CNN/LSTM) from
the original plan can be compared later; with 28 residual features a
tree ensemble is a strong, explainable baseline.

Training data : synthetic flights with NEW random seeds, a random fault
                onset (25-60 % of the flight) and a random final severity
                (0.3-1.0). None of them are the test flights.
Test data     : the 8 flights in data/synthetic/ plus 16 extra unseen flights
                with different seeds, onsets and severities.

Only windows where a fault has developed far enough to matter
(severity >= MIN_SEVERITY) are labelled with the fault; earlier windows of
a faulty flight are left out of training, because they look healthy and
would only confuse the classifier. M6 is meant to run after M5 has raised
an alarm.

Outputs (results/):
  results.md            accuracy, per-fault recall, confusion matrix
  confusion_matrix.png
  feature_importance.png

Usage:
    python fault_classifier.py
"""

import argparse
import os
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, confusion_matrix

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "m02_data_pipeline"))

from feature_extraction import (ExpectedModel, build_features,  # noqa: E402
                                clean, feature_columns)
from preprocessing import load_flights  # noqa: E402
from synthetic_data_generator import FAULTS, generate  # noqa: E402

MIN_SEVERITY = 0.05
BANDS = [(0.05, 0.15), (0.15, 0.3), (0.3, 1.01)]
CLASSES = list(FAULTS)
SHORT = {"none": "Healthy", "spark_plug": "F1 Spark plug", "turbo_degradation": "F2 Turbo",
         "injector_clog": "F3 Injector", "cooling_fault": "F4 Cooling", "oil_leak": "F5 Oil",
         "bearing_wear": "F6 Bearing", "sensor_drift": "F8 EGT sensor"}


def random_flights(seed0, per_fault, rng, sev_range=(0.3, 1.0)):
    """Faulty and healthy flights with random onset and severity."""
    out, s = {}, seed0
    for fault in CLASSES:
        for _ in range(per_fault):
            onset, sev = rng.uniform(0.25, 0.6), rng.uniform(*sev_range)
            out[f"{fault}_{s}"] = clean(generate(fault, onset, sev, dt=5, seed=s))
            s += 1
    return out


def labelled(feats):
    """Keep healthy windows and developed-fault windows; label them."""
    keep = (feats["fault"] == "none") | (feats["fault_severity"] >= MIN_SEVERITY)
    f = feats[keep].copy()
    # healthy windows of a faulty flight (before onset) are labelled 'none'
    f["label"] = f["fault"]
    return f


class FaultClassifier:
    def __init__(self, seed=0):
        self.seed = seed

    def fit(self, flights, expected):
        self.expected = expected
        f = labelled(build_features(flights, expected))
        self.cols = feature_columns(f)
        self.model = RandomForestClassifier(n_estimators=300, min_samples_leaf=2,
                                            class_weight="balanced", n_jobs=-1,
                                            random_state=self.seed)
        self.model.fit(f[self.cols], f["label"])
        return self

    def predict(self, flights):
        f = labelled(build_features(flights, self.expected))
        proba = self.model.predict_proba(f[self.cols])
        f["predicted"] = self.model.classes_[proba.argmax(axis=1)]
        f["confidence"] = proba.max(axis=1)
        return f


def plot_confusion(cm, labels, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    pct = cm / cm.sum(axis=1, keepdims=True) * 100
    fig, ax = plt.subplots(figsize=(8, 6.5))
    ax.imshow(pct, cmap="Blues", vmin=0, vmax=100)
    for i in range(len(labels)):
        for j in range(len(labels)):
            if cm[i, j]:
                txt = f"{pct[i, j]:.1f}" if pct[i, j] >= 0.1 else "<0.1"
                ax.text(j, i, f"{txt}%\n({cm[i, j]})", ha="center", va="center", fontsize=7,
                        color="white" if pct[i, j] > 60 else "black")
    names = [SHORT[c] for c in labels]
    ax.set_xticks(range(len(labels)), names, rotation=40, ha="right", fontsize=8)
    ax.set_yticks(range(len(labels)), names, fontsize=8)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title("M6 fault classifier – test windows (row %, window count)")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def pretty_feature(c):
    if c == "spikes":
        return "spike count"
    name, stat = c[2:].rsplit("_", 1)
    return f"{name} ({ {'mean': 'mean', 'std': 'variation', 'slope': 'trend'}[stat] })".replace("( ", "(").replace(" )", ")")


def plot_importance(model, cols, path, top=15):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    imp = pd.Series(model.feature_importances_, index=[pretty_feature(c) for c in cols])
    imp = imp.sort_values().tail(top)
    fig, ax = plt.subplots(figsize=(8, 5.5))
    ax.barh(imp.index, imp.values * 100, color="#2b6cb0")
    ax.set_xlabel("Importance (%)")
    ax.set_title(f"M6 fault classifier – top {top} residual features")
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return imp[::-1]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=os.path.join(HERE, "..", "data", "synthetic"))
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    ap.add_argument("--per-fault", type=int, default=4, help="training flights per class")
    args = ap.parse_args()
    rng = np.random.default_rng(2026)

    # Expected-value model from healthy training flights only (same as M5)
    healthy = {f"h_{s}": clean(generate("none", dt=5, seed=s)) for s in (100, 101, 102)}
    expected = ExpectedModel().fit(list(healthy.values()))

    train = random_flights(1000, args.per_fault, rng)
    test = {n: clean(d) for n, d in load_flights(args.data).items()}
    test.update(random_flights(5000, 2, rng))
    print(f"training flights: {len(train)}, test flights: {len(test)}")

    clf = FaultClassifier().fit(train, expected)
    res = clf.predict(test)

    acc = accuracy_score(res["label"], res["predicted"])
    labels = [c for c in CLASSES if c in set(res["label"])]
    cm = confusion_matrix(res["label"], res["predicted"], labels=labels)
    faulty = res[res["label"] != "none"]
    fault_acc = accuracy_score(faulty["label"], faulty["predicted"])
    wrong = res[res["label"] != res["predicted"]]

    os.makedirs(args.out, exist_ok=True)
    plot_confusion(cm, labels, os.path.join(args.out, "confusion_matrix.png"))
    imp = plot_importance(clf.model, clf.cols, os.path.join(args.out, "feature_importance.png"))

    rows = []
    for i, c in enumerate(labels):
        r = res[res["label"] == c]
        rows.append((SHORT[c], len(r), cm[i, i] / cm[i].sum(),
                     r.loc[r["predicted"] == c, "confidence"].mean()))
    md = ["# M6 Fault Classifier – Results", "",
          f"Random Forest trained on {len(train)} synthetic flights (random fault onset 25–60 %, "
          f"final severity 0.3–1.0) and tested on {len(test)} unseen flights "
          "(the 8 flights in `data/synthetic/` plus 16 new ones with different seeds).", "",
          f"Windows with a developed fault (severity ≥ {MIN_SEVERITY}) are labelled with the fault; "
          "windows before the fault starts are labelled healthy.", "",
          f"- **Overall accuracy: {acc:.1%}** ({len(res):,} test windows)",
          f"- **Accuracy on faulty windows only: {fault_acc:.1%}** ({len(faulty):,} windows)",
          f"- Misclassified windows: {len(wrong)}", "",
          "**Accuracy by how far the fault has developed** (faulty windows only)", "",
          "| Fault severity | Windows | Accuracy |", "|---|---|---|"]
    for lo, hi in BANDS:
        b = faulty[(faulty["fault_severity"] >= lo) & (faulty["fault_severity"] < hi)]
        md.append(f"| {lo:.2f} – {min(hi, 1):.2f} | {len(b):,} | {accuracy_score(b['label'], b['predicted']):.1%} |")
    md += ["",
          "| Class | Test windows | Recall | Mean confidence when right |", "|---|---|---|---|"]
    md += [f"| {a} | {b:,} | {c:.1%} | {d:.2f} |" for a, b, c, d in rows]
    md += ["", "**Most common mistakes**", ""]
    if len(wrong):
        pairs = (wrong.groupby(["label", "predicted"]).size().sort_values(ascending=False).head(6))
        md += ["| True | Predicted as | Windows | Typical severity |", "|---|---|---|---|"]
        for (t, p), n in pairs.items():
            sev = wrong[(wrong["label"] == t) & (wrong["predicted"] == p)]["fault_severity"].median()
            md.append(f"| {SHORT[t]} | {SHORT[p]} | {n} | {sev:.2f} |")
    else:
        md.append("None.")
    md += ["", "**Features the model relies on most**", "",
           "| Feature | Importance |", "|---|---|"]
    md += [f"| {k} | {v:.1%} |" for k, v in imp.head(8).items()]
    md += ["", "![Confusion matrix](confusion_matrix.png)", "",
           "![Feature importance](feature_importance.png)", "",
           "**Limitations**", "",
           "- Synthetic data with one clean fault at a time. Each fault has its own clear residual pattern, "
           "so these numbers are an upper bound; real engine data and simultaneous faults will score lower.",
           "- Early-stage windows (severity below "
           f"{MIN_SEVERITY}) are not scored here. They are M5's job: M6 runs after M5 has raised an alarm.",
           "- Most mistakes on healthy windows are 'F8 EGT sensor drift': a slightly noisy EGT reading looks like "
           "the start of a drift. M5's alarm logic (3 abnormal windows in a row) filters most of these out "
           "before M6 is asked.",
           "- F7 detonation needs high-rate vibration data and is not in this classifier yet."]
    path = os.path.join(args.out, "results.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md[6:]))
    print(f"-> {path}")


if __name__ == "__main__":
    main()
