"""
Ground station dashboard server (module M10, backend).

Serves the operator display and pushes live updates to it. Python standard
library only (http.server), so it runs on any ground station laptop without
installing a web framework.

Endpoints
  GET  /                    the dashboard page (static/index.html)
  GET  /api/state           everything the operator sees now, as JSON
  GET  /api/history?signal=cht_c&signal=egt_c&minutes=30
                            recent values for charts (1 sample per 5 s)
  GET  /api/events          alarms, fault diagnosis and advice so far
  GET  /stream              Server-Sent Events: a 'state' message every 0.25 s,
                            plus an 'event' message the moment an alert happens
  GET  /api/mission         flight phases as flown and where each event happened
  POST /api/control         {"speed": 60} or {"pause": true} for replays
  POST /api/ack             {"time_s": ..., "kind": "alarm"}: operator acknowledges an alert
  GET  /api/ping            server is up

Where the data comes from: the end-to-end pipeline (integration/pipeline.py)
processes a flight through M1 -> M9 -> M2 -> M4 -> M5/M6 -> M7 -> M8; this
server REPLAYS its results on a flight clock (speed x real time), as if they
arrived live. Every alert is written to an SQLite log as it is shown (FR-13).
The live, sample-by-sample timing of the processing is measured separately in
the 24 h software-in-the-loop test.

Usage:
    python server.py                          # cooling-fault flight at 60x, http://localhost:8050
    python server.py --fault oil_leak --speed 120 --port 8050
"""

import argparse
import json
import os
import sqlite3
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STATIC = os.path.join(HERE, "static")
SENSORS = ["rpm", "map_inhg", "boost_bar", "fuel_flow_lph", "egt_c", "cht_c", "oil_temp_c", "oil_press_bar",
           "vib_rms_g"]
FACTORS = ["h_turbo", "h_injector", "h_cooling", "h_friction", "h_oil_pump"]
# operating limits shown on the display (Rotax 914 operator's manual values; rpm/MAP take-off limits)
LIMITS = {"rpm": (None, 5800), "map_inhg": (None, 39.9), "cht_c": (None, 135), "oil_temp_c": (50, 130),
          "oil_press_bar": (1.5, 5.0), "egt_c": (None, 950)}
HISTORY_STEP_S = 5.0


