# M8 – Mission Reliability & Decision Support

Estimates the probability of completing the mission and recommends an action (continue, reduce power, return to base).

| | |
|---|---|
| **Input** | RUL, active faults, mission plan |
| **Output** | Mission success probability, recommended action |
| **Planned work** | Reliability Block Diagram and Monte Carlo mission success probability (done), decision support (continue, reduce power, return to base), scenario study |
| **Status** | 🟡 In progress – mission success probability done |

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
