"""
Live demo of the whole system (module M10).

Runs one flight through every module (integration/pipeline.py), starts the
ground station dashboard and opens it in the browser. The flight is replayed
at the chosen speed; alarms, the diagnosis and the advice appear on screen
as they happen, with a banner (and sound, once switched on) until the
operator acknowledges them.

    python demo.py                           # radiator failing, 120x, opens the browser
    python demo.py --fault oil_leak --speed 300
    python demo.py --fault none              # a healthy flight
    python demo.py --check                   # no browser: run at high speed and print what the operator saw

Faults: none, cooling_fault, oil_leak, turbo_degradation, injector_clog,
bearing_wear, spark_plug. The first run trains the models (about 1 minute,
then cached).
"""

import argparse
import json
import os
import threading
import time
import urllib.request
import webbrowser

import server as srv

HERE = os.path.dirname(os.path.abspath(__file__))


def check(base, timeout_s=60):
    """Follow the live stream until the flight ends; return what the operator saw."""
    seen, states = [], 0
    end = time.monotonic() + timeout_s
    with urllib.request.urlopen(base + "/stream", timeout=timeout_s) as r:
        kind = None
        while time.monotonic() < end:
            line = r.readline().decode().rstrip("\n")
            if line.startswith("event: "):
                kind = line[7:]
            elif line.startswith("data: "):
                d = json.loads(line[6:])
                if kind == "event":
                    seen.append(d)
                    print(f"  T+{d['time_s'] / 60:6.1f} min  [{d['level']:8s}] {d['text']}")
                else:
                    states += 1
                    if d["time_s"] >= d["duration_s"]:
                        return seen, d, states
    return seen, None, states


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fault", default="cooling_fault")
    ap.add_argument("--seed", type=int, default=41)
    ap.add_argument("--speed", type=float, default=120.0)
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--check", action="store_true", help="no browser; replay fast and print the events")
    a = ap.parse_args()

    print(f"Flying '{a.fault}' through all modules (engine -> CAN bus -> radio link -> twin -> advice) ...")
    t0 = time.perf_counter()
    tl = srv.timeline_from_pipeline(a.fault, a.seed)
    print(f"  done in {time.perf_counter() - t0:.0f} s: {tl.duration_s / 3600:.1f} h flight, {len(tl.events)} events")
    speed = 2000.0 if a.check else a.speed
    dash = srv.Dashboard(tl, srv.FlightClock(speed), srv.AlertLog(), push_s=0.25 if a.check else 1.0)
    httpd = srv.serve(dash, a.port)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://localhost:{a.port}"
    try:
        if a.check:
            print(f"Replaying at {speed:g}x; what the operator sees:")
            seen, final, states = check(base)
            if final:
                print(f"Flight over: {states} screen updates, final advice '{final['advice']['best']}', "
                      f"fault '{final['fault']['fault'] if final['fault'] else 'none'}', "
                      f"RUL {final['rul']['q10']:.0f}-{final['rul']['q90']:.0f} h, "
                      f"{len(final['unacked'])} alerts not acknowledged")
            return
        print(f"Dashboard: {base}  (replay at {speed:g}x; Ctrl+C to stop)")
        webbrowser.open(base)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        dash.stop.set()
        httpd.shutdown()


if __name__ == "__main__":
    main()
