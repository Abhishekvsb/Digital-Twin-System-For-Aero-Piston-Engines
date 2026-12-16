"""
CAN frame definitions for the engine ECU bus (module M1).

The engine ECU and the extra sensors on the UAV send their values as
classic CAN frames (11-bit ID, up to 8 data bytes). Each frame carries
up to three 16-bit signals, a 4-bit rolling counter and a checksum byte:

    byte 0-1 : signal A   (unsigned 16-bit, big-endian)
    byte 2-3 : signal B
    byte 4-5 : signal C
    byte 6   : high nibble = frame type version, low nibble = rolling counter
    byte 7   : checksum = (sum of bytes 0-6 + CAN ID) & 0xFF

Physical value = raw * scale + offset.

The CAN controller already rejects frames with a bad CRC. The counter and
checksum catch the problems the CRC cannot see: a frozen ECU task that
keeps sending the same frame, frames lost in a gateway, or data corrupted
before it was put on the bus. This is the same idea as the "alive counter"
and checksum used by most automotive and aviation ECUs.

The frame layout here is our own simplified definition. A real Rotax ECU
uses its own (proprietary) message set; only this table would change.
"""

from dataclasses import dataclass
import struct

VERSION = 1


@dataclass(frozen=True)
class Signal:
    name: str
    scale: float
    offset: float = 0.0
    unit: str = ""

    def to_raw(self, value):
        raw = round((value - self.offset) / self.scale)
        return max(0, min(0xFFFF, raw))

    def to_phys(self, raw):
        return raw * self.scale + self.offset


@dataclass(frozen=True)
class FrameDef:
    can_id: int
    name: str
    rate_hz: float
    signals: tuple


# Rates follow requirement FR-01 (>= 10 Hz for thermal / pressure values).
# Vibration is sent as an RMS value at 10 Hz; the 1 kHz raw vibration
# stream stays on the edge computer (see README).
FRAMES = (
    FrameDef(0x100, "ENGINE_SPEED", 20, (
        Signal("rpm", 0.25, 0, "rpm"),
        Signal("map_inhg", 0.01, 0, "inHg"),
        Signal("throttle", 0.001, 0, "-"),
    )),
    FrameDef(0x110, "TURBO_FUEL", 10, (
        Signal("boost_bar", 0.001, 0, "bar"),
        Signal("fuel_flow_lph", 0.01, 0, "L/h"),
    )),
    FrameDef(0x120, "TEMPERATURES", 10, (
        Signal("egt_c", 0.1, -50, "degC"),
        Signal("cht_c", 0.1, -50, "degC"),
        Signal("oil_temp_c", 0.1, -50, "degC"),
    )),
    FrameDef(0x130, "OIL_VIB", 10, (
        Signal("oil_press_bar", 0.001, 0, "bar"),
        Signal("vib_rms_g", 0.001, 0, "g"),
    )),
)

BY_ID = {f.can_id: f for f in FRAMES}
ALL_SIGNALS = [s.name for f in FRAMES for s in f.signals]


def checksum(can_id, data7):
    return (sum(data7) + (can_id & 0xFF) + (can_id >> 8)) & 0xFF


def encode(frame_def, values, counter):
    """values: {signal name: physical value} -> 8 data bytes."""
    raws = [s.to_raw(values[s.name]) for s in frame_def.signals]
    raws += [0] * (3 - len(raws))
    body = struct.pack(">HHHB", *raws, (VERSION << 4) | (counter & 0x0F))
    return body + bytes([checksum(frame_def.can_id, body)])


class FrameError(ValueError):
    pass


def decode(can_id, data):
    """8 data bytes -> (values dict, counter). Raises FrameError if invalid."""
    fd = BY_ID.get(can_id)
    if fd is None:
        raise FrameError(f"unknown CAN ID 0x{can_id:03X}")
    if len(data) != 8:
        raise FrameError(f"0x{can_id:03X}: length {len(data)}, expected 8")
    if checksum(can_id, data[:7]) != data[7]:
        raise FrameError(f"0x{can_id:03X}: checksum mismatch")
    *raws, ctr_byte = struct.unpack(">HHHB", data[:7])
    if ctr_byte >> 4 != VERSION:
        raise FrameError(f"0x{can_id:03X}: unsupported version {ctr_byte >> 4}")
    values = {s.name: s.to_phys(r) for s, r in zip(fd.signals, raws)}
    return values, ctr_byte & 0x0F
