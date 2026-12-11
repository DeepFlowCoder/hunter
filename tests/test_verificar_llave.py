"""The release's key check: the secret must sign what Hunter's built-in public key accepts.

Intent source: the request to prove in CI, before publishing 1.1, that the signed list verifies against
`actualizaciones.CLAVE_PUBLICA` without exposing the key. The vector is RFC 8032 section 7.1 test 2; the
signer below is the RFC's own algorithm, so the check meets a real signature, not a canned one.
"""
import base64
import hashlib

from tooling import verificar_llave as v

PUB2 = base64.b64encode(bytes.fromhex("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")).decode()
SIG2 = base64.b64encode(bytes.fromhex(
    "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
    "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00")).decode()


def _enc(pt):
    zi = pow(pt[2], v.P - 2, v.P)
    x, y = pt[0] * zi % v.P, pt[1] * zi % v.P
    return (y | (x & 1) << 255).to_bytes(32, "little")


def _sign(seed, msg):
    """RFC 8032 section 5.1.6, returned the way Sparkle prints it: base64."""
    h = hashlib.sha512(seed).digest()
    a = (int.from_bytes(h[:32], "little") & (1 << 254) - 8) | 1 << 254
    pub = _enc(v._mul(a, v.BASE))
    r = int.from_bytes(hashlib.sha512(h[32:] + msg).digest(), "little") % v.L
    rb = _enc(v._mul(r, v.BASE))
    k = int.from_bytes(hashlib.sha512(rb + pub + msg).digest(), "little") % v.L
    return base64.b64encode(pub).decode(), base64.b64encode(rb + ((r + k * a) % v.L).to_bytes(32, "little")).decode()


def test_rfc_signature_verifies_and_changes_are_rejected():
    assert v.verify(PUB2, SIG2, b"\x72")
    assert not v.verify(PUB2, SIG2, b"\x73")
    flipped = bytearray(base64.b64decode(SIG2))
    flipped[5] ^= 1
    assert not v.verify(PUB2, base64.b64encode(bytes(flipped)).decode(), b"\x72")
    assert not v.verify(PUB2, "no es base64", b"\x72")
    assert not v.verify(base64.b64encode(b"corta").decode(), SIG2, b"\x72")


def test_cli_says_coincide_for_the_built_in_key_and_refuses_another(monkeypatch, capsys):
    pub, _ = _sign(b"a" * 32, b"")
    monkeypatch.setattr(v, "sign_file", lambda su, kf, path: (_sign(b"a" * 32, path.read_bytes())[1], "1"))
    args = ["--sign-update", "x", "--key-file", "y"]
    monkeypatch.setattr(v, "CLAVE_PUBLICA", pub)
    assert v.main(args) == 0
    assert capsys.readouterr().out.strip() == "coincide"
    # a secret that is another key signs fine, but Hunter would reject it
    monkeypatch.setattr(v, "sign_file", lambda su, kf, path: (_sign(b"b" * 32, path.read_bytes())[1], "1"))
    assert v.main(args) == 1
    assert "no coincide" in capsys.readouterr().out
