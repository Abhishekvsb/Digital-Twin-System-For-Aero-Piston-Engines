"""
Re-evaluation of M5 (anomaly detection) and M6 (fault classifier) on dataset v2.

The first M5/M6 results (99.8 % accuracy, 0.1 % false alarms) were measured
on version 1 data: one mission, one clean fault per flight, hand-made fault
effects. Dataset v2 (M2) is much harder: every flight has its own mission
and weather, faults come from the physics model, some flights have two
faults at once, and some have sensor faults. The test engine is also made
deliberately different from the twin's model (see m04 residuals.py).

This script measures how much the old pipeline loses on the new data, and
how much of it the M4 physics twin wins back:

  M5  old:  phase-aware detector on the M2 regression residuals
  M5  new:  the same detector on the M4 physics-twin residuals
  M6  old:  Random Forest trained on v1 flights, regression residuals
  M6  new:  Random Forest trained on v2 flights, physics-twin residuals,
            with the 4 sensor-fault classes added

Split: dataset v2 flights 0-119 for training, 120-199 for testing (never
seen in training). Healthy training flights only for the M5 detector.

Usage:
    python evaluate_v2.py         # about 3 minutes; results/evaluation_v2.md
"""

import argparse
import os
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

HERE = os.path.dirname(os.path.abspath(__file__))
for d in ("m02_data_pipeline", "m04_digital_twin_core", "m06_fault_diagnosis"):
    sys.path.insert(0, os.path.join(HERE, "..", d))

import dataset_v2  # noqa: E402
import residuals  # noqa: E402
from feature_extraction import ExpectedModel, build_features, clean, feature_columns  # noqa: E402
from phase_limits import PhaseAwareMonitor  # noqa: E402

N_FLIGHTS, N_TRAIN, DT = 200, 120, 5.0
MIN_SEVERITY = 0.05


class TwinExpected:
    """Adapter: physics-twin residuals in the shape M2's feature extraction expects."""

    def __init__(self, healthy):
        self.mon = residuals.ResidualMonitor(residuals.PhysicsTwin()).fit(healthy)

    def residuals(self, df):
        z = (self.mon.raw(df) - self.mon.mean) / self.mon.std
        return z.rename(columns=lambda c: f"r_{c}")


def label_column(df):
    """One label per sample: engine fault(s), sensor fault, or 'none'."""
    eng, sen = df["fault"].astype(str), df["sensor_fault"].astype(str)
    lab = np.where(sen != "none", np.where(eng == "none", "sensor:" + sen, eng + "+sensor:" + sen), eng)
    return pd.Series(lab, index=df.index)


def prepare(flights):
    """Clean each flight; put the combined label in 'fault' (window_features reads it from there)."""
    out = {}
    for df in flights:
        d = clean(df.copy())
        d["fault"] = label_column(df)
        out[f"v2_{int(df['flight_id'].iloc[0]):03d}"] = d
    return out


def windows_kind(label):
    if label == "none":
        return "healthy"
    if label.startswith("sensor:"):
        return "sensor"
    if "+" in label:
        return "mixed"
    return "single"


def eval_m5(feats):
    feats = feats.copy()
    feats["kind"] = feats["fault"].map(windows_kind)
    healthy = feats[feats["fault"] == "none"]
    fa_flights = healthy.groupby("flight")["alarm"].any()
    rows = {"False-alarm rate (healthy windows)": f"{healthy['alarm'].mean():.2%}",
            "Flights with a false alarm in their healthy part": f"{fa_flights.sum()} of {fa_flights.size}"}
    det = {}
    for kind in ("single", "mixed", "sensor"):
        f = feats[feats["kind"] == kind]
        if kind != "sensor":
            f = f[f["fault_severity"] >= 0.3]
        per_flight = f.groupby("flight")["alarm"].any()
        det[kind] = (per_flight.sum(), per_flight.size)
        rows[f"Flights detected: {kind} faults"] = f"{per_flight.sum()} of {per_flight.size}"
    return rows, det


def m6_labels(feats):
    """Windows used for M6: healthy, or a developed fault (sensor faults count at once)."""
    f = feats.copy()
    sev_ok = (f["fault_severity"] >= MIN_SEVERITY) | f["fault"].str.startswith("sensor:")
    f = f[(f["fault"] == "none") | sev_ok]
    f["kind"] = f["fault"].map(windows_kind)
    return f


