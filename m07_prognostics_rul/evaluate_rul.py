"""
Evaluation of the remaining-life predictions (module M7).

Compares three predictors on the 40 test engines with the standard
prognostics metrics (Saxena et al., "Metrics for evaluating performance of
prognostic techniques", PHM 2008):

  trend    rul_baseline.py: per-part trend extrapolation, first part to the limit
  ML       rul_ml.py: quantile gradient boosting, median prediction
  hybrid   ML, but the trend once the trend says less than T hours are left
           (T chosen on the training engines with out-of-fold ML predictions)

Metrics
  RMSE / MAE            over every prediction after every flight
  late share            predictions that say more life is left than there is
                        (the dangerous direction for maintenance)
  alpha-lambda          at lambda = 25, 50, 75, 90 % of life: is the prediction
                        within +/-20 % of the true RUL? (alpha = 0.2)
  relative accuracy     1 - |error| / true RUL at the same points
  prognostic horizon    how long before failure the predictions enter, and then
                        stay inside, +/-10 % of the engine's total life
                        (alpha = 0.1); longer is better
  NFR-05                share within +/-10 % of the true RUL at the checkpoints

Usage:
    python evaluate_rul.py      # results/evaluate_rul.md and evaluate_rul.png (about 2 minutes)
"""

import argparse
import os

import numpy as np
import pandas as pd

import degradation_dataset as dd
import rul_baseline as rb
from rul_ml import QuantileRUL, feature_table

HERE = os.path.dirname(os.path.abspath(__file__))
LAMBDAS = (0.25, 0.5, 0.75, 0.9)
ALPHA_LAMBDA = 0.2
ALPHA_PH = 0.1
T_GRID = (0, 100, 150, 200, 250, 300, 400, 500, 1e9)


def hybrid(ml, trend, t_switch):
    return np.where(trend < t_switch, trend, ml)


def out_of_fold_ml(F, folds=4, seed=0):
    """ML median for training engines, each predicted by models that never saw it."""
    engines = np.array(sorted(F["engine"].unique()))
    pred = pd.Series(np.nan, index=F.index)
    for k in range(folds):
        hold = F["engine"].isin(set(engines[k::folds]))
        pred[hold] = QuantileRUL(seed).fit(F[~hold]).predict(F[hold], raw=True)["q50"]
    return pred


def choose_switch(F, ml_oof):
    """T that minimises the mean relative error on the training engines."""
    rel = {t: (np.abs(hybrid(ml_oof, F["trend"], t) - F["true_rul"]) / F["true_rul"].clip(lower=1)).mean()
           for t in T_GRID}
    return min(rel, key=rel.get), rel


def prognostic_horizon(d, col, alpha=ALPHA_PH):
    """Hours before failure from which every prediction stays within +/-alpha*total life."""
    eol = d["hours"].iloc[-1] + d["true_rul"].iloc[-1]
    ok = (d[col] - d["true_rul"]).abs() <= alpha * eol
    bad = np.where(~ok.to_numpy())[0]
    if len(bad) == 0:
        return float(d["true_rul"].iloc[0])
    if bad[-1] == len(d) - 1:
        return 0.0
    return float(d["true_rul"].iloc[bad[-1] + 1])


def metrics(P, col):
    err = P[col] - P["true_rul"]
    out = {"RMSE (h)": np.sqrt((err ** 2).mean()), "MAE (h)": err.abs().mean(),
           "late predictions": (err > 0).mean(),
           "late by >20 %": (err > 0.2 * P["true_rul"]).mean()}
    pts = []
    for _, d in P.groupby("engine"):
        for lam in LAMBDAS:
            r = d.iloc[(d["life_frac"] - lam).abs().argmin()]
            e = abs(r[col] - r["true_rul"]) / max(r["true_rul"], 1.0)
            pts.append({"lambda": lam, "ok_alpha": e <= ALPHA_LAMBDA, "ra": 1 - e, "nfr05": e <= 0.10})
    pts = pd.DataFrame(pts)
    for lam in LAMBDAS:
        out[f"alpha-lambda {lam:.0%}"] = pts.loc[pts["lambda"] == lam, "ok_alpha"].mean()
    out["relative accuracy"] = pts["ra"].clip(lower=-1).mean()
    ph = np.array([prognostic_horizon(d, col) for _, d in P.groupby("engine")])
    life = P.groupby("engine").apply(lambda d: d["hours"].iloc[-1] + d["true_rul"].iloc[-1], include_groups=False)
    out["prognostic horizon (h, median)"] = float(np.median(ph))
    out["prognostic horizon (share of life)"] = float(np.median(ph / life.to_numpy()))
    out["NFR-05 within ±10 %"] = pts["nfr05"].mean()
    return out, ph


