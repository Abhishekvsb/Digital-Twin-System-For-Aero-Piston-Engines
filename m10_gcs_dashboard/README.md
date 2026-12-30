# M10 – GCS Dashboard & Alerting

Live display of engine parameters, health, faults, RUL and mission risk for the operator.

| | |
|---|---|
| **Input** | All module outputs |
| **Output** | Dashboard, alerts, reports |
| **Planned work** | Server with live updates (done), browser display with charts (done), alerts and mission view, live demo (done) |
| **Status** | ✅ Done |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Dashboard Server

`server.py` serves the operator display and pushes live updates to it. It uses only the Python standard library (`http.server`), so it runs on any ground-station laptop without installing a web framework. The original plan named React/Grafana and WebSockets; Server-Sent Events do the same job for a one-way live feed with less to install.

| Endpoint | What it gives |
|---|---|
| `GET /` | the dashboard page |
| `GET /api/state` | everything the operator sees now: sensors, limits exceeded, Health Index, health factors, fault, RUL band, advice |
| `GET /api/history?signal=cht_c&minutes=30` | recent values for the charts |
| `GET /api/events`, `GET /api/log` | alerts so far; the SQLite alert log (FR-13) |
| `GET /stream` | live feed: a state update every 0.25 s (was 1 s; changed after the 24 h test), each alert with it |
| `POST /api/control` | replay speed, pause, jump |

The data comes from the end-to-end pipeline: the server runs a flight through all modules, then replays the results on a flight clock as if they arrived live.

```bash
python server.py                                   # cooling-fault flight at 60x, http://localhost:8050
python server.py --fault oil_leak --speed 120
python bench_server.py                             # results/server.md
```

| Check (same machine) | Result |
|---|---|
| `/api/state` response | 0.9 ms median |
| Alert on the screen after it happens | 0.38 s median, 1.0 s worst (NFR-01 allows 2 s from sensor to ground station alert) |
| 20 viewers at once | all served |
| Alerts in the SQLite log | 5 of 5 |

Limitations: it replays a flight already processed (the live processing time is measured in the 24 h test); no login or TLS, as it is meant for a closed ground-station network. Details: [results/server.md](results/server.md).

---

## Operator Display

`static/index.html`, `app.js` and `style.css`: the page the operator watches, fed by the live stream. Plain HTML and JavaScript with charts drawn by hand on canvas, so it needs no internet and no libraries on the ground-station network.

- **Engine health:** Health Index with alarm state, the sensor that deviates most, and its trend.
- **Advice:** the recommended action, why, and every option with its chance of a safe landing.
- **Diagnosis and remaining life:** fault, confidence, which detector found it, and the RUL band.
- **Engine parameters:** live values; a tile turns red above its Rotax 914 limit.
- **Twin health factors:** turbo, injectors, radiator, friction, oil pump (1.00 = as new).
- **Trends:** CHT, oil temperature, EGT and oil pressure over the last 30 minutes with their limits.
- **Events:** alarms, diagnosis and advice as they happen. Replay speed and pause at the top.

```bash
python server.py        # then open http://localhost:8050
```

![Dashboard](results/dashboard.png)

*Cooling-fault flight 4 h in: the twin's radiator factor (0.61) found the fault at T+2:12, long before the Health Index alarm at T+3:51.*

---

## Alerts, Mission View and Live Demo

- **Alerts:** every warning or critical event raises a banner at the top (red and pulsing for critical advice such as "return to base"), marks the event in the list and changes the browser tab title, until the operator presses **Acknowledge**. An optional tone (switched on by the operator, as browsers require) plays for each new alert. Acknowledgements are stored with the alert in the SQLite log (`POST /api/ack`, `GET /api/log`).
- **Mission view:** the flight's phases as a timeline, the current position, and a marker where each alert happened (`GET /api/mission`).
- **Live demo:** `demo.py` flies one flight through every module, starts the dashboard and opens it in the browser.

```bash
python demo.py                            # radiator failing, replayed at 120x
python demo.py --fault oil_leak --speed 300
python demo.py --check --fault oil_leak   # no browser: prints what the operator saw
```

`--check` output for the oil leak:

```
T+   0.0 min  [info    ] Flight started, twin running
T+ 100.4 min  [warning ] Health Index below 50 (main deviation: oil_press_bar)
T+ 102.9 min  [warning ] Fault: oil_leak (91% confidence, by M5/M6)
T+ 102.9 min  [critical] Advice: RETURN, LOW POWER – safe-landing chance 80.8% if continuing vs 98.4% with 'return, low power'
T+ 124.0 min  [warning ] Twin health factor off nominal: h_oil_pump = 0.89
```

![Alert](results/alert.png)

Limitation: the replayed flight keeps to its original plan after the advice (the simulated aircraft does not turn back), because the flight was recorded before the advice was given.
