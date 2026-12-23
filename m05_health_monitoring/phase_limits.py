"""
Flight-phase-aware alarm limits for the M5 health monitor.

The baseline detector (anomaly_detection.py) uses ONE set of alarm limits
for the whole flight. Almost all of its false alarms come from take-off and
climb: the engine is changing power quickly, the simple expected-value
model lags behind, and healthy residuals are larger than in cruise.

This version keeps the same detector (robust Mahalanobis distance + largest
single-feature deviation) but learns the alarm limits separately for each
group of flight phases (a phase can only widen the whole-flight limits,
never tighten them):

    power change : warmup, takeoff, climb
    cruise       : cruise
    descent      : descent, landing

Each group gets its own 99.5th-percentile limits from healthy data. Wider
limits during power changes mean fewer false alarms there; the price is
that a fault is noticed a little later if it develops during those phases.

Both versions are trained on the SAME healthy flights and tested on the
same 8 unseen flights, so the comparison is fair. More healthy training
flights are used than in the baseline (8 instead of 3), because take-off
only lasts 2 minutes per flight and needs enough windows for its own limit.

Usage:
    python phase_limits.py         # writes results/phase_limits.md and .png
"""

import argparse
import os

import numpy as np
import pandas as pd
from sklearn.covariance import MinCovDet

from anomaly_detection import (CONSECUTIVE, FAULTS, HI_THRESHOLD, HERE, LIMIT_PCT,
                               HealthMonitor, clean, evaluate, generate, load_flights)
from feature_extraction import ExpectedModel, build_features, feature_columns

TRAIN_SEEDS = list(range(100, 108))
PHASE_GROUP = {"warmup": "power change", "takeoff": "power change", "climb": "power change",
               "cruise": "cruise", "descent": "descent", "landing": "descent"}


class PhaseAwareMonitor(HealthMonitor):
    """HealthMonitor with alarm limits learned per flight-phase group."""

    def fit(self, healthy_flights, expected=None):
        """expected: model with .residuals(df); default is the M2 regression fitted here."""
        self.expected = expected or ExpectedModel().fit(list(healthy_flights.values()))
        feats = build_features(healthy_flights, self.expected, self.window, self.step)
        self.cols = [c for c in feature_columns(feats) if not c.endswith("_slope")]
        X = feats[self.cols]
        groups = feats["phase"].map(PHASE_GROUP)

        self.mcd = MinCovDet(random_state=self.seed, support_fraction=0.9).fit(X)
        d = np.sqrt(self.mcd.mahalanobis(X))
        # Whole-flight limits, as in the baseline. A phase may WIDEN them,
        # never tighten them: tighter cruise limits were tried first and moved
        # the false alarms from take-off into cruise.
        g_med = X.median()
        g_spread = (X - g_med).abs().quantile(LIMIT_PCT / 100).replace(0, 1.0)
        g_dlim = np.percentile(d, LIMIT_PCT)
        self.limits = {}
        for g in groups.unique():
            m = (groups == g).to_numpy()
            Xg = X[m]
            spread = np.maximum((Xg - g_med).abs().quantile(LIMIT_PCT / 100), g_spread)
            self.limits[g] = {"d_lim": max(np.percentile(d[m], LIMIT_PCT), g_dlim),
                              "median": g_med, "spread": spread, "n": int(m.sum())}
        s, _ = self._score_groups(X, groups)
        for g in self.limits:
            self.limits[g]["s_typ"] = np.median(s[(groups == g).to_numpy()])
        return self

    def _score_groups(self, X, groups):
        d = np.sqrt(self.mcd.mahalanobis(X))
        score = np.zeros(len(X))
        top = pd.Series("", index=X.index)
        for g, lim in self.limits.items():
            m = (groups == g).to_numpy()
            if not m.any():
                continue
            z = (X[m] - lim["median"]).abs() / lim["spread"]
            score[m] = np.maximum(d[m] / lim["d_lim"], z.max(axis=1).to_numpy())
            top[m] = (z.idxmax(axis=1).str.replace(r"^r_", "", regex=True)
                      .str.replace(r"_mean$", "", regex=True)
                      .str.replace(r"_std$", " (variation)", regex=True))
        return score, top

    def assess(self, flights):
        feats = build_features(flights, self.expected, self.window, self.step)
        X = feats[self.cols]
        groups = feats["phase"].map(PHASE_GROUP)
        s, top = self._score_groups(X, groups)
        s_typ = groups.map({g: v["s_typ"] for g, v in self.limits.items()}).to_numpy()
        x = (s - s_typ) / (1.0 - s_typ)
        feats["health_index"] = np.clip(100 - (100 - HI_THRESHOLD) * x, 0, 100)
        feats["top_contributor"] = top
        feats["health_index"] = (feats.groupby("flight")["health_index"]
                                 .transform(lambda h: h.ewm(span=4).mean()))
        feats["below"] = feats["health_index"] < HI_THRESHOLD
        feats["alarm"] = (feats.groupby("flight")["below"]
                          .transform(lambda b: b.rolling(CONSECUTIVE).sum() >= CONSECUTIVE))
        feats["iforest_alarm"] = False
        return feats


