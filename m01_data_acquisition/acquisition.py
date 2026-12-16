"""
On-board data acquisition: CAN reader, timestamping and ring buffer (module M1).

The reader takes raw CAN frames, checks them, and turns them into
timestamped engine samples that the rest of the system can use:

  1. Validate   : known ID, length, checksum, frame version.
                  Bad frames are rejected and counted, never passed on.
  2. Continuity : the 4-bit rolling counter shows how many frames were lost
                  between two good frames.
  3. Timestamp  : every value keeps the time it was received.
  4. Staleness  : if a frame has not arrived for STALE_PERIODS periods, its
                  signals are flagged as stale (sensor box silent / failed).
  5. Sampling   : a fixed-rate scheduler (10 Hz) takes a snapshot of the
                  latest value of every signal, with its age and a valid flag.
  6. Buffering  : snapshots go into a fixed-size ring buffer, so data is
                  kept on board while the telemetry link is down (FR-02).
                  When the buffer is full the oldest samples are overwritten.

Usage:
    python acquisition.py              # demo on a synthetic flight, writes results/
"""

import argparse
import os
import sys
import time

import numpy as np
import pandas as pd

from can_frames import ALL_SIGNALS, BY_ID, FRAMES, FrameError, decode
from sensor_bus import BusFaults, simulate_bus

HERE = os.path.dirname(os.path.abspath(__file__))
STALE_PERIODS = 5            # frame missing for 5 periods -> stale
SAMPLE_HZ = 10


class RingBuffer:
    """Fixed-size buffer of snapshots (one row per sample)."""

    def __init__(self, capacity, columns):
        self.columns = list(columns)
        self.data = np.full((capacity, len(self.columns)), np.nan)
        self.capacity, self.head, self.count, self.overwritten = capacity, 0, 0, 0

    def push(self, row):
        if self.count == self.capacity:
            self.overwritten += 1
        self.data[self.head] = row
        self.head = (self.head + 1) % self.capacity
        self.count = min(self.count + 1, self.capacity)

    def latest(self, n=None):
        n = self.count if n is None else min(n, self.count)
        idx = (self.head - n + np.arange(n)) % self.capacity
        return pd.DataFrame(self.data[idx], columns=self.columns)

    def drain(self):
        """Return everything buffered (oldest first) and empty the buffer."""
        out = self.latest()
        self.head = self.count = 0
        return out


class AcquisitionUnit:
    def __init__(self, buffer_s=3600):
        self.values = {s: np.nan for s in ALL_SIGNALS}
        self.stamp = {s: -np.inf for s in ALL_SIGNALS}
        self.last_rx = {i: None for i in BY_ID}
        self.last_ctr = {i: None for i in BY_ID}
        self.stats = {"received": 0, "accepted": 0, "rejected": 0,
                      "lost_by_counter": 0, "stale_events": 0}
        self.reject_reasons = {}
        self._stale = {i: False for i in BY_ID}
        cols = ["time_s"] + ALL_SIGNALS + [f"{s}_age_s" for s in ALL_SIGNALS] + ["all_valid"]
        self.buffer = RingBuffer(int(buffer_s * SAMPLE_HZ), cols)

    def on_frame(self, t, can_id, data):
        self.stats["received"] += 1
        try:
            values, ctr = decode(can_id, data)
        except FrameError as e:
            self.stats["rejected"] += 1
            reason = str(e).split(": ", 1)[-1].split(" ")[0]
            self.reject_reasons[reason] = self.reject_reasons.get(reason, 0) + 1
            return False
        prev = self.last_ctr[can_id]
        if prev is not None:
            self.stats["lost_by_counter"] += (ctr - prev - 1) % 16
        self.last_ctr[can_id] = ctr
        self.last_rx[can_id] = t
        for k, v in values.items():
            self.values[k], self.stamp[k] = v, t
        self.stats["accepted"] += 1
        return True

    def snapshot(self, t):
        """Sample every signal at time t and push it into the ring buffer."""
        valid = True
        for cid, fd in BY_ID.items():
            last = self.last_rx[cid]
            stale = last is None or t - last > STALE_PERIODS / fd.rate_hz
            if stale and not self._stale[cid] and last is not None:
                self.stats["stale_events"] += 1
            self._stale[cid] = stale
            valid &= not stale
        ages = [t - self.stamp[s] for s in ALL_SIGNALS]
        row = [t] + [self.values[s] for s in ALL_SIGNALS] + ages + [float(valid)]
        self.buffer.push(row)

    def stale_ids(self):
        return [BY_ID[i].name for i, s in self._stale.items() if s]