def run():
    flights, engines = dd.build(100)
    tr_ids = set(engines.loc[engines["split"] == "train", "engine"])
    train = flights[flights["engine"].isin(tr_ids)]
    test = flights[~flights["engine"].isin(tr_ids)]

    perr = {m: rb.part_errors(train, m) for m in rb.METHODS}
    choice = {p: min(rb.METHODS, key=lambda m: perr[m][p] if not np.isnan(perr[m][p]) else 1e9) for p in dd.PARTS}

    def trend_preds(fl):
        return pd.concat([rb.predict_engine(d, choice) for _, d in fl.groupby("engine")], ignore_index=True)

    F = feature_table(flights)
    Ftr = F[F["engine"].isin(tr_ids)].reset_index(drop=True)
    Fte = F[~F["engine"].isin(tr_ids)].reset_index(drop=True)
    # trend predictions line up with the feature rows (both start at flight MIN_FLIGHTS)
    Ftr["trend"] = trend_preds(train)["pred_rul"].to_numpy()
    Fte["trend"] = trend_preds(test)["pred_rul"].to_numpy()

    t_switch, rel = choose_switch(Ftr, out_of_fold_ml(Ftr))
    model = QuantileRUL().fit(Ftr).calibrate(Ftr)
    Fte = Fte.join(model.predict(Fte))
    Fte["ml"] = Fte["q50"]
    Fte["hybrid"] = hybrid(Fte["ml"], Fte["trend"], t_switch)
    return Fte, t_switch, rel


