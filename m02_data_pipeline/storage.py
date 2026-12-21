"""
Time-series storage and flight replay (module M2).

The ground station keeps every flight: the 10 Hz samples that arrive in
M9 BATCH packets, plus events (alarms, fault onsets, notes). Later modules
read them back: M7 prognostics needs the history of many flights, M10
shows past flights, and every model can be tested by replaying a stored
flight as if it were live.

Storage: SQLite (part of Python, one file, no server). The plan named
InfluxDB / TimescaleDB; those are the choice for a fleet, but for one
ground station SQLite is enough and keeps the project runnable anywhere.
The class below hides the database, so it can be swapped later.

Tables
  flights (flight_id, name, started, meta JSON)
  samples (flight_id, t_ms, phase code, one REAL column per signal)
          primary key (flight_id, t_ms), stored WITHOUT ROWID so the rows
          sit in time order on disk and a time-range read is one scan
  events  (flight_id, t_ms, kind, detail)

Replay: FlightReplayer reads a flight in chunks, in time order, and hands
out samples at real time, faster than real time (speed=60 -> 1 h in 1 min)
or as fast as possible (speed=None). The clock and sleep functions can be
replaced, so tests run instantly.

Usage:
    python storage.py              # storage study: 24 h at 10 Hz and the 200-flight dataset v2
"""

import argparse
import json
import os
import sqlite3
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))

SIGNALS = ["throttle", "altitude_m", "oat_c", "rpm", "map_inhg", "boost_bar", "fuel_flow_lph", "egt_c",
           "cht_c", "oil_temp_c", "oil_press_bar", "vib_rms_g"]
PHASES = ["warmup", "takeoff", "climb", "cruise", "descent", "landing"]


class FlightStore:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        cols = ", ".join(f"{s} REAL" for s in SIGNALS)
        self.db.executescript(f"""
            CREATE TABLE IF NOT EXISTS flights (
                flight_id INTEGER PRIMARY KEY, name TEXT, started TEXT, meta TEXT);
            CREATE TABLE IF NOT EXISTS samples (
                flight_id INTEGER NOT NULL, t_ms INTEGER NOT NULL, phase INTEGER, {cols},
                PRIMARY KEY (flight_id, t_ms)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS events (
                flight_id INTEGER NOT NULL, t_ms INTEGER NOT NULL, kind TEXT, detail TEXT);
            CREATE INDEX IF NOT EXISTS events_by_flight ON events (flight_id, t_ms);
        """)

    # --- writing -------------------------------------------------------------
    def create_flight(self, name, meta=None, started=None):
        cur = self.db.execute("INSERT INTO flights (name, started, meta) VALUES (?, ?, ?)",
                              (name, started or time.strftime("%Y-%m-%dT%H:%M:%S"), json.dumps(meta or {})))
        self.db.commit()
        return cur.lastrowid

    def append(self, flight_id, df):
        """Append samples (DataFrame with time_s and any of SIGNALS, phase optional).
        Can be called again and again as BATCH packets arrive; a repeated
        timestamp replaces the old row (a re-sent packet is harmless)."""
        n = len(df)
        t_ms = np.round(df["time_s"].to_numpy() * 1000).astype(np.int64)
        phase = (df["phase"].map({p: i for i, p in enumerate(PHASES)}).fillna(-1).astype(int).to_numpy()
                 if "phase" in df else np.full(n, -1))
        vals = [df[s].to_numpy(dtype=float) if s in df else np.full(n, np.nan) for s in SIGNALS]
        rows = zip([flight_id] * n, t_ms.tolist(), phase.tolist(), *[v.tolist() for v in vals])
        ph = ", ".join("?" * (3 + len(SIGNALS)))
        with self.db:
            self.db.executemany(f"INSERT OR REPLACE INTO samples VALUES ({ph})", rows)
        return n

    def add_event(self, flight_id, t_s, kind, detail=""):
        with self.db:
            self.db.execute("INSERT INTO events VALUES (?, ?, ?, ?)", (flight_id, int(round(t_s * 1000)), kind, detail))

    # --- reading -------------------------------------------------------------
    def flights(self):
        df = pd.read_sql("""SELECT f.flight_id, f.name, f.started, f.meta, COUNT(s.t_ms) AS samples,
                                   MAX(s.t_ms) / 60000.0 AS minutes
                            FROM flights f LEFT JOIN samples s USING (flight_id) GROUP BY f.flight_id""", self.db)
        df["meta"] = df["meta"].map(json.loads)
        return df

    def query(self, flight_id, t0_s=0.0, t1_s=None, signals=None):
        """Samples of one flight between t0 and t1 (seconds), in time order."""
        cols = signals or SIGNALS
        t1 = 2 ** 62 if t1_s is None else int(t1_s * 1000)
        df = pd.read_sql(f"SELECT t_ms, phase, {', '.join(cols)} FROM samples "
                         "WHERE flight_id = ? AND t_ms BETWEEN ? AND ? ORDER BY t_ms",
                         self.db, params=(flight_id, int(t0_s * 1000), t1))
        df.insert(0, "time_s", df.pop("t_ms") / 1000.0)
        df["phase"] = df["phase"].map(lambda i: PHASES[i] if 0 <= i < len(PHASES) else "")
        return df

    def downsample(self, flight_id, bucket_s, signals=None):
        """Mean, min and max per time bucket, computed in the database (for plots of long flights)."""
        cols = signals or ["rpm", "egt_c", "cht_c", "oil_temp_c", "oil_press_bar"]
        b = int(bucket_s * 1000)
        agg = ", ".join(f"AVG({c}) AS {c}, MIN({c}) AS {c}_min, MAX({c}) AS {c}_max" for c in cols)
        df = pd.read_sql(f"SELECT (t_ms / {b}) * {b} AS t_ms, {agg} FROM samples WHERE flight_id = ? "
                         "GROUP BY t_ms / ? ORDER BY 1", self.db, params=(flight_id, b))
        df.insert(0, "time_s", df.pop("t_ms") / 1000.0)
        return df

    def events(self, flight_id):
        df = pd.read_sql("SELECT t_ms, kind, detail FROM events WHERE flight_id = ? ORDER BY t_ms",
                         self.db, params=(flight_id,))
        df.insert(0, "time_s", df.pop("t_ms") / 1000.0)
        return df

    def close(self):
        self.db.close()


