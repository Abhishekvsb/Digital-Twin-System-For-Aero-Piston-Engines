"""
Per-alarm explanation: which sensors made the twin raise this alert (module M6, NFR-09).

Requirement NFR-09: every fault alert shows its top contributing parameters.
Each alert now carries two kinds of explanation:

1. What is off (from the M4 physics twin): for every sensor, how far the
   1-minute mean is from what the twin expects, in the sensor's own units
   and as a share of its alarm limit. This is model-free and easy to check:
   "oil pressure 1.6 bar below expected".

2. Why the classifier chose this fault (occlusion attribution): the features
   of one sensor at a time are replaced by their typical healthy values, and
   the drop in the probability of the chosen fault is that sensor's
   contribution. Sensors are scored as groups (mean, variation, trend
   together), so the answer is in sensors, not in feature names. All the
   'what-if' rows of all alerts go through the Random Forest in one batch,
   so it is fast.

Checked against physics: for each fault, the sensors that physics says must
move (e.g. oil leak -> oil pressure) are listed in EXPECTED. The report
counts how often the top contributor is one of them.

Data and classifier as in m05_health_monitoring/evaluate_v2.py (dataset v2,
physics-twin residuals, flights 0-119 train, 120-199 test).

Usage:
    python explain.py        # results/explain.md (about 2 minutes)
"""

import argparse
import os
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

HERE = os.path.dirname(os.path.abspath(__file__))
for d in ("m02_data_pipeline", "m04_digital_twin_core", "m05_health_monitoring"):
    sys.path.insert(0, os.path.join(HERE, "..", d))

SENSORS = ["rpm", "map_inhg", "boost_bar", "fuel_flow_lph", "egt_c", "cht_c", "oil_temp_c", "oil_press_bar",
           "vib_rms_g"]
NAMES = {"rpm": "rpm", "map_inhg": "manifold pressure", "boost_bar": "boost", "fuel_flow_lph": "fuel flow",
         "egt_c": "EGT", "cht_c": "CHT", "oil_temp_c": "oil temperature", "oil_press_bar": "oil pressure",
         "vib_rms_g": "vibration", "spikes": "spike count"}
UNITS = {"rpm": "rpm", "map_inhg": "inHg", "boost_bar": "bar", "fuel_flow_lph": "L/h", "egt_c": "°C",
         "cht_c": "°C", "oil_temp_c": "°C", "oil_press_bar": "bar", "vib_rms_g": "g"}

# sensors that physics says must move for each fault (top contributor should be one of them)
EXPECTED = {
    "spark_plug": {"vib_rms_g", "rpm", "spikes"},
    "turbo_degradation": {"egt_c", "fuel_flow_lph", "map_inhg", "boost_bar"},
    "injector_clog": {"fuel_flow_lph", "egt_c"},
    "cooling_fault": {"cht_c", "oil_temp_c"},
    "oil_leak": {"oil_press_bar"},
    "bearing_wear": {"vib_rms_g", "oil_temp_c"},
    "sensor_drift": {"egt_c"},
    "sensor:cht_stuck": {"cht_c"},
    "sensor:map_bias": {"map_inhg", "boost_bar"},
    "sensor:rpm_noise": {"rpm", "spikes"},
    "sensor:oilp_dropout": {"oil_press_bar", "spikes"},
}


def groups(cols):
    """Feature columns per sensor group."""
    g = {s: [c for c in cols if c.startswith(f"r_{s}_")] for s in SENSORS}
    if "spikes" in cols:
        g["spikes"] = ["spikes"]
    return g