@dataclass
class Timeline:
    """Everything known about one flight, by flight time. Built from a pipeline run (or by hand in tests)."""
    name: str
    sensors: pd.DataFrame            # time_s, phase, altitude_m, ias_ms + SENSORS, 1 Hz
    health_index: pd.DataFrame       # time_s, health_index, top_contributor, alarm
    factors: pd.DataFrame            # time_s + FACTORS
    events: list                     # dicts: time_s, kind (alarm/diagnosis/advice/info), level, text, data
    rul: dict                        # before / after the decision: {"q10", "q50", "q90"}
    rul_before: dict = None
    advice: dict = None              # {"best", "why", "options": [...]}, valid from the advice event
    duration_s: float = field(init=False)

    def __post_init__(self):
        self.duration_s = float(self.sensors["time_s"].iloc[-1])
        self.events = sorted(self.events, key=lambda e: e["time_s"])
        self._t = self.sensors["time_s"].to_numpy()
        self._hi_t = self.health_index["time_s"].to_numpy()
        self._f_t = self.factors["time_s"].to_numpy()

    @staticmethod
    def _row(df, times, t):
        i = int(np.searchsorted(times, t, side="right")) - 1
        return None if i < 0 else df.iloc[i]

    def state(self, t):
        """The operator's view at flight time t (JSON-ready)."""
        t = float(np.clip(t, 0, self.duration_s))
        s = self._row(self.sensors, self._t, t)
        hi = self._row(self.health_index, self._hi_t, t)
        fc = self._row(self.factors, self._f_t, t)
        past = [e for e in self.events if e["time_s"] <= t]
        advice_ev = [e for e in past if e["kind"] == "advice"]
        diag = [e for e in past if e["kind"] == "diagnosis"]
        alarm_now = bool(hi is not None and hi["alarm"]) or any(e["kind"] == "alarm" for e in past)
        sensors = {k: _num(s[k]) for k in SENSORS} if s is not None else {}
        return {
            "flight": self.name, "time_s": t, "duration_s": self.duration_s,
            "phase": None if s is None else str(s["phase"]),
            "altitude_m": None if s is None else _num(s["altitude_m"]),
            "ias_ms": None if s is None else _num(s["ias_ms"]),
            "sensors": sensors,
            "limits_exceeded": [k for k, (lo, hi_) in LIMITS.items() if k in sensors and sensors[k] is not None
                                and ((lo is not None and sensors[k] < lo) or (hi_ is not None and sensors[k] > hi_))],
            "health_index": None if hi is None else _num(hi["health_index"]),
            "top_contributor": None if hi is None else (str(hi["top_contributor"]) or None),
            "alarm": alarm_now,
            "factors": {} if fc is None else {k: _num(fc[k]) for k in FACTORS if k in fc},
            "fault": diag[-1]["data"] if diag else None,
            "rul": self.rul if advice_ev else (self.rul_before or self.rul),
            "advice": self.advice if advice_ev else {"best": "continue", "why": "no alert"},
            "events": len(past),
        }

    def mission(self):
        """Flight plan as flown: phase segments, and where each event happened."""
        ph = self.sensors["phase"].astype(str).to_numpy()
        t = self._t
        cut = np.flatnonzero(ph[1:] != ph[:-1]) + 1
        starts, ends = np.r_[0, cut], np.r_[cut, len(ph)] - 1
        segs = [{"phase": ph[a], "start_s": float(t[a]), "end_s": float(t[b]),
                 "alt_m": _num(self.sensors["altitude_m"].iloc[a:b + 1].max())} for a, b in zip(starts, ends)]
        return {"duration_s": self.duration_s, "segments": segs,
                "events": [{"time_s": e["time_s"], "kind": e["kind"], "level": e["level"]} for e in self.events]}

    def history(self, signals, t, minutes):
        lo = max(0.0, t - minutes * 60)
        d = self.sensors[(self.sensors["time_s"] >= lo) & (self.sensors["time_s"] <= t)]
        d = d.iloc[::max(1, int(HISTORY_STEP_S / max(self._t[1] - self._t[0], 1e-9)))]
        out = {"time_s": d["time_s"].round(1).tolist()}
        for s in signals:
            if s in d:
                out[s] = [_num(v) for v in d[s]]
            elif s == "health_index":
                h = self.health_index[(self.health_index["time_s"] >= lo) & (self.health_index["time_s"] <= t)]
                out[s] = {"time_s": h["time_s"].tolist(), "values": [_num(v) for v in h["health_index"]]}
            elif s in FACTORS:
                f = self.factors[(self.factors["time_s"] >= lo) & (self.factors["time_s"] <= t)]
                out[s] = {"time_s": f["time_s"].tolist(), "values": [_num(v) for v in f[s]]}
        return out


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if not np.isfinite(v) else round(v, 4)


class FlightClock:
    """Flight time advancing at `speed` x real time; can pause. Thread-safe."""

    def __init__(self, speed=60.0, start_s=0.0, now=time.monotonic):
        self._now, self._lock = now, threading.Lock()
        self._t0, self._base, self.speed, self.paused = now(), start_s, float(speed), False

    def time(self):
        with self._lock:
            return self._base if self.paused else self._base + (self._now() - self._t0) * self.speed

    def set(self, speed=None, pause=None, seek_s=None):
        with self._lock:
            cur = self._base if self.paused else self._base + (self._now() - self._t0) * self.speed
            self._base, self._t0 = (cur if seek_s is None else float(seek_s)), self._now()
            if speed is not None:
                self.speed = float(speed)
            if pause is not None:
                self.paused = bool(pause)


