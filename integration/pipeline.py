"""
End-to-end pipeline: one flight through every module.

    engine (simulated plant)
      -> M1  CAN bus frames, acquisition unit, 10 Hz ring buffer       (aircraft)
      -> M9  10 s compressed batches, AES-256-GCM, lossy radio link     (aircraft -> ground)
      -> M2  storage (SQLite), cleaning, resampling                     (ground)
      -> M4  Digital Twin: health factors (turbo, injector, cooling, friction, oil pump)
      -> M5  anomaly detection, Health Index, alarms
      -> M6  fault class + confidence for the alarmed windows
      -> M7  remaining useful life with an uncertainty band
      -> M8  mission success probability and recommended action

Until now every module was tested on its own, usually on the generator's
clean columns. Here each module gets only what the module before it
produced: the twin never sees the simulator's true health factors or fault
labels, only decoded CAN data that crossed the radio link.

The models are trained once, offline, on simulated data ("ground training")
and cached in integration/.cache (not in git). The flown engine differs from
the twin's model (plant mismatch, as in M4), so this is not the twin
predicting itself.

Usage:
    python pipeline.py                     # 4 demo flights -> results/pipeline.md, pipeline.png
    python pipeline.py --fault oil_leak    # one flight
"""

import argparse
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for d in ("m01_data_acquisition", "m02_data_pipeline", "m03_physics_model", "m04_digital_twin_core",
          "m05_health_monitoring", "m06_fault_diagnosis", "m07_prognostics_rul", "m08_mission_reliability",
          "m09_telemetry"):
    sys.path.insert(0, os.path.join(ROOT, d))

import acquisition  # noqa: E402
import dataset_v2  # noqa: E402
import decision  # noqa: E402
import degradation_dataset as dd  # noqa: E402
import generator_v2 as g  # noqa: E402
import health_packet as hp  # noqa: E402
import mission_reliability as mr  # noqa: E402
import residuals  # noqa: E402
from evaluate_v2 import TwinExpected, m6_labels, prepare  # noqa: E402
from feature_extraction import build_features, clean, feature_columns  # noqa: E402
from health_estimation import HealthEstimator  # noqa: E402
from phase_limits import PhaseAwareMonitor  # noqa: E402
from rul_ml import QuantileRUL, feature_table  # noqa: E402
from secure_link import SecureChannel  # noqa: E402
from sensor_bus import BusFaults, simulate_bus  # noqa: E402
from storage import FlightStore  # noqa: E402

CACHE = os.path.join(HERE, ".cache", "models.pkl")
N_TRAIN_FLIGHTS = 80
BATCH_S = 10                   # telemetry batch length
LINK_LOSS = 0.01               # radio packets lost (and sent again, see M9)
# from the autopilot, not the engine telemetry batch (the autopilot commands the throttle)
AIR_DATA = ["phase", "throttle", "altitude_m", "oat_c", "ias_ms"]
CLASSIFY_WINDOWS = 6           # alarmed windows (3 min) averaged for the fault class
HISTORY_ENGINE = 70            # M7 test engine whose history stands in for this engine's past
HISTORY_AT = 0.6               # ... cut at 60 % of its life
# Second detector: the twin's own health factors. Off-nominal by more than HEALTH_DEV for HEALTH_WINDOWS
# windows in a row, after the warm-up (the cooling estimate starts far off while the engine is cold).
HEALTH_DEV = 0.10
HEALTH_WINDOWS = 3
HEALTH_SKIP_S = 1200
HEALTH_CONFIDENCE = 0.8          # confidence given to a fault named from a health factor (assumption)
FACTOR_FAULT = {"h_turbo": "turbo_degradation", "h_injector": "injector_clog", "h_cooling": "cooling_fault",
                "h_oil_pump": "oil_leak", "h_friction": "bearing_wear"}
FAULT_TO_M8 = {"spark_plug": "spark_plug", "turbo_degradation": "turbo_degradation",
               "injector_clog": "injector_clog", "cooling_fault": "cooling_fault", "oil_leak": "oil_leak",
               "bearing_wear": "bearing_wear"}


