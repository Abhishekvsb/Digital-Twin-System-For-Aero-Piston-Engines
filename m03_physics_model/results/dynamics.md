# M3 Engine Dynamics – Results

Throttle steps simulated with the calibrated mean-value model plus three dynamic states (turbo pressure ratio, manifold pressure, engine speed). Times are how long the value takes to cover 90 % of its change after the throttle moves. "Low power" is the closed-throttle setting of the model (15 inHg), not ground idle.

| Throttle step | MAP 90 % time | MAP 90 % time without turbo lag | rpm 90 % time | rpm before → after | Power before → after |
|---|---|---|---|---|---|
| Low power → take-off, sea level | 1.90 s | 0.11 s | 1.54 s | 3510 → 5720 | 19.1 → 82.7 kW |
| Cruise → take-off, sea level | 2.50 s | 0.08 s | 2.76 s | 5207 → 5720 | 62.4 → 82.7 kW |
| Take-off → cruise, sea level | 0.07 s | 0.07 s | 0.72 s | 5720 → 5207 | 82.7 → 62.4 kW |
| Low power → take-off, 4000 m | 3.34 s | 0.09 s | 3.31 s | 4395 → 6439 | 25.1 → 78.9 kW |

**Overspeed found:** at 4000 m full throttle drives the engine to 6439 rpm, above the 5800 rpm limit. With a fixed-pitch propeller the thinner air unloads the propeller while the turbo still delivers full manifold pressure. A real UAV needs a constant-speed propeller or an rpm limit on the throttle at altitude; the model makes this visible, but does not model the fix yet.

![Step response](dynamics_step.png)

**Assumed values (no published data; replace with test-bench data)**

| Parameter | Value |
|---|---|
| Manifold + plenum volume | 2.0 L |
| Shaft inertia at the crankshaft (engine, gearbox, propeller) | 0.15 kg m² |
| Turbo time constant | 0.8 s at full power, up to 3.3 s at idle |
| Throttle → manifold pressure | linear, 15.0 inHg closed to 39.9 inHg open |
| Propeller | fixed pitch, load ∝ rpm² × air density, holds 5500 rpm at 35.4 inHg |

**What this means for the Digital Twin**

- After a large throttle change the engine needs a few seconds to settle. During that time the steady-state model is wrong by design, which is why the steady-state residuals in M5 jumped at take-off. The Digital Twin core (M4) will run this dynamic model instead, so the expected values move with the engine.

**Limitations**

- The turbo is a first-order lag, not a turbine/compressor power balance; turbo speed is not modelled.
- Fixed-pitch propeller. A constant-speed propeller would hold rpm and change the rpm response completely.
- The closed-throttle setting gives about 3500 rpm, well above a real ground idle; friction at low rpm and closed-throttle airflow are not calibrated.
- No measured transient data to compare against yet; the time constants are assumptions.
- Temperatures (CHT, oil) are not dynamic yet; they come with the thermal model (next push).
