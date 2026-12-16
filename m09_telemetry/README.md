# M9 – Telemetry & Communication

Secure, low-bandwidth link between the UAV and the Ground Control Station.

| | |
|---|---|
| **Input** | Health packets, commands |
| **Output** | Encrypted, compressed link data |
| **Planned work** | Binary health packets + compression (done), AES-256-GCM encryption, link simulator with dropouts and store-and-forward, MAVLink wrapping |
| **Status** | 🟡 In progress – packet format done |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Health packets

`health_packet.py` defines the binary packets the UAV sends to the ground, replacing the draft JSON packet in the architecture document.

| Packet | Rate | Content | Size |
|---|---|---|---|
| **HEALTH** | 1 Hz | Latest value of 9 engine signals, Health Index, alarm flag, fault class, confidence, top contributing sensor | 37 bytes |
| **BATCH** | every 10 s | All 10 Hz samples from the M1 ring buffer, 16-bit, delta-encoded and zlib-compressed | ≈ 1.3 kB |

Every packet has a header (magic `DT`, version, type, sequence number, time in ms) and a CRC-32, so damaged or out-of-order packets are detected.

```bash
cd m09_telemetry
python health_packet.py         # size / bandwidth study, writes results/results.md
```

## Results

60 minutes of 10 Hz data from the M1 acquisition chain, budget 20 kbps (NFR-06), including the 28 bytes per packet that encryption will add:

| | Bandwidth |
|---|---|
| Draft JSON health packet, 1 Hz | 1.73 kbps |
| Binary HEALTH packet, 1 Hz | 0.52 kbps |
| Full 10 Hz data, delta + zlib, 10 s batches (with full sensor noise) | 1.04 kbps |
| **HEALTH + BATCH together** | **1.56 kbps, 8 % of the budget** |

- Packets decode to exactly the values that went in; delta + zlib is lossless.
- A packet with one flipped bit fails the CRC and is rejected.

Full table: [results/results.md](results/results.md)

## Limitations

- The simulated 10 Hz data is smoother than a real sensor, so the budget uses a version with independent sensor noise added to every sample. Real compression has to be measured on real data.
- Encryption and the link simulator (dropouts, latency, store-and-forward) are the next step.
