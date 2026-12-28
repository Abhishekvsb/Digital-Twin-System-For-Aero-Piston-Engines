# M8 – Mission Reliability & Decision Support

Estimates the probability of completing the mission and recommends an action (continue, reduce power, return to base).

| | |
|---|---|
| **Input** | RUL, active faults, mission plan |
| **Output** | Mission success probability, recommended action |
| **Planned work** | Reliability Block Diagram and Monte Carlo mission success probability (done), decision support (continue, reduce power, return to base) (done), scenario study (done) |
| **Status** | ✅ Done |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Mission Success Probability

`mission_reliability.py` answers: if the UAV flies this mission plan, how likely is the engine to keep running to the end? The engine is a series Reliability Block Diagram: wear-out (a lognormal fitted to the M7 remaining-life band), each active fault from M6 (real with the classifier's confidence, then a constant engine-stopping rate that grows with severity), random failures, and the two ignition circuits in parallel. High power uses up life faster: mission time becomes equivalent cruise hours with (power / 75 %)³. The probability is computed by Monte Carlo and in closed form, and the two agree within sampling error.

```bash
python mission_reliability.py     # results/mission_reliability.md and .png (about 1.5 minutes, includes the M7 check)
```

| 20 h ISR mission | P(engine runs to the end) |
|---|---|
| Healthy engine, mid-life | 99.8 % |
| Worn engine, about 15 h left | 75 % |
| Cooling fault (80 % sure, severity 0.6) | 85 % |
| Oil leak (90 % sure, severity 0.5) | 78 % |
| Spark plug fault (one ignition circuit left) | 99.4 % |

The wear-out block was checked against the M7 test engines: when it said "P(lasts another 100 h) = 90–95 %", 89 % really did (Brier score 0.022). The fault and random failure rates are assumptions (no public Rotax 914 data), so the absolute numbers set a scale; the ranking and the effect of power are more trustworthy. Details: [results/mission_reliability.md](results/mission_reliability.md).

---

## Decision Support

`decision.py` compares four options at any moment of a mission: **continue**, **reduce power** (transit and loiter capped at 55 %), **return to base**, and **return at low power**. For each option the calibrated M3 engine model, with the twin's current health factors, checks every leg: can the engine still give the power at that altitude (a worn turbo may not), and what are the steady cylinder head and oil temperatures with the current radiator health (against the Rotax 914 limits of 135 °C and 130 °C)? The reliability model above then gives the chance of a safe landing. The recommendation maximises expected value: loiter hours still flown, minus the aircraft's value (300 loiter hours, an assumption) times the chance of losing it.

```bash
python decision.py      # results/decision.md and decision.png (a few seconds)
```

6 h into a 20 h mission, 2 h from base:

| Situation | Recommendation | Why |
|---|---|---|
| Healthy engine | Continue | 99.9 % chance of a safe landing |
| Radiator at 45 % (cooling fault) | Return at low power | continuing overheats (CHT 148 °C): 5.6 % vs 99.1 % |
| Oil leak | Return at low power | 84.7 % if continuing vs 98.3 % |
| Turbo at 75 % | Reduce power | cannot give 75 % power at 4,500 m; 90.1 % vs 99.7 % |
| About 12 h of engine life left | Reduce power | 96.5 % vs 99.0 % |
| One ignition circuit lost | Continue | 99.7 % |

The rates and the aircraft value are assumptions, so the method matters more than the exact thresholds. Details and a decision map over remaining life and radiator health: [results/decision.md](results/decision.md).

---

## Scenario Study

`scenario_study.py` asks whether the decision support pays off. 1,000 simulated missions reach the decision point with a hidden true engine state (60 % healthy, 10 % worn, 25 % a real fault, 5 % a sensor fault mistaken for an engine fault). The twin sees only estimates, with the errors measured in M4, M6 and M7, and the true failure rates differ from the twin's by a factor of 0.5–2. Every policy's choice is scored against the true state.

```bash
python scenario_study.py      # results/scenario_study.md and .png (about 10 seconds)
```

| Policy | Aircraft lost per 1,000 missions | Loiter hours delivered | Aborts not needed |
|---|---|---|---|
| Always continue (no twin) | 46.8 | 95 % | – |
| Abort on any alert | 24.1 | 58 % | 42 % |
| **Twin decision** | **6.4** | **81 %** | 20 % |
| Oracle (knows the truth) | 4.5 | 85 % | 0 % |

The twin cuts losses by about 7 times compared with ignoring it and keeps far more of the mission than a cautious abort rule, close to what perfect knowledge would allow. It is weakest on spark plug faults (whether 75 % power is still reachable at altitude lies within the estimate's error) and on sensor false alarms, which it believes. The fleet is enriched with problems, so the absolute numbers are high; the comparison is the result. Details: [results/scenario_study.md](results/scenario_study.md).
