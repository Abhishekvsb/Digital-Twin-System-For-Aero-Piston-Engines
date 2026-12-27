# M8 Decision Support – Results

Decision point: 6 h on station in a 20 h ISR mission at 4,500 m, 2 h flight from base, ISA day. Rest of the plan: 9.2 h loiter at 55 % power, 2 h transit home at 75 %, descent. Aircraft loss counted as 300 loiter hours.

| Scenario | Option | P(safe landing) | Loiter h still flown | Max CHT (°C) | Max oil (°C) | Expected value | |
|---|---|---|---|---|---|---|---|
| Healthy engine | continue | 99.88% | 9.2 | 80 | 85 | 8.8 | **recommended** |
|  | reduce power | 99.88% | 9.2 | 80 | 85 | 8.8 |  |
|  | return to base | 99.98% | 0.0 | 80 | 85 | -0.1 |  |
|  | return, low power | 99.97% | 0.0 | 80 | 85 | -0.1 |  |
| Cooling degraded (radiator 45 %), fault 90 % sure | continue | 5.58% | 9.2 | 148 | 96 | -282.7 |  |
|  | reduce power | 9.36% | 9.2 | 141 | 96 | -271.1 |  |
|  | return to base | 58.81% | 0.0 | 148 | 85 | -123.6 |  |
|  | return, low power | 99.13% | 0.0 | 94 | 85 | -2.6 | **recommended** |
| Oil leak, 90 % sure | continue | 84.71% | 9.2 | 80 | 85 | -38.1 |  |
|  | reduce power | 87.49% | 9.2 | 80 | 85 | -29.5 |  |
|  | return to base | 94.15% | 0.0 | 80 | 85 | -17.6 |  |
|  | return, low power | 98.31% | 0.0 | 80 | 85 | -5.1 | **recommended** |
| Turbo degraded (75 %), fault 90 % sure | continue | 90.15% | 9.2 | 80 | 85 | -21.3 |  |
|  | reduce power | 99.68% | 9.2 | 80 | 85 | 8.2 | **recommended** |
|  | return to base | 90.38% | 0.0 | 80 | 85 | -28.9 |  |
|  | return, low power | 99.95% | 0.0 | 80 | 85 | -0.2 |  |
| Worn engine, about 12 h of life left | continue | 96.47% | 9.2 | 80 | 85 | -1.7 |  |
|  | reduce power | 98.97% | 9.2 | 80 | 85 | 6.0 | **recommended** |
|  | return to base | 99.98% | 0.0 | 80 | 85 | -0.1 |  |
|  | return, low power | 99.97% | 0.0 | 80 | 85 | -0.1 |  |
| Spark plug fault (one ignition circuit) | continue | 99.68% | 9.2 | 80 | 85 | 8.2 | **recommended** |
|  | reduce power | 99.67% | 9.2 | 80 | 85 | 8.2 |  |
|  | return to base | 99.93% | 0.0 | 80 | 85 | -0.2 |  |
|  | return, low power | 99.92% | 0.0 | 80 | 85 | -0.2 |  |

**Recommendations and why**

- **Healthy engine:** CONTINUE: engine can finish the plan with 99.9% chance of a safe landing.
- **Cooling degraded (radiator 45 %), fault 90 % sure:** RETURN, LOW POWER: continuing runs above the temperature limits for 11.2 h (CHT up to 148 °C); safe-landing chance 5.6% if continuing vs 99.1% with 'return, low power'.
- **Oil leak, 90 % sure:** RETURN, LOW POWER: safe-landing chance 84.7% if continuing vs 98.3% with 'return, low power'.
- **Turbo degraded (75 %), fault 90 % sure:** REDUCE POWER: the engine cannot give the planned power for 2.0 h; safe-landing chance 90.1% if continuing vs 99.7% with 'reduce power'.
- **Worn engine, about 12 h of life left:** REDUCE POWER: safe-landing chance 96.5% if continuing vs 99.0% with 'reduce power'.
- **Spark plug fault (one ignition circuit):** CONTINUE: engine can finish the plan with 99.7% chance of a safe landing.

![Decision map](decision.png)

The map repeats the decision for many combinations of remaining life and radiator health (cooling fault 90 % sure). Green: continue; amber: reduce power; red: return to base; dark red: return at low power. At 30 % radiator health the engine overheats even at low power, so the faster flight home at normal power is the better of two bad options. Below about 12 h of life a low-power return beats staying on station even with a healthy radiator.

**Assumptions (constants in decision.py)**

- Constant-speed propeller at 5500 rpm; rated power = Rotax 914 take-off power, so max continuous is 87 % of it. Holding altitude on station needs at least 45%; 'reduce power' caps transit and loiter at 55%; airspeed grows with power^(1/3).
- Above CHT 135 °C or oil 130 °C (Rotax 914 limits) the engine stops at 0.25 per hour; flying a leg without the power it needs costs 0.05 per hour.
- The aircraft is worth 300 loiter hours. A cheaper aircraft (or a more valuable mission) moves the map towards 'continue'.

**Limitations**

- Steady-state temperatures per leg; the transient after a power change (minutes) is ignored.
- Temperatures below the thermostat range are shown as the thermostat opening temperature (80 °C CHT, 85 °C oil): the model does not regulate them in steady state.
- The options are a fixed short list; diverting to another airfield or changing altitude is not considered yet.
- The rates and the aircraft value are assumptions; the method, not the numbers, is the result.
