"""
Baseline anomaly detection and Engine Health Index (module M5).

The detector is trained ONLY on healthy-engine data. It learns what
"normal" looks like and flags anything that does not fit, so it can catch
faults it has never seen. It combines two scores:

  1. Robust Mahalanobis distance (Minimum Covariance Determinant): how far
     the whole feature vector is from healthy behaviour, taking into
     account how sensors normally move together.
  2. Largest single-feature deviation: catches one sensor going wrong
     early, and tells the operator WHICH sensor is responsible.

Both are scaled so that 1.0 = the 99.5th percentile of healthy data.

An Isolation Forest was tried first and is kept for comparison: it cannot
score a value outside its training range as more abnormal than the most
extreme healthy value, so large faults were "capped" and missed.

Training data : 3 extra healthy flights generated with different random
                seeds (never used for testing)
Test data     : the 8 flights in data/synthetic/ (1 healthy + 7 faults)

Outputs:
  * Health Index 0-100 for every 1-minute window
      100 = looks like a healthy engine, 0 = far from healthy
  * Alarm when the Health Index stays below the threshold for
    3 windows in a row (about 1.5 min), to avoid one-off false alarms
  * results/results.md     - metrics table
  * results/health_index.png - Health Index for every test flight

Usage:
    python anomaly_detection.py
"""

import argparse
import os
import sys

import numpy as np
import pandas as pd
from sklearn.covariance import MinCovDet
from sklearn.ensemble import IsolationForest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "m02_data_pipeline"))

from feature_extraction import (ExpectedModel, build_features,  # noqa: E402
                                clean, feature_columns)
from preprocessing import load_flights  # noqa: E402
from synthetic_data_generator import FAULTS, generate  # noqa: E402

TRAIN_SEEDS = [100, 101, 102]
CONSECUTIVE = 3          # windows below threshold before raising an alarm
HI_THRESHOLD = 50.0      # Health Index alarm threshold
LIMIT_PCT = 99.5         # healthy percentile used as the alarm limit
SMOOTH_SPAN = 4          # Health Index smoothing (windows)


class HealthMonitor:
    def __init__(self, window=12, step=6, seed=0):
        self.window, self.step, self.seed = window, step, seed

    def fit(self, healthy_flights):
        """healthy_flights: {name: cleaned DataFrame}"""
        self.expected = ExpectedModel().fit(list(healthy_flights.values()))
        feats = build_features(healthy_flights, self.expected, self.window, self.step)
        self.cols = [c for c in feature_columns(feats) if not c.endswith("_slope")]
        X = feats[self.cols]

        self.mcd = MinCovDet(random_state=self.seed, support_fraction=0.9).fit(X)
        d = np.sqrt(self.mcd.mahalanobis(X))
        self.d_lim = np.percentile(d, LIMIT_PCT)

        self.median = X.median()
        self.spread = (X - self.median).abs().quantile(LIMIT_PCT / 100).replace(0, 1.0)

        s = self._score(X)[0]
        self.s_typ = np.median(s)

        # Comparison model
        self.forest = IsolationForest(n_estimators=300, random_state=self.seed).fit(X)
        f = -self.forest.score_samples(X)
        self.f_lim = np.percentile(f, LIMIT_PCT)
        return self

    def _score(self, X):
        d = np.sqrt(self.mcd.mahalanobis(X)) / self.d_lim
        z = (X - self.median).abs() / self.spread
        top = (z.idxmax(axis=1).str.replace(r"^r_", "", regex=True)
               .str.replace(r"_mean$", "", regex=True)
               .str.replace(r"_std$", " (variation)", regex=True))
        return np.maximum(d, z.max(axis=1).to_numpy()), top

    def health_index(self, X):
        s, top = self._score(X)
        x = (s - self.s_typ) / (1.0 - self.s_typ)           # 0 typical, 1 limit
        return np.clip(100 - (100 - HI_THRESHOLD) * x, 0, 100), top

    def assess(self, flights):
        feats = build_features(flights, self.expected, self.window, self.step)
        X = feats[self.cols]
        feats["health_index"], feats["top_contributor"] = self.health_index(X)
        # Light smoothing (about 2 min) so the index does not flicker
        feats["health_index"] = (feats.groupby("flight")["health_index"]
                                 .transform(lambda h: h.ewm(span=SMOOTH_SPAN).mean()))
        feats["below"] = feats["health_index"] < HI_THRESHOLD
        feats["iforest_below"] = -self.forest.score_samples(X) > self.f_lim
        for col, out in [("below", "alarm"), ("iforest_below", "iforest_alarm")]:
            # alarm when the last CONSECUTIVE windows are all beyond the limit
            feats[out] = (feats.groupby("flight")[col]
                          .transform(lambda b: b.rolling(CONSECUTIVE).sum() >= CONSECUTIVE))
        return feats


