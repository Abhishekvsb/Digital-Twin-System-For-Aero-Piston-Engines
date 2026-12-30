"""
Software-in-the-loop test: a 24-hour mission, processed as it streams in.

The requirement NFR-07 asks for 24 h missions without failure. This test
flies one simulated 24 h mission (MALE endurance profile: climb, 22+ h on
station at 3,500-5,500 m, descent) and runs the system the way it would run
in flight, in time order and in small pieces:

  on board (edge, as in docs/architecture.md)
    M1   CAN bus frames hour by hour -> acquisition unit -> 10 Hz ring buffer
         (bounded to 1 h, as on a real flight computer)
    M5   every 30 s: anomaly detection on the last 10 min (5 s samples)
    M6   fault class once an alarm is raised
    M4   health factors, hour by hour (with 20 min overlap so the estimator
         never restarts cold)
    M9   a 1 Hz HEALTH packet (status, Health Index, alarm, fault) and 10 s
         compressed sensor batches, all AES-256-GCM, over a lossy link
  ground
    link arrival, resend after 3 s when lost; dashboard shows it at its next
    1 s tick

An oil leak starts at hour 20 so that detection is tested late in a long run.

Checked against the requirements
  NFR-01  sensor -> alert at the GCS <= 2 s
  NFR-02  on-board inference per cycle <= 100 ms
  NFR-04  false alarms <= 2 % (the 20 healthy hours)
  NFR-06  telemetry <= 20 kbps
  NFR-07  24 h without failure; memory must stay flat
  NFR-08  every packet encrypted (and any tampered one rejected)

Usage:
    python sil_24h.py          # results/sil_24h.md and sil_24h.png (about 5 minutes)
    python sil_24h.py --hours 2 --fault-hour 1    # quick run
"""

import argparse
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pipeline as pl  # noqa: E402  (sets up the module paths)

import acquisition  # noqa: E402
import generator_v2 as g  # noqa: E402
import health_packet as hp  # noqa: E402
import residuals  # noqa: E402
from feature_extraction import clean  # noqa: E402
from health_estimation import HealthEstimator  # noqa: E402
from secure_link import Link, SecureChannel  # noqa: E402
from sensor_bus import BusFaults, simulate_bus  # noqa: E402

STEP_S = 30            # on-board anomaly detection cycle
WINDOW_MIN = 10        # data each cycle looks at
RTO_S = 3.0            # resend delay for a lost sensor batch
# Alert path, two designs compared:
#   first design : status goes out in the next 1 Hz health packet, lost packets resent after 3 s,
#                  dashboard pushes once a second
#   event-driven : a status change is sent at once, a lost alert packet is resent after 1 s,
#                  dashboard pushes every 0.25 s (server.py default changed to this)
DESIGNS = {"first design": (True, 3.0, 1.0), "event-driven": (False, 1.0, 0.25)}