class AlertLog:
    """Alerts as shown to the operator, in SQLite (FR-13: log all alerts for post-flight analysis)."""

    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.execute("CREATE TABLE IF NOT EXISTS alerts (shown_at REAL, flight TEXT, time_s REAL, kind TEXT, "
                        "level TEXT, text TEXT, data TEXT, acked_at REAL)")
        self.logged = set()

    def ack(self, flight, time_s, kind):
        """Operator acknowledged an alert. Returns True if it was found and not yet acknowledged."""
        with self.lock:
            cur = self.db.execute("UPDATE alerts SET acked_at=? WHERE flight=? AND time_s=? AND kind=? "
                                  "AND acked_at IS NULL", (time.time(), flight, float(time_s), kind))
            self.db.commit()
            return cur.rowcount > 0

    def unacked(self, flight):
        with self.lock:
            return [{"time_s": r[0], "kind": r[1]} for r in self.db.execute(
                "SELECT time_s, kind FROM alerts WHERE flight=? AND acked_at IS NULL AND level != 'info'",
                (flight,))]

    def log(self, flight, ev):
        key = (flight, ev["time_s"], ev["kind"])
        with self.lock:
            if key in self.logged:
                return False
            self.logged.add(key)
            self.db.execute("INSERT INTO alerts VALUES (?,?,?,?,?,?,?,?)",
                            (time.time(), flight, ev["time_s"], ev["kind"], ev.get("level", "info"), ev["text"],
                             json.dumps(ev.get("data")), None))
            self.db.commit()
            return True

    def rows(self):
        with self.lock:
            return self.db.execute("SELECT flight, time_s, kind, level, text, acked_at FROM alerts "
                                   "ORDER BY time_s").fetchall()


class Dashboard:
    """Shared state for all HTTP handlers."""

    def __init__(self, timeline, clock, log=None, push_s=0.25):
        self.tl, self.clock, self.log, self.push_s = timeline, clock, log or AlertLog(), push_s
        self.stop = threading.Event()

    def now(self):
        t = self.clock.time()
        if t >= self.tl.duration_s:
            self.clock.set(pause=True, seek_s=self.tl.duration_s)
            t = self.tl.duration_s
        for e in self.tl.events:            # log every alert that has become visible
            if e["time_s"] <= t:
                self.log.log(self.tl.name, e)
        return t

    def state(self):
        st = self.tl.state(self.now())
        st.update(speed=self.clock.speed, paused=self.clock.paused, unacked=self.log.unacked(self.tl.name))
        return st


def make_handler(dash):
    class Handler(BaseHTTPRequestHandler):
        server_version = "DTDashboard/1.0"

        def log_message(self, *a):                       # keep the console quiet
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/api/ping":
                return self._send(200, {"ok": True})
            if u.path == "/api/state":
                return self._send(200, dash.state())
            if u.path == "/api/events":
                t = dash.now()
                return self._send(200, [e for e in dash.tl.events if e["time_s"] <= t])
            if u.path == "/api/history":
                sig = q.get("signal", ["cht_c"])
                minutes = float(q.get("minutes", ["30"])[0])
                return self._send(200, dash.tl.history(sig, dash.now(), minutes))
            if u.path == "/api/log":
                return self._send(200, [dict(zip(("flight", "time_s", "kind", "level", "text", "acked_at"), r))
                                        for r in dash.log.rows()])
            if u.path == "/api/mission":
                return self._send(200, dash.tl.mission())
            if u.path == "/stream":
                return self._stream()
            return self._static(u.path)

        def do_POST(self):
            path = urlparse(self.path).path
            if path == "/api/ack":
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    body = json.loads(self.rfile.read(n) or b"{}")
                    ok = dash.log.ack(dash.tl.name, body["time_s"], body["kind"])
                except (ValueError, TypeError, KeyError) as e:
                    return self._send(400, {"error": str(e)})
                return self._send(200 if ok else 404, {"acked": ok})
            if path != "/api/control":
                return self._send(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n) or b"{}")
                dash.clock.set(speed=body.get("speed"), pause=body.get("pause"), seek_s=body.get("seek_s"))
            except (ValueError, TypeError) as e:
                return self._send(400, {"error": str(e)})
            return self._send(200, {"speed": dash.clock.speed, "paused": dash.clock.paused, "time_s": dash.now()})

        def _static(self, path):
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            full = os.path.normpath(os.path.join(STATIC, name))
            if not full.startswith(STATIC) or not os.path.isfile(full):
                return self._send(404, {"error": "not found"})
            ctype = {"html": "text/html; charset=utf-8", "js": "text/javascript", "css": "text/css",
                     "svg": "image/svg+xml"}.get(full.rsplit(".", 1)[-1], "application/octet-stream")
            with open(full, "rb") as fh:
                return self._send(200, fh.read(), ctype)

        def _stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            sent = 0
            try:
                while not dash.stop.is_set():
                    st = dash.state()
                    past = [e for e in dash.tl.events if e["time_s"] <= st["time_s"]]
                    for e in past[sent:]:
                        self.wfile.write(f"event: event\ndata: {json.dumps(e)}\n\n".encode())
                    sent = len(past)
                    self.wfile.write(f"event: state\ndata: {json.dumps(st)}\n\n".encode())
                    self.wfile.flush()
                    dash.stop.wait(dash.push_s)
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