def false_alarms_by_phase(feats):
    h = feats[feats["fault"] == "none"]
    return h.groupby("phase", sort=False)["alarm"].agg(["sum", "count"])


def plot(base, phase, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 1, figsize=(11, 5.5), sharex=True)
    for ax, (feats, title) in zip(axes, [(base, "One limit for the whole flight"),
                                         (phase, "Limits per flight phase")]):
        f = feats[feats["flight"] == "flight_none"]
        m = f["end_s"] / 60
        ax.plot(m, f["health_index"], color="#2b6cb0", lw=1)
        ax.axhline(HI_THRESHOLD, color="#718096", ls=":", lw=1)
        ax.fill_between(m, 0, 100, where=f["alarm"], color="#c53030", alpha=0.2, lw=0)
        ax.set_ylim(0, 105)
        ax.set_ylabel("Health Index")
        ax.set_title(f"Healthy test flight – {title}", fontsize=10, loc="left")
        ax.grid(alpha=0.3)
        ax.axvspan(5, 27, color="#ecc94b", alpha=0.12, lw=0)
    axes[-1].set_xlabel("Time (min)   ·   yellow = take-off and climb, red = false alarm")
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

    base = HealthMonitor().fit(train).assess(test)
    phase_mon = PhaseAwareMonitor().fit(train)
    phase = phase_mon.assess(test)
    tb, tp = evaluate(base), evaluate(phase)

    def fa(f):
        return f[f["fault"] == "none"]["alarm"].mean()

    def det(f):
        return f[(f["fault"] != "none") & (f["fault_severity"] >= 0.3)]["alarm"].mean()

    rows = []
    for (_, b), (_, p) in zip(tb.iterrows(), tp.iterrows()):
        if b["Detected"] == "—":
            continue
        rows.append((b["Case"], b["Detected"], p["Detected"],
                     b.get("Delay (min)"), p.get("Delay (min)")))
    fab, fap = false_alarms_by_phase(base), false_alarms_by_phase(phase)

    os.makedirs(args.out, exist_ok=True)
    plot(base, phase, os.path.join(args.out, "phase_limits.png"))

    def mins(v):
        return "—" if pd.isna(v) else f"{v:.1f}"

    delays = [(p - b) for _, _, _, b, p in rows if not (pd.isna(b) or pd.isna(p))]
    md = ["# M5 Alarm Limits per Flight Phase – Results", "",
          f"Both detectors trained on the same {len(TRAIN_SEEDS)} healthy synthetic flights and tested on the "
          "8 unseen flights in `data/synthetic/` (fault starts at 40 % of the flight).", "",
          "| | One limit | Limits per phase |", "|---|---|---|",
          f"| False alarm rate (all healthy windows) | {fa(base):.1%} | {fa(phase):.1%} |",
          f"| Faults detected | {(tb['Detected'] == 'Yes').sum()} of 7 | {(tp['Detected'] == 'Yes').sum()} of 7 |",
          f"| Detection rate (severity ≥ 0.3) | {det(base):.1%} | {det(phase):.1%} |",
          f"| Average change in detection delay | — | {np.mean(delays):+.1f} min |", "",
          "**False alarms by flight phase** (alarmed healthy windows / all healthy windows)", "",
          "| Phase | One limit | Limits per phase |", "|---|---|---|"]
    for ph in fab.index:
        md.append(f"| {ph} | {int(fab.loc[ph, 'sum'])} / {int(fab.loc[ph, 'count'])} | "
                  f"{int(fap.loc[ph, 'sum'])} / {int(fap.loc[ph, 'count'])} |")
    md += ["", "**Detection delay per fault** (minutes after the fault starts)", "",
           "| Fault | One limit | Limits per phase |", "|---|---|---|"]
    md += [f"| {c} | {mins(b) if db == 'Yes' else 'missed'} | {mins(p) if dp == 'Yes' else 'missed'} |"
           for c, db, dp, b, p in rows]
    md += ["", "**Healthy windows used for each limit:** " +
           ", ".join(f"{g} {v['n']}" for g, v in phase_mon.limits.items()), "",
           "![Health Index on the healthy flight](phase_limits.png)", "",
           "**Notes**", "",
           "- A first version also gave cruise its own, tighter limits. That moved the false alarms from "
          "take-off into cruise (16 of 1,270 cruise windows), so phases may now only widen the limits.",
          "- The faults in these test flights start in cruise, so the extra delay here is small. A fault that "
           "starts during take-off or climb would be caught later with the wider limits; that case is not "
           "tested yet.",
           "- The take-off limit is learned from only "
           f"{phase_mon.limits['power change']['n']} windows (warm-up, take-off and climb together). "
           "Real flight data with many take-offs is needed before these limits can be trusted.",
           "- Synthetic data, one clean fault at a time: an upper bound, as for the baseline."]
    path = os.path.join(args.out, "phase_limits.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
