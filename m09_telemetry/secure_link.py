"""
Encrypted telemetry link with store-and-forward (module M9).

Builds on health_packet.py:

1. Encryption: AES-256-GCM (NFR-08). Every packet is encrypted and
   authenticated. The 12-byte nonce is a 4-byte sender ID plus an 8-byte
   message counter, so a nonce is never reused with the same key. The
   ground rejects a packet that was changed on the way (authentication tag
   fails) and a packet it has already accepted (replay).

2. Link simulator: the radio link between UAV and GCS, with latency and
   jitter, random packet loss, a bandwidth limit (the 20 kbps health-data
   budget, NFR-06) and complete link dropouts.

3. Store-and-forward: HEALTH packets are live data, so during a dropout
   only the newest one is kept. BATCH packets (full 10 Hz data) are kept
   on board until the ground acknowledges them, and are re-sent after a
   loss or once the link comes back, oldest first.

Usage:
    python secure_link.py          # 60-minute simulation, writes results/secure_link.md
"""

import argparse
import os
import struct
from collections import deque

import numpy as np
import pandas as pd
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from health_packet import (BUDGET_BPS, HEADER, HERE, NAMES, decode_batch, decode_health,
                           encode_batch, encode_health, snapshots)

NONCE = struct.Struct(">IQ")          # sender id, counter


class SecureChannel:
    """AES-256-GCM with counter nonces and replay protection."""

    def __init__(self, key, sender_id):
        self.aead, self.sender_id, self.counter = AESGCM(key), sender_id, 0
        self.seen = set()
        self.rejected = {"tampered": 0, "replay": 0}

    def seal(self, packet):
        self.counter += 1
        nonce = NONCE.pack(self.sender_id, self.counter)
        aad = packet[:HEADER.size]                      # header stays readable, but is authenticated
        return aad + nonce + self.aead.encrypt(nonce, packet[HEADER.size:], aad)

    def open(self, data):
        aad, nonce, ct = data[:HEADER.size], data[HEADER.size:HEADER.size + 12], data[HEADER.size + 12:]
        if nonce in self.seen:
            self.rejected["replay"] += 1
            return None
        try:
            body = self.aead.decrypt(nonce, ct, aad)
        except InvalidTag:
            self.rejected["tampered"] += 1
            return None
        self.seen.add(nonce)
        return aad + body


class Link:
    """One-way radio link with latency, jitter, loss, bandwidth and dropouts."""

    def __init__(self, rng, bps=BUDGET_BPS, latency_s=0.25, jitter_s=0.1, loss=0.01, outages=()):
        self.rng, self.bps, self.lat, self.jit, self.loss = rng, bps, latency_s, jitter_s, loss
        self.outages = outages
        self.busy_until = 0.0
        self.sent_bytes = 0

    def up(self, t):
        return not any(a <= t < b for a, b in self.outages)

    def free(self, t):
        return t >= self.busy_until

    def send(self, t, nbytes):
        """Returns arrival time, or None if the packet is lost."""
        start = max(t, self.busy_until)
        self.busy_until = start + nbytes * 8 / self.bps
        self.sent_bytes += nbytes
        if not self.up(start) or self.rng.random() < self.loss:
            return None
        return self.busy_until + self.lat + abs(self.rng.normal(0, self.jit))


def simulate(snap, minutes, outages, seed=0, dt=0.1, rto_s=3.0, batch_s=10):
    rng = np.random.default_rng(seed)
    key = AESGCM.generate_key(bit_length=256)
    tx, rx = SecureChannel(key, 1), SecureChannel(key, 1)
    down, up = Link(rng, outages=outages), Link(rng, bps=2000, outages=outages, loss=0.01)

    vals, times = snap[NAMES].to_numpy(), snap["time_s"].to_numpy()
    end = minutes * 60
    in_flight = []                                  # (arrival time, kind, seq, sealed bytes)
    acks = []                                       # (arrival time, seq) going up
    pending = {}                                    # BATCH seq -> {"data", "created", "last_tx"}
    latest_health = None
    health_lat, batch_delay, delivered = [], {}, set()
    h_seq = b_seq = 0
    n_health = 0

    for k in range(int(end / dt)):
        t = k * dt
        # --- UAV side: make packets
        if k % int(1 / dt) == 0:
            i = min(int(t * 10), len(vals) - 1)
            p = encode_health(h_seq, t * 1000, vals[i], 95.0, False)
            latest_health = (t, h_seq, tx.seal(p))   # older unsent HEALTH is dropped
            h_seq += 1
            n_health += 1
        if k > 0 and k % int(batch_s / dt) == 0:
            i0 = int((t - batch_s) * 10)
            p = encode_batch(b_seq, (t - batch_s) * 1000, vals[i0:i0 + batch_s * 10])
            pending[b_seq] = {"plain": p, "created": t, "last_tx": None}
            b_seq += 1
        # ACKs that reached the UAV
        for a in [a for a in acks if a[0] <= t]:
            pending.pop(a[1], None)
        acks = [a for a in acks if a[0] > t]

        # --- send: HEALTH first, then the oldest BATCH that needs (re)sending
        if down.free(t) and down.up(t):
            if latest_health is not None:
                t0, seq, data = latest_health
                arr = down.send(t, len(data))
                if arr is not None:
                    in_flight.append((arr, "H", seq, data, t0))
                latest_health = None
            elif pending:
                for seq in sorted(pending):
                    e = pending[seq]
                    if e["last_tx"] is None or t - e["last_tx"] > rto_s:
                        data = tx.seal(e["plain"])      # fresh nonce on every (re)send
                        arr = down.send(t, len(data))
                        e["last_tx"] = t
                        if arr is not None:
                            in_flight.append((arr, "B", seq, data, e["created"]))
                        break

        # --- GCS side: receive
        for arr, kind, seq, data, t0 in [f for f in in_flight if f[0] <= t]:
            plain = rx.open(data)
            if plain is None:
                continue
            if kind == "H":
                decode_health(plain)
                health_lat.append(arr - t0)
            else:
                if seq not in delivered:
                    decode_batch(plain)
                    delivered.add(seq)
                    batch_delay[seq] = arr - (t0)
                ack_arr = up.send(arr, 40)
                if ack_arr is not None:
                    acks.append((ack_arr, seq))
        in_flight = [f for f in in_flight if f[0] > t]

    return {"health_lat": np.array(health_lat), "n_health": n_health, "batch_delay": batch_delay,
            "n_batch": b_seq, "delivered": len(delivered), "left_on_board": len(pending),
            "kbps": down.sent_bytes * 8 / end / 1000, "tx": tx, "rx": rx, "key": key}