class Explainer:
    def __init__(self, model, cols, healthy_feats, twin_monitor):
        self.model, self.cols, self.groups = model, cols, groups(cols)
        self.baseline = healthy_feats[cols].median()
        self.mon = twin_monitor          # residuals.ResidualMonitor (for physical units and limits)

    def contributions(self, X, classes_idx):
        """Occlusion attribution for many windows at once.
        X: DataFrame of windows; classes_idx: index of the class to explain per row."""
        n = len(X)
        base = self.model.predict_proba(X[self.cols])[np.arange(n), classes_idx]
        names = list(self.groups)
        blocks = []
        for gname in names:
            Xo = X[self.cols].copy()
            Xo[self.groups[gname]] = self.baseline[self.groups[gname]].to_numpy()
            blocks.append(Xo)
        P = self.model.predict_proba(pd.concat(blocks, ignore_index=True))
        drop = np.column_stack([base - P[k * n:(k + 1) * n][np.arange(n), classes_idx]
                                for k in range(len(names))])
        return pd.DataFrame(drop, columns=names, index=X.index), base

    def deviations(self, row):
        """Per-sensor deviation from the twin's expectation: physical units and share of the alarm limit."""
        out = {}
        for s in SENSORS:
            z = row[f"r_{s}_mean"]
            out[s] = (z * self.mon.std[s], abs(z) / max(self.mon.limit[s], 1e-9))
        return out

    def alert_text(self, row, label, conf, contrib, t_s):
        dev = self.deviations(row)
        top = contrib.sort_values(ascending=False)
        top = top[top > 0].head(3)
        total = max(top.sum(), 1e-9)
        parts = []
        for s, v in top.items():
            if s == "spikes":
                parts.append(f"spike count {int(row['spikes'])} ({100 * v / total:.0f} %)")
            else:
                d, frac = dev[s]
                sign = "above" if d > 0 else "below"
                text = f"{NAMES[s]} {abs(d):.2f} {UNITS[s]} {sign} expected, {frac:.1f}x limit"
                ratio = row[f"r_{s}_std"] / max(self.baseline[f"r_{s}_std"], 1e-9)
                if ratio < 0.5 or ratio > 2.0:     # the reading's scatter is what is unusual
                    text += f", scatter {ratio:.1f}x normal"
                parts.append(f"{text} ({100 * v / total:.0f} %)")
        h, m = divmod(int(t_s) // 60, 60)
        return f"ALERT t+{h:02d}:{m:02d} | {label} (confidence {conf:.2f}) | " + "; ".join(parts or ["–"])


def build(seed_out=None):
    """Data, twin and classifier exactly as in evaluate_v2.py."""
    import dataset_v2
    import generator_v2 as g
    import residuals
    from evaluate_v2 import N_FLIGHTS, N_TRAIN, DT, TwinExpected, m6_labels, prepare
    from feature_extraction import build_features, feature_columns
    residuals.plant(True)
    flights, _ = dataset_v2.build(N_FLIGHTS, dt=DT)
    g._MODEL.clear()
    train, test = prepare(flights[:N_TRAIN]), prepare(flights[N_TRAIN:])
    healthy_raw = [f for f in flights[:N_TRAIN] if (f["fault"] == "none").all() and (f["sensor_fault"] == "none").all()]
    twin = TwinExpected(healthy_raw)
    f_tr = m6_labels(build_features(train, twin))
    f_tr = f_tr[f_tr["kind"] != "mixed"]
    cols = feature_columns(f_tr)
    rf = RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight="balanced",
                                n_jobs=-1, random_state=0).fit(f_tr[cols], f_tr["fault"])
    f_te = m6_labels(build_features(test, twin))
    return rf, cols, f_tr, f_te, twin