def evaluate(feats):
    rows = []
    for flight, f in feats.groupby("flight", sort=False):
        fault = flight.replace("flight_", "")
        healthy = f[f["fault"] == "none"]
        faulty = f[f["fault"] != "none"]
        row = {
            "Case": FAULTS.get(fault, fault),
            "False alarm rate": healthy["alarm"].mean(),
        }
        if len(faulty):
            onset = faulty["start_s"].iloc[0]
            hits = faulty[faulty["alarm"]]
            if len(hits):
                first = hits.iloc[0]
                row["Detected"] = "Yes"
                row["Delay (min)"] = (first["end_s"] - onset) / 60
                row["Severity at detection"] = first["fault_severity"]
                row["Top sensor"] = first["top_contributor"]
            else:
                row["Detected"] = "No"
            late = faulty[faulty["fault_severity"] >= 0.3]
            row["Detection rate (severity ≥ 0.3)"] = late["alarm"].mean()
            row["Isolation Forest (severity ≥ 0.3)"] = late["iforest_alarm"].mean()
        else:
            row["Detected"] = "—"
        rows.append(row)
    return pd.DataFrame(rows)


def plot(feats, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    flights = list(dict.fromkeys(feats["flight"]))
    fig, axes = plt.subplots(len(flights), 1, figsize=(11, 2.0 * len(flights)), sharex=True)
    for ax, name in zip(axes, flights):
        f = feats[feats["flight"] == name]
        m = f["end_s"] / 60
        ax.plot(m, f["health_index"], color="#2b6cb0", lw=1)
        ax.axhline(HI_THRESHOLD, color="#718096", ls=":", lw=1)
        ax.fill_between(m, 0, 100, where=f["alarm"], color="#c53030", alpha=0.15, lw=0)
        on = f[f["fault"] != "none"]
        if len(on):
            ax.axvline(on["start_s"].iloc[0] / 60, color="#c53030", ls="--", lw=1)
        ax.set_ylim(0, 105)
        ax.set_ylabel("HI", fontsize=8)
        ax.set_title(FAULTS.get(name.replace("flight_", ""), name), fontsize=9, loc="left")
        ax.grid(alpha=0.3)
    axes[-1].set_xlabel("Time (min)   ·   dashed red = fault onset, shaded = alarm, dotted = threshold")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=os.path.join(HERE, "..", "data", "synthetic"))
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()

    train = {f"train_{s}": clean(generate("none", dt=5, seed=s)) for s in TRAIN_SEEDS}
    test = {n: clean(d) for n, d in load_flights(args.data).items()}

    monitor = HealthMonitor().fit(train)
    feats = monitor.assess(test)
    table = evaluate(feats)

    os.makedirs(args.out, exist_ok=True)
    plot(feats, os.path.join(args.out, "health_index.png"))

    fmt = table.copy()
    for c in ["False alarm rate", "Detection rate (severity ≥ 0.3)",
              "Isolation Forest (severity ≥ 0.3)"]:
        fmt[c] = fmt[c].map(lambda v: "—" if pd.isna(v) else f"{v:.1%}")
    for c in ["Delay (min)", "Severity at detection"]:
        fmt[c] = fmt[c].map(lambda v: "—" if pd.isna(v) else f"{v:.1f}" if c.startswith("Delay") else f"{v:.2f}")
    fmt["Top sensor"] = fmt["Top sensor"].fillna("—")
    fmt = fmt[["Case", "Detected", "Delay (min)", "Severity at detection", "Top sensor",
               "Detection rate (severity ≥ 0.3)", "False alarm rate",
               "Isolation Forest (severity ≥ 0.3)"]]

    healthy = feats[feats["fault"] == "none"]
    faulty = feats[(feats["fault"] != "none") & (feats["fault_severity"] >= 0.3)]
    summary = (f"- Faults detected: {(table['Detected'] == 'Yes').sum()} of {len(FAULTS) - 1}\n"
               f"- Overall detection rate (severity ≥ 0.3): {faulty['alarm'].mean():.1%}\n"
               f"- Overall false alarm rate (all healthy windows): {healthy['alarm'].mean():.1%}\n"
               f"- Isolation Forest, for comparison: {faulty['iforest_alarm'].mean():.1%} detection, "
               f"{healthy['iforest_alarm'].mean():.1%} false alarms\n")

    md = ("# M5 Baseline Anomaly Detection – Results\n\n"
          "Detector (robust Mahalanobis distance + largest single-feature deviation) "
          "trained on 3 healthy synthetic flights; tested on 8 unseen "
          "synthetic flights (fault starts at 40 % of the flight and grows gradually).\n\n"
          + summary + "\n" + fmt.to_markdown(index=False) +
          "\n\n*Severity* runs from 0 (fault just started) to 1 (end of flight). "
          "*Top sensor* is the feature that contributed most when the alarm was raised.\n\n"
          "**Note:** this is synthetic data with clean, single faults, so these numbers are "
          "an upper bound. Real engine data will be noisier and results will be lower.\n\n"
          "![Health Index](health_index.png)\n")
    with open(os.path.join(args.out, "results.md"), "w") as f:
        f.write(md)
    print(md)


if __name__ == "__main__":
    main()
