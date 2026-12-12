"""
Preprocessing for engine sensor data (module M2).

Steps:
  1. Load flight CSVs
  2. Remove spikes / outliers with a rolling-median filter
  3. Smooth sensor noise
  4. Scale every sensor using statistics from healthy flights only
  5. Cut each flight into overlapping time windows

The scaler is fitted on healthy data only, so a faulty engine shows up as
values far from 0 instead of being hidden by the scaling.

Usage:
    python preprocessing.py                     # uses ../data/synthetic
    python preprocessing.py --window 60 --step 30
"""

import argparse
import glob
import json
import os

import numpy as np
import pandas as pd

SENSORS = ["rpm", "map_inhg", "boost_bar", "fuel_flow_lph", "egt_c", "cht_c",
           "oil_temp_c", "oil_press_bar", "vib_rms_g"]
CONTEXT = ["throttle", "altitude_m", "oat_c"]


def load_flights(folder):
    """Load every flight_*.csv in a folder. Returns {flight_name: DataFrame}."""
    flights = {}
    for path in sorted(glob.glob(os.path.join(folder, "flight_*.csv"))):
        name = os.path.splitext(os.path.basename(path))[0]
        flights[name] = pd.read_csv(path)
    if not flights:
        raise FileNotFoundError(f"No flight_*.csv files in {folder}")
    return flights


def remove_outliers(df, cols=SENSORS, window=5, k=6.0):
    """
    Replace isolated spikes with the rolling median.
    A sample is a spike if it is more than k robust standard deviations
    away from the median of its neighbours.

    Spikes are not thrown away silently: the number of sensors that spiked
    at each sample is kept in a `spike_count` column, because frequent
    spikes are themselves a fault sign (e.g. spark plug misfire).
    """
    out = df.copy()
    out["spike_count"] = 0
    for c in cols:
        med = out[c].rolling(window, center=True, min_periods=1).median()
        resid = out[c] - med
        mad = (resid.abs().rolling(50, center=True, min_periods=1).median() * 1.4826)
        mad = mad.replace(0, mad[mad > 0].min() if (mad > 0).any() else 1.0)
        spikes = resid.abs() > k * mad
        out.loc[spikes, c] = med[spikes]
        out["spike_count"] += spikes.astype(int)
    return out


def smooth(df, cols=SENSORS, span=3):
    """Exponential moving average to reduce sensor noise."""
    out = df.copy()
    out[cols] = out[cols].ewm(span=span, adjust=False).mean()
    return out


class HealthyScaler:
    """Standard scaler fitted only on healthy samples."""

    def fit(self, df, cols=SENSORS + CONTEXT):
        self.cols = cols
        self.mean = df[cols].mean()
        self.std = df[cols].std().replace(0, 1.0)
        return self

    def transform(self, df):
        out = df.copy()
        out[self.cols] = (out[self.cols] - self.mean) / self.std
        return out

    def save(self, path):
        with open(path, "w") as f:
            json.dump({"cols": self.cols, "mean": self.mean.to_dict(),
                       "std": self.std.to_dict()}, f, indent=2)


def make_windows(df, window, step):
    """
    Cut a flight into overlapping windows.
    Returns a list of (start_index, window DataFrame).
    The window label is the fault label at the end of the window.
    """
    windows = []
    for start in range(0, len(df) - window + 1, step):
        windows.append((start, df.iloc[start:start + window]))
    return windows


def preprocess(folder, clean_spikes=True):
    """Load, clean and scale all flights. Returns (flights, scaler)."""
    flights = load_flights(folder)
    cleaned = {}
    for name, df in flights.items():
        d = remove_outliers(df) if clean_spikes else df
        cleaned[name] = smooth(d)

    healthy = pd.concat([d[d["fault"] == "none"] for d in cleaned.values()])
    scaler = HealthyScaler().fit(healthy)
    scaled = {n: scaler.transform(d) for n, d in cleaned.items()}
    return scaled, scaler


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="../data/synthetic")
    ap.add_argument("--out", default="../data/processed")
    ap.add_argument("--window", type=int, default=12,
                    help="window length in samples (12 x 5 s = 1 min)")
    ap.add_argument("--step", type=int, default=6, help="window step in samples")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    flights, scaler = preprocess(args.data)
    scaler.save(os.path.join(args.out, "scaler.json"))

    summary = []
    for name, df in flights.items():
        df.to_csv(os.path.join(args.out, f"{name}_clean.csv"), index=False)
        wins = make_windows(df, args.window, args.step)
        n_fault = sum(w["fault"].iloc[-1] != "none" for _, w in wins)
        summary.append((name, len(df), len(wins), n_fault))

    print(f"{'flight':<32}{'samples':>8}{'windows':>9}{'fault win':>10}")
    for row in summary:
        print(f"{row[0]:<32}{row[1]:>8}{row[2]:>9}{row[3]:>10}")
    print(f"\nScaler (fitted on healthy samples only) saved to {args.out}/scaler.json")


if __name__ == "__main__":
    main()