def serve(dash, port=8050, host="127.0.0.1"):
    httpd = ThreadingHTTPServer((host, port), make_handler(dash))
    httpd.daemon_threads = True
    return httpd


# ------------------------------------------------------------------ build a timeline from the pipeline
def timeline_from_pipeline(fault="cooling_fault", seed=41):
    sys.path.insert(0, os.path.join(ROOT, "integration"))
    import pipeline as pl
    models = pl.train()
    r = pl.run_flight(fault, models, seed=seed)
    tr = r["truth"]
    sens = tr[["time_s", "phase", "altitude_m", "ias_ms"]].copy()
    # the operator sees the values that crossed the link (M1 -> M9), 1 Hz
    gcs, _ = pl.m9_downlink(pl.m1_acquire(tr, seed)[0], seed)
    g1 = gcs.groupby((gcs["time_s"] // 1).astype(int)).mean()
    for c in SENSORS:
        sens[c] = np.interp(sens["time_s"], g1["time_s"], g1[c])
    f = r["det"]["feats"]
    hi = pd.DataFrame({"time_s": f["end_s"], "health_index": f["health_index"],
                       "top_contributor": f["top_contributor"], "alarm": f["alarm"]})
    d = r["det"]
    events = [{"time_s": 0.0, "kind": "info", "level": "info", "text": "Flight started, twin running", "data": None}]
    if d["alarm_s"] is not None:
        events.append({"time_s": d["alarm_s"], "kind": "alarm", "level": "warning",
                       "text": f"Health Index below 50 (main deviation: {f.loc[f['alarm'], 'top_contributor'].iloc[0]})",
                       "data": None})
    if d["health_alarm_s"] is not None:
        hf = r["health"].set_index("time_s").loc[d["health_alarm_s"], pl.FACTOR_FAULT.keys()]
        worst = (1 - hf).abs().idxmax()
        events.append({"time_s": d["health_alarm_s"], "kind": "alarm", "level": "warning",
                       "text": f"Twin health factor off nominal: {worst} = {hf[worst]:.2f}", "data": None})
    if d.get("classified_s"):
        events.append({"time_s": d["classified_s"], "kind": "diagnosis", "level": "warning",
                       "text": f"Fault: {d['fault']} ({d['confidence']:.0%} confidence, by {d['source']})",
                       "data": {"fault": d["fault"], "confidence": d["confidence"], "source": d["source"]}})
        best = r["dec"]["best"]
        events.append({"time_s": d["classified_s"] + 1, "kind": "advice",
                       "level": "critical" if best.startswith("return") else "warning",
                       "text": f"Advice: {best.upper()} – {r['dec']['why']}", "data": {"best": best}})
    advice = {"best": r["dec"]["best"], "why": r["dec"]["why"],
              "options": [{k: (round(float(v), 4) if isinstance(v, (float, np.floating)) else v) for k, v in o.items()}
                          for o in r["dec"]["rows"]]}
    before = pl.m7_rul(r["health"][r["health"]["time_s"] <= 1800], models)
    return Timeline(name=f"{fault} (seed {seed})", sensors=sens, health_index=hi, factors=r["health"][
        ["time_s"] + FACTORS], events=events, rul={k: round(float(v), 1) for k, v in r["rul"].items()},
        rul_before={k: round(float(v), 1) for k, v in before.items()}, advice=advice)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fault", default="cooling_fault")
    ap.add_argument("--seed", type=int, default=41)
    ap.add_argument("--speed", type=float, default=60.0)
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--log", default=os.path.join(HERE, "results", "alerts.sqlite"))
    a = ap.parse_args()
    print("running the pipeline for this flight ...")
    tl = timeline_from_pipeline(a.fault, a.seed)
    os.makedirs(os.path.dirname(a.log), exist_ok=True)
    dash = Dashboard(tl, FlightClock(a.speed), AlertLog(a.log))
    httpd = serve(dash, a.port)
    print(f"dashboard: http://localhost:{a.port}  ({tl.duration_s / 3600:.1f} h flight at {a.speed:g}x)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        dash.stop.set()
        httpd.shutdown()


if __name__ == "__main__":
    main()
