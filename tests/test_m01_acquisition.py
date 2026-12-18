"""M1: CAN frame encode/decode, reader checks, ring buffer."""
import numpy as np
import pytest

from acquisition import AcquisitionUnit, RingBuffer, run
from can_frames import BY_ID, FRAMES, FrameError, decode, encode
from sensor_bus import BusFaults, simulate_bus
from synthetic_data_generator import generate

VALUES = {"rpm": 5210.0, "map_inhg": 33.1, "throttle": 0.82, "boost_bar": 1.21,
          "fuel_flow_lph": 24.2, "egt_c": 842.0, "cht_c": 98.0, "oil_temp_c": 101.0,
          "oil_press_bar": 3.6, "vib_rms_g": 0.54}


@pytest.mark.parametrize("fd", FRAMES, ids=lambda f: f.name)
def test_roundtrip_within_scaling_step(fd):
    data = encode(fd, VALUES, counter=5)
    assert len(data) == 8
    values, ctr = decode(fd.can_id, data)
    assert ctr == 5
    for s in fd.signals:
        assert abs(values[s.name] - VALUES[s.name]) <= s.scale / 2 + 1e-9


def test_values_outside_range_are_clipped():
    fd = BY_ID[0x100]
    values, _ = decode(fd.can_id, encode(fd, {**VALUES, "rpm": 1e9}, 0))
    assert values["rpm"] == pytest.approx(0xFFFF * 0.25)


@pytest.mark.parametrize("pos", range(8))
def test_any_single_damaged_byte_is_rejected(pos):
    fd = BY_ID[0x120]
    data = bytearray(encode(fd, VALUES, 1))
    data[pos] ^= 0x5A
    with pytest.raises(FrameError):
        decode(fd.can_id, bytes(data))


def test_unknown_id_and_wrong_length_are_rejected():
    with pytest.raises(FrameError):
        decode(0x7FF, bytes(8))
    with pytest.raises(FrameError):
        decode(0x100, bytes(7))


def test_ring_buffer_keeps_newest_and_counts_overwrites():
    buf = RingBuffer(3, ["a"])
    for i in range(5):
        buf.push([i])
    assert buf.latest()["a"].tolist() == [2, 3, 4]
    assert buf.overwritten == 2
    assert buf.drain()["a"].tolist() == [2, 3, 4]
    assert buf.count == 0


def test_reader_counts_lost_frames_and_flags_silent_box():
    flight = generate("none", dt=5, seed=1)
    faults = BusFaults(drop_prob=0.0, corrupt_prob=0.0, silent_id=0x130,
                       silent_from_s=60, silent_to_s=70)
    events, log = simulate_bus(flight, faults, seed=0, duration_s=120)
    unit = AcquisitionUnit(buffer_s=120)
    run(events, unit, 120)
    assert unit.stats["rejected"] == 0
    assert unit.stats["accepted"] == log.sent
    buf = unit.buffer.latest()
    during = buf[(buf["time_s"] > 61) & (buf["time_s"] < 69)]
    before = buf[(buf["time_s"] > 10) & (buf["time_s"] < 59)]
    assert (during["all_valid"] == 0).all()
    assert (before["all_valid"] == 1).all()
    assert unit.stats["stale_events"] == 1
