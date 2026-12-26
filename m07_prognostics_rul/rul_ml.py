"""
RUL with machine learning and uncertainty bands (module M7).

The trend baseline (rul_baseline.py) extrapolates each part on its own and
reaches only 26 % of predictions within +/-10 % (NFR-05). This model learns
from the training engines' complete histories how health trends turn into
remaining life, and says how sure it is.

Features after every flight (per part, from the twin's health estimates):
  level        mean of the last 5 estimates, as share of the way to the limit
  slopes       wear per 100 h over the last 100 h, 300 h and the whole history
  curvature    quadratic term of a fit over the whole history (acceleration)
  trend RUL    the baseline's time-to-limit with a recent line and a parabola
plus hours flown and the engine's average mission wear rate so far.
This is a hybrid: the physics twin gives the health factors, the trend
extrapolation gives physically meaningful features, the model learns the rest.

Model: gradient-boosted trees (scikit-learn HistGradientBoostingRegressor)
with quantile loss, trained three times for the 10 %, 50 % and 90 %
quantiles of log(RUL). The median is the prediction; 10-90 % is the
uncertainty band (80 % of true values should fall inside it). Log space
makes the model care about relative error, which is what NFR-05 measures.

Training: the 60 training engines, every flight from the 8th on. Test: the
40 test engines, never seen in training, scored at the same points in life
as the baseline.

Usage:
    python rul_ml.py        # results/rul_ml.md and rul_ml.png (about 1 minute)
"""

import argparse
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

import degradation_dataset as dd
import rul_baseline as rb

HERE = os.path.dirname(os.path.abspath(__file__))
QUANTILES = (0.1, 0.5, 0.9)


def _slope(x, y, span):
    m = x >= x[-1] - span
    if m.sum() < 3:
        return 0.0
    return float(np.polyfit(x[m], y[m], 1)[0] * 100)


def features(d):
    """One feature row per flight (from MIN_FLIGHTS on) for one engine."""
    x_all = d["hours"].to_numpy()
    wear = d["wear_rate"].to_numpy()
    rows = []
    for k in range(rb.MIN_FLIGHTS - 1, len(d)):
        x = x_all[:k + 1]
        r = {"engine": d["engine"].iloc[0], "hours": x[-1], "mean_wear": wear[:k + 1].mean(),
             "true_rul": d["rul_hours"].iloc[k], "life_frac": x[-1] / x_all[-1], "true_part": d["failed_part"].iloc[0]}
        lowest = np.inf
        for part in dd.PARTS:
            y = d[f"{dd.FACTOR[part]}_est"].to_numpy()[:k + 1]
            sign = 1.0 if part in dd.RISING else -1.0          # +1 means 'towards the limit'
            span = abs(dd.LIMIT[part] - 1.0)
            r[f"{part}_level"] = sign * (y[-5:].mean() - 1.0) / span
            for w in (100, 300, 1e9):
                r[f"{part}_slope_{int(min(w, 9999))}"] = sign * _slope(x, y, w) / span
            r[f"{part}_curv"] = sign * float(np.polyfit(x - x[-1], y, 2)[0]) * 1e4 / span if k >= 3 else 0.0
            for m in ("linear-recent", "quadratic"):
                t = rb.crossing(x, y, dd.LIMIT[part], part in dd.RISING, m)
                r[f"{part}_rul_{m}"] = t
                lowest = min(lowest, t)
        r["min_trend_rul"] = lowest
        rows.append(r)
    return pd.DataFrame(rows)


def feature_table(flights):
    return pd.concat([features(d) for _, d in flights.groupby("engine")], ignore_index=True)


