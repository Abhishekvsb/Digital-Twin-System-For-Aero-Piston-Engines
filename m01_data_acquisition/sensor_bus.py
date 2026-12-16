"""
Simulated engine CAN bus (module M1).

Stands in for the real ECU until hardware is available. It replays a
flight from data/synthetic/ as a stream of CAN frames at the rates in
can_frames.FRAMES, and can inject the problems a real bus has:

  * lost frames         (gateway overload, bus-off recovery)
  * corrupted payloads  (data damaged before it reached the bus)
  * a silent node       (one sensor box stops sending for a while)

Every injected problem is recorded, so the reader can be checked against
what really happened.
"""

from dataclasses import dataclass, field

import numpy as np

from can_frames import FRAMES, encode


@dataclass
class BusFaults:
    drop_prob: float = 0.0          # chance that any single frame is lost
    corrupt_prob: float = 0.0       # chance that a frame's payload is damaged
    silent_id: int = None           # CAN ID that stops sending ...
    silent_from_s: float = 0.0      # ... from this time ...
    silent_to_s: float = 0.0        # ... until this time


@dataclass
class BusLog:
    sent: int = 0
    dropped: int = 0
    corrupted: int = 0
    silenced: int = 0
    dropped_by_id: dict = field(default_factory=dict)


def simulate_bus(flight, faults=BusFaults(), seed=0, duration_s=None):
    """
    flight : DataFrame from the synthetic generator (time_s + sensor columns)
    Returns (list of (timestamp_s, can_id, bytes), BusLog).
    """
    rng = np.random.default_rng(seed)
    t_src = flight["time_s"].to_numpy(dtype=float)
    end = t_src[-1] if duration_s is None else min(t_src[-1], duration_s)
    log = BusLog()
    events = []
    for fd in FRAMES:
        period = 1.0 / fd.rate_hz
        # small clock jitter, as on a real ECU task
        base = np.arange(0.0, end, period)
        ts = np.clip(base + rng.normal(0, period * 0.02, len(base)), 0, None)
        cols = {s.name: np.interp(ts, t_src, flight[s.name].to_numpy(dtype=float))
                for s in fd.signals}
        for k, t in enumerate(ts):
            counter = k & 0x0F
            if fd.can_id == faults.silent_id and faults.silent_from_s <= t < faults.silent_to_s:
                log.silenced += 1
                continue
            if rng.random() < faults.drop_prob:
                log.dropped += 1
                log.dropped_by_id[fd.can_id] = log.dropped_by_id.get(fd.can_id, 0) + 1
                continue
            data = bytearray(encode(fd, {n: v[k] for n, v in cols.items()}, counter))
            if rng.random() < faults.corrupt_prob:
                # damage 1 or 2 random bytes
                for pos in rng.choice(8, size=rng.integers(1, 3), replace=False):
                    data[pos] ^= int(rng.integers(1, 256))
                log.corrupted += 1
            events.append((float(t), fd.can_id, bytes(data)))
            log.sent += 1
    events.sort(key=lambda e: e[0])
    return events, log
