"""
Feature extraction for engine health monitoring (module M2).

Idea: a healthy engine's sensor values can be predicted from how it is being
flown (throttle, altitude, outside air temperature). We fit a simple
"expected value" model on healthy data, then look at the RESIDUAL:

    residual = measured value - expected value

A healthy engine gives residuals close to 0. A developing fault pushes one
or more residuals away from 0, and the pattern of which residuals move
tells us which fault it is. (This is a simple data-driven stand-in for the
physics-based Digital Twin that module M3/M4 will provide later.)

For every 1-minute window we then compute, per sensor residual:
    mean, standard deviation, slope (trend)
plus the number of spikes in the window.

Usage:
    python feature_extraction.py                 # writes ../data/processed/features.csv
"""

import argparse
import os

import numpy as np
import pandas as pd

from preprocessing import SENSORS, load_flights, remove_outliers, smooth


def _ema(x, tau, dt):
    """Exponential lag, so the model knows the engine is still heating/cooling."""
    a = dt / (tau + dt)
    y = np.empty(len(x))
    y[0] = x[0]
    for i in range(1, len(x)):
        y[i] = y[i - 1] + a * (x[i] - y[i - 1])
    return y


def context_matrix(df):
    """Operating-condition inputs for the expected-value model."""
    dt = float(df["time_s"].iloc[1] - df["time_s"].iloc[0])
    thr = df["throttle"].to_numpy()
    return np.column_stack([
        np.ones(len(df)),
        thr, thr ** 2,
        df["altitude_m"].to_numpy() / 1000.0,
        df["oat_c"].to_numpy() / 10.0,
        _ema(thr, 20, dt),     # fast response (EGT, boost)
        _ema(thr, 120, dt),    # cylinder head temperature
        _ema(thr, 300, dt),    # oil temperature
    ])


class ExpectedModel:
    """Per-sensor linear regression: expected value from operating conditions."""

    def fit(self, flights):
        X = np.vstack([context_matrix(d) for d in flights])
        Y = pd.concat(flights)[SENSORS].to_numpy()
        self.coef, *_ = np.linalg.lstsq(X, Y, rcond=None)
        resid = Y - X @ self.coef
        self.resid_std = resid.std(axis=0)
        self.resid_std[self.resid_std == 0] = 1.0
        return self

    def residuals(self, df):
        """Residuals in units of healthy standard deviations."""
        expected = context_matrix(df) @ self.coef
        r = (df[SENSORS].to_numpy() - expected) / self.resid_std
        return pd.DataFrame(r, columns=[f"r_{s}" for s in SENSORS], index=df.index)


def window_features(df, resid, window=12, step=6):
    """One row of features per window."""
    t = np.arange(window)
    t = (t - t.mean()) / (t.std() * window)
    rows = []
    rvals = resid.to_numpy()
    spikes = df["spike_count"].to_numpy() if "spike_count" in df else np.zeros(len(df))
    for start in range(0, len(df) - window + 1, step):
        end = start + window
        w = rvals[start:end]
        row = {
            "start_s": df["time_s"].iloc[start],
            "end_s": df["time_s"].iloc[end - 1],
            "phase": df["phase"].iloc[end - 1],
            "fault": df["fault"].iloc[end - 1],
            "fault_severity": df["fault_severity"].iloc[end - 1],
            "spikes": spikes[start:end].sum(),
        }
        for j, col in enumerate(resid.columns):
            row[f"{col}_mean"] = w[:, j].mean()
            row[f"{col}_std"] = w[:, j].std()
            row[f"{col}_slope"] = (t * w[:, j]).sum()
        rows.append(row)
    return pd.DataFrame(rows)


def feature_columns(feats):
    return [c for c in feats.columns if c.startswith("r_") or c == "spikes"]


def clean(df):
    return smooth(remove_outliers(df))


def build_features(flights, model, window=12, step=6):
    """flights: {name: cleaned DataFrame}. Returns one feature table."""
    tables = []
    for name, df in flights.items():
        f = window_features(df, model.residuals(df), window, step)
        f.insert(0, "flight", name)
        tables.append(f)
    return pd.concat(tables, ignore_index=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="../data/synthetic")
    ap.add_argument("--out", default="../data/processed")
    ap.add_argument("--window", type=int, default=12)
    ap.add_argument("--step", type=int, default=6)
    args = ap.parse_args()

    flights = {n: clean(d) for n, d in load_flights(args.data).items()}
    healthy = [d[d["fault"] == "none"] for d in flights.values()]
    model = ExpectedModel().fit(healthy)

    feats = build_features(flights, model, args.window, args.step)
    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, "features.csv")
    feats.round(4).to_csv(path, index=False)
    print(f"{len(feats)} windows x {len(feature_columns(feats))} features -> {path}\n")

    # Which residuals move most for each fault (late-stage windows)?
    late = feats[(feats["fault"] != "none") & (feats["fault_severity"] > 0.5)]
    means = late.groupby("fault")[[f"r_{s}_mean" for s in SENSORS]].mean()
    print("Strongest residual per fault (healthy = 0, units = healthy std):")
    for fault, row in means.iterrows():
        top = row.abs().sort_values(ascending=False).index[:2]
        desc = ", ".join(f"{c[2:-5]} {row[c]:+.1f}" for c in top)
        print(f"  {fault:<20} {desc}")


if __name__ == "__main__":
    main()
