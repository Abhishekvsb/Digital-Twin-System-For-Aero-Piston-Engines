"""
RUL baseline: extend each part's wear trend to its failure limit (module M7).

After every flight the twin has a new health estimate for every part. The
simplest prognosis: fit a trend to each part's history, extend it until it
crosses the part's failure limit, and take the earliest crossing as the
engine's Remaining Useful Life (RUL). This is the baseline the ML model
(next step) has to beat.

Trend models compared (all fitted on the health estimates against flight hours):
  linear-all     straight line through the whole history
  linear-recent  straight line through the last RECENT_H flight hours
  quadratic      parabola through the whole history (bends for accelerating wear)
The model used for each part is the one with the smallest error on the
TRAINING engines; the test engines are only used for the final numbers.

If a part's trend does not point towards its limit (no wear yet, or noise),
its RUL is 'more than CAP_H' and it cannot be the engine's limiting part.

Scored on the 40 test engines of the run-to-failure dataset at 25 %, 50 %,
75 % and 90 % of each engine's life, against NFR-05 (RUL error <= 10 % of
the actual RUL).

Usage:
    python rul_baseline.py      # results/rul_baseline.md and rul_baseline.png
"""

import argparse
import os

import numpy as np
import pandas as pd

import degradation_dataset as dd

HERE = os.path.dirname(os.path.abspath(__file__))
RECENT_H = 300.0
CAP_H = 3000.0
MIN_FLIGHTS = 8
METHODS = ["linear-all", "linear-recent", "quadratic"]
CHECKPOINTS = [0.25, 0.50, 0.75, 0.90]


def crossing(x, y, limit, rising, method):
    """Hours from x[-1] until the fitted trend reaches limit (CAP_H if it does not)."""
    if method == "linear-recent":
        m = x >= x[-1] - RECENT_H
        if m.sum() >= 4:
            x, y = x[m], y[m]
    deg = 2 if method == "quadratic" else 1
    if len(x) <= deg + 1:
        return CAP_H
    c = np.polyfit(x - x[-1], y, deg)                  # centred at 'now'
    p = np.poly1d(c)
    now = p(0.0)
    if (rising and now >= limit) or (not rising and now <= limit):
        return 0.0
    roots = (p - limit).roots
    roots = roots[np.isreal(roots)].real
    roots = roots[roots > 0]
    return float(min(roots.min(), CAP_H)) if len(roots) else CAP_H


def predict_engine(d, methods_by_part):
    """RUL prediction after every flight (from MIN_FLIGHTS on). Returns DataFrame."""
    x_all = d["hours"].to_numpy()
    rows = []
    for k in range(MIN_FLIGHTS - 1, len(d)):
        x = x_all[:k + 1]
        part_rul = {}
        for part in dd.PARTS:
            y = d[f"{dd.FACTOR[part]}_est"].to_numpy()[:k + 1]
            part_rul[part] = crossing(x, y, dd.LIMIT[part], part in dd.RISING, methods_by_part[part])
        first = min(part_rul, key=part_rul.get)
        rows.append({"engine": d["engine"].iloc[0], "hours": x[-1], "life_frac": x[-1] / x_all[-1],
                     "true_rul": d["rul_hours"].iloc[k], "pred_rul": part_rul[first], "pred_part": first,
                     "true_part": d["failed_part"].iloc[0], **{f"rul_{p}": v for p, v in part_rul.items()}})
    return pd.DataFrame(rows)


def part_errors(flights, method):
    """Error of each part's own predicted time-to-limit, on engines where that part failed."""
    out = {}
    for part in dd.PARTS:
        errs = []
        for _, d in flights[flights["failed_part"] == part].groupby("engine"):
            pred = predict_engine(d, {p: method for p in dd.PARTS})
            pred = pred[pred["life_frac"] >= 0.25]
            errs.append(np.abs(pred[f"rul_{part}"] - pred["true_rul"]).mean())
        out[part] = float(np.mean(errs)) if errs else np.nan
    return out


def at_checkpoints(pred):
    rows = []
    for (e, d) in pred.groupby("engine"):
        for cp in CHECKPOINTS:
            r = d.iloc[(d["life_frac"] - cp).abs().argmin()]
            rows.append({**r.to_dict(), "checkpoint": cp})
    c = pd.DataFrame(rows)
    c["abs_err"] = (c["pred_rul"] - c["true_rul"]).abs()
    c["rel_err"] = c["abs_err"] / c["true_rul"].clip(lower=1.0)
    c["within_10pct"] = c["rel_err"] <= 0.10
    return c