class FlightReplayer:
    """Hands out a stored flight sample by sample, at a chosen speed.

    speed : 1.0 = real time, 60 = one hour per minute, None = as fast as possible
    start_s : where to start in the flight
    clock, sleep : replaceable (tests pass a fake clock)
    """

    def __init__(self, store, flight_id, speed=1.0, start_s=0.0, signals=None, chunk=5000,
                 clock=time.monotonic, sleep=time.sleep):
        self.store, self.fid, self.speed = store, flight_id, speed
        self.start_s, self.signals, self.chunk = start_s, signals, chunk
        self.clock, self.sleep = clock, sleep
        self.late_s = 0.0          # largest delay behind schedule seen

    def _chunks(self):
        cols = ", ".join(self.signals or SIGNALS)
        last = int(self.start_s * 1000) - 1
        while True:
            rows = self.store.db.execute(
                f"SELECT t_ms, phase, {cols} FROM samples WHERE flight_id = ? AND t_ms > ? "
                "ORDER BY t_ms LIMIT ?", (self.fid, last, self.chunk)).fetchall()
            if not rows:
                return
            yield rows
            last = rows[-1][0]

    def __iter__(self):
        names = ["time_s", "phase"] + (self.signals or SIGNALS)
        t_wall0 = self.clock()
        t_flight0 = None
        for rows in self._chunks():
            for r in rows:
                t = r[0] / 1000.0
                if t_flight0 is None:
                    t_flight0 = t
                if self.speed:
                    due = t_wall0 + (t - t_flight0) / self.speed
                    wait = due - self.clock()
                    if wait > 0:
                        self.sleep(wait)
                    else:
                        self.late_s = max(self.late_s, -wait)
                yield dict(zip(names, (t, PHASES[r[1]] if 0 <= r[1] < len(PHASES) else "") + tuple(r[2:])))


# --- study ---------------------------------------------------------------------
def _long_mission(hours=24.0, rate_hz=10):
    """24 h of 10 Hz data: a generator v2 flight (1 s samples) repeated, interpolated to 10 Hz, with noise."""
    import generator_v2 as g
    base = g.generate(dt=1.0, seed=3)
    reps = int(np.ceil(hours * 3600 / len(base)))
    t = np.arange(int(hours * 3600 * rate_hz)) / rate_hz
    src_t = np.arange(len(base) * reps, dtype=float)
    rng = np.random.default_rng(0)
    out = {"time_s": t, "phase": np.tile(base["phase"].to_numpy(), reps)[(t).astype(int)]}
    for s in SIGNALS:
        y = np.tile(base[s].to_numpy(), reps)
        out[s] = np.interp(t, src_t, y) + rng.normal(0, 0.1 * g.NOISE.get(s, 0.0) + 1e-9, len(t))
    return pd.DataFrame(out)