def score_m6(f, classes, proba):
    f = f.copy()
    order = np.argsort(-proba, axis=1)
    f["top1"] = classes[order[:, 0]]
    f["top2"] = classes[order[:, 1]]
    out = {}
    for kind in ("single", "sensor", "healthy"):
        g = f[f["kind"] == kind]
        out[kind] = (g["top1"] == g["fault"]).mean() if len(g) else np.nan
    g = f[f["kind"] == "mixed"]
    parts = g["fault"].str.split("+")
    one = [t in p for t, p in zip(g["top1"], parts)]
    both = [set(p) <= {a, b} for a, b, p in zip(g["top1"], g["top2"], parts)]
    out["mixed_one"] = np.mean(one) if len(g) else np.nan
    out["mixed_both"] = np.mean(both) if len(g) else np.nan
    return out, f


def report(out):
    os.makedirs(out, exist_ok=True)
    residuals.plant(True)                        # test engine differs from the twin's model
    flights, man = dataset_v2.build(N_FLIGHTS, dt=DT)
    import generator_v2 as g
    g._MODEL.clear()
    train_raw, test_raw = flights[:N_TRAIN], flights[N_TRAIN:]
    train, test = prepare(train_raw), prepare(test_raw)
    healthy_train = {k: v for k, v in train.items() if (v["fault"] == "none").all()}
    healthy_raw = [f for f in train_raw if (f["fault"] == "none").all() and (f["sensor_fault"] == "none").all()]

    # ---------------- M5
    reg = PhaseAwareMonitor().fit(healthy_train)
    twin_exp = TwinExpected(healthy_raw)
    twin = PhaseAwareMonitor().fit(healthy_train, expected=twin_exp)
    m5_old, det_old = eval_m5(reg.assess(test))
    m5_new, det_new = eval_m5(twin.assess(test))

    # ---------------- M6
    # old: v1-trained classifier (as in fault_classifier.py) on v2 test windows
    from fault_classifier import FaultClassifier, random_flights
    v1_expected = ExpectedModel().fit([clean(g.generate("none", dt=DT, seed=s)) for s in (100, 101, 102)])
    import synthetic_data_generator as v1
    v1_healthy = {f"h_{s}": clean(v1.generate("none", dt=5, seed=s)) for s in (100, 101, 102)}
    v1_expected = ExpectedModel().fit(list(v1_healthy.values()))
    old_clf = FaultClassifier().fit(random_flights(1000, 4, np.random.default_rng(2026)), v1_expected)
    f_old = m6_labels(build_features(test, v1_expected))
    p_old = old_clf.model.predict_proba(f_old[old_clf.cols])
    s_old, _ = score_m6(f_old, old_clf.model.classes_, p_old)

    # new: trained on v2 training flights with twin residuals; mixed windows are not used for training
    f_tr = m6_labels(build_features(train, twin_exp))
    f_tr = f_tr[f_tr["kind"] != "mixed"]
    cols = feature_columns(f_tr)
    rf = RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight="balanced",
                                n_jobs=-1, random_state=0).fit(f_tr[cols], f_tr["fault"])
    f_te = m6_labels(build_features(test, twin_exp))
    s_new, res_new = score_m6(f_te, rf.classes_, rf.predict_proba(f_te[cols]))

    per_class = (res_new[res_new["kind"].isin(["single", "sensor"])]
                 .assign(ok=lambda d: d["top1"] == d["fault"]).groupby("fault")["ok"].agg(["mean", "size"]))
    wrong = res_new[res_new["kind"].isin(["single", "sensor", "healthy"]) & (res_new["top1"] != res_new["fault"])]
    pairs = wrong.groupby(["fault", "top1"]).size().sort_values(ascending=False).head(6)

    n_test = len(test_raw)
    md = ["# M5 / M6 Re-evaluation on Dataset v2 – Results", "",
          f"Dataset v2: {N_FLIGHTS} flights with their own missions and weather, single faults, two faults at "
          f"once and sensor faults; {DT:.0f} s samples. Flights 0-{N_TRAIN - 1} train, {N_TRAIN}-{N_FLIGHTS - 1} "
          f"test ({n_test} flights never seen in training). The test engine differs from the twin's model.", "",
          "## M5 anomaly detection", "",
          "Same phase-aware detector, same alarm rule (3 abnormal 30 s windows in a row); only the 'expected "
          "healthy value' changes. Fault flights count as detected if an alarm comes once the fault is "
          "developed (severity 0.3 or more; sensor faults from their start).", "",
          "| | Regression residuals (old) | Physics-twin residuals (new) |", "|---|---|---|"]
    for k in m5_old:
        md.append(f"| {k} | {m5_old[k]} | {m5_new[k]} |")
    md += ["", "For comparison, on version 1 data the old detector had 0.1 % false alarms and found 7 of 7 faults.", "",
           "## M6 fault classifier", "",
           "Share of test windows where the top answer is right (healthy windows: answer 'none'). For two "
           "faults at once: is the top answer one of them, and are both among the top two answers.", "",
           "| | Old: trained on v1, regression residuals | New: trained on v2, twin residuals |", "|---|---|---|",
           f"| Single engine fault | {s_old['single']:.1%} | {s_new['single']:.1%} |",
           f"| Healthy windows named 'none' | {s_old['healthy']:.1%} | {s_new['healthy']:.1%} |",
           f"| Sensor fault (old model has no such class) | {s_old['sensor']:.1%} | {s_new['sensor']:.1%} |",
           f"| Two faults: top answer is one of them | {s_old['mixed_one']:.1%} | {s_new['mixed_one']:.1%} |",
           f"| Two faults: both in the top two | {s_old['mixed_both']:.1%} | {s_new['mixed_both']:.1%} |", "",
           "On version 1 data the old classifier scored 99.8 %.", "",
           "**New classifier, per class** (test windows, top answer right)", "",
           "| Class | Windows | Right |", "|---|---|---|"]
    for c, r in per_class.iterrows():
        md.append(f"| {c} | {int(r['size']):,} | {r['mean']:.1%} |")
    md += ["", "**Most common mistakes (new classifier)**", "", "| True | Answered | Windows |", "|---|---|---|"]
    md += [f"| {t} | {p} | {n} |" for (t, p), n in pairs.items()]
    md += ["", "## What this means", "",
           f"- **M5 holds up.** On the harder data the detector still finds most faults with very few false "
           f"alarms. The physics twin finds a few more ({det_new['single'][0]} vs {det_old['single'][0]} single-fault "
           f"flights, {det_new['mixed'][0]} vs {det_old['mixed'][0]} two-fault flights) at the same false-alarm level.",
           "- **M6 trained on v1 data collapses on v2** (single-fault accuracy "
           f"{s_old['single']:.0%} instead of 99.8 %): it learnt the hand-made v1 fault patterns, which the physics "
           "model does not reproduce, and the regression residuals shift with every new mission. Re-trained on v2 "
           f"with twin residuals it reaches {s_new['single']:.0%}. The v2 numbers are the honest ones to quote.",
           "- **Two faults at once:** never seen in training, yet the top answer is one of the two in "
           f"{s_new['mixed_one']:.0%} of windows; both are in the top two in only {s_new['mixed_both']:.0%}. Naming "
           "both needs a multi-label model; meanwhile M4's health factors show each part's wear separately.",
           "- **Sensor faults expose a preprocessing problem.** M5 catches only a few sensor-fault flights, and "
           "M6 almost never recognises oil-pressure dropouts. The M2 cleaning step removes short spikes and "
           "smooths noise, so it erases exactly these faults before the models see them (the spike count is "
           "kept, but one sensor's dropouts barely move it). Fix planned: run sensor checks (dropout, stuck, "
           "noise level) on the raw data before cleaning; the M4 Kalman filter already flags stuck sensors.",
           "- Most remaining mistakes are healthy windows named as a fault (noisy rpm, cooling, turbo). M6 only "
           "runs after M5 has raised an alarm, which filters most of these out.",
           "", "## Limitations", "",
           "- Still synthetic data from the same physics family as the twin (with deliberate parameter errors). "
           "Real engine data will be harder again.",
           "- One test set of 80 flights; the numbers move by a few percent with another split.",
           "- F7 detonation is not in this data yet (planned with high-rate vibration)."]
    with open(os.path.join(out, "evaluation_v2.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))
    return m5_old, m5_new, s_old, s_new


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    report(ap.parse_args().out)


if __name__ == "__main__":
    main()
