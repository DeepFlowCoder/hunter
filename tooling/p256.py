"""p256.py — ECDSA P-256 with SHA-256, verification only, standard library only.

A phone paired in the browser signs with a key WebCrypto made and will not export (tooling/phone.py); the Mac keeps
only the public point and checks signatures here. Verification handles nothing secret, so plain big-integer
arithmetic with its data-dependent timing is fine; a signing key would need constant-time code, which is why this
module signs nothing.

Formats are WebCrypto's: a public key is `exportKey("raw")`, the 65-byte uncompressed point 0x04 ‖ x ‖ y; a
signature is `sign({name: "ECDSA", hash: "SHA-256"})`, the 64-byte r ‖ s (IEEE P1363, not DER).
Curve constants: SEC 2 v2 §2.4.2 (secp256r1), the same as NIST FIPS 186-5's P-256.
"""
import hashlib

P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
     0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)
KEY_BYTES = 65
SIGNATURE_BYTES = 64

Jacobian = tuple[int, int, int]


def public_key(raw):
    """The affine point of a raw public key, or ValueError: wrong length or prefix, coordinates out of range, or a
    point off the curve (the cofactor is 1, so every point on it is in the signing group)."""
    if not isinstance(raw, bytes) or len(raw) != KEY_BYTES or raw[0] != 4:
        raise ValueError("not an uncompressed P-256 point")
    x, y = int.from_bytes(raw[1:33], "big"), int.from_bytes(raw[33:], "big")
    if x >= P or y >= P or (y * y - (x * x * x - 3 * x + B)) % P:
        raise ValueError("not a point on P-256")
    return x, y


def _double(p: Jacobian | None) -> Jacobian | None:
    if p is None or p[1] == 0:
        return None
    x, y, z = p
    yy = y * y % P
    s = 4 * x * yy % P
    zz = z * z % P
    m = 3 * (x - zz) * (x + zz) % P  # 3x² + a·z⁴ with a = -3
    x3 = (m * m - 2 * s) % P
    return x3, (m * (s - x3) - 8 * yy * yy) % P, 2 * y * z % P


def _add(p: Jacobian | None, q: Jacobian | None) -> Jacobian | None:
    if p is None:
        return q
    if q is None:
        return p
    x1, y1, z1 = p
    x2, y2, z2 = q
    z1z1, z2z2 = z1 * z1 % P, z2 * z2 % P
    u1, u2 = x1 * z2z2 % P, x2 * z1z1 % P
    s1, s2 = y1 * z2 * z2z2 % P, y2 * z1 * z1z1 % P
    if u1 == u2:
        return _double(p) if s1 == s2 else None
    h, r = (u2 - u1) % P, (s2 - s1) % P
    hh = h * h % P
    hhh, v = h * hh % P, u1 * hh % P
    x3 = (r * r - hhh - 2 * v) % P
    return x3, (r * (v - x3) - s1 * hhh) % P, h * z1 * z2 % P


def _multiply(k, point) -> Jacobian | None:
    result, addend = None, (point[0], point[1], 1)
    while k:
        if k & 1:
            result = _add(result, addend)
        addend = _double(addend)
        k >>= 1
    return result


def verify(point, message, signature):
    """Whether `signature` (r ‖ s) is a valid ECDSA P-256 SHA-256 signature of `message` under the affine `point`."""
    if not isinstance(signature, bytes) or len(signature) != SIGNATURE_BYTES:
        return False
    r, s = int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")
    if not (0 < r < N and 0 < s < N):
        return False
    e = int.from_bytes(hashlib.sha256(message).digest(), "big")  # 256 bits, as long as N: nothing to truncate
    w = pow(s, -1, N)
    total = _add(_multiply(e * w % N, G), _multiply(r * w % N, point))
    if total is None:
        return False
    x, _, z = total
    return x * pow(z * z, -1, P) % P % N == r
