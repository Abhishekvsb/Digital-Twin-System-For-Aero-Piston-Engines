# M1 Data Acquisition – Results

Simulated CAN bus replaying the first 60 minutes of `flight_none.csv` with 1 % random frame loss, 0.5 % corrupted frames, and the OIL_VIB sensor box silent for 30 s.

| Check | Result |
|---|---|
| Frames sent on the bus | 180,000 |
| Frames lost (injected) | 1,754 random + 301 while OIL_VIB was silent |
| Gaps seen by the rolling counter (lost + rejected frames) | 2,681 |
| Frames corrupted (injected) | 915 |
| Frames rejected by the reader | 914 (checksum: 912, unsupported: 2) |
| Corrupted frames that got through | 1 |
| Silent sensor box (OIL_VIB, 600–630 s) flagged stale | 600.4 s to 630.1 s |
| Samples in ring buffer (10 Hz) | 36,000 |
| Processing time | 0.55 s for 60 min of data (3.1 µs per frame) |

**Difference between the buffered value and the value the ECU sent** (this is the rounding error of each 16-bit signal, at most half of its scale step):

| Signal | 99.9th percentile error | Max error |
|---|---|---|
| rpm | 0.1249 | 0.125 |
| map_inhg | 0.004996 | 0.005 |
| throttle | 0.0003711 | 0.0004962 |
| boost_bar | 0.0004998 | 0.0005 |
| fuel_flow_lph | 0.004997 | 0.005 |
| egt_c | 0.04995 | 0.05 |
| cht_c | 0.04996 | 0.05 |
| oil_temp_c | 0.04994 | 0.05 |
| oil_press_bar | 0.0004997 | 0.0005 |
| vib_rms_g | 0.0004998 | 0.0005 |

**Notes**

- The rolling counter saw 2,681 missing frames. That is the 1,754 random losses plus the 914 rejected frames, plus only 13 of the 301 frames from the 30 s silence: a 4-bit counter wraps every 16 frames, so it cannot measure a long gap. Long gaps are caught by the staleness check (time since the last frame) instead.
- Corrupted frames are caught by the checksum byte. With one damaged byte the checksum always changes; with two damaged bytes there is about a 1 in 256 chance that the damage cancels out, which is what happened to the one frame that got through here. A real CAN controller also has a 15-bit hardware CRC on top of this.
- This runs on simulated frames on a PC. Timing on the real edge computer and a real CAN interface (e.g. SocketCAN on Linux) still has to be measured.
