"""M9: health packets, compression and encryption."""
import numpy as np
import pytest

from health_packet import (NAMES, SCALE, PacketError, decode_batch, decode_health,
                           encode_batch, encode_health, quantise, dequantise)
from secure_link import SecureChannel, security_checks
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VALUES = np.array([5210, 33.1, 1.21, 24.2, 842, 98, 101, 3.6, 0.54])


def test_health_packet_roundtrip():
    p = encode_health(7, 123456, VALUES, 87.5, True, "oil_leak", 0.9, "oil_press_bar")
    assert len(p) == 37
    d = decode_health(p)
    assert d["seq"] == 7 and d["t_ms"] == 123456
    assert d["alarm"] and d["fault"] == "oil_leak" and d["top_sensor"] == "oil_press_bar"
    assert d["health_index"] == 87.5
    assert d["confidence"] == pytest.approx(0.9, abs=1 / 255)
    got = np.array([d[n] for n in NAMES])
    assert np.all(np.abs(got - VALUES) <= SCALE / 2 + 1e-9)


def test_batch_is_lossless_after_quantisation():
    rng = np.random.default_rng(0)
    samples = VALUES + rng.normal(0, 1, (100, 9)) * VALUES * 0.01
    back = decode_batch(encode_batch(3, 0, samples))["samples"]
    assert np.allclose(back, dequantise(quantise(samples)))


def test_batch_compresses_smooth_data():
    samples = np.tile(VALUES, (100, 1))
    assert len(encode_batch(0, 0, samples)) < 100 * 9 * 2 / 4


def test_crc_rejects_damaged_packet():
    p = bytearray(encode_health(0, 0, VALUES, 90, False))
    p[12] ^= 0x10
    with pytest.raises(PacketError):
        decode_health(bytes(p))


def test_all_security_checks_pass():
    for name, passed in security_checks(AESGCM.generate_key(bit_length=256)):
        assert passed, name


def test_nonces_never_repeat():
    ch = SecureChannel(AESGCM.generate_key(bit_length=256), 1)
    p = encode_health(0, 0, VALUES, 90, False)
    nonces = {ch.seal(p)[10:22] for _ in range(1000)}
    assert len(nonces) == 1000
