# M9 Encrypted Link and Store-and-Forward – Results

60 minutes of simulated flight. Link: 20 kbps, 0.25 s latency ± 0.1 s jitter, 1 % random packet loss, and two complete dropouts (60 s at 10 min, 5 min at 30 min). HEALTH packets every second, BATCH packets (full 10 Hz data) every 10 s, all encrypted with AES-256-GCM.

| Check | Result |
|---|---|
| HEALTH packets delivered | 3,210 of 3,600 (89.2%) |
| HEALTH latency (link up), median / 99th percentile / max | 0.34 s / 0.53 s / 0.60 s |
| BATCH packets delivered (full 10 Hz data) | 359 of 359 |
| BATCH delay, link up (median / max) | 0.6 s / 3.6 s |
| BATCH delay, made during or just before a dropout (max) | 301 s |
| Bandwidth used (average) | 0.80 kbps of 20 kbps |
| Packets rejected at the ground | 0 tampered, 0 replayed |

**Security checks**

| Test | Passed |
|---|---|
| Normal packet decrypts to the original | Yes |
| Same packet sent again (replay) is rejected | Yes |
| One flipped bit in the encrypted payload is rejected | Yes |
| Changed header (sequence number) is rejected | Yes |
| Packet from a sender with a different key is rejected | Yes |

**Notes**

- HEALTH packets during a dropout are not delivered by design: they are live data, and only the newest one is sent when the link returns. The full data for that time arrives later in the BATCH packets, so nothing is lost for storage and prognostics.
- HEALTH latency stays well under the 2 s end-to-end target (NFR-01) while the link is up. The real radio's latency has to be measured.
- The key is generated for the simulation. Key loading and rotation on the real aircraft (e.g. a key per mission, stored in a secure element) is not done yet.
- ACKs go back over a separate 2 kbps uplink in this simulation.
- The bandwidth here uses the smooth simulated 10 Hz data. With full sensor noise the BATCH packets are larger (see results.md: 1.56 kbps in total), still far below 20 kbps.
