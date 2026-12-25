"""tooling/p256.py against signatures it did not make: RFC 6979's published ones and OpenSSL's
(tests/fixtures/p256/vectors.json, described in tests/fixtures/README.md)."""
import json
from pathlib import Path

import pytest

from tooling import p256
from tests.phone_key import Key

VECTORS = json.loads((Path(__file__).parent / "fixtures" / "p256" / "vectors.json").read_text())
CASES = VECTORS["rfc6979"] + VECTORS["openssl"]


def _case(case):
    return p256.public_key(bytes.fromhex(case["key"])), case["message"].encode(), bytes.fromhex(case["signature"])


@pytest.mark.parametrize("case", CASES)
def test_a_signature_made_elsewhere_verifies_and_one_changed_bit_breaks_it(case):
    point, message, signature = _case(case)
    assert p256.verify(point, message, signature)
    assert not p256.verify(point, message + b"x", signature)
    for byte in (0, 31, 32, 63):  # one bit in r's and in s's first and last byte
        broken = bytearray(signature)
        broken[byte] ^= 1
        assert not p256.verify(point, message, bytes(broken))


def test_a_signature_verifies_only_under_its_own_key():
    one, other = (_case(c) for c in VECTORS["openssl"][:2])
    assert not p256.verify(other[0], one[1], one[2])


def test_signatures_out_of_range_or_of_the_wrong_length_are_refused():
    point, message, signature = _case(CASES[0])
    r, s = signature[:32], signature[32:]
    n = p256.N.to_bytes(32, "big")
    zero = bytes(32)
    for bad in (zero + s, r + zero, n + s, r + n, signature[:63], signature + b"\0", b"", "texto"):
        assert not p256.verify(point, message, bad), bad
    # ECDSA accepts N - s as well, and WebCrypto does not normalize s, so the check must not refuse either one.
    high = (p256.N - int.from_bytes(s, "big")).to_bytes(32, "big")
    assert p256.verify(point, message, r + high)


def _small_x_point(plus_p=False):
    """A point with a small x, written with x + P when `plus_p`: the same point modulo P, out of range as bytes."""
    for x in range(100):
        rhs = (x ** 3 - 3 * x + p256.B) % p256.P
        y = pow(rhs, (p256.P + 1) // 4, p256.P)  # a square root, P being 3 mod 4
        if y * y % p256.P == rhs:
            return b"\x04" + (x + p256.P * plus_p).to_bytes(32, "big") + y.to_bytes(32, "big")
    raise AssertionError("no small x on the curve")


def test_a_public_key_must_be_an_uncompressed_point_on_the_curve():
    raw = bytes.fromhex(CASES[0]["key"])
    x, y = int.from_bytes(raw[1:33], "big"), int.from_bytes(raw[33:], "big")
    off_curve = b"\x04" + raw[1:33] + ((y + 1) % p256.P).to_bytes(32, "big")
    compressed = bytes([2 + (y & 1)]) + raw[1:33]
    for bad in (raw[:64], raw + b"\0", b"\x03" + raw[1:], compressed, off_curve, bytes(65), b"\x04" + bytes(64),
                _small_x_point(plus_p=True), raw.hex()):
        with pytest.raises(ValueError):
            p256.public_key(bad)
    assert p256.public_key(raw) == (x, y)
    assert p256.public_key(_small_x_point())  # the same point, in range, is a key


def test_the_test_signer_and_the_verifier_agree():
    key = Key()
    point = p256.public_key(key.raw)
    signature = key.sign("entrar", "mac-ejemplo.colas-alfa.ts.net", "dispositivo", "reto")
    message = "\n".join(("hunter-telefono-v1", "entrar", "mac-ejemplo.colas-alfa.ts.net", "dispositivo", "reto"))
    assert p256.verify(point, message.encode(), signature)
    assert not p256.verify(p256.public_key(Key().raw), message.encode(), signature)
