# M7 – Prognostics & RUL Prediction

Predicts the Remaining Useful Life of key engine components.

| | |
|---|---|
| **Input** | Health indicator history |
| **Output** | RUL per component with confidence interval |
| **Planned work** | Run-to-failure dataset (done), trend-extrapolation baseline, ML model with uncertainty bands, evaluation against NFR-05 |
| **Status** | 🟡 In progress |

See [docs/architecture.md](../docs/architecture.md) for how this module connects to the others.

---

## Run-to-Failure Dataset

`degradation_dataset.py` simulates a fleet of 100 engines that fly missions (4–24 h, varying weather and power) until the first part reaches its failure limit. Each part wears in a typical way: turbo slowly accelerating, injector deposits linear, radiator fouling linear with sudden steps, oil pump accelerating, and bearings in two stages (nothing until a crack starts, then exponential). After every flight the dataset stores what the M4 twin would estimate: the true health plus an error sized from the M4 results.

```bash
cd m07_prognostics_rul
python degradation_dataset.py     # data/synthetic_v2/rul/ and results/degradation_dataset.md
```

| | |
|---|---|
| Engines / flights | 100 / 7,976 (60 engines for training, 40 for testing) |
| Engine life | 526 to 1,812 flight hours (median 1,041) |
| First part to fail | turbo 39, injector 21, cooling 20, bearing 13, oil pump 7 |

Spark plugs are left out: the twin cannot observe their health (no torque sensor), so they stay on scheduled replacement. A first version that included them had plugs end 75 of 100 engine lives, which hid every other part. Wear shapes and lives are assumptions, not fleet statistics. Details: [results/degradation_dataset.md](results/degradation_dataset.md).
