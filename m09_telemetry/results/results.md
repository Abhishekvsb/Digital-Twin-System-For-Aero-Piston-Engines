# M9 Health Packets – Size and Bandwidth

60 minutes of 10 Hz engine data from the M1 acquisition chain (`flight_none.csv`). Budget for health data: **20 kbps** (NFR-06). All sizes include the 28-byte encryption overhead that the next step adds, except the JSON and raw rows.

**Live 1 Hz health packet**

| Format | Bytes per packet | Bandwidth |
|---|---|---|
| JSON (draft in architecture.md) | 216 | 1.73 kbps |
| Binary HEALTH packet | 37 (+28) | 0.52 kbps |

**Full 10 Hz data for the ground (9 engine signals)**

| Format | Bandwidth | Share of 20 kbps |
|---|---|---|
| Raw float32, no compression | 2.88 kbps | 14% |
| 16-bit integers, no compression | 1.44 kbps | 7% |
| Delta + zlib, 1 s batches | 1.00 kbps (126 bytes/batch) | 5% |
| Delta + zlib, 5 s batches | 0.41 kbps (255 bytes/batch) | 2% |
| Delta + zlib, 10 s batches | 0.33 kbps (407 bytes/batch) | 2% |
| Delta + zlib, 30 s batches | 0.27 kbps (1008 bytes/batch) | 1% |
| Delta + zlib, 1 s batches, **with full sensor noise** | 1.72 kbps (215 bytes/batch) | 9% |
| Delta + zlib, 10 s batches, **with full sensor noise** | 1.04 kbps (1301 bytes/batch) | 5% |

**Chosen setup (noisy worst case):** 1 Hz HEALTH packets + 10 s compressed BATCH packets = **1.56 kbps, 8% of the 20 kbps budget.**

**Round-trip check (encode then decode)**

- HEALTH and BATCH packets decode to exactly the values that went in (largest difference 0). M1 already delivers values on the same 16-bit steps, so packing adds no further rounding, and delta + zlib is lossless.
- A packet with a single flipped bit fails the CRC-32 check and is rejected (tested in the code).

**Notes**

- Longer batches compress better but arrive later and lose more data if one packet is lost. Batches of 10 s or less keep the ground copy close to live; the store-and-forward link simulator (next step) re-sends batches lost during a link dropout.
- The simulated 10 Hz stream is interpolated from 5-second data and is smoother than a real sensor, which makes it compress unrealistically well. The 'with full sensor noise' rows add independent noise to every sample and are used for the budget.
- Compression depends on the data: during take-off and climb values change faster and batches are larger than in cruise. The numbers above are averages over the whole period.
- A MAVLink custom message could carry the same payload; the packet format here is kept independent of the radio protocol.
