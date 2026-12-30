"""M10: dashboard server (built on a small hand-made timeline, no pipeline run)."""
import json
import threading
import urllib.request

import numpy as np
import pandas as pd

import server as srv


def _timeline():
    t = np.arange(0, 600, 1.0)
    sens = pd.DataFrame({"time_s": t, "phase": "cruise", "altitude_m": 3000.0, "ias_ms": 40.0,
                         **{s: np.full_like(t, 100.0) for s in srv.SENSORS}})
    sens["map_inhg"], sens["oil_press_bar"] = 30.0, 3.5
    sens.loc[t >= 300, "cht_c"] = 140.0                       # above the 135 C limit
    hi = pd.DataFrame({"time_s": t[::30], "health_index": np.where(t[::30] < 300, 80.0, 30.0),
                       "top_contributor": "cht_c", "alarm": t[::30] >= 330})
    fac = pd.DataFrame({"time_s": t[::60], **{f: 1.0 for f in srv.FACTORS}})
    ev = [{"time_s": 330.0, "kind": "alarm", "level": "warning", "text": "HI below 50", "data": None},
          {"time_s": 360.0, "kind": "diagnosis", "level": "warning", "text": "cooling", "data": {"fault": "cooling_fault"}},
          {"time_s": 361.0, "kind": "advice", "level": "critical", "text": "RTB", "data": {"best": "return to base"}}]
    return srv.Timeline("test", sens, hi, fac, ev, rul={"q10": 1, "q50": 2, "q90": 3},
                        rul_before={"q10": 10, "q50": 20, "q90": 30}, advice={"best": "return to base", "why": "x"})


class FakeTime:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_state_follows_the_flight_clock():
    tl, ft = _timeline(), FakeTime()
    clock = srv.FlightClock(speed=10, now=ft)
    dash = srv.Dashboard(tl, clock)
    ft.t = 10                                                  # 100 s of flight
    st = dash.state()
    assert st["time_s"] == 100 and not st["alarm"] and st["advice"]["best"] == "continue"
    assert st["rul"]["q50"] == 20 and st["limits_exceeded"] == []
    ft.t = 40                                                  # 400 s
    st = dash.state()
    assert st["alarm"] and st["fault"]["fault"] == "cooling_fault" and st["advice"]["best"] == "return to base"
    assert st["rul"]["q50"] == 2 and "cht_c" in st["limits_exceeded"]
    assert len(dash.log.rows()) == 3
    clock.set(pause=True)
    ft.t = 100
    assert dash.state()["time_s"] == 400
    ft.t = 1000
    clock.set(pause=False)
    ft.t = 2000
    assert dash.state()["time_s"] == tl.duration_s              # stops at the end of the flight


def test_http_endpoints_and_stream():
    tl = _timeline()
    clock = srv.FlightClock(speed=1, start_s=340)
    dash = srv.Dashboard(tl, clock, push_s=0.1)
    httpd = srv.serve(dash, 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        st = json.load(urllib.request.urlopen(base + "/api/state"))
        assert st["alarm"] and st["flight"] == "test"
        h = json.load(urllib.request.urlopen(base + "/api/history?signal=cht_c&signal=health_index&minutes=2"))
        assert len(h["cht_c"]) == len(h["time_s"]) > 0 and "values" in h["health_index"]
        req = urllib.request.Request(base + "/api/control", data=b'{"speed": 5}', method="POST")
        assert json.load(urllib.request.urlopen(req))["speed"] == 5
        assert urllib.request.urlopen(base + "/").status == 200
        with urllib.request.urlopen(base + "/stream", timeout=5) as r:
            kinds = []
            while len([k for k in kinds if k == "state"]) < 2:
                line = r.readline().decode()
                if line.startswith("event: "):
                    kinds.append(line[7:].strip())
        assert kinds[0] == "event" and "state" in kinds
        try:
            urllib.request.urlopen(base + "/../server.py")
            assert False
        except urllib.error.HTTPError as e:
            assert e.code == 404
    finally:
        dash.stop.set()
        httpd.shutdown()


def test_display_files_are_served():
    tl = _timeline()
    dash = srv.Dashboard(tl, srv.FlightClock(speed=1), push_s=0.1)
    httpd = srv.serve(dash, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        page = urllib.request.urlopen(base + "/").read().decode()
        assert "app.js" in page and "style.css" in page
        for f, ctype in (("app.js", "javascript"), ("style.css", "css")):
            r = urllib.request.urlopen(base + "/" + f)
            assert ctype in r.headers["Content-Type"] and len(r.read()) > 1000
    finally:
        dash.stop.set()
        httpd.shutdown()


def test_acknowledge_and_mission_view():
    tl = _timeline()
    clock = srv.FlightClock(speed=1, start_s=400)
    dash = srv.Dashboard(tl, clock, push_s=0.1)
    httpd = srv.serve(dash, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST")
        return json.load(urllib.request.urlopen(req))

    try:
        st = json.load(urllib.request.urlopen(base + "/api/state"))
        assert len(st["unacked"]) == 3
        assert post("/api/ack", {"time_s": 361.0, "kind": "advice"})["acked"]
        st = json.load(urllib.request.urlopen(base + "/api/state"))
        assert {u["kind"] for u in st["unacked"]} == {"alarm", "diagnosis"}
        try:
            post("/api/ack", {"time_s": 361.0, "kind": "advice"})      # already acknowledged
            assert False
        except urllib.error.HTTPError as e:
            assert e.code == 404
        m = json.load(urllib.request.urlopen(base + "/api/mission"))
        assert m["segments"][0]["phase"] == "cruise" and len(m["events"]) == 3
        assert any(r["acked_at"] for r in json.load(urllib.request.urlopen(base + "/api/log")))
    finally:
        dash.stop.set()
        httpd.shutdown()
