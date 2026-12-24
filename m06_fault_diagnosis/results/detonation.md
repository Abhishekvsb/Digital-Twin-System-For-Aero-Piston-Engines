# F7 Detonation Detection – Results

Simulated knock sensor on the cylinder head, 40 kHz. Knock rings at the first chamber resonance, 7.0 kHz from Draper's formula (bore 79.5 mm, c ≈ 950 m/s), plus a second mode at 11.6 kHz. Detector: band-pass 5.5-8.5 kHz, knock intensity per firing (0-60° after TDC vs a reference window before combustion), limit 3.0x the cylinder's healthy median, alarm when more than 2% of firings in a second knock. Averages over 4 engine speeds (4300-5800 rpm), 10 s each.

| Knock level | Share of cycles knocking | Knocking firings caught | Normal firings flagged | Seconds with alarm | Without band-pass: caught / flagged / alarm |
|---|---|---|---|---|---|
| none | 0% | – | 0.19% | 0% | – / 0.00% / 0% |
| trace | 3% | 5% | 0.14% | 0% | 0% / 0.00% / 0% |
| light | 10% | 36% | 0.14% | 85% | 2% / 0.00% / 0% |
| moderate | 25% | 78% | 0.29% | 100% | 27% / 0.00% / 100% |
| heavy | 50% | 97% | 0.17% | 100% | 67% / 0.00% / 100% |

**Smallest knock caught** (5500 rpm; background vibration 1.6 g RMS):

| Median knock amplitude (g) | Knocking firings caught |
|---|---|
| 0.5 | 0% |
| 1.0 | 1% |
| 1.5 | 5% |
| 2.0 | 10% |
| 3.0 | 26% |
| 4.0 | 42% |
| 6.0 | 66% |

**Cost:** 2.4 ms to process one second of 40 kHz signal on this machine, so the on-board unit keeps up in real time with a wide margin (NFR-02: 100 ms per cycle).

**Tuning (honest record):** the first setting (limit 2.5x, alarm at 2 % of firings) raised alarms in about 12 % of healthy seconds. A small grid on separate simulated runs gave limit 3.0x and 2 %: no healthy alarms and every light-knock second caught on those runs. The table above uses fresh runs not used for tuning: no healthy alarms, light knock alarmed in 85% of seconds. Trace knock (3 % of cycles, small) is not alarmed; it is usually harmless, and an engine control unit would only retard the timing slightly.

![Detonation](detonation.png)

**What this means**

- The ringing is a few milliseconds long and sits at 7 kHz, far above the firing harmonics. The band-pass filter plus the knock window is what makes it visible; without the filter the same steps catch much less and the alarm comes later (last column).
- The 1-minute vibration RMS used by M5/M6 cannot see knock at all: a few milliseconds of ringing per second barely changes a 1-minute average. That is why F7 has its own on-board detector.
- Only the 1 Hz knock rate and peak intensity need to go to the ground station, which adds a few bytes per second to the telemetry (NFR-06).

**Limitations**

- The knock and background signals are simulated. Real resonance frequencies depend on chamber shape and temperature, and real background vibration (gearbox, propeller) must be measured; the band and the limit have to be set on a test bench.
- One sensor for all four cylinders is assumed, with the firing order known from the crank sensor.
- The link from detonation to its causes (high manifold pressure, hot intake air, lean mixture, high CHT) is not modelled yet; M8 decision support should recommend less power when knock is detected.
