# M1 – Sensor Data Acquisition & Edge Processing

Reads engine sensors and ECU data on board the UAV, timestamps them and buffers them when the telemetry link drops.

| | |
|---|---|
| **Input** | Sensor signals, ECU CAN frames |
| **Output** | Timestamped raw samples |
| **Planned work** | CAN bus reader, sampling scheduler, on-board ring buffer |
| **Status** | ⚪ Not started |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.
