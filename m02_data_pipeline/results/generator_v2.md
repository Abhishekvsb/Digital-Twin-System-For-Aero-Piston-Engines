# M2 Generator v2 – Results

Every sensor value now comes from the calibrated M3 model (mean-value engine model, propeller load balance, thermal model). A fault is a slow change of a health factor, and the model decides how each sensor reacts.

**Test mission** (seed 7): cruise at 4875 m, ISA -7 °C, fault from 30 % of the flight, full severity at the end.

**Healthy values, last 5 min of cruise:** rpm 5495.8 rpm, map_inhg 31.1 inHg, fuel_flow_lph 22.7 L/h, egt_c 833.2 °C, cht_c 87.9 °C, oil_temp_c 93.6 °C, oil_press_bar 3.89 bar, vib_rms_g 0.6 g, power_kw 58.9 kW

**Fault signature: change at the end of cruise, faulty minus healthy (same mission and weather)**

| Fault | rpm (rpm) | map_inhg (inHg) | fuel_flow_lph (L/h) | egt_c (°C) | cht_c (°C) | oil_temp_c (°C) | oil_press_bar (bar) | vib_rms_g (g) | power_kw (kW) |
|---|---|---|---|---|---|---|---|---|---|
| spark_plug | -4.2 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 | +0.00 | +0.80 | -5.4 |
| turbo_degradation | +0.0 | +0.0 | -1.3 | +20.2 | -0.4 | -0.0 | +0.00 | +0.00 | -4.6 |
| injector_clog | +0.0 | +0.0 | -3.9 | -100.7 | -1.3 | -0.0 | +0.00 | +0.00 | -10.7 |
| cooling_fault | +0.0 | +0.0 | +0.0 | +0.0 | +6.4 | +0.1 | -0.01 | +0.00 | +0.0 |
| oil_leak | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 | -2.20 | +0.00 | +0.0 |
| bearing_wear | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 | +1.2 | -0.06 | +1.30 | -2.8 |
| sensor_drift | +0.0 | +0.0 | +0.0 | +78.2 | +0.0 | +0.0 | +0.00 | +0.00 | +0.0 |

Notes on the table:

- rpm hardly moves because the propeller governor / rpm limit holds 5500 rpm in cruise. The power loss shows up as lower power and fuel flow instead.
- **Coupled sensors.** A clogged injector makes the mixture leaner: power, fuel flow and EGT all change from one cause, which in v1 were three unrelated offsets. Caution: the model has no EGT peak near stoichiometric, so its EGT falls when leaner. A real engine's EGT first rises a little, then falls. M4/M6 must not rely on the sign of this EGT change until it is checked on real data.
- **Faults that depend on where the engine is flying.** A worn turbo (h_turbo 0.75) does not change cruise manifold pressure here, because the turbo has spare capacity; it only shows as hotter intake air, higher EGT and less fuel. At climb power it cannot reach the target at altitude (climb MAP target 35.4 inHg, 5500 rpm):

| Altitude (m) | MAP healthy (inHg) | MAP worn turbo (inHg) |
|---|---|---|
| 0 | 35.4 | 35.4 |
| 2000 | 35.4 | 35.4 |
| 4000 | 35.4 | 35.4 |
| 5000 | 35.4 | 31.1 |

- **Faults that show up in another system.** Bearing wear adds friction, the friction heat goes into the oil, so oil temperature rises and power falls with no change to the cooling system.
- **Masking by the thermostat.** In cold cruise the coolant thermostat is not fully open, so most of a 55 % radiator loss is hidden: CHT rises only a few degrees (see M3 thermal results).

**Variety: 20 healthy flights, random mission and weather**

| | min | mean | max |
|---|---|---|---|
| Cruise altitude (m) | 3256.9 | 4734.0 | 5868.0 |
| ISA deviation (°C) | -14.4 | -3.5 | 18.2 |
| Flight length (min) | 137.8 | 211.1 | 278.9 |
| Peak CHT (°C) | 109.8 | 115.9 | 125.6 |
| Peak oil temp (°C) | 98.3 | 102.0 | 113.0 |
| Peak EGT (°C) | 833.4 | 857.2 | 890.7 |
| Lowest oil pressure after warm-up (bar) | 2.3 | 2.4 | 2.5 |

Healthy flights crossing a CHT or oil temperature limit: 0 of 20 flights. Hot days (ISA +20 °C) raise peak temperatures, which is exactly why the health monitor must not use fixed limits alone.

![Turbo degradation, generator v2](generator_v2_turbo.png)

**Limitations**

- Everything rests on the M3 assumptions (heat capacities, friction, turbo limit). Nothing is validated against a real engine.
- The simple turbo limit of the M3 base model is used here (pressure-ratio cap), not the fitted turbo power limit from the altitude study.
- Engine speed is quasi-steady (rpm settles in seconds); fast transients come from M3 dynamics, not from this generator.
- Vibration still uses the v1 relation, and F1 misfire spikes are added the v1 way. A vibration model is planned (F7 detonation work).
- One fault per flight. Mixed faults and sensor faults are the next step (dataset v2).
