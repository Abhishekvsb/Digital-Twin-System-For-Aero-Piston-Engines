# Integration – End-to-End Pipeline

`pipeline.py` sends one flight through every module in order. Each module gets only what the module before it produced: the ground side never sees the simulator's true health factors or fault labels, only decoded CAN data that crossed the encrypted radio link.

```
engine (simulated, differs from the twin's model)
  -> M1  CAN bus frames (1 % lost, 0.5 % damaged), acquisition unit, 10 Hz buffer
  -> M9  10 s compressed batches, AES-256-GCM, lossy link with resend
  -> M2  SQLite storage, cleaning, resampling to 5 s and 2 s
  -> M4  health factors (turbo, injector, cooling, friction, oil pump)
  -> M5  Health Index and alarms      -> M6  fault class and confidence
  -> M7  remaining useful life band   -> M8  mission success and advice
```

```bash
python pipeline.py                     # 4 demo flights -> results/pipeline.md, pipeline.png
python pipeline.py --fault oil_leak    # one flight
```

The first run trains the models on 80 separate simulated flights and the M7 fleet (about 1 minute) and caches them in `integration/.cache/` (not in git).

| Flight (hidden truth) | Fault starts | M5 alarm | Twin health-factor alarm | Fault named | Advice |
|---|---|---|---|---|---|
| Healthy | – | none | none | – | continue |
| Radiator failing | 89 min | 231 min | 132 min | cooling fault | reduce power |
| Oil leak | 67 min | 75 min | 94 min | oil leak (84 %) | return at low power |
| Turbo wearing | 41 min | 61 min | 82 min | turbo (35 %) | reduce power |

**Found by running it end to end:** a slowly failing radiator stays hidden from M5 for over 2 hours, because the coolant thermostat opens further and keeps the temperatures normal. The twin's radiator health factor (M4) sees the lost capacity much earlier. The pipeline now uses both: an M5 alarm named by M6, or a health factor more than 10 % off nominal for 3 minutes, whichever comes first.

Each stage processes a 2–4 h flight in a few seconds. Limitations and details: [results/pipeline.md](results/pipeline.md).

---

## 24-Hour Software-in-the-Loop Test

`sil_24h.py` flies one simulated 24 h MALE mission and runs the system the way it would run in flight: in time order, in small pieces. On board: CAN acquisition hour by hour into a 1 h ring buffer, anomaly detection every 30 s on the last 10 minutes, fault classification after an alarm, health factors hour by hour, a 1 Hz health packet and 10 s sensor batches, all encrypted, over a lossy link. An oil leak starts at hour 20, so detection is tested late in a long run.

```bash
python sil_24h.py                             # results/sil_24h.md and .png (about 3 minutes)
python sil_24h.py --hours 2 --fault-hour 1    # quick run
```

Results against the requirements: [results/sil_24h.md](results/sil_24h.md).

**Found by this test:** the first alert path (status in the next 1 Hz packet, 3 s resend, dashboard push once a second) missed the 2 s alert requirement (NFR-01) in 38 % of cycles. Sending a status change at once, resending a lost alert after 1 s and pushing to the dashboard every 0.25 s fixed it (99th percentile 1.5 s); the dashboard server now pushes every 0.25 s. The test also showed that the twin's health-factor detector, tuned on short flights, raises a false alarm on a 24 h flight; that is recorded as an open issue.
