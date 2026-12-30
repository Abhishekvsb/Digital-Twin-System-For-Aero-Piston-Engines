# 24-Hour Software-in-the-Loop Test – Results

One simulated 24 h MALE mission processed as it streams in (see sil_24h.py): 4,276,671 CAN frames, 2,876 on-board detection cycles, 86,370 health packets. An oil leak starts late in the mission.

| Requirement | Measured | |
|---|---|---|
| NFR-01 sensor → alert at GCS ≤ 2 s | event-driven alert path: median 0.53 s, 99th percentile 1.48 s, worst 1.77 s over 2,879 cycles; the real alarm(s): 0.48 s | ✅ met |
| NFR-02 on-board inference ≤ 100 ms per cycle | median 36 ms, 99th percentile 121 ms, worst 194 ms (M5 + M6, 2,876 cycles) | ❌ not met |
| NFR-04 false alarms ≤ 2 % | M5: 0.00% of 2,396 healthy cycles, 0 false alarm(s) in 20 healthy hours. M4 health-factor detector: 0.3% of healthy windows off nominal (worst h_turbo 0.16 off), **a false 'turbo_degradation' alarm at 2.9 h** | ⚠️ M5 met, M4 detector not |
| NFR-06 telemetry ≤ 20 kbps | 1.10 kbps average (sensor batches + 1 Hz health packets, encrypted, with resends) | ✅ met |
| NFR-07 ≥ 24 h without failure | 24.0 h processed in 3.1 min, no error; memory 663 → 701 MB (+19 MB after hour 3) | ✅ met |
| NFR-08 encrypted telemetry | every packet AES-256-GCM; 17 of 17 tampered packets rejected | ✅ met |

**Detection:** Oil leak starts at 20.00 h. First M5 alarm at 20.31 h (18 min later); named 'oil_leak' (51%).

**Where the time goes (whole 24 h, this machine):** M1 40 s, M5/M6 129 s, M4 9 s, M9 4 s; simulating the engine itself 7 s. All of it runs far faster than real time.

![SIL](sil_24h.png)

**How the alert latency is counted:** from the end of the on-board detection cycle that raises the alert (data up to that moment), through on-board processing, the radio link (250 ms ± 100 ms, 1 % loss) and the dashboard's update. Two designs were compared on the same packets and losses:

| Alert path | Median | 99th percentile | Worst | Share over 2 s |
|---|---|---|---|---|
| first design | 1.88 s | 2.85 s | 5.31 s | 37.86% |
| event-driven | 0.53 s | 1.48 s | 1.77 s | 0.00% |

The first design (status in the next 1 Hz packet, 3 s resend, dashboard push once a second) missed NFR-01 in 38% of cycles: waiting for the next packet and the next dashboard push already cost about 1.5 s on average, and a lost packet added 3 s. Sending a status change at once, resending a lost alert after 1 s and pushing to the dashboard every 0.25 s brings the 99th percentile under 2 s; the dashboard server's default push period was changed to 0.25 s for this. Two losses in a row can still exceed 2 s.

**Limitations**

- Processing times are for this cloud machine (a few CPU cores), not an on-board computer; an embedded processor may be several times slower, which would still leave room under 100 ms only if the median stays near the figure above.
- The detection cycle runs every 30 s, so a fault is seen up to 30 s (plus the 3-window alarm rule) after the data shows it; NFR-01 counts from the alert, not from the first sign in the data.
- M4 is run hour by hour with a 20-minute overlap rather than sample by sample.
- One mission, one fault, simulated engine.
- The twin's health-factor detector, added after the end-to-end test, was tuned on 2–4 h flights. Over a long flight its estimates wander further (see the NFR-04 row), so its 10 % threshold is too tight for 24 h missions: it needs a long-flight false-alarm study and probably a wider or time-averaged threshold. Recorded as an open issue.
- NFR-02 is judged at the 99th percentile; occasional slow cycles on this shared cloud machine (other processes) push it over 100 ms.
