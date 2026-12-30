# M10 Dashboard Server – Results

Server (server.py, Python standard library) replaying the pipeline's cooling-fault flight (4.3 h, 5 events). Measured on this machine, client and server on the same computer.

| Check | Result |
|---|---|
| /api/state response (median / 99th percentile) | 0.9 / 1.8 ms (629 bytes) |
| /api/history, 30 min of 3 signals (median / 99th percentile) | 1.6 / 2.3 ms |
| Alert on the live stream after it happens (median / worst) | 0.38 / 1.00 s (32 of 32 trials received) |
| 20 viewers on the stream for 6 s | each got at least 6 updates |
| Alerts written to the SQLite log (FR-13) | 5 of 5 events |

**What this means**

- The stream sends a state update every second, so an alert reaches the screen within about one second of the moment it is raised. NFR-01 allows 2 s from sensor to alert at the ground station; the dashboard uses at most half of that. The other half (radio link and processing) is measured in the 24 h test.
- Requests are answered in milliseconds; a ground station laptop can serve several operator screens.

**Limitations**

- The server replays a flight already processed by the pipeline. It is the display path that is tested here, not the live processing.
- Client and server on one machine: a real network adds its own delay.
- No login or TLS: meant for a closed ground-station network. The radio link itself is encrypted (M9).
