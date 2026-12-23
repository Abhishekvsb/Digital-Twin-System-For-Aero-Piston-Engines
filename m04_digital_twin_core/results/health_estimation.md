# M4 Online Health-Parameter Estimation – Results

One flight per case (same mission, fault from 30 % of the flight, full severity at the end), 2 s samples, test engine deliberately different from the model, baseline from 3 healthy flights of that engine. Values are relative to the healthy engine (1.00 = healthy).

**Estimate at the end of cruise vs the true value** (± one standard deviation)

| Case | h_turbo | h_injector | h_cooling | h_friction | h_oil_pump |
|---|---|---|---|---|---|
| Healthy engine | 1.008 ± 0.008 (true 1.00) | 0.991 ± 0.003 (true 1.00) | 1.000 ± 0.009 (true 1.00) | 1.010 ± 0.014 (true 1.00) | 1.005 ± 0.002 (true 1.00) |
| F2 Turbocharger degradation | **0.788 ± 0.006** (true 0.78) | 0.990 ± 0.004 (true 1.00) | 1.001 ± 0.009 (true 1.00) | 1.010 ± 0.014 (true 1.00) | 1.005 ± 0.002 (true 1.00) |
| F3 Fuel injector clogging | 0.922 ± 0.006 (true 1.00) | **0.837 ± 0.001** (true 0.82) | 1.002 ± 0.010 (true 1.00) | 1.011 ± 0.014 (true 1.00) | 1.005 ± 0.002 (true 1.00) |
| F4 Cooling system degradation | 1.008 ± 0.008 (true 1.00) | 0.991 ± 0.003 (true 1.00) | **0.523 ± 0.005** (true 0.52) | 1.006 ± 0.014 (true 1.00) | 1.005 ± 0.002 (true 1.00) |
| F6 Bearing / crankshaft wear | 1.008 ± 0.008 (true 1.00) | 0.991 ± 0.003 (true 1.00) | 1.000 ± 0.009 (true 1.00) | **1.487 ± 0.014** (true 1.53) | 1.005 ± 0.002 (true 1.00) |
| F5 Oil system fault (pressure loss) | 1.008 ± 0.008 (true 1.00) | 0.991 ± 0.003 (true 1.00) | 1.000 ± 0.009 (true 1.00) | 1.010 ± 0.014 (true 1.00) | **0.435 ± 0.002** (true 0.43) |

**When the estimate first leaves the healthy band** (|estimate - 1| > 3 sigma and > 2 %, counted from fault onset)

| Fault | Factor | First sure at fault severity | True factor then |
|---|---|---|---|
| F2 Turbocharger degradation | h_turbo | 0.08 | 0.979 |
| F3 Fuel injector clogging | h_injector | 0.11 | 0.978 |
| F4 Cooling system degradation | h_cooling | 0.07 | 0.960 |
| F6 Bearing / crankshaft wear | h_friction | 0.15 | 1.092 |
| F5 Oil system fault (pressure loss) | h_oil_pump | 0.03 | 0.980 |

**Healthy flight:** largest distance from 1.00 during cruise: h_turbo 0.016, h_injector 0.009, h_cooling 0.022, h_friction 0.040, h_oil_pump 0.008.

**What this means**

- Each fault moves its own factor, and in most cases only that one: the twin can say *which part* is wearing and *by how much*, which is what M7 needs to predict remaining life.
- Faults are found early: a 2-9 % change in the factor is enough (fault severity 0.03-0.15).
- One clear cross-talk: a clogged injector also pulls the turbo estimate down (to about 0.92). Both make less fuel at the same manifold pressure; only the EGT direction separates them. M6 should treat 'injector low, turbo slightly low' as an injector fault.
- The thermal estimates use the current turbo and injector estimates for the heat input. Without that, a clogged injector showed up as a 19 % *better* radiator (less fuel burnt, cooler heads); fixed by chaining the estimators.
- The ± bands are too narrow: they only count sensor noise, not model error (the injector estimate is 0.837 ± 0.001 against a true 0.82). Treat them as relative, not absolute.
- Oil temperature changes slowly, so h_friction needs a long time after a cold start to settle (it starts far off while the engine warms up; see plot) and it lags a fast-growing fault. Its first useful value comes in cruise.

![Health factor estimates](health_estimation.png)

**Limitations**

- Turbo and injector are only fitted in climb and cruise (steady power); in other phases the last estimate is held.
- h_cooling is only visible when the thermostat is open: in cold cruise most of a radiator loss is hidden (see M3 thermal results), so its uncertainty band is wide there.
- Spark plug health (h_combustion) is not observable with rpm held by the governor and no torque sensor; a torque or crank-speed-fluctuation sensor would make it observable.
- Injector vs turbo separation relies on the EGT direction for a lean mixture, which the M3 model may get wrong (no EGT peak near stoichiometric). Check on real data before trusting it.
- The test engine is the M3 model with changed parameters. Real engines have other model errors, so real bands will be wider.