class QuantileRUL:
    """Three quantile models. calibrate() widens the band so it holds its promised coverage
    (cross-conformal quantile regression over folds of training engines)."""

    def __init__(self, seed=0):
        self.seed = seed
        self.widen = 0.0
        self.models = {q: HistGradientBoostingRegressor(loss="quantile", quantile=q, max_iter=400,
                                                        learning_rate=0.05, max_leaf_nodes=31,
                                                        min_samples_leaf=40, random_state=seed)
                       for q in QUANTILES}

    def fit(self, F):
        self.cols = [c for c in F.columns if c not in ("engine", "true_rul", "life_frac", "true_part")]
        y = np.log(F["true_rul"].clip(lower=5.0))
        for m in self.models.values():
            m.fit(F[self.cols], y)
        return self

    def calibrate(self, F, folds=4):
        """Conformal step: on each fold of engines, models fitted on the other folds; the band is widened
        (in log space) by the 80 % quantile of how far true values fall outside it."""
        engines = np.array(sorted(F["engine"].unique()))
        scores = []
        for k in range(folds):
            hold = set(engines[k::folds])
            fit = QuantileRUL(self.seed).fit(F[~F["engine"].isin(hold)])
            Fh = F[F["engine"].isin(hold)]
            p = fit.predict(Fh, raw=True)
            y = np.log(Fh["true_rul"].clip(lower=5.0))
            scores.append(np.maximum(np.log(p["q10"]) - y, y - np.log(p["q90"])).to_numpy())
        s = np.concatenate(scores)
        n = len(s)
        self.widen = float(np.quantile(s, min(1.0, 0.8 * (1 + 1 / n))))
        return self

    def predict(self, F, raw=False):
        out = pd.DataFrame({f"q{int(100 * q)}": np.exp(m.predict(F[self.cols])) for q, m in self.models.items()},
                           index=F.index)
        if not raw:
            out["q10"] *= np.exp(-self.widen)
            out["q90"] *= np.exp(self.widen)
        # quantile models are trained separately; keep the band ordered
        out["q10"] = np.minimum(out["q10"], out["q50"])
        out["q90"] = np.maximum(out["q90"], out["q50"])
        return out


def checkpoints(F, pred_col):
    rows = []
    for _, d in F.groupby("engine"):
        for cp in rb.CHECKPOINTS:
            rows.append({**d.iloc[(d["life_frac"] - cp).abs().argmin()].to_dict(), "checkpoint": cp})
    c = pd.DataFrame(rows)
    c["abs_err"] = (c[pred_col] - c["true_rul"]).abs()
    c["rel_err"] = c["abs_err"] / c["true_rul"].clip(lower=1.0)
    c["within_10pct"] = c["rel_err"] <= 0.10
    return c


