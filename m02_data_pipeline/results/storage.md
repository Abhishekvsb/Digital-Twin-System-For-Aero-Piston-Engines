# M2 Storage and Replay – Results

**1. One 24 h mission at 10 Hz** (NFR-07: at least 24 h continuous operation), written in 10 s batches as M9 BATCH packets arrive:

| | Result |
|---|---|
| Samples (12 signals each) | 864,000 |
| Write time | 5.6 s (155,186 samples/s; the link delivers 10 samples/s, so 15,519x faster than needed) |
| Database size | 118 MB (137 bytes per sample) |
| Read a 10 min window from hour 12 | 18 ms (6,001 samples) |
| Whole flight as 1 min mean/min/max (for a plot) | 477 ms (1,440 points) |
| Replay as fast as possible | 2.2 s for 24 h (391,015 samples/s) |
| Paced replay at 600x, 2 min of flight | 0.20 s (expected 0.20 s) |

**2. The 200-flight dataset v2 in one database** (what M7 will train on):

| | Result |
|---|---|
| Flights / samples / fault-onset events | 200 / 469,026 / 166 |
| Load time | 1.1 s |
| Database size | 65 MB |
| Cruise peak CHT and lowest oil pressure for every flight (one SQL query) | 49 ms (200 flights) |

**What this means**

- Storage is far from being a bottleneck: the ground station can write a 10 Hz stream thousands of times faster than it arrives, and a 24 h mission fits in a file of the size above.
- Re-sent BATCH packets (after a link outage, see M9) are harmless: a repeated timestamp replaces the row instead of duplicating it.
- Replay turns any stored flight into a live stream, so M4-M10 can be tested on stored data at any speed. M10 (dashboard) and the 24 h software-in-the-loop test will use it.

**Limitations**

- Timings are from this development container (shared CPU), not from the ground station hardware; they only show the order of magnitude.
- SQLite allows one writer at a time. A fleet of many aircraft writing at once would need TimescaleDB / InfluxDB, as in the original plan. The FlightStore interface stays the same.
- Values are stored as 8-byte REAL. Storing the 16-bit quantised values from M9 would make the file about 3x smaller; not needed at this size.