def study(out):
    import tempfile
    os.makedirs(out, exist_ok=True)
    md = ["# M2 Storage and Replay – Results", ""]
    with tempfile.TemporaryDirectory() as tmp:
        # 1) one 24 h mission at 10 Hz, written as 10 s BATCH packets would arrive
        path = os.path.join(tmp, "mission.db")
        store = FlightStore(path)
        df = _long_mission()
        fid = store.create_flight("24 h mission, 10 Hz", {"source": "generator_v2 seed 3, repeated"})
        t0 = time.perf_counter()
        for k in range(0, len(df), 100):          # 100 samples = one 10 s batch
            store.append(fid, df.iloc[k:k + 100])
        write_s = time.perf_counter() - t0
        store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        size = os.path.getsize(path)
        t0 = time.perf_counter()
        w = store.query(fid, 12 * 3600, 12 * 3600 + 600)
        q_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        ds = store.downsample(fid, 60)
        ds_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        n_rep = sum(1 for _ in FlightReplayer(store, fid, speed=None))
        rep_s = time.perf_counter() - t0
        # paced replay: 2 minutes of flight at 600x for real (0.2 s), check timing
        rp = FlightReplayer(store, fid, speed=600, start_s=3600, clock=time.perf_counter)
        t0 = time.perf_counter()
        for row in rp:
            if row["time_s"] >= 3600 + 120:
                break
        paced_s = time.perf_counter() - t0
        store.close()
        n = len(df)
        md += ["**1. One 24 h mission at 10 Hz** (NFR-07: at least 24 h continuous operation), written in "
               "10 s batches as M9 BATCH packets arrive:", "",
               "| | Result |", "|---|---|",
               f"| Samples (12 signals each) | {n:,} |",
               f"| Write time | {write_s:.1f} s ({n / write_s:,.0f} samples/s; the link delivers 10 samples/s, "
               f"so {n / write_s / 10:,.0f}x faster than needed) |",
               f"| Database size | {size / 1e6:.0f} MB ({size / n:.0f} bytes per sample) |",
               f"| Read a 10 min window from hour 12 | {1000 * q_s:.0f} ms ({len(w):,} samples) |",
               f"| Whole flight as 1 min mean/min/max (for a plot) | {1000 * ds_s:.0f} ms ({len(ds):,} points) |",
               f"| Replay as fast as possible | {rep_s:.1f} s for 24 h ({n_rep / rep_s:,.0f} samples/s) |",
               f"| Paced replay at 600x, 2 min of flight | {paced_s:.2f} s (expected 0.20 s) |", ""]

        # 2) the 200-flight dataset v2 in one database
        import dataset_v2 as d
        path = os.path.join(tmp, "fleet.db")
        store = FlightStore(path)
        flights, man = d.build(200, dt=5.0)
        t0 = time.perf_counter()
        for fdf, (_, m) in zip(flights, man.iterrows()):
            fid = store.create_flight(f"dataset v2 flight {m['flight_id']}", m.to_dict())
            store.append(fid, fdf)
            for f, on in zip(str(m["engine_faults"]).split("+"), str(m["onsets"]).split(";")):
                if f != "none" and on:
                    store.add_event(fid, float(on) * len(fdf) * 5.0, "fault_onset", f)
        load_s = time.perf_counter() - t0
        store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        size2 = os.path.getsize(path)
        total = sum(len(f) for f in flights)
        t0 = time.perf_counter()
        summary = pd.read_sql("SELECT flight_id, MAX(cht_c) AS cht_max, MIN(oil_press_bar) AS oilp_min "
                              "FROM samples WHERE phase = 3 GROUP BY flight_id", store.db)
        agg_s = time.perf_counter() - t0
        n_ev = store.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        store.close()
        md += ["**2. The 200-flight dataset v2 in one database** (what M7 will train on):", "",
               "| | Result |", "|---|---|",
               f"| Flights / samples / fault-onset events | 200 / {total:,} / {n_ev} |",
               f"| Load time | {load_s:.1f} s |",
               f"| Database size | {size2 / 1e6:.0f} MB |",
               f"| Cruise peak CHT and lowest oil pressure for every flight (one SQL query) | "
               f"{1000 * agg_s:.0f} ms ({len(summary)} flights) |", ""]

    md += ["**What this means**", "",
           "- Storage is far from being a bottleneck: the ground station can write a 10 Hz stream thousands of "
           "times faster than it arrives, and a 24 h mission fits in a file of the size above.",
           "- Re-sent BATCH packets (after a link outage, see M9) are harmless: a repeated timestamp "
           "replaces the row instead of duplicating it.",
           "- Replay turns any stored flight into a live stream, so M4-M10 can be tested on stored data "
           "at any speed. M10 (dashboard) and the 24 h software-in-the-loop test will use it.", "",
           "**Limitations**", "",
           "- Timings are from this development container (shared CPU), not from the ground station "
           "hardware; they only show the order of magnitude.",
           "- SQLite allows one writer at a time. A fleet of many aircraft writing at once would need "
           "TimescaleDB / InfluxDB, as in the original plan. The FlightStore interface stays the same.",
           "- Values are stored as 8-byte REAL. Storing the 16-bit quantised values from M9 would make the "
           "file about 3x smaller; not needed at this size."]
    with open(os.path.join(out, "storage.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    study(ap.parse_args().out)


if __name__ == "__main__":
    main()
