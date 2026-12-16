"""
Binary health packets and compression for the UAV-to-GCS link (module M9).

The draft JSON health packet in docs/architecture.md is easy to read but
large (about 200 bytes per second for one snapshot). The telemetry budget
for health data is 20 kbps (NFR-06), shared with everything else the link
carries, so M9 packs the data into fixed binary packets.

Two packet types
----------------
HEALTH  (1 Hz, 37 bytes): the latest engine values plus the outputs of
        M5 / M6: Health Index, alarm flag, fault class, confidence and
        top contributing sensor. This is what the operator needs live.

BATCH   (every N seconds, variable size): all 10 Hz samples from the M1
        ring buffer for that period, so the ground has the full-rate data
        for storage, M7 prognostics and post-flight analysis. Samples are
        quantised to 16-bit integers, delta-encoded (each sample minus the
        previous one, per signal) and compressed with zlib. Engine values
        change slowly, so the deltas are small numbers that compress well.

Packet layout (big-endian)
--------------------------
    header  : magic 'DT' (2) | version (1) | type (1) | sequence (2) | time ms (4)
    payload : see HEALTH_FMT / BATCH below
    trailer : CRC-32 of header + payload (4)

Encryption (AES-256-GCM) is added in the next step; it adds a fixed
28 bytes per packet (12-byte nonce + 16-byte tag), which the budget
below already includes.

Usage:
    python health_packet.py      # size / bandwidth study, writes results/
"""

import argparse
import json
import os
import struct
import sys
import zlib

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "m01_data_acquisition"))

MAGIC, VERSION = b"DT", 1
T_HEALTH, T_BATCH = 1, 2
HEADER = struct.Struct(">2sBBHI")
CRC = struct.Struct(">I")
CRYPTO_OVERHEAD = 12 + 16            # AES-GCM nonce + tag (next step)
BUDGET_BPS = 20_000                  # NFR-06

# Signal, scale (physical units per count), offset. 16-bit unsigned.
SIGNALS = [
    ("rpm", 0.25, 0), ("map_inhg", 0.01, 0), ("boost_bar", 0.001, 0),
    ("fuel_flow_lph", 0.01, 0), ("egt_c", 0.1, -50), ("cht_c", 0.1, -50),
    ("oil_temp_c", 0.1, -50), ("oil_press_bar", 0.001, 0), ("vib_rms_g", 0.001, 0),
]
NAMES = [s[0] for s in SIGNALS]
SCALE = np.array([s[1] for s in SIGNALS])
OFFSET = np.array([s[2] for s in SIGNALS])

FAULT_CODES = ["none", "spark_plug", "turbo_degradation", "injector_clog", "cooling_fault",
               "oil_leak", "bearing_wear", "detonation", "sensor_drift"]
# HEALTH payload: 9 x u16 values, health index (u8, 0-200 = 0-100 %), flags (u8),
# fault code (u8), confidence (u8, 0-255), top sensor index (u8)
HEALTH_FMT = struct.Struct(">9HBBBBB")


def quantise(values):
    q = np.round((np.asarray(values, float) - OFFSET) / SCALE)
    return np.clip(q, 0, 0xFFFF).astype(np.int64)


def dequantise(q):
    return np.asarray(q) * SCALE + OFFSET


class PacketError(ValueError):
    pass


def _frame(ptype, seq, t_ms, payload):
    body = HEADER.pack(MAGIC, VERSION, ptype, seq & 0xFFFF, int(t_ms) & 0xFFFFFFFF) + payload
    return body + CRC.pack(zlib.crc32(body))


def _unframe(packet):
    if len(packet) < HEADER.size + CRC.size:
        raise PacketError("too short")
    body, (crc,) = packet[:-CRC.size], CRC.unpack(packet[-CRC.size:])
    if zlib.crc32(body) != crc:
        raise PacketError("CRC mismatch")
    magic, ver, ptype, seq, t_ms = HEADER.unpack(body[:HEADER.size])
    if magic != MAGIC or ver != VERSION:
        raise PacketError("bad magic/version")
    return ptype, seq, t_ms, body[HEADER.size:]


def encode_health(seq, t_ms, values, health_index, alarm, fault="none", confidence=0.0, top_sensor=None):
    q = quantise(values)
    flags = 1 if alarm else 0
    top = NAMES.index(top_sensor) if top_sensor in NAMES else 255
    payload = HEALTH_FMT.pack(*q, int(round(health_index * 2)), flags,
                              FAULT_CODES.index(fault), int(round(confidence * 255)), top)
    return _frame(T_HEALTH, seq, t_ms, payload)