def security_checks(key):
    """Tampering and replay must be rejected."""
    tx, rx = SecureChannel(key, 7), SecureChannel(key, 7)
    p = encode_health(0, 0, np.full(9, 100.0), 90, False)
    sealed = tx.seal(p)
    ok = rx.open(sealed) == p
    replay = rx.open(sealed) is None
    bad = bytearray(tx.seal(p))
    bad[-20] ^= 0x01
    tampered = rx.open(bytes(bad)) is None
    hdr = bytearray(tx.seal(p))
    hdr[5] ^= 0x01                      # change the sequence number in the readable header
    header_tampered = rx.open(bytes(hdr)) is None
    wrong_key = SecureChannel(AESGCM.generate_key(bit_length=256), 7).open(tx.seal(p)) is None
    return [("Normal packet decrypts to the original", ok),
            ("Same packet sent again (replay) is rejected", replay),
            ("One flipped bit in the encrypted payload is rejected", tampered),
            ("Changed header (sequence number) is rejected", header_tampered),
            ("Packet from a sender with a different key is rejected", wrong_key)]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--flight", default=os.path.join(HERE, "..", "data", "synthetic", "flight_none.csv"))
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()

    snap = snapshots(args.minutes, pd.read_csv(args.flight))
    outages = [(600, 660), (1800, 2100)]
    r = simulate(snap, args.minutes, outages)
    checks = security_checks(r["key"])

    lat = r["health_lat"]
    bd = pd.Series(r["batch_delay"])
    created = pd.Series({s: (s + 1) * 10 for s in bd.index})
    hit = bd[[any(a <= c < b + 10 or a <= c + d <= b for a, b in outages)
              for c, d in zip(created, bd)]]
    normal = bd.drop(hit.index)
    rows = [
        ("HEALTH packets delivered", f"{len(lat):,} of {r['n_health']:,} ({len(lat) / r['n_health']:.1%})"),
        ("HEALTH latency (link up), median / 99th percentile / max",
         f"{np.median(lat):.2f} s / {np.percentile(lat, 99):.2f} s / {lat.max():.2f} s"),
        ("BATCH packets delivered (full 10 Hz data)", f"{r['delivered']} of {r['n_batch']}"
         + (f", {r['left_on_board']} still on board at the end" if r['left_on_board'] else "")),
        ("BATCH delay, link up (median / max)", f"{normal.median():.1f} s / {normal.max():.1f} s"),
        ("BATCH delay, made during or just before a dropout (max)", f"{hit.max():.0f} s" if len(hit) else "—"),
        ("Bandwidth used (average)", f"{r['kbps']:.2f} kbps of 20 kbps"),
        ("Packets rejected at the ground", f"{r['rx'].rejected['tampered']} tampered, {r['rx'].rejected['replay']} replayed"),
    ]

    md = ["# M9 Encrypted Link and Store-and-Forward – Results", "",
          f"{args.minutes:.0f} minutes of simulated flight. Link: 20 kbps, 0.25 s latency ± 0.1 s jitter, "
          "1 % random packet loss, and two complete dropouts (60 s at 10 min, 5 min at 30 min). "
          "HEALTH packets every second, BATCH packets (full 10 Hz data) every 10 s, "
          "all encrypted with AES-256-GCM.", "",
          "| Check | Result |", "|---|---|"]
    md += [f"| {a} | {b} |" for a, b in rows]
    md += ["", "**Security checks**", "", "| Test | Passed |", "|---|---|"]
    md += [f"| {a} | {'Yes' if b else '**No**'} |" for a, b in checks]
    md += ["", "**Notes**", "",
           "- HEALTH packets during a dropout are not delivered by design: they are live data, and only the "
           "newest one is sent when the link returns. The full data for that time arrives later in the "
           "BATCH packets, so nothing is lost for storage and prognostics.",
           f"- HEALTH latency stays well under the 2 s end-to-end target (NFR-01) while the link is up. "
           "The real radio's latency has to be measured.",
           "- The key is generated for the simulation. Key loading and rotation on the real aircraft "
           "(e.g. a key per mission, stored in a secure element) is not done yet.",
           "- ACKs go back over a separate 2 kbps uplink in this simulation.",
           "- The bandwidth here uses the smooth simulated 10 Hz data. With full sensor noise the BATCH packets "
           "are larger (see results.md: 1.56 kbps in total), still far below 20 kbps."]
    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, "secure_link.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))
    if not all(b for _, b in checks):
        raise SystemExit("security check failed")


if __name__ == "__main__":
    main()
