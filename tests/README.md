# Tests

Unit tests, Software-in-the-Loop (SIL) and Hardware-in-the-Loop (HIL) test cases.

## Unit tests

```bash
pip install -r requirements.txt pytest
pytest              # from the repository root
```

| File | Module | What it checks |
|---|---|---|
| `test_m01_acquisition.py` | M1 | CAN frames encode/decode within one scaling step; every single damaged byte, unknown ID and wrong length rejected; ring buffer keeps the newest samples; a silent sensor box is flagged stale |
| `test_m02_pipeline.py` | M2 | Generator is reproducible and complete; faults start at the onset and grow; spikes are removed and counted; healthy scaling; residuals small when healthy and large when faulty; feature table shape |
| `test_m03_mvem.py` | M3 | ISA atmosphere; calibrated model within 2 % of published Rotax 914 power and torque; more boost gives more power; turbo limit above critical altitude; worn turbo and clogged injector behave as expected |
| `test_m09_telemetry.py` | M9 | HEALTH and BATCH packets round-trip; compression is lossless; CRC rejects damage; encryption rejects tampering, replay, header changes and wrong keys; nonces never repeat |

40 tests, under 2 seconds. They run automatically on GitHub for every push (Python 3.10 and 3.12, see `.github/workflows/tests.yml`).

**Not covered yet:** M5 and M6 (they train models and take longer; planned as a slower test set), SIL tests (24-hour simulated mission, planned for 30 Dec) and HIL tests (need hardware).