def decode_health(packet):
    ptype, seq, t_ms, payload = _unframe(packet)
    if ptype != T_HEALTH:
        raise PacketError("not a HEALTH packet")
    *q, hi, flags, fault, conf, top = HEALTH_FMT.unpack(payload)
    return {"seq": seq, "t_ms": t_ms, **dict(zip(NAMES, dequantise(q))),
            "health_index": hi / 2, "alarm": bool(flags & 1), "fault": FAULT_CODES[fault],
            "confidence": conf / 255, "top_sensor": NAMES[top] if top < len(NAMES) else None}


def encode_batch(seq, t_ms, samples, rate_hz=10, level=9):
    """samples: (n, 9) array of physical values at rate_hz, oldest first."""
    q = quantise(samples)
    first = q[0].astype(">u2").tobytes()
    deltas = np.diff(q, axis=0).astype(">i2").tobytes()
    meta = struct.pack(">HB", len(q), rate_hz)
    payload = meta + zlib.compress(first + deltas, level)
    return _frame(T_BATCH, seq, t_ms, payload)


def decode_batch(packet):
    ptype, seq, t_ms, payload = _unframe(packet)
    if ptype != T_BATCH:
        raise PacketError("not a BATCH packet")
    n, rate = struct.unpack(">HB", payload[:3])
    raw = zlib.decompress(payload[3:])
    k = len(NAMES)
    first = np.frombuffer(raw[:2 * k], ">u2").astype(np.int64)
    deltas = np.frombuffer(raw[2 * k:], ">i2").astype(np.int64).reshape(n - 1, k)
    q = np.vstack([first, first + np.cumsum(deltas, axis=0)])
    return {"seq": seq, "t_ms": t_ms, "rate_hz": rate, "samples": dequantise(q)}


# ---------------------------------------------------------------- study
def json_packet(row, hi, alarm, fault, conf):
    d = {"t": round(row["time_s"], 1), "rpm": round(row["rpm"]), "map": round(row["map_inhg"], 1),
         "egt": round(row["egt_c"]), "cht": round(row["cht_c"]), "oil_t": round(row["oil_temp_c"]),
         "oil_p": round(row["oil_press_bar"], 2), "fuel_flow": round(row["fuel_flow_lph"], 1),
         "boost": round(row["boost_bar"], 2), "vib_rms": round(row["vib_rms_g"], 2),
         "health_index": round(hi, 1), "anomaly": alarm, "fault": fault, "fault_conf": conf}
    return json.dumps(d).encode()