def report(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out, exist_ok=True)
    P, t_switch, rel = run()
    names = {"trend": "Trend baseline", "ml": "ML model", "hybrid": f"Hybrid (trend below {t_switch:.0f} h)"}
    res, phs = {}, {}
    for c in names:
        res[c], phs[c] = metrics(P, c)
    pct = lambda v: f"{v:.0%}"
    lo_late = (P["q10"] > P["true_rul"]).mean()
    end = P["true_rul"] <= 300
    late_ok = ((P.loc[end, "ml"] - P.loc[end, "true_rul"]).abs() <= 50).mean()
    fmt = {"RMSE (h)": "{:.0f}".format, "MAE (h)": "{:.0f}".format, "prognostic horizon (h, median)": "{:.0f}".format,
           "relative accuracy": "{:.2f}".format}

    # figure: alpha-lambda cone for the hybrid, and PH distribution
    fig, ax = plt.subplots(1, 2, figsize=(13, 5))
    lf = np.linspace(0, 1, 50)
    ax[0].fill_between(lf, (1 - lf) * (1 - ALPHA_LAMBDA), (1 - lf) * (1 + ALPHA_LAMBDA), color="#c6f6d5",
                       label="±20 % of true RUL (alpha-lambda)")
    ax[0].plot(lf, 1 - lf, "k--", lw=1, label="true RUL")
    for c, col in (("trend", "#d69e2e"), ("hybrid", "#2b6cb0")):
        for i, (_, d) in enumerate(P.groupby("engine")):
            life = d["hours"].iloc[-1] + d["true_rul"].iloc[-1]
            ax[0].plot(d["life_frac"], (d[c] / life).clip(upper=1.6), color=col, lw=0.4, alpha=0.35,
                       label=names[c] if i == 0 else None)
    ax[0].set_xlabel("share of life used")
    ax[0].set_ylabel("RUL as share of total life")
    ax[0].set_ylim(0, 1.6)
    ax[0].legend(fontsize=8)
    ax[0].set_title("Predictions of all 40 test engines, scaled to their life")
    ax[1].boxplot([phs[c] for c in names], tick_labels=[names[c].split(" (")[0] for c in names])
    ax[1].set_ylabel("prognostic horizon (h before failure)")
    ax[1].set_title("Prognostic horizon (alpha = 10 % of life)")
    ax[1].grid(alpha=0.3)
    for a in ax:
        a.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "evaluate_rul.png"), dpi=100)
    plt.close(fig)

    md = ["# M7 Remaining-Life Prediction – Evaluation", "",
          f"40 test engines never used for training, {len(P):,} predictions (one after every flight). "
          "Metrics after Saxena et al. (PHM 2008). See evaluate_rul.py for the definitions.", "",
          "| Metric | " + " | ".join(names.values()) + " |", "|---|" + "---|" * len(names)]
    for k in res["trend"]:
        md.append(f"| {k} | " + " | ".join(fmt.get(k, pct)(res[c][k]) for c in names) + " |")
    md += ["", f"The switch point T = {t_switch:.0f} h was chosen on the training engines, with ML predictions "
           "made out-of-fold (4 groups of engines), so the test engines played no part in it. Mean relative error on "
           "the training engines for each T: " +
           ", ".join(f"{'never' if t > 1e8 else f'{t:.0f} h'}: {v:.2f}" for t, v in rel.items()) + ".", "",
           "![Evaluation](evaluate_rul.png)", "",
           "**What this means**", ""]
    best = min(names, key=lambda c: res[c]["RMSE (h)"])
    md += [f"- Lowest RMSE: {names[best]} ({res[best]['RMSE (h)']:.0f} h, trend {res['trend']['RMSE (h)']:.0f} h).",
           f"- Prognostic horizon (median): trend {res['trend']['prognostic horizon (h, median)']:.0f} h, ML "
           f"{res['ml']['prognostic horizon (h, median)']:.0f} h, hybrid {res['hybrid']['prognostic horizon (h, median)']:.0f} h "
           "before failure. This is the warning time with predictions that can be trusted to within ±10 % of the "
           "engine's life, and the useful number for planning an engine change. All three are alike here "
           "(about 40 % of the engine's life): late in life every method gets close to the truth.",
           f"- Late predictions (more life promised than there is): trend {pct(res['trend']['late predictions'])}, "
           f"ML {pct(res['ml']['late predictions'])}, hybrid {pct(res['hybrid']['late predictions'])}. For safety, "
           f"maintenance should plan on the lower edge of the ML band: the 10 % quantile promised too much life in "
           f"only {pct(lo_late)} of predictions (median width of the margin it costs: "
           f"{np.median((P['ml'] - P['q10']) / P['ml']):.0%} of the predicted RUL).",
           f"- The hybrid gains little: switching to the trend in the last {t_switch:.0f} h helps at 90 % of life "
           f"(alpha-lambda {pct(res['ml']['alpha-lambda 90%'])} → {pct(res['hybrid']['alpha-lambda 90%'])}) and costs "
           "a little elsewhere. The ML model alone is the simpler choice and is the default in the integrated twin.",
           "- The trend method is better than ML at 75 % of life on alpha-lambda; ML wins clearly early in life, "
           "where the trend has almost nothing to extrapolate.",
           f"- NFR-05 (within ±10 % of true RUL): best {max(res[c]['NFR-05 within ±10 %'] for c in names):.0%}. "
           "**Not met**, and not close: even ±20 % (alpha-lambda) is reached by only 35-57 % of the predictions "
           "at 75 % and 90 % of life, because the remaining hours are small and a few tens of hours is already a large share. "
           "A realistic restatement would be an absolute bound late in life (e.g. within ±50 h in the last 300 h: "
           f"{pct(late_ok)} for the ML model here) plus the band coverage.", "",
           "**Limitations**", "",
           "- Simulated run-to-failure fleet with assumed wear shapes; real failure data would change all numbers.",
           "- 40 test engines: a few engines move each percentage by 2.5 points.",
           "- One end-of-life definition per part (a fixed health limit); real engines are removed on "
           "inspection findings and hours limits (TBO), not only on a health threshold."]
    with open(os.path.join(out, "evaluate_rul.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    report(ap.parse_args().out)


if __name__ == "__main__":
    main()
