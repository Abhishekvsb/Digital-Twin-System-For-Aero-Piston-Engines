# M3 – Physics-Based Engine Model

Thermodynamic and mechanical model of the engine: combustion, turbocharger, cooling and lubrication.

| | |
|---|---|
| **Input** | Throttle, altitude, outside air temperature |
| **Output** | Expected engine states |
| **Planned work** | Steady-state mean-value model (done), engine dynamics (turbo lag, manifold filling), thermal model (CHT, oil), altitude / compressor-map study |
| **Status** | 🟡 In progress – steady-state model calibrated |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Mean-Value Engine Model (steady state)

`mvem.py` models a Rotax 914-class engine (4 cylinders, 1211 cm³, turbocharged, waste gate, no intercooler) by its average behaviour over each engine cycle. For an operating point (rpm, manifold pressure target, altitude, outside air temperature) it calculates:

1. **Ambient air** from the ISA standard atmosphere.
2. **Turbocharger:** the waste gate holds the manifold pressure target until the compressor reaches its maximum pressure ratio; compressed air gets hotter (isentropic relation, 70 % efficiency).
3. **Air flow** into the cylinders from manifold pressure, temperature and volumetric efficiency.
4. **Fuel flow** from air flow and mixture (richer at high boost, for cooling).
5. **Power and torque** from fuel energy × indicated efficiency, minus friction.
6. **EGT** from a simple exhaust energy balance.

It also has three **health factors** (turbo, injector, combustion; 1.0 = healthy) that the Digital Twin (M4) will estimate later to tell which part of the engine is wearing.

```bash
cd m03_physics_model
python calibrate.py         # fits the model, writes calibration.json and results/
```

## Calibration

Two parameters are fitted (volumetric efficiency 1.04, indicated efficiency 0.40) to five published values:

| Point | Published | Model | Error | Source |
|---|---|---|---|---|
| Take-off power, 5800 rpm | 84.5 kW | 83.5 kW | −1.2 % | [Rotax 914 UL datasheet](https://flyrotax.com/assets/files/914-UL_Datasheet_2020.pdf) |
| Max torque, 4900 rpm | 144 Nm | 143.4 Nm | −0.4 % | Rotax 914 UL datasheet |
| Max continuous power, 5500 rpm | 73.5 kW | 73.5 kW | 0.0 % | Operator manual (100 hp) |
| Take-off fuel flow | 25.9 kg/h | 26.4 kg/h | +1.8 % | [FOCA emissions data sheet](https://www.bazl.admin.ch/dam/de/sd-web/yg0hzbcJTFyX/p004foca_rotax914.pdf) |
| 65 % cruise fuel flow | 15.1 kg/h | 14.8 kg/h | −1.9 % | FOCA emissions data sheet |

![Calibration](results/mvem_calibration.png)

Full results: [results/results.md](results/results.md)

## Open issues

- **Power falls with altitude** (about 17 % by 6000 m at max continuous settings) although the turbo still holds manifold pressure. Without an intercooler the compressed air gets hotter as the pressure ratio rises, and the model leaves out the lower exhaust back-pressure at altitude. A compressor map and back-pressure model are planned for 20 Dec.
- **No torque peak.** The real engine's torque peaks at 4900 rpm; with a constant volumetric efficiency the model's torque keeps rising at lower rpm.
- **Every value is fitted.** With only five published numbers there is no independent check yet. Real test-bench data is needed, and the manifold pressure settings (39.9 / 35.4 inHg) must be confirmed against the engine's operator manual.
- Steady state only; engine dynamics and temperatures over time come next (19 Dec).