def report(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out, exist_ok=True)
    flights, engines = dd.build(100)
    tr_ids = set(engines.loc[engines["split"] == "train", "engine"])
    F = feature_table(flights)
    Ftr, Fte = F[F["engine"].isin(tr_ids)].copy(), F[~F["engine"].isin(tr_ids)].copy()
    model = QuantileRUL().fit(Ftr)
    raw = model.predict(Fte, raw=True)
    raw_cover = ((Fte["true_rul"] >= raw["q10"]) & (Fte["true_rul"] <= raw["q90"])).mean()
    model.calibrate(Ftr)
    Fte = Fte.join(model.predict(Fte))
    Fte["baseline"] = Fte["min_trend_rul"]          # close to rul_baseline's chosen models

    # baseline exactly as in rul_baseline.py (per-part model choice) for a fair comparison
    test = flights[~flights["engine"].isin(tr_ids)]
    train = flights[flights["engine"].isin(tr_ids)]
    perr = {m: rb.part_errors(train, m) for m in rb.METHODS}
    choice = {p: min(rb.METHODS, key=lambda m: perr[m][p] if not np.isnan(perr[m][p]) else 1e9) for p in dd.PARTS}
    base = pd.concat([rb.predict_engine(d, choice) for _, d in test.groupby("engine")], ignore_index=True)
    cb = rb.at_checkpoints(base)
    cm = checkpoints(Fte, "q50")
    cm["inside"] = (cm["true_rul"] >= cm["q10"]) & (cm["true_rul"] <= cm["q90"])
    cm["width_rel"] = (cm["q90"] - cm["q10"]) / cm["q50"]
    coverage_all = ((Fte["true_rul"] >= Fte["q10"]) & (Fte["true_rul"] <= Fte["q90"])).mean()

    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharey=False)
    for ax, (e, d) in zip(axes.ravel(), list(Fte.groupby("engine"))[:4]):
        ax.fill_between(d["hours"], d["q10"], d["q90"], color="#90cdf4", alpha=0.6, label="10-90 % band")
        ax.plot(d["hours"], d["q50"], color="#2b6cb0", lw=1.2, label="ML prediction")
        ax.plot(d["hours"], d["baseline"].clip(upper=2500), color="#d69e2e", lw=0.8, label="trend baseline")
        ax.plot(d["hours"], d["true_rul"], color="k", ls="--", lw=1, label="true RUL")
        ax.set_ylim(0, max(2000, d["true_rul"].max() * 1.3))
        ax.set_title(f"test engine {e} (fails by: {d['true_part'].iloc[0]})", fontsize=9)
        ax.grid(alpha=0.3)
    axes[0][0].legend(fontsize=7)
    for ax in axes[-1]:
        ax.set_xlabel("flight hours so far")
    for ax in axes[:, 0]:
        ax.set_ylabel("remaining useful life (h)")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "rul_ml.png"), dpi=100)
    plt.close(fig)

    md = ["# M7 RUL with Machine Learning and Uncertainty – Results", "",
          f"Gradient-boosted trees with quantile loss on log(RUL), features from the twin's health estimates and "
          f"the trend extrapolation (see rul_ml.py). Trained on {len(tr_ids)} engines ({len(Ftr):,} flights), "
          f"tested on {engines.shape[0] - len(tr_ids)} unseen engines.", "",
          "| Point in life | Baseline: mean error (h) | ML: mean error (h) | Baseline: within ±10 % | "
          "ML: within ±10 % | True RUL inside the ML 10-90 % band | Band width (share of prediction) |",
          "|---|---|---|---|---|---|---|"]
    for cp in rb.CHECKPOINTS:
        b, m = cb[cb["checkpoint"] == cp], cm[cm["checkpoint"] == cp]
        md.append(f"| {cp:.0%} | {b['abs_err'].mean():.0f} | {m['abs_err'].mean():.0f} | {b['within_10pct'].mean():.0%} | "
                  f"{m['within_10pct'].mean():.0%} | {m['inside'].mean():.0%} | {m['width_rel'].median():.0%} |")
    md.append(f"| **all** | **{cb['abs_err'].mean():.0f}** | **{cm['abs_err'].mean():.0f}** | "
              f"**{cb['within_10pct'].mean():.0%}** | **{cm['within_10pct'].mean():.0%}** | "
              f"**{cm['inside'].mean():.0%}** | **{cm['width_rel'].median():.0%}** |")
    imp_cols = model.cols
    md += ["", f"Over every test flight (not only the checkpoints) the true RUL falls inside the calibrated band "
           f"{coverage_all:.0%} of the time (target 80 %).", "",
           f"**Calibrating the band:** straight from the quantile models, the 10-90 % band held the true RUL only "
           f"{raw_cover:.0%} of the time: the models were overconfident, probably because flights of one engine are very "
           "alike and the models learn them too well. A conformal step fixes this: the training engines are split "
           "into 4 groups, each group is predicted by models trained on the other three, and the band is widened "
           f"(by a factor of {np.exp(model.widen):.2f} on each side) until it covers 80 % of those held-out cases.", "",
           "![RUL ML](rul_ml.png)", "",
           "**What this means**", "",
           f"- The ML model {'roughly halves' if cm['abs_err'].mean() < 0.6 * cb['abs_err'].mean() else 'reduces'} the "
           f"mean error of the baseline ({cb['abs_err'].mean():.0f} h → {cm['abs_err'].mean():.0f} h) and puts more "
           f"predictions within ±10 % ({cb['within_10pct'].mean():.0%} → {cm['within_10pct'].mean():.0%}). "
           "NFR-05 (all predictions within ±10 %) is still not met; on this data it may not be reachable early "
           "in life, when the wear that will end the engine has hardly started.",
           "- The gain is all early in life (25 %: within ±10 % rises from 12 % to 40 %). From mid-life on the ML "
           "model is no better than the trend baseline on the ±10 % measure (slightly worse), while its error in "
           "hours is a little smaller. A sensible combination: ML early, trend extrapolation once a clear trend "
           "exists; to be tested in the evaluation step.",
           "- The calibrated band is wide (about 70 % of the prediction from end to end). That is the honest "
           "uncertainty with 60 training engines and noisy health estimates.",
           "- The band is the more useful output for maintenance planning: it says 'between X and Y hours' and, "
           "after calibration, can be trusted to hold the true value about as often as it promises.",
           "- Final evaluation (prognostic horizon, alpha-lambda accuracy) follows in the next step.", "",
           "**Limitations**", "",
           "- Trained and tested on simulated run-to-failure data; the model has learnt the assumed wear shapes. "
           "Real fleets need real failure histories, which are rare: transfer from simulation is an open question.",
           "- The three quantile models are trained separately; the band is forced to stay ordered. The conformal "
           "widening is one factor for all points in life, so the band is too wide at some points and too narrow at "
           "others (see the coverage column).",
           "- Only 60 training engines. The original plan named LSTM/GRU networks; with this little data a tree "
           "model on hand-made trend features is the safer choice, and it needs no deep-learning library."]
    with open(os.path.join(out, "rul_ml.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))
    return cb, cm


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    report(ap.parse_args().out)


if __name__ == "__main__":
    main()