def run(events, unit, end_s):
    """Feed frames in time order and take 10 Hz snapshots."""
    t_next, k = 0.0, 0
    start = time.perf_counter()
    for t, cid, data in events:
        while t_next <= t and t_next <= end_s:
            unit.snapshot(t_next)
            k += 1
            t_next = k / SAMPLE_HZ
        unit.on_frame(t, cid, data)
    while t_next <= end_s:
        unit.snapshot(t_next)
        k += 1
        t_next = k / SAMPLE_HZ
    return time.perf_counter() - start


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--flight", default=os.path.join(HERE, "..", "data", "synthetic", "flight_none.csv"))
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()

    flight = pd.read_csv(args.flight)
    end_s = args.minutes * 60
    faults = BusFaults(drop_prob=0.01, corrupt_prob=0.005,
                       silent_id=0x130, silent_from_s=600, silent_to_s=630)
    events, log = simulate_bus(flight, faults, seed=7, duration_s=end_s)

    unit = AcquisitionUnit(buffer_s=end_s)
    cpu_s = run(events, unit, end_s)
    st = unit.stats
    buf = unit.buffer.latest()

    # Accuracy: compare buffered values with the source flight at the same times
    errs = {}
    ok = buf[buf["all_valid"] == 1]
    for s in ALL_SIGNALS:
        # source value at the moment the frame was received
        rx_t = ok["time_s"] - ok[f"{s}_age_s"]
        ref = np.interp(rx_t, flight["time_s"], flight[s])
        e = np.abs(ok[s].to_numpy() - ref)
        errs[s] = (np.percentile(e, 99.9), e.max())

    # Stale-detection check on the silent sensor box
    oil = buf[(buf["time_s"] >= 595) & (buf["time_s"] <= 640)]
    flagged = oil.loc[oil["all_valid"] == 0, "time_s"]

    lost_true = log.dropped + log.silenced
    rows = [
        ("Frames sent on the bus", f"{log.sent + log.dropped + log.silenced:,}"),
        ("Frames lost (injected)", f"{log.dropped:,} random + {log.silenced} while OIL_VIB was silent"),
        ("Gaps seen by the rolling counter (lost + rejected frames)", f"{st['lost_by_counter']:,}"),
        ("Frames corrupted (injected)", f"{log.corrupted}"),
        ("Frames rejected by the reader", f"{st['rejected']} ({', '.join(f'{k}: {v}' for k, v in unit.reject_reasons.items())})"),
        ("Corrupted frames that got through", f"{log.corrupted - st['rejected']}"),
        ("Silent sensor box (OIL_VIB, 600–630 s) flagged stale",
         f"{flagged.min():.1f} s to {flagged.max():.1f} s" if len(flagged) else "not flagged"),
        ("Samples in ring buffer (10 Hz)", f"{unit.buffer.count:,}"),
        ("Processing time", f"{cpu_s:.2f} s for {args.minutes:.0f} min of data "
                            f"({cpu_s / st['received'] * 1e6:.1f} µs per frame)"),
    ]

    os.makedirs(args.out, exist_ok=True)
    md = ["# M1 Data Acquisition – Results", "",
          f"Simulated CAN bus replaying the first {args.minutes:.0f} minutes of `{os.path.basename(args.flight)}` "
          "with 1 % random frame loss, 0.5 % corrupted frames, and the OIL_VIB sensor box silent for 30 s.", "",
          "| Check | Result |", "|---|---|"]
    md += [f"| {a} | {b} |" for a, b in rows]
    md += ["", "**Difference between the buffered value and the value the ECU sent** "
               "(this is the rounding error of each 16-bit signal, at most half of its scale step):", "",
           "| Signal | 99.9th percentile error | Max error |", "|---|---|---|"]
    md += [f"| {s} | {a:.4g} | {b:.4g} |" for s, (a, b) in errs.items()]
    md += ["", "**Notes**", "",
           f"- The rolling counter saw {st['lost_by_counter']:,} missing frames. That is the {log.dropped:,} random losses "
           f"plus the {st['rejected']} rejected frames, plus only {log.silenced % 16} of the {log.silenced} frames from the "
           "30 s silence: a 4-bit counter wraps every 16 frames, so it cannot measure a long gap. "
           "Long gaps are caught by the staleness check (time since the last frame) instead.",
           "- Corrupted frames are caught by the checksum byte. With one damaged byte the checksum always changes; "
           "with two damaged bytes there is about a 1 in 256 chance that the damage cancels out, "
           "which is what happened to the one frame that got through here. "
           "A real CAN controller also has a 15-bit hardware CRC on top of this.",
           "- This runs on simulated frames on a PC. Timing on the real edge computer and a real CAN interface "
           "(e.g. SocketCAN on Linux) still has to be measured."]
    path = os.path.join(args.out, "results.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    for a, b in rows:
        print(f"{a:55s} {b}")
    print(f"-> {path}")


if __name__ == "__main__":
    sys.exit(main())