def snapshots(minutes, flight):
    """10 Hz snapshots from the M1 acquisition chain (no bus faults)."""
    from acquisition import AcquisitionUnit, run
    from sensor_bus import simulate_bus
    end = minutes * 60
    events, _ = simulate_bus(flight, seed=3, duration_s=end)
    unit = AcquisitionUnit(buffer_s=end)
    run(events, unit, end)
    buf = unit.buffer.latest()
    return buf[buf["all_valid"] == 1].reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--flight", default=os.path.join(HERE, "..", "data", "synthetic", "flight_none.csv"))
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()

    snap = snapshots(args.minutes, pd.read_csv(args.flight))
    vals = snap[NAMES].to_numpy()
    secs = len(snap) / 10

    # 1 Hz health packets: JSON vs binary
    one_hz = snap.iloc[::10]
    js = [json_packet(r, 95.0, False, None, 0.0) for _, r in one_hz.iterrows()]
    hp = [encode_health(i, r["time_s"] * 1000, r[NAMES].to_numpy(float), 95.0, False)
          for i, (_, r) in enumerate(one_hz.iterrows())]
    rt = [decode_health(p) for p in hp]
    hp_err = np.max(np.abs(np.array([[d[n] for n in NAMES] for d in rt]) - one_hz[NAMES].to_numpy()), axis=0)

    # Full-rate data: float32 vs int16 vs delta+zlib in batches of different lengths
    rows = []
    raw_f32 = vals.astype(np.float32).nbytes / secs * 8
    raw_i16 = vals.shape[1] * 2 * 10 * 8
    for batch_s in (1, 5, 10, 30):
        n = int(batch_s * 10)
        sizes, worst = [], 0.0
        for k in range(0, len(vals) - n + 1, n):
            p = encode_batch(k // n, snap["time_s"].iloc[k] * 1000, vals[k:k + n])
            sizes.append(len(p) + CRYPTO_OVERHEAD)
            back = decode_batch(p)["samples"]
            worst = max(worst, float(np.max(np.abs(back - vals[k:k + n]) / SCALE)))
        bps = np.mean(sizes) * 8 / batch_s
        rows.append((batch_s, np.mean(sizes), bps, worst))

    # The simulated 10 Hz stream is interpolated from 5 s data, so it is smoother
    # than a real sensor. Repeat with independent sensor noise on every sample
    # (same noise levels as the synthetic generator) as a realistic worst case.
    noise_sd = np.array([15, 0.2, 0.01, 0.3, 4, 0.8, 0.5, 0.05, 0.03])
    noisy = vals + np.random.default_rng(1).normal(0, 1, vals.shape) * noise_sd
    noisy_rows = []
    for batch_s in (1, 10):
        n = batch_s * 10
        sz = [len(encode_batch(0, 0, noisy[k:k + n])) + CRYPTO_OVERHEAD
              for k in range(0, len(noisy) - n + 1, n)]
        noisy_rows.append((batch_s, np.mean(sz), np.mean(sz) * 8 / batch_s))

    health_bps = (len(hp[0]) + CRYPTO_OVERHEAD) * 8
    json_bps = np.mean([len(j) for j in js]) * 8
    best = noisy_rows[-1]
    total = health_bps + best[2]

    md = ["# M9 Health Packets – Size and Bandwidth", "",
          f"{args.minutes:.0f} minutes of 10 Hz engine data from the M1 acquisition chain "
          f"(`{os.path.basename(args.flight)}`). Budget for health data: **20 kbps** (NFR-06). "
          f"All sizes include the {CRYPTO_OVERHEAD}-byte encryption overhead that the next step adds, "
          "except the JSON and raw rows.", "",
          "**Live 1 Hz health packet**", "",
          "| Format | Bytes per packet | Bandwidth |", "|---|---|---|",
          f"| JSON (draft in architecture.md) | {np.mean([len(j) for j in js]):.0f} | {json_bps / 1000:.2f} kbps |",
          f"| Binary HEALTH packet | {len(hp[0])} (+{CRYPTO_OVERHEAD}) | {health_bps / 1000:.2f} kbps |", "",
          "**Full 10 Hz data for the ground (9 engine signals)**", "",
          "| Format | Bandwidth | Share of 20 kbps |", "|---|---|---|",
          f"| Raw float32, no compression | {raw_f32 / 1000:.2f} kbps | {raw_f32 / BUDGET_BPS:.0%} |",
          f"| 16-bit integers, no compression | {raw_i16 / 1000:.2f} kbps | {raw_i16 / BUDGET_BPS:.0%} |"]
    for b, size, bps, _ in rows:
        md.append(f"| Delta + zlib, {b} s batches | {bps / 1000:.2f} kbps ({size:.0f} bytes/batch) | {bps / BUDGET_BPS:.0%} |")
    for b, size, bps in noisy_rows:
        md.append(f"| Delta + zlib, {b} s batches, **with full sensor noise** | {bps / 1000:.2f} kbps "
                  f"({size:.0f} bytes/batch) | {bps / BUDGET_BPS:.0%} |")
    md += ["",
           f"**Chosen setup (noisy worst case):** 1 Hz HEALTH packets + {best[0]} s compressed BATCH packets = "
           f"**{total / 1000:.2f} kbps, {total / BUDGET_BPS:.0%} of the 20 kbps budget.**", "",
           "**Round-trip check (encode then decode)**", "",
           f"- HEALTH and BATCH packets decode to exactly the values that went in (largest difference "
           f"{max(hp_err.max(), max(r[3] for r in rows)):.3g}). M1 already delivers values on the same 16-bit "
           "steps, so packing adds no further rounding, and delta + zlib is lossless.",
           "- A packet with a single flipped bit fails the CRC-32 check and is rejected (tested in the code).", "",
           "**Notes**", "",
           "- Longer batches compress better but arrive later and lose more data if one packet is lost. "
           "Batches of 10 s or less keep the ground copy close to live; the store-and-forward link "
           "simulator (next step) re-sends batches lost during a link dropout.",
           "- The simulated 10 Hz stream is interpolated from 5-second data and is smoother than a real sensor, "
           "which makes it compress unrealistically well. The 'with full sensor noise' rows add independent "
           "noise to every sample and are used for the budget.",
           "- Compression depends on the data: during take-off and climb values change faster and batches are larger "
           "than in cruise. The numbers above are averages over the whole period.",
           "- A MAVLink custom message could carry the same payload; the packet format here is kept "
           "independent of the radio protocol."]

    # integrity spot-check
    bad = bytearray(hp[0])
    bad[10] ^= 0x01
    try:
        decode_health(bytes(bad))
        raise SystemExit("CRC check failed to reject a damaged packet")
    except PacketError:
        pass

    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, "results.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md[5:]))
    print(f"-> {path}")


if __name__ == "__main__":
    main()
