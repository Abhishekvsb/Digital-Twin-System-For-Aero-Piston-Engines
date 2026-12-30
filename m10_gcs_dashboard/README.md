# M10 – GCS Dashboard & Alerting

Live display of engine parameters, health, faults, RUL and mission risk for the operator.

| | |
|---|---|
| **Input** | All module outputs |
| **Output** | Dashboard, alerts, reports |
| **Planned work** | Server with live updates (done), browser display with charts, alerts and mission view, live demo |
| **Status** | 🟡 In progress – server done |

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
| `GET /stream` | live feed: a state update every second, each alert the moment it happens |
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