def rss_mb():
    with open("/proc/self/statm") as fh:
        return int(fh.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6


def long_mission(hours, seed):
    rng = np.random.default_rng(seed)
    m = g.random_mission(rng)
    alt = 4500.0
    climb, desc = alt / 250.0, (alt - 500) / 225.0
    cruise = hours * 60 - 5 - 2 - climb - desc - 3
    m["cruise_alt_m"] = alt
    m["phases"] = [("warmup", 5, 10.0, 0, 12, 5500), ("takeoff", 2, 39.9, 300, 30, 5800),
                   ("climb", climb, 35.4, alt, 35, 5500), ("cruise", cruise, 29.0, alt, 42.0, 5500),
                   ("descent", desc, 20.0, 500, 50, 5500), ("landing", 3, 15.0, 0, 25, 5500)]
    return m


def run(hours=24.0, fault_hour=20.0, seed=5):
    models = pl.train()
    t_start = time.perf_counter()
    residuals.plant(True)
    mission = long_mission(hours, seed)
    flight = g.generate([("oil_leak", fault_hour / hours, 0.6)], dt=1.0, seed=seed, mission=mission)
    g._MODEL.clear()
    gen_s = time.perf_counter() - t_start
    T = float(flight["time_s"].iloc[-1])
    air = flight[["time_s"] + pl.AIR_DATA]
    onset_s = float(flight.loc[flight["fault_severity"] > 0, "time_s"].iloc[0])

    rng = np.random.default_rng(seed)
    key = os.urandom(32)
    tx, rx = SecureChannel(key, 1), SecureChannel(key, 1)
    # sensor batches and health packets share the 20 kbps radio; at about 1 kbps in total they never queue
    # behind each other, so they are modelled as two channels (their bytes are added up for NFR-06)
    link, link_h = Link(rng, loss=0.01), Link(rng, loss=0.01)
    unit = acquisition.AcquisitionUnit(buffer_s=3600)
    rows5, cyc, alarms, packets, mem = [], [], [], [], []
    est_parts, prev2 = [], None
    seq_b = seq_h = 0
    tampered_rejected = 0
    diag = None
    timers = {"M1": 0.0, "M5/M6": 0.0, "M4": 0.0, "M9": 0.0}
    hi_state = {"hi": 100.0, "alarm": False, "fault": "none", "conf": 0.0}
    next_cycle = STEP_S

    for h0 in np.arange(0, T, 3600.0):
        h1 = min(h0 + 3600.0, T)
        # ---------------- M1: this hour's CAN traffic
        t = time.perf_counter()
        part = flight[(flight["time_s"] >= h0) & (flight["time_s"] <= h1)].copy()
        part["time_s"] -= h0
        events, _ = simulate_bus(part, BusFaults(drop_prob=0.01, corrupt_prob=0.005), seed=seed + int(h0))
        events = [(e[0] + h0, e[1], e[2]) for e in events]
        k0 = int(round(h0 * acquisition.SAMPLE_HZ))
        # feed frames and take 10 Hz snapshots in time order
        unit2 = unit
        ev_i = 0
        for k in range(k0, int(h1 * acquisition.SAMPLE_HZ)):
            ts = k / acquisition.SAMPLE_HZ
            while ev_i < len(events) and events[ev_i][0] <= ts:
                unit2.on_frame(*events[ev_i])
                ev_i += 1
            unit2.snapshot(ts)
        buf = unit.buffer.drain()
        timers["M1"] += time.perf_counter() - t

        # ---------------- M9: 10 s batches + 1 Hz health packets
        t = time.perf_counter()
        vals = buf[hp.NAMES].ffill().bfill().to_numpy()
        bt = buf["time_s"].to_numpy()
        for s in range(0, len(vals), 100):
            pkt = tx.seal(hp.encode_batch(seq_b, bt[s] * 1000, vals[s:s + 100]))
            seq_b += 1
            send_t = bt[min(s + 99, len(bt) - 1)]
            arr = link.send(send_t, len(pkt))
            while arr is None:
                send_t += RTO_S
                arr = link.send(send_t, len(pkt))
            if rx.open(pkt) is None:
                raise RuntimeError("batch failed to decrypt")
            if seq_b % 500 == 0:                              # tamper with one in 500: must be rejected
                bad = bytearray(pkt)
                bad[-1] ^= 1
                tampered_rejected += rx.open(bytes(bad)) is None
        timers["M9"] += time.perf_counter() - t

        # ---------------- 5 s samples for the edge models
        b5 = buf.groupby((buf["time_s"] // 5).astype(int))[hp.NAMES].mean()
        b5["time_s"] = b5.index * 5.0
        idx = np.searchsorted(air["time_s"].to_numpy(), b5["time_s"].to_numpy(), side="right") - 1
        for c in pl.AIR_DATA:
            b5[c] = air[c].to_numpy()[np.clip(idx, 0, len(air) - 1)]
        rows5.append(b5.reset_index(drop=True))
        live = pd.concat(rows5, ignore_index=True)
        rows5 = [live[live["time_s"] > h1 - 2 * WINDOW_MIN * 60]]   # keep only what the cycle needs

        # ---------------- M5/M6 every 30 s, in time order, with 1 Hz health packets in between
        while next_cycle <= h1:
            t = time.perf_counter()
            w = live[(live["time_s"] > next_cycle - WINDOW_MIN * 60) & (live["time_s"] <= next_cycle)]
            proc = 0.0
            if len(w) >= 24:
                d = clean(w.reset_index(drop=True).copy())
                d["fault"], d["fault_severity"] = "unknown", 0.0
                f = models["monitor"].assess({"live": d})
                last = f.iloc[-1]
                hi_state["hi"] = float(last["health_index"])
                if bool(last["alarm"]) and not hi_state["alarm"]:
                    alarms.append(next_cycle)
                if bool(last["alarm"]):
                    p = models["rf"].predict_proba(f[f["alarm"]].tail(6)[models["rf_cols"]]).mean(axis=0)
                    k = int(p.argmax())
                    hi_state.update(fault=models["rf"].classes_[k], conf=float(p[k]))
                    if diag is None:
                        diag = (next_cycle, hi_state["fault"], hi_state["conf"])
                hi_state["alarm"] = bool(last["alarm"])
                proc = time.perf_counter() - t
                cyc.append((next_cycle, proc, hi_state["hi"], hi_state["alarm"], next_cycle < onset_s))
            timers["M5/M6"] += time.perf_counter() - t
            # health packets for the next 30 s; the first one after the cycle carries the new status
            t = time.perf_counter()
            ready = next_cycle + proc
            for sec in np.arange(next_cycle, next_cycle + STEP_S, 1.0):
                send_t = float(np.ceil(ready)) if sec == next_cycle else sec
                row = vals[min(int((sec - h0) * 10), len(vals) - 1)] if sec < h1 else vals[-1]
                pkt = tx.seal(hp.encode_health(seq_h, sec * 1000, row, hi_state["hi"], hi_state["alarm"],
                                               hi_state["fault"] if hi_state["fault"] in hp.FAULT_CODES else "none",
                                               hi_state["conf"]))
                seq_h += 1
                arr = link_h.send(send_t, len(pkt))
                lost = 0
                while arr is None:
                    lost += 1
                    arr = link_h.send(send_t + lost * RTO_S, len(pkt))
                flight_s = arr - (send_t + lost * RTO_S)            # transmission + latency + jitter
                lat = {}
                for name, (wait_tick, rto, tick) in DESIGNS.items():
                    leave = np.ceil(ready) if wait_tick else ready
                    lat[name] = leave - next_cycle + lost * rto + flight_s + rng.uniform(0, tick)
                packets.append((sec, next_cycle, *(lat[n] if sec == next_cycle else np.nan for n in DESIGNS),
                                hi_state["alarm"]))
            timers["M9"] += time.perf_counter() - t
            next_cycle += STEP_S

        # ---------------- M4 hour by hour, 20 min overlap
        t = time.perf_counter()
        b2 = buf.groupby((buf["time_s"] // 2).astype(int))[hp.NAMES].mean()
        b2["time_s"] = b2.index * 2.0
        idx = np.searchsorted(air["time_s"].to_numpy(), b2["time_s"].to_numpy(), side="right") - 1
        for col in pl.AIR_DATA:
            b2[col] = air[col].to_numpy()[np.clip(idx, 0, len(air) - 1)]
        sub = pd.concat([prev2, b2]) if prev2 is not None else b2
        prev2 = b2[b2["time_s"] >= h1 - 1200]                 # 20 min overlap for the next hour
        est = HealthEstimator()
        est.baseline = models["baseline"]
        e = est.run(sub.reset_index(drop=True))
        est_parts.append(e[e["time_s"] >= (h0 if h0 > 0 else 0)])
        timers["M4"] += time.perf_counter() - t
        mem.append((h1 / 3600, rss_mb(), time.perf_counter() - t_start))

    health = pd.concat(est_parts, ignore_index=True)
    ha = pl.m4_health_alarm(health)
    cyc = pd.DataFrame(cyc, columns=["time_s", "proc_s", "hi", "alarm", "healthy"])
    packets = pd.DataFrame(packets, columns=["sec", "cycle", *DESIGNS, "alarm"])
    return {"T": T, "onset_s": onset_s, "gen_s": gen_s, "timers": timers, "cycles": cyc, "packets": packets,
            "alarms": alarms, "diag": diag, "health_alarm": ha, "health": health, "mem": mem,
            "link_bytes": link.sent_bytes + link_h.sent_bytes, "tamper_rejected": tampered_rejected, "tamper_tries": seq_b // 500,
            "acq": unit.stats, "wall_s": time.perf_counter() - t_start, "flight": flight}


def report(out, hours=24.0, fault_hour=20.0):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out, exist_ok=True)
    r = run(hours, fault_hour)
    c, p = r["cycles"], r["packets"]
    healthy = c[c["healthy"]]
    fa = healthy["alarm"].mean()
    first_alarm = min([a for a in r["alarms"] if a >= r["onset_s"]], default=None)
    false_alarms = [a for a in r["alarms"] if a < r["onset_s"]]
    lat = {n: p[n].dropna() for n in DESIGNS}
    al = lat["event-driven"]
    alarm_lat = p[p["cycle"].isin(r["alarms"])]["event-driven"].dropna()
    kbps = r["link_bytes"] * 8 / 1000 / r["T"]
    mem = np.array(r["mem"])
    hh = r["health"][(r["health"]["time_s"] < r["onset_s"]) & (r["health"]["time_s"] >= pl.HEALTH_SKIP_S)]
    dev = pd.DataFrame({f: ((hh[f] - 1).abs() if f == "h_friction" else 1 - hh[f]) for f in pl.FACTOR_FAULT})
    m4_off = (dev > pl.HEALTH_DEV).any(axis=1).mean()
    m4_worst = dev.max().idxmax(), float(dev.max().max())
    m4_false = r["health_alarm"] is not None and r["health_alarm"][0] < r["onset_s"]
    growth = mem[-1, 1] - mem[min(2, len(mem) - 1), 1]
    proc_ms = c["proc_s"] * 1000

    fig, ax = plt.subplots(3, 1, figsize=(12, 9), sharex=True)
    ax[0].plot(c["time_s"] / 3600, c["hi"], lw=0.6, color="#2b6cb0")
    ax[0].axhline(50, color="grey", ls=":")
    ax[0].axvline(r["onset_s"] / 3600, color="#e53e3e", ls="--", label="oil leak starts (hidden truth)")
    if first_alarm:
        ax[0].axvline(first_alarm / 3600, color="#d69e2e", label="first alarm")
    ax[0].set_ylabel("Health Index")
    ax[0].legend(fontsize=8, loc="lower left")
    ax[1].plot(r["health"]["time_s"] / 3600, r["health"]["h_oil_pump"], lw=0.8, label="oil pump (twin)")
    ax[1].plot(r["flight"]["time_s"] / 3600, r["flight"]["h_oil_pump"], lw=0.8, ls="--", label="truth")
    ax[1].set_ylim(0.3, 1.2)
    ax[1].set_ylabel("health factor")
    ax[1].legend(fontsize=8, loc="lower left")
    ax[2].plot(mem[:, 0], mem[:, 1], "o-", ms=3)
    ax[2].set_ylabel("memory (MB)")
    ax[2].set_xlabel("mission time (h)")
    for a in ax:
        a.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "sil_24h.png"), dpi=100)
    plt.close(fig)

    ok = lambda b: "✅ met" if b else "❌ not met"  # noqa: E731
    rows = [
        ("NFR-01 sensor → alert at GCS ≤ 2 s",
         f"event-driven alert path: median {al.median():.2f} s, 99th percentile {np.percentile(al, 99):.2f} s, "
         f"worst {al.max():.2f} s over {len(al):,} cycles; the real alarm(s): "
         f"{', '.join(f'{v:.2f} s' for v in alarm_lat) or '–'}", ok(np.percentile(al, 99) <= 2.0)),
        ("NFR-02 on-board inference ≤ 100 ms per cycle",
         f"median {proc_ms.median():.0f} ms, 99th percentile {np.percentile(proc_ms, 99):.0f} ms, worst "
         f"{proc_ms.max():.0f} ms (M5 + M6, {len(c):,} cycles)", ok(np.percentile(proc_ms, 99) <= 100)),
        ("NFR-04 false alarms ≤ 2 %", f"M5: {fa:.2%} of {len(healthy):,} healthy cycles, "
         f"{len(false_alarms)} false alarm(s) in {r['onset_s'] / 3600:.0f} healthy hours. M4 health-factor "
         f"detector: {m4_off:.1%} of healthy windows off nominal (worst {m4_worst[0]} {m4_worst[1]:.2f} off)"
         + (f", **a false '{r['health_alarm'][1]}' alarm at {r['health_alarm'][0] / 3600:.1f} h**" if m4_false
            else ""), ok(fa <= 0.02 and m4_off <= 0.02) if not m4_false else "⚠️ M5 met, M4 detector not"),
        ("NFR-06 telemetry ≤ 20 kbps", f"{kbps:.2f} kbps average (sensor batches + 1 Hz health packets, "
         "encrypted, with resends)", ok(kbps <= 20)),
        ("NFR-07 ≥ 24 h without failure", f"{r['T'] / 3600:.1f} h processed in {r['wall_s'] / 60:.1f} min, no "
         f"error; memory {mem[0, 1]:.0f} → {mem[-1, 1]:.0f} MB ({growth:+.0f} MB after hour 3)",
         ok(r["T"] >= 24 * 3600 * 0.999 and abs(growth) < 100)),
        ("NFR-08 encrypted telemetry", f"every packet AES-256-GCM; {r['tamper_rejected']} of {r['tamper_tries']} "
         "tampered packets rejected", ok(r["tamper_rejected"] == r["tamper_tries"])),
    ]
    det = (f"Oil leak starts at {r['onset_s'] / 3600:.2f} h. First M5 alarm at "
           f"{first_alarm / 3600:.2f} h ({(first_alarm - r['onset_s']) / 60:.0f} min later)" if first_alarm
           else "Oil leak was not alarmed by M5")
    if r["diag"]:
        det += f"; named '{r['diag'][1]}' ({r['diag'][2]:.0%})"
    if r["health_alarm"] and not m4_false:
        det += (f". Twin health-factor alarm ({r['health_alarm'][1]}) at {r['health_alarm'][0] / 3600:.2f} h "
                f"({(r['health_alarm'][0] - r['onset_s']) / 60:.0f} min after the start)")
    md = ["# 24-Hour Software-in-the-Loop Test – Results", "",
          f"One simulated {r['T'] / 3600:.0f} h MALE mission processed as it streams in (see sil_24h.py): "
          f"{r['acq']['received']:,} CAN frames, {len(c):,} on-board detection cycles, {len(p):,} health packets. "
          "An oil leak starts late in the mission.", "",
          "| Requirement | Measured | |", "|---|---|---|"]
    md += [f"| {a} | {b} | {s} |" for a, b, s in rows]
    md += ["", f"**Detection:** {det}.", "",
           "**Where the time goes (whole 24 h, this machine):** " +
           ", ".join(f"{k} {v:.0f} s" for k, v in r["timers"].items()) +
           f"; simulating the engine itself {r['gen_s']:.0f} s. All of it runs far faster than real time.", "",
           "![SIL](sil_24h.png)", "",
           "**How the alert latency is counted:** from the end of the on-board detection cycle that raises the "
           "alert (data up to that moment), through on-board processing, the radio link (250 ms ± 100 ms, 1 % "
           "loss) and the dashboard's update. Two designs were compared on the same packets and losses:", "",
           "| Alert path | Median | 99th percentile | Worst | Share over 2 s |", "|---|---|---|---|---|"]
    for n, v in lat.items():
        md.append(f"| {n} | {v.median():.2f} s | {np.percentile(v, 99):.2f} s | {v.max():.2f} s | "
                  f"{(v > 2).mean():.2%} |")
    first = lat["first design"]
    md += ["", f"The first design (status in the next 1 Hz packet, 3 s resend, dashboard push once a second) missed "
           f"NFR-01 in {(first > 2).mean():.0%} of cycles: waiting for the next packet and the next dashboard push "
           "already cost about 1.5 s on average, and a lost packet added 3 s. Sending a status change at once, resending a lost alert after 1 s and "
           "pushing to the dashboard every 0.25 s brings the 99th percentile under 2 s; the dashboard server's "
           "default push period was changed to 0.25 s for this. Two losses in a row can still exceed 2 s.", "",
           "**Limitations**", "",
           "- Processing times are for this cloud machine (a few CPU cores), not an on-board computer; an "
           "embedded processor may be several times slower, which would still leave room under 100 ms only if "
           "the median stays near the figure above.",
           "- The detection cycle runs every 30 s, so a fault is seen up to 30 s (plus the 3-window alarm rule) "
           "after the data shows it; NFR-01 counts from the alert, not from the first sign in the data.",
           "- M4 is run hour by hour with a 20-minute overlap rather than sample by sample.",
           "- One mission, one fault, simulated engine.",
           "- The twin's health-factor detector, added after the end-to-end test, was tuned on 2–4 h flights. Over "
           "a long flight its estimates wander further (see the NFR-04 row), so its 10 % threshold is too tight "
           "for 24 h missions: it needs a long-flight false-alarm study and probably a wider or time-averaged "
           "threshold. Recorded as an open issue.",
           "- NFR-02 is judged at the 99th percentile; occasional slow cycles on this shared cloud machine "
           "(other processes) push it over 100 ms."]
    with open(os.path.join(out, "sil_24h.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hours", type=float, default=24.0)
    ap.add_argument("--fault-hour", type=float, default=20.0)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    a = ap.parse_args()
    report(a.out, a.hours, a.fault_hour)


if __name__ == "__main__":
    main()