def report(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out, exist_ok=True)
    flights, engines = dd.build(100)
    train_ids = engines.loc[engines["split"] == "train", "engine"]
    test_ids = engines.loc[engines["split"] == "test", "engine"]
    train = flights[flights["engine"].isin(train_ids)]
    test = flights[flights["engine"].isin(test_ids)]

    # choose the trend model per part on the training engines
    perr = {m: part_errors(train, m) for m in METHODS}
    choice = {p: min(METHODS, key=lambda m: perr[m][p] if not np.isnan(perr[m][p]) else 1e9) for p in dd.PARTS}

    pred = pd.concat([predict_engine(d, choice) for _, d in test.groupby("engine")], ignore_index=True)
    cps = at_checkpoints(pred)
    single = {m: at_checkpoints(pd.concat([predict_engine(d, {p: m for p in dd.PARTS})
                                           for _, d in test.groupby("engine")], ignore_index=True))
              for m in METHODS}

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    for e, d in list(pred.groupby("engine"))[:6]:
        axes[0].plot(d["hours"], d["pred_rul"].clip(upper=2000), lw=1, label=f"engine {e} ({d['true_part'].iloc[0]})")
        axes[0].plot(d["hours"], d["true_rul"], color="#2d3748", lw=0.7, ls="--")
    axes[0].set_xlabel("flight hours so far")
    axes[0].set_ylabel("RUL (h): predicted (colour) vs true (dashed)")
    axes[0].set_ylim(0, 2000)
    axes[0].legend(fontsize=7)
    for cp in CHECKPOINTS:
        c = cps[cps["checkpoint"] == cp]
        axes[1].scatter(c["true_rul"], c["pred_rul"].clip(upper=2500), s=12, label=f"{cp:.0%} of life")
    lim = 2000
    xs = np.linspace(0, lim, 10)
    axes[1].plot(xs, xs, color="k", lw=1)
    axes[1].fill_between(xs, 0.9 * xs, 1.1 * xs, color="#9ae6b4", alpha=0.5, label="±10 % (NFR-05)")
    axes[1].set_xlim(0, lim)
    axes[1].set_ylim(0, 2500)
    axes[1].set_xlabel("true RUL (h)")
    axes[1].set_ylabel("predicted RUL (h)")
    axes[1].legend(fontsize=7)
    for ax in axes:
        ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "rul_baseline.png"), dpi=100)
    plt.close(fig)

    md = ["# M7 RUL Baseline (trend extrapolation) – Results", "",
          f"Each part's health history is fitted with a trend and extended to its failure limit; the earliest "
          f"crossing is the engine's RUL. Trend model per part chosen on the {len(train_ids)} training engines, "
          f"scores on the {len(test_ids)} test engines.", "",
          "**Trend model chosen per part** (mean error of that part's time-to-limit on training engines where it "
          "failed, hours)", "", "| Part | " + " | ".join(METHODS) + " | Chosen |", "|---|" + "---|" * (len(METHODS) + 1)]
    for p in dd.PARTS:
        md.append(f"| {p} | " + " | ".join(f"{perr[m][p]:.0f}" for m in METHODS) + f" | {choice[p]} |")
    md += ["", "**Engine RUL on test engines** (chosen models)", "",
           "| Point in life | Mean error (h) | Median relative error | Within ±10 % (NFR-05) | Right part named |",
           "|---|---|---|---|---|"]
    for cp in CHECKPOINTS:
        c = cps[cps["checkpoint"] == cp]
        md.append(f"| {cp:.0%} | {c['abs_err'].mean():.0f} | {c['rel_err'].median():.0%} | "
                  f"{c['within_10pct'].mean():.0%} | {(c['pred_part'] == c['true_part']).mean():.0%} |")
    md += ["", "**Same, with one trend model for all parts** (share within ±10 %, all checkpoints together)", "",
           "| Model | Within ±10 % | Mean error (h) |", "|---|---|---|"]
    for m in METHODS:
        c = single[m]
        md.append(f"| {m} | {c['within_10pct'].mean():.0%} | {c['abs_err'].mean():.0f} |")
    md.append(f"| chosen per part | {cps['within_10pct'].mean():.0%} | {cps['abs_err'].mean():.0f} |")
    late = cps[cps["checkpoint"] >= 0.75]
    md += ["", "![RUL baseline](rul_baseline.png)", "",
           "**What this means**", "",
           f"- The error in hours shrinks as the wear trend becomes clear (mean {cps[cps['checkpoint'] == 0.25]['abs_err'].mean():.0f} h "
           f"at 25 % of life, {cps[cps['checkpoint'] == 0.9]['abs_err'].mean():.0f} h at 90 %). Measured against NFR-05 it is far "
           f"from enough: only {cps['within_10pct'].mean():.0%} of all predictions are within ±10 % of the true RUL "
           f"({late['within_10pct'].mean():.0%} at 75–90 % of life). Near the end the target is strict: 10 % of 100 h "
           "left is 10 h, about one flight.",
           "- Choosing the trend model per part gives the most predictions within ±10 %, but a slightly larger "
           "mean error than 'linear-recent' for all parts, probably because a parabola fitted on a short early history can bend the wrong way.",
           "- Bearings are the hardest case: nothing changes until a crack starts, so no trend can see the "
           "failure coming until the friction starts to rise.",
           "- Naming the part that will fail first is easier than predicting when: the right part is named in "
           "most cases from mid-life on.",
           "- The next step adds an ML model trained on the training engines' whole histories, with "
           "uncertainty bands, and must beat these numbers.", "",
           "**Limitations**", "",
           "- Run-to-failure data is simulated (see degradation_dataset.md); real wear may follow other shapes.",
           "- Future missions are assumed to be like past ones (RUL in flight hours at average wear).",
           f"- 'No trend towards the limit' is reported as more than {CAP_H:.0f} h; the operator sees 'no wear "
           "detected' rather than a number."]
    with open(os.path.join(out, "rul_baseline.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    report(ap.parse_args().out)


if __name__ == "__main__":
    main()
