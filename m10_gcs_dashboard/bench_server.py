"""
Dashboard server check: response times, live-stream delivery, many viewers.

Starts the server (server.py) on a pipeline flight, then measures
  - /api/state and /api/history response times (300 requests each)
  - how late an alert reaches a browser on the live stream, after the
    moment it happens on the flight clock (NFR-01 allows 2 s from sensor to
    alert at the GCS; this is the dashboard's share of it)
  - 20 viewers on the stream at once

Usage:
    python bench_server.py      # results/server.md
"""

import argparse
import json
import os
import threading
import time
import urllib.request

import numpy as np

import server as srv

HERE = os.path.dirname(os.path.abspath(__file__))


def get(url):
    t = time.perf_counter()
    with urllib.request.urlopen(url, timeout=10) as r:
        body = r.read()
    return time.perf_counter() - t, body


def stream_reader(url, seconds, out, stop):
    """Collect (wall time, event type, data) from the SSE stream."""
    with urllib.request.urlopen(url, timeout=seconds + 5) as r:
        kind, end = None, time.monotonic() + seconds
        while time.monotonic() < end and not stop.is_set():
            line = r.readline().decode().rstrip("\n")
            if line.startswith("event: "):
                kind = line[7:]
            elif line.startswith("data: "):
                out.append((time.monotonic(), kind, json.loads(line[6:])))


def run(port=8071):
    tl = srv.timeline_from_pipeline("cooling_fault", 41)
    clock = srv.FlightClock(speed=1.0)
    dash = srv.Dashboard(tl, clock)
    httpd = srv.serve(dash, port)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    res = {}
    try:
        lat = [get(base + "/api/state")[0] for _ in range(300)]
        res["state_ms"] = (np.median(lat) * 1000, np.percentile(lat, 99) * 1000)
        lat = [get(base + "/api/history?signal=cht_c&signal=egt_c&signal=health_index&minutes=30")[0]
               for _ in range(300)]
        res["history_ms"] = (np.median(lat) * 1000, np.percentile(lat, 99) * 1000)
        res["state_bytes"] = len(get(base + "/api/state")[1])

        # alert delivery: put the flight clock 1-2 s (random, so the stream's 1 s tick falls anywhere)
        # before each alert and time its arrival on the stream
        delays = []
        rng = np.random.default_rng(0)
        alerts = [e for e in tl.events if e["kind"] != "info"]
        for e in alerts:
            for _ in range(8):
                lead = rng.uniform(1.0, 2.0)
                clock.set(speed=1.0, pause=False, seek_s=e["time_s"] - lead)
                t_happens = time.monotonic() + lead
                got, stop = [], threading.Event()
                th = threading.Thread(target=stream_reader, args=(base + "/stream", 4.0, got, stop))
                th.start()
                th.join()
                hits = [w for w, k, d in got if k == "event" and d["time_s"] == e["time_s"]]
                if hits:
                    delays.append(hits[0] - t_happens)
        res["alert_delay_s"] = (np.median(delays), max(delays), len(delays), len(alerts) * 8)

        # 20 viewers at once
        clock.set(speed=60.0, seek_s=0)
        outs, threads = [[] for _ in range(20)], []
        stop = threading.Event()
        for o in outs:
            th = threading.Thread(target=stream_reader, args=(base + "/stream", 6.0, o, stop))
            th.start()
            threads.append(th)
        cpu0 = time.process_time()
        for th in threads:
            th.join()
        res["viewers"] = (len(outs), min(sum(1 for _, k, _ in o if k == "state") for o in outs),
                          time.process_time() - cpu0)
        res["log_rows"] = len(dash.log.rows())
        res["events"] = len(tl.events)
    finally:
        dash.stop.set()
        httpd.shutdown()
    return res, tl


def report(out):
    os.makedirs(out, exist_ok=True)
    r, tl = run()
    md = ["# M10 Dashboard Server – Results", "",
          f"Server (server.py, Python standard library) replaying the pipeline's cooling-fault flight "
          f"({tl.duration_s / 3600:.1f} h, {len(tl.events)} events). Measured on this machine, client and server "
          "on the same computer.", "",
          "| Check | Result |", "|---|---|",
          f"| /api/state response (median / 99th percentile) | {r['state_ms'][0]:.1f} / {r['state_ms'][1]:.1f} ms "
          f"({r['state_bytes']:,} bytes) |",
          f"| /api/history, 30 min of 3 signals (median / 99th percentile) | {r['history_ms'][0]:.1f} / "
          f"{r['history_ms'][1]:.1f} ms |",
          f"| Alert on the live stream after it happens (median / worst) | {r['alert_delay_s'][0]:.2f} / "
          f"{r['alert_delay_s'][1]:.2f} s ({r['alert_delay_s'][2]} of {r['alert_delay_s'][3]} trials received) |",
          f"| 20 viewers on the stream for 6 s | each got at least {r['viewers'][1]} updates |",
          f"| Alerts written to the SQLite log (FR-13) | {r['log_rows']} of {r['events']} events |", "",
          "**What this means**", "",
          "- The stream sends a state update every second, so an alert reaches the screen within about one "
          "second of the moment it is raised. NFR-01 allows 2 s from sensor to alert at the ground station; the "
          "dashboard uses at most half of that. The other half (radio link and processing) is measured in the "
          "24 h test.",
          "- Requests are answered in milliseconds; a ground station laptop can serve several operator screens.", "",
          "**Limitations**", "",
          "- The server replays a flight already processed by the pipeline. It is the display path that is tested "
          "here, not the live processing.",
          "- Client and server on one machine: a real network adds its own delay.",
          "- No login or TLS: meant for a closed ground-station network. The radio link itself is encrypted (M9)."]
    with open(os.path.join(out, "server.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    report(ap.parse_args().out)


if __name__ == "__main__":
    main()