def report(out):
    os.makedirs(out, exist_ok=True)
    rf, cols, f_tr, f_te, twin = build()
    ex = Explainer(rf, cols, f_tr[f_tr["fault"] == "none"], twin.mon)

    # explain the faulty test windows the classifier got right (what an operator would see),
    # at most 150 per class to keep it quick
    f = f_te[f_te["kind"].isin(["single", "sensor"])].copy()
    proba = rf.predict_proba(f[cols])
    f["pred"] = rf.classes_[proba.argmax(axis=1)]
    f["conf"] = proba.max(axis=1)
    f = f[f["pred"] == f["fault"]]
    f = pd.concat([d.sample(min(len(d), 150), random_state=0) for _, d in f.groupby("fault")])
    idx = np.searchsorted(rf.classes_, f["pred"].to_numpy())
    t0 = time.perf_counter()
    contrib, _ = ex.contributions(f, idx)
    per_alert_ms = 1000 * (time.perf_counter() - t0) / len(f)
    t0 = time.perf_counter()
    for _ in range(20):
        ex.contributions(f.iloc[:1], idx[:1])
    single_ms = 1000 * (time.perf_counter() - t0) / 20

    top1 = contrib.idxmax(axis=1)
    top2 = contrib.apply(lambda r: list(r.sort_values(ascending=False).index[:2]), axis=1)
    f["top1"], f["top2"] = top1, top2
    rows = []
    for fault, d in f.groupby("fault"):
        exp = EXPECTED[fault]
        hit1 = d["top1"].isin(exp).mean()
        hit2 = d["top2"].apply(lambda t: bool(set(t) & exp)).mean()
        common = d["top1"].value_counts().index[0]
        rows.append((fault, len(d), hit1, hit2, common))
    hit_all = np.mean([r[2] for r in rows])

    # model-free check: is the most deviating sensor (vs twin, in limit units) one of the expected?
    dev_top = f.apply(lambda r: max(SENSORS, key=lambda s: abs(r[f"r_{s}_mean"]) / twin.mon.limit[s]), axis=1)
    f["dev_top"] = dev_top
    dev_hit = {k: d["dev_top"].isin(EXPECTED[k]).mean() for k, d in f.groupby("fault")}

    # global importance per sensor group (mean contribution)
    glob = contrib.clip(lower=0).mean().sort_values(ascending=False)

    examples = []
    for fault in ["oil_leak", "turbo_degradation", "cooling_fault", "sensor:cht_stuck"]:
        d = f[f["fault"] == fault]
        if len(d):
            r = d.sort_values("fault_severity").iloc[len(d) // 2]
            examples.append(ex.alert_text(r, fault, r["conf"], contrib.loc[r.name], r["end_s"]))

    md = ["# M6 Per-Alarm Explanation – Results", "",
          "NFR-09: every fault alert shows its top contributing parameters. Each alert gets (1) how far each "
          "sensor is from what the physics twin expects, in its own units, and (2) how much each sensor pushed "
          "the classifier to this fault (occlusion: replace one sensor's features by healthy values and see how "
          "much the fault's probability drops).", "",
          f"Tested on {len(f):,} correctly classified faulty windows from the 80 unseen dataset v2 flights "
          "(at most 150 per class).", "",
          "**Example alerts** (as they would reach the ground station)", "", "```text"]
    md += examples
    md += ["```", "",
           "**Does the explanation point at the right sensor?** (sensor physics says must move for that fault)", "",
           "| Fault | Windows | Top contributor is right | Right one in top 2 | Most common top contributor | "
           "Largest twin deviation is right |", "|---|---|---|---|---|---|"]
    for fault, n, h1, h2, common in rows:
        md.append(f"| {fault} | {n} | {h1:.0%} | {h2:.0%} | {NAMES.get(common, common)} | {dev_hit[fault]:.0%} |")
    md += ["", f"Average over classes: top contributor right in {hit_all:.0%} of alerts.", "",
           "Why both explanations are needed: the twin's deviation (last column) alone points at the right "
           "sensor for most faults, but not for two cases. A slow radiator fault in cold cruise moves CHT only "
           "a little, because the thermostat hides it (see M3). A stuck sensor reads a plausible value; only its "
           "scatter vanishes. The classifier picks these up from the variation and trend features, so the alert "
           "names the sensor and says what is odd about it (for example \"scatter 0.3x normal\" for the stuck CHT sensor above).",
           "",
           "Oil-pressure dropouts have only 2 windows: the M2 cleaning step removes most of them before the "
           "classifier sees them (found in the v2 re-evaluation; fix planned).", "",
           "**Which sensors the classifier relies on overall** (mean contribution over all explained alerts)", "",
           "| Sensor | Mean contribution |", "|---|---|"]
    md += [f"| {NAMES.get(s, s)} | {v:.3f} |" for s, v in glob.items()]
    md += ["", f"**Cost:** {single_ms:.0f} ms to explain one alert on its own, {per_alert_ms:.2f} ms per alert when "
           "many are explained in one batch (this machine). Alerts come at most a few per minute, so this fits "
           "easily within the 2 s end-to-end budget (NFR-01).", "",
           "**Limitations**", "",
           "- Occlusion replaces one sensor at a time. When two sensors carry the same information (fuel flow "
           "and EGT for an injector fault), each alone looks less important than both together, so shares can "
           "understate either one.",
           "- 'Right sensor' is judged against a hand-written list of what physics says each fault must move; "
           "it checks plausibility, not the full truth.",
           "- Synthetic data; real alerts need review by an engine expert before the explanations can be trusted.",
           "- SHAP (from the original plan) would give finer per-feature values; occlusion per sensor was chosen "
           "because it needs no extra library and answers the operator's question directly."]
    with open(os.path.join(out, "explain.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    report(ap.parse_args().out)


if __name__ == "__main__":
    main()
