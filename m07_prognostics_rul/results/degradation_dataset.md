# M7 Run-to-Failure Dataset – Results

100 simulated engines flown until the first part reaches its failure limit: 7,976 flights, 105,720 flight hours in total. Engines 0-59 are for training, the rest for testing.

| Engine life (flight hours) | Value |
|---|---|
| Shortest | 526 |
| Median | 1041 |
| Longest | 1812 |
| Flights per engine (median) | 79 |

The median part lives are assumptions. The fleet is run to failure without any maintenance (no cleaning, no part replaced), so lives are shorter than a maintained engine's. For testing RUL methods the spread between engines matters more than the level.

**Which part failed first**

| Part | Engines | Failure limit | Median life assumed (h) |
|---|---|---|---|
| turbo | 39 | h_turbo ≤ 0.75 | 1300 |
| injector | 21 | h_injector ≤ 0.8 | 1500 |
| cooling | 20 | h_cooling ≤ 0.45 | 1700 |
| oil_pump | 7 | h_oil_pump ≤ 0.35 | 1900 |
| bearing | 13 | h_friction ≥ 1.6 | 1600 |

**What the twin sees** (error of the M4 estimate after each flight, 1 sigma, plus a fixed per-engine bias of up to about half of it)

| Part | Error |
|---|---|
| turbo | 0.010 |
| injector | 0.015 |
| cooling | 0.012 |
| oil_pump | 0.006 |
| bearing | 0.040 |

One flight on a hot day at high power wears the engine up to 2.5 times faster than a cool, low-power one. Over an engine's whole life the mission mix averages out (correlation between an engine's average wear rate and its life: -0.05), so the spread between engines comes mostly from the parts themselves. A RUL method therefore has to learn each engine's own wear speed from its health history.

![Degradation](degradation_dataset.png)

**Limitations**

- Wear shapes, median lives and spreads are assumptions chosen to be typical for these parts, not fleet statistics. They decide the numbers a RUL method can reach.
- Parts wear independently. In a real engine a failing cooling system, for example, speeds up other wear.
- Spark plugs are not in the dataset (not observable by the twin); they stay on scheduled replacement.
- No maintenance actions (cleaning, replacing plugs). These reset a part's health and will be added if the decision support (M8) needs them.
- The twin's estimate is modelled as truth plus noise and a bias; the full M4 estimator is not run on every one of these flights (it would take hours). Its error sizes come from the M4 results.
