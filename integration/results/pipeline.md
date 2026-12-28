# End-to-End Pipeline – Results

Each flight goes through every module in order; every module gets only what the one before it produced (see pipeline.py). The flown engine differs from the twin's model. Models trained once on 80 separate simulated flights (took 61 s, cached).

| Flight (hidden truth) | Fault starts | M5 alarm | M4 health-factor alarm | Fault named (confidence, by) | Twin health factors at the decision | RUL band (h) | Advice |
|---|---|---|---|---|---|---|---|
| none (3.9 h) | – | none | none | – | turbo 0.99, cooling 0.99, oil pump 1.00 | 438 – 791 | **continue** |
| cooling_fault (4.3 h) | 89 min | 231 min | 132 min | cooling_fault (80%, M4 health factor) | turbo 0.99, cooling 0.90, oil pump 1.00 | 421 – 789 | **reduce power** |
| oil_leak (3.2 h) | 67 min | 75 min | 94 min | oil_leak (84%, M5/M6) | turbo 0.99, cooling 1.00, oil pump 0.97 | 451 – 790 | **return, low power** |
| turbo_degradation (2.0 h) | 41 min | 61 min | 82 min | turbo_degradation (35%, M5/M6) | turbo 0.94, cooling 1.00, oil pump 1.00 | 380 – 683 | **reduce power** |

Why the advice:

- **none:** engine can finish the plan with 99.8% chance of a safe landing.
- **cooling_fault:** safe-landing chance 98.0% if continuing vs 98.2% with 'reduce power'.
- **oil_leak:** safe-landing chance 82.1% if continuing vs 98.5% with 'return, low power'.
- **turbo_degradation:** safe-landing chance 99.8% if continuing vs 99.8% with 'reduce power'.

**Data path, first flight**

- M1: 702,025 CAN frames, 7,075 lost and 3,473 damaged on the bus (simulated); 698,558 accepted, 3,467 rejected by checksum; 141,821 samples at 10 Hz.
- M9: 1,419 encrypted 10 s batches, 14 sent again after loss, 0.58 kbps on average (budget 20 kbps, NFR-06), 0 rejected by the decryption check.
- M2 → M4 → M5/M6 → M7 → M8 as in the table.

**Processing time per stage (whole flight, this machine)**

| Stage | none | cooling_fault | oil_leak | turbo_degradation |
|---|---|---|---|---|
| plant (simulated engine) | 0.8 s | 1.8 s | 1.4 s | 1.0 s |
| M1 acquisition | 4.4 s | 4.8 s | 3.5 s | 2.2 s |
| M9 telemetry + encryption | 0.6 s | 0.7 s | 0.4 s | 0.3 s |
| M2 storage + cleaning | 0.3 s | 0.5 s | 0.2 s | 0.2 s |
| M4 digital twin (health factors) | 0.7 s | 1.1 s | 0.6 s | 0.4 s |
| M5 + M6 detection and diagnosis | 0.3 s | 0.4 s | 0.2 s | 0.1 s |
| M7 remaining life | 0.1 s | 0.1 s | 0.1 s | 0.1 s |
| M8 decision | 0.0 s | 0.0 s | 0.0 s | 0.0 s |

Every stage runs much faster than the flight itself (hours of flight in seconds), so the ground side keeps up in real time. Latency per sample is measured in the 24 h software-in-the-loop test (next).

![Pipeline](pipeline.png)

**What this shows**

- The modules work together on their own outputs: decoded CAN data that crossed an encrypted, lossy link is enough for the twin to find, name and act on the faults.
- **Found by running it end to end:** a slowly failing radiator is hidden from M5 for a long time, because the coolant thermostat opens further and keeps the temperatures normal until it is fully open. The twin's health-factor estimate (M4) sees the radiator lose capacity much earlier. The pipeline therefore uses both detectors: an M5 alarm (named by the M6 classifier after 3 minutes) or a health factor more than 10% off nominal for 3 minutes, whichever comes first.
- The decision is made at that moment, with the health factors, the fault and the RUL band together.

**Limitations**

- This engine's past is a stand-in: the history of M7 test engine 70 up to 60% of its life, with today's twin estimates added as the latest flight.
- Air data (phase, throttle command, altitude, outside temperature, airspeed) is taken from the autopilot as it is; in the aircraft it would come over its own link.
- A fault named from a health factor gets a fixed confidence of 80% (an assumption); the health-factor alarm was tuned on these demo flights only and needs a false-alarm study on many healthy flights.
- Batch processing of a recorded flight; the live, sample-by-sample version is the dashboard and the 24 h test.
