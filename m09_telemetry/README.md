# M9 – Telemetry & Communication

Secure, low-bandwidth link between the UAV and the Ground Control Station.

| | |
|---|---|
| **Input** | Health packets, commands |
| **Output** | Encrypted, compressed link data |
| **Planned work** | Binary health packets + compression (done), AES-256-GCM encryption (done), link simulator with dropouts and store-and-forward (done), MAVLink wrapping, real radio tests |
| **Status** | ✅ Done for this project (simulated link). Not done: MAVLink wrapping and real radio tests, which need hardware |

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

---

## Encrypted link with store-and-forward

`secure_link.py` encrypts every packet and simulates the radio link to the ground.

- **AES-256-GCM** (NFR-08). The nonce is a sender ID plus a message counter, so it is never reused. The packet header stays readable for routing but is authenticated too. The ground rejects changed packets, replayed packets and packets made with another key.
- **Link simulator:** 20 kbps, 0.25 s latency with jitter, 1 % random loss and complete dropouts.
- **Store-and-forward:** HEALTH packets are live, so during a dropout only the newest is kept. BATCH packets stay on board until the ground acknowledges them and are re-sent after a loss or when the link returns.

```bash
python secure_link.py           # 60-minute simulation, writes results/secure_link.md
```

**Result** (60 min, 1 % loss, dropouts of 60 s and 5 min):

| | |
|---|---|
| Full 10 Hz data (BATCH packets) delivered | **359 of 359**, including everything recorded during both dropouts |
| HEALTH latency while the link is up | median 0.34 s, max 0.60 s (target ≤ 2 s, NFR-01) |
| Longest wait for data from a dropout | 301 s (it arrives right after the 5-minute dropout ends) |
| Security checks (tampering, replay, header change, wrong key) | all 5 rejected as they should be |

Full results: [results/secure_link.md](results/secure_link.md)

**Still to do:** key loading and rotation on the aircraft, MAVLink wrapping, and latency on a real radio.