# ------------------------------------------------------------------ ground training
def train(verbose=True):
    """Train M4 baseline, M5, M6 and M7 once; cache the result."""
    if os.path.exists(CACHE):
        with open(CACHE, "rb") as fh:
            return pickle.load(fh)
    t0 = time.perf_counter()
    residuals.plant(True)
    flights, _ = dataset_v2.build(N_TRAIN_FLIGHTS, seed0=20_000, dt=5.0)
    healthy_raw = [f for f in flights if (f["fault"] == "none").all() and (f["sensor_fault"] == "none").all()]
    train_cl = prepare(flights)
    healthy_cl = {k: v for k, v in train_cl.items() if (v["fault"] == "none").all()}
    expected = TwinExpected(healthy_raw)
    monitor = PhaseAwareMonitor().fit(healthy_cl, expected=expected)
    f_tr = m6_labels(build_features(train_cl, expected))
    f_tr = f_tr[f_tr["kind"] != "mixed"]
    cols = feature_columns(f_tr)
    from sklearn.ensemble import RandomForestClassifier
    rf = RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight="balanced", n_jobs=-1,
                                random_state=0).fit(f_tr[cols], f_tr["fault"])
    est = HealthEstimator().learn_baseline([g.generate("none", dt=2.0, seed=s) for s in (31, 32, 33)])
    g._MODEL.clear()
    fl, engines = dd.build(100)
    tr_ids = set(engines.loc[engines["split"] == "train", "engine"])
    F = feature_table(fl[fl["engine"].isin(tr_ids)])
    rul = QuantileRUL().fit(F).calibrate(F)
    history = fl[fl["engine"] == HISTORY_ENGINE]
    history = history[history["hours"] <= HISTORY_AT * history["hours"].max()].copy()
    models = {"monitor": monitor, "rf": rf, "rf_cols": cols, "baseline": est.baseline, "rul": rul,
              "history": history, "train_s": time.perf_counter() - t0}
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, "wb") as fh:
        pickle.dump(models, fh)
    if verbose:
        print(f"trained in {models['train_s']:.0f} s")
    return models


# ------------------------------------------------------------------ aircraft side
def fly(fault, seed, onset=0.35, severity=0.8):
    """The real engine (differs from the twin's model). Returns 1 Hz plant data incl. hidden truth."""
    residuals.plant(True)
    df = g.generate(fault, onset=onset, severity=severity, dt=1.0, seed=seed)
    g._MODEL.clear()
    return df


def m1_acquire(flight, seed):
    faults = BusFaults(drop_prob=0.01, corrupt_prob=0.005)
    events, log = simulate_bus(flight, faults, seed=seed)
    unit = acquisition.AcquisitionUnit(buffer_s=flight["time_s"].iloc[-1] + 10)
    acquisition.run(events, unit, flight["time_s"].iloc[-1])
    return unit.buffer.latest(), unit.stats, log


def m9_downlink(buf, seed):
    """10 s batches -> encrypt -> radio (1 % loss, lost packets sent again) -> decrypt -> decode."""
    rng = np.random.default_rng(seed)
    key = os.urandom(32)
    tx, rx = SecureChannel(key, 1), SecureChannel(key, 1)
    vals = buf[hp.NAMES].ffill().bfill().to_numpy()
    t = buf["time_s"].to_numpy()
    n = int(BATCH_S * acquisition.SAMPLE_HZ)
    out, sent_bytes, resent = [], 0, 0
    for seq, start in enumerate(range(0, len(vals), n)):
        pkt = tx.seal(hp.encode_batch(seq, t[start] * 1000, vals[start:start + n]))
        while rng.random() < LINK_LOSS:          # lost on the radio: sent again (M9's retransmission)
            sent_bytes += len(pkt)
            resent += 1
        sent_bytes += len(pkt)
        b = hp.decode_batch(rx.open(pkt))
        k = len(b["samples"])
        out.append(pd.DataFrame(b["samples"], columns=hp.NAMES).assign(time_s=t[start:start + k]))
    gcs = pd.concat(out, ignore_index=True)
    stats = {"packets": seq + 1, "resent": resent, "bytes": sent_bytes,
             "kbps": sent_bytes * 8 / 1000 / (t[-1] - t[0]), "rejected": sum(rx.rejected.values())}
    return gcs, stats


