# M5 Alarm Limits per Flight Phase – Results

Both detectors trained on the same 8 healthy synthetic flights and tested on the 8 unseen flights in `data/synthetic/` (fault starts at 40 % of the flight).

| | One limit | Limits per phase |
|---|---|---|
| False alarm rate (all healthy windows) | 1.8% | 0.1% |
| Faults detected | 7 of 7 | 7 of 7 |
| Detection rate (severity ≥ 0.3) | 100.0% | 100.0% |
| Average change in detection delay | — | +0.0 min |

**False alarms by flight phase** (alarmed healthy windows / all healthy windows)

| Phase | One limit | Limits per phase |
|---|---|---|
| warmup | 0 / 72 | 0 / 72 |
| takeoff | 15 / 32 | 1 / 32 |
| climb | 15 / 320 | 0 / 320 |
| cruise | 0 / 1270 | 0 / 1270 |
| descent | 1 / 40 | 0 / 40 |
| landing | 0 / 6 | 0 / 6 |

**Detection delay per fault** (minutes after the fault starts)

| Fault | One limit | Limits per phase |
|---|---|---|
| F6 Bearing / crankshaft wear | 5.4 | 5.4 |
| F4 Cooling system degradation | 7.4 | 7.4 |
| F3 Fuel injector clogging | 8.4 | 8.4 |
| F5 Oil system fault (pressure loss) | 5.4 | 5.4 |
| F8 EGT sensor drift | 5.9 | 5.9 |
| F1 Spark plug degradation / misfire | 6.4 | 6.4 |
| F2 Turbocharger degradation | 11.4 | 11.4 |

**Healthy windows used for each limit:** power change 424, cruise 2880, descent 368

![Health Index on the healthy flight](phase_limits.png)

**Notes**

- A first version also gave cruise its own, tighter limits. That moved the false alarms from take-off into cruise (16 of 1,270 cruise windows), so phases may now only widen the limits.
- The faults in these test flights start in cruise, so the extra delay here is small. A fault that starts during take-off or climb would be caught later with the wider limits; that case is not tested yet.
- The take-off limit is learned from only 424 windows (warm-up, take-off and climb together). Real flight data with many take-offs is needed before these limits can be trusted.
- Synthetic data, one clean fault at a time: an upper bound, as for the baseline.
