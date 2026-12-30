# M1 – Sensor Data Acquisition & Edge Processing

Reads engine sensors and ECU data on board the UAV, timestamps them and buffers them when the telemetry link drops.

| | |
|---|---|
| **Input** | Sensor signals, ECU CAN frames |
| **Output** | Timestamped raw samples |
| **Planned work** | CAN frame definitions (done), simulated ECU bus (done), CAN reader + ring buffer (done), real CAN interface (SocketCAN), 1 kHz vibration channel |
| **Status** | ✅ Done for this project (simulated bus). Not done: real CAN interface (SocketCAN) and 1 kHz vibration channel, which need hardware |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## How it works

```
ECU / sensor boxes ──CAN frames──▶ AcquisitionUnit ──10 Hz snapshots──▶ RingBuffer ──▶ M9 telemetry / M2
                                   │ validate (ID, length, checksum, version)
                                   │ rolling counter → lost frames
                                   │ timestamp every value
                                   └ staleness check per frame
```

| File | What it does |
|---|---|
| `can_frames.py` | Frame table (CAN ID, rate, signals, scaling), `encode()` and `decode()` with rolling counter and checksum |
| `sensor_bus.py` | Simulated engine CAN bus: replays a synthetic flight as CAN frames and injects lost frames, corrupted frames and a silent sensor box |
| `acquisition.py` | The on-board reader: checks every frame, tracks lost frames, timestamps values, flags stale sensors, samples at 10 Hz into a ring buffer |

### CAN frames

| ID | Name | Rate | Signals |
|---|---|---|---|
| 0x100 | ENGINE_SPEED | 20 Hz | rpm, MAP, throttle |
| 0x110 | TURBO_FUEL | 10 Hz | boost pressure, fuel flow |
| 0x120 | TEMPERATURES | 10 Hz | EGT, CHT, oil temperature |
| 0x130 | OIL_VIB | 10 Hz | oil pressure, vibration RMS |

Each frame: three 16-bit signals, a 4-bit rolling counter and a checksum byte. The layout is our own simplified definition; a real ECU's message set would only change this table.

## Run it

```bash
cd m01_data_acquisition
python acquisition.py                 # 60 min of a healthy flight, writes results/results.md
python acquisition.py --minutes 240   # the whole flight
```

## Results

1 hour of simulated bus traffic (180,000 frames) with 1 % random frame loss, 0.5 % corrupted frames and the OIL_VIB box silent for 30 s:

- **914 of 915 corrupted frames rejected.** The one that got through had two damaged bytes that cancelled out in the checksum (about a 1 in 256 chance per two-byte error).
- **The silent sensor box was flagged stale from 600.4 s to 630.1 s** (it was silent from 600 to 630 s), so the samples from that time are marked invalid.
- **Values arrive within the 16-bit rounding step** of each signal (e.g. ±0.125 rpm, ±0.05 °C).
- **About 2 µs per frame** on a PC, far below the 100 ms cycle budget (NFR-02).

Full table: [results/results.md](results/results.md)

## Limitations

- Simulated bus only. Reading a real CAN interface (SocketCAN, `python-can`) and timing on the edge computer are still to do.
- A 4-bit rolling counter cannot measure gaps of 16 frames or more; long gaps are found by the staleness check instead.
- Vibration is sent as an RMS value at 10 Hz. The 1 kHz raw vibration stream from FR-01 is planned for the detonation work (F7).