# ------------------------------------------------------------------ ground side
def m2_store_and_prepare(gcs, flight):
    """Join the autopilot's air data, store, clean, resample to the rates the models were built for."""
    air = flight[["time_s"] + AIR_DATA]
    df = gcs.copy()
    idx = np.searchsorted(air["time_s"].to_numpy(), df["time_s"].to_numpy(), side="right") - 1
    for c in AIR_DATA:
        df[c] = air[c].to_numpy()[np.clip(idx, 0, len(air) - 1)]
    store = FlightStore()
    fid = store.create_flight("demo")
    store.append(fid, df.drop(columns=["phase"]))

    def resample(dt):
        b = (df["time_s"] // dt).astype(int)
        num = df.drop(columns=["phase"]).groupby(b).mean()
        num["time_s"] = num.index * dt
        num["phase"] = df.groupby(b)["phase"].last().to_numpy()
        num = num.reset_index(drop=True)
        num["throttle"] = num["throttle"].clip(0, 1)
        return num

    d5, d2 = resample(5.0), resample(2.0)
    d5c = clean(d5.copy())
    d5c["fault"], d5c["fault_severity"] = "unknown", 0.0      # the ground does not know the truth
    return d5c, d2, store


def m4_health(d2, baseline):
    est = HealthEstimator()
    est.baseline = baseline
    return est.run(d2)


def m5_m6(d5, models):
    feats = models["monitor"].assess({"flight": d5})
    alarm_t = feats.loc[feats["alarm"], "end_s"]
    out = {"feats": feats, "alarm_s": float(alarm_t.iloc[0]) if len(alarm_t) else None,
           "fault": "none", "confidence": 0.0, "top": None}
    if out["alarm_s"] is not None:
        w = feats[feats["alarm"]].head(CLASSIFY_WINDOWS)
        p = models["rf"].predict_proba(w[models["rf_cols"]]).mean(axis=0)
        k = int(p.argmax())
        out.update(fault=models["rf"].classes_[k], confidence=float(p[k]), top=w["top_contributor"].iloc[-1],
                   classified_s=float(w["end_s"].iloc[-1]))
    return out


def m4_health_alarm(health):
    """First time a health factor is off-nominal for HEALTH_WINDOWS windows. Returns (time_s, fault) or None."""
    h = health[health["time_s"] >= HEALTH_SKIP_S]
    for i in range(HEALTH_WINDOWS - 1, len(h)):
        w = h.iloc[i - HEALTH_WINDOWS + 1:i + 1]
        dev = {f: (w[f] - 1.0).abs().min() if f == "h_friction" else (1.0 - w[f]).min() for f in FACTOR_FAULT}
        f = max(dev, key=dev.get)
        if dev[f] > HEALTH_DEV:
            return float(h["time_s"].iloc[i]), FACTOR_FAULT[f]
    return None


def m7_rul(health, models):
    """This engine's past (stand-in history) + today's twin estimates -> RUL band."""
    hist = models["history"].copy()
    last = hist.iloc[[-1]].copy()
    cruise = health[health["phase"] == "cruise"]
    now = (cruise if len(cruise) else health).tail(10)
    for part, col in dd.FACTOR.items():
        src = "h_friction" if col == "h_bearing" else col
        if src in now:
            last[f"{col}_est"] = now[src].mean()
    last["hours"] = hist["hours"].iloc[-1] + 1.0
    hist = pd.concat([hist, last], ignore_index=True)
    F = feature_table(hist)
    band = models["rul"].predict(F.tail(1)).iloc[0]
    return {"q10": band["q10"], "q50": band["q50"], "q90": band["q90"]}


def m8_decide(det, health, rul, t_s):
    hours_on_station = max(t_s / 3600 - 2.4, 0.5)
    remaining = decision.isr_from(hours_done=min(hours_on_station, 14.0))
    faults = []
    if det["fault"] in FAULT_TO_M8:
        sev = {"cooling_fault": 1 - health["h_cooling"], "turbo_degradation": 1 - health["h_turbo"]}.get(
            det["fault"], 0.6)
        faults.append(mr.Fault(FAULT_TO_M8[det["fault"]], det["confidence"], float(np.clip(sev, 0.05, 1))))
    state = mr.EngineState(rul["q10"], rul["q50"], rul["q90"], faults=faults)
    hl = decision.Health(h_turbo=float(min(health["h_turbo"], 1.0)), h_injector=float(min(health["h_injector"], 1)),
                         h_cooling=float(min(health["h_cooling"], 1.0)))
    rows, best = decision.evaluate(state, hl, remaining, 2.0, decision.EngineCheck())
    return {"best": best, "why": decision.why(rows, best), "rows": rows}


def run_flight(fault, models, seed=7, onset=0.35, severity=0.8):
    timing = {}
    t = time.perf_counter()
    flight = fly(fault, seed, onset, severity)
    timing["plant (simulated engine)"] = time.perf_counter() - t
    t = time.perf_counter()
    buf, acq_stats, bus_log = m1_acquire(flight, seed)
    timing["M1 acquisition"] = time.perf_counter() - t
    t = time.perf_counter()
    gcs, link = m9_downlink(buf, seed)
    timing["M9 telemetry + encryption"] = time.perf_counter() - t
    t = time.perf_counter()
    d5, d2, store = m2_store_and_prepare(gcs, flight)
    timing["M2 storage + cleaning"] = time.perf_counter() - t
    t = time.perf_counter()
    health = m4_health(d2, models["baseline"])
    timing["M4 digital twin (health factors)"] = time.perf_counter() - t
    t = time.perf_counter()
    det = m5_m6(d5, models)
    timing["M5 + M6 detection and diagnosis"] = time.perf_counter() - t
    ha = m4_health_alarm(health)
    det["health_alarm_s"] = ha[0] if ha else None
    det["source"] = "M5/M6"
    if ha and (det.get("classified_s") is None or ha[0] < det["classified_s"]):
        if det["alarm_s"] is None or det["fault"] in ("none", ha[1]):
            det.update(fault=ha[1], confidence=HEALTH_CONFIDENCE)
        det.update(classified_s=ha[0], source="M4 health factor")
    t_dec = det.get("classified_s") or float(flight["time_s"].iloc[-1])
    h_now = health[health["time_s"] <= t_dec].tail(5).mean(numeric_only=True)
    t = time.perf_counter()
    rul = m7_rul(health[health["time_s"] <= t_dec], models)
    timing["M7 remaining life"] = time.perf_counter() - t
    t = time.perf_counter()
    dec = m8_decide(det, h_now, rul, t_dec)
    timing["M8 decision"] = time.perf_counter() - t
    true_onset = flight.loc[flight["fault_severity"] > 0, "time_s"]
    return {"fault": fault, "flight_h": flight["time_s"].iloc[-1] / 3600, "onset_s": float(true_onset.iloc[0])
            if len(true_onset) else None, "acq": acq_stats, "bus": bus_log, "link": link, "det": det,
            "health": health, "h_now": h_now, "rul": rul, "dec": dec, "timing": timing, "t_dec": t_dec,
            "truth": flight, "samples": len(gcs)}


# ------------------------------------------------------------------ report
DEMO = ["none", "cooling_fault", "oil_leak", "turbo_degradation"]


def report(out, faults=DEMO):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out, exist_ok=True)
    models = train()
    res = [run_flight(f, models, seed=40 + i) for i, f in enumerate(faults)]

    fig, axes = plt.subplots(len(res), 2, figsize=(13, 2.8 * len(res)), squeeze=False)
    for (a1, a2), r in zip(axes, res):
        f = r["det"]["feats"]
        a1.plot(f["end_s"] / 3600, f["health_index"], color="#2b6cb0", lw=1)
        a1.axhline(50, color="grey", ls=":", lw=1)
        if r["onset_s"] is not None:
            a1.axvline(r["onset_s"] / 3600, color="#e53e3e", lw=1, ls="--", label="fault starts (hidden truth)")
        if r["det"]["alarm_s"] is not None:
            a1.axvline(r["det"]["alarm_s"] / 3600, color="#d69e2e", lw=1.5, label="M5 alarm")
        if r["det"]["health_alarm_s"] is not None:
            a1.axvline(r["det"]["health_alarm_s"] / 3600, color="#805ad5", lw=1.5, label="M4 health-factor alarm")
        a1.set_ylim(0, 105)
        a1.set_ylabel("Health Index")
        a1.set_title(f"{r['fault']}: detected '{r['det']['fault']}', advice: {r['dec']['best']}", fontsize=9)
        a1.legend(fontsize=7, loc="lower left")
        h, tr = r["health"], r["truth"]
        for col, c in (("h_turbo", "#805ad5"), ("h_cooling", "#dd6b20"), ("h_oil_pump", "#319795")):
            a2.plot(h["time_s"] / 3600, h[col], color=c, lw=1, label=f"{col} (twin)")
            a2.plot(tr["time_s"] / 3600, tr[col], color=c, lw=0.8, ls="--")
        a2.set_ylim(0.2, 1.2)
        a2.set_ylabel("health factor")
        a2.legend(fontsize=7, loc="lower left", ncol=3)
        a2.set_title("twin estimates (solid) vs hidden truth (dashed)", fontsize=9)
    for a in axes[-1]:
        a.set_xlabel("flight time (h)")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "pipeline.png"), dpi=100)
    plt.close(fig)

    md = ["# End-to-End Pipeline – Results", "",
          "Each flight goes through every module in order; every module gets only what the one before it produced "
          "(see pipeline.py). The flown engine differs from the twin's model. Models trained once on "
          f"{N_TRAIN_FLIGHTS} separate simulated flights (took {models['train_s']:.0f} s, cached).", "",
          "| Flight (hidden truth) | Fault starts | M5 alarm | M4 health-factor alarm | Fault named (confidence, by) | "
          "Twin health factors at the decision | RUL band (h) | Advice |", "|---|---|---|---|---|---|---|---|"]
    for r in res:
        d, h = r["det"], r["h_now"]
        onset = f"{r['onset_s'] / 60:.0f} min" if r["onset_s"] is not None else "–"
        alarm = f"{d['alarm_s'] / 60:.0f} min" if d["alarm_s"] is not None else "none"
        halarm = f"{d['health_alarm_s'] / 60:.0f} min" if d["health_alarm_s"] is not None else "none"
        named = f"{d['fault']} ({d['confidence']:.0%}, {d['source']})" if d.get("classified_s") else "–"
        hf = f"turbo {h['h_turbo']:.2f}, cooling {h['h_cooling']:.2f}, oil pump {h['h_oil_pump']:.2f}"
        md.append(f"| {r['fault']} ({r['flight_h']:.1f} h) | {onset} | {alarm} | {halarm} | {named} | {hf} | "
                  f"{r['rul']['q10']:.0f} – {r['rul']['q90']:.0f} | **{r['dec']['best']}** |")
    md += ["", "Why the advice:", ""]
    md += [f"- **{r['fault']}:** {r['dec']['why']}." for r in res]
    r0 = res[0]
    md += ["", "**Data path, first flight**", "",
           f"- M1: {r0['bus'].sent:,} CAN frames, {r0['bus'].dropped:,} lost and {r0['bus'].corrupted:,} damaged on "
           f"the bus (simulated); {r0['acq']['accepted']:,} accepted, {r0['acq']['rejected']:,} rejected by checksum; "
           f"{r0['samples']:,} samples at 10 Hz.",
           f"- M9: {r0['link']['packets']:,} encrypted 10 s batches, {r0['link']['resent']} sent again after loss, "
           f"{r0['link']['kbps']:.2f} kbps on average (budget 20 kbps, NFR-06), "
           f"{r0['link']['rejected']} rejected by the decryption check.",
           "- M2 → M4 → M5/M6 → M7 → M8 as in the table.", "",
           "**Processing time per stage (whole flight, this machine)**", "",
           "| Stage | " + " | ".join(r["fault"] for r in res) + " |", "|---|" + "---|" * len(res)]
    for k in res[0]["timing"]:
        md.append(f"| {k} | " + " | ".join(f"{r['timing'][k]:.1f} s" for r in res) + " |")
    md += ["", "Every stage runs much faster than the flight itself (hours of flight in seconds), so the "
           "ground side keeps up in real time. Latency per sample is measured in the 24 h software-in-the-loop "
           "test (next).", "",
           "![Pipeline](pipeline.png)", "",
           "**What this shows**", "",
           "- The modules work together on their own outputs: decoded CAN data that crossed an encrypted, lossy "
           "link is enough for the twin to find, name and act on the faults.",
           "- **Found by running it end to end:** a slowly failing radiator is hidden from M5 for a long time, "
           "because the coolant thermostat opens further and keeps the temperatures normal until it is fully "
           "open. The twin's health-factor estimate (M4) sees the radiator lose capacity much earlier. The "
           "pipeline therefore uses both detectors: an M5 alarm (named by the M6 classifier after 3 minutes) or "
           f"a health factor more than {HEALTH_DEV:.0%} off nominal for {HEALTH_WINDOWS} minutes, whichever "
           "comes first.",
           "- The decision is made at that moment, with the health factors, the fault and the RUL band together.", "",
           "**Limitations**", "",
           f"- This engine's past is a stand-in: the history of M7 test engine {HISTORY_ENGINE} up to "
           f"{HISTORY_AT:.0%} of its life, with today's twin estimates added as the latest flight.",
           "- Air data (phase, throttle command, altitude, outside temperature, airspeed) is taken from the autopilot as it is; in "
           "the aircraft it would come over its own link.",
           f"- A fault named from a health factor gets a fixed confidence of {HEALTH_CONFIDENCE:.0%} (an "
           "assumption); the health-factor alarm was tuned on these demo flights only and needs a false-alarm "
           "study on many healthy flights.",
           "- Batch processing of a recorded flight; the live, sample-by-sample version is the dashboard and the "
           "24 h test."]
    with open(os.path.join(out, "pipeline.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fault", nargs="*", default=DEMO)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    a = ap.parse_args()
    report(a.out, a.fault)


if __name__ == "__main__":
    main()
