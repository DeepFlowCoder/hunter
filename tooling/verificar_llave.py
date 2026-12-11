#!/usr/bin/env python3
"""Checks that the update key held as the release secret is the one Hunter trusts, without showing it.

    python3 tooling/verificar_llave.py --sign-update <sign_update> --key-file <llave>

Signs a throwaway file with Sparkle's own `sign_update` and verifies the signature against
`actualizaciones.CLAVE_PUBLICA`, the key built into every Hunter. Prints only «coincide» or «no coincide»; a
mismatch exits 1, because an app would then reject every update the workflow signs. The Ed25519 check is the
RFC 8032 reference algorithm in plain Python so the runner needs no extra package.
"""
import argparse
import base64
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from actualizaciones import CLAVE_PUBLICA
    from lista_versiones import sign_file
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling.actualizaciones import CLAVE_PUBLICA
    from tooling.lista_versiones import sign_file

P = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, P - 2, P) % P
I = pow(2, (P - 1) // 4, P)
BASE_Y = 4 * pow(5, P - 2, P) % P


def _x(y, sign):
    xx = (y * y - 1) * pow(D * y * y + 1, P - 2, P) % P
    x = pow(xx, (P + 3) // 8, P)
    if (x * x - xx) % P:
        x = x * I % P
    if (x * x - xx) % P:
        raise ValueError("not a point")
    return P - x if x & 1 != sign else x


BASE = (_x(BASE_Y, 0), BASE_Y, 1, _x(BASE_Y, 0) * BASE_Y % P)


def _add(a, b):
    A, B = (a[1] - a[0]) * (b[1] - b[0]) % P, (a[1] + a[0]) * (b[1] + b[0]) % P
    C, Dd = 2 * a[3] * b[3] * D % P, 2 * a[2] * b[2] % P
    E, F, G, H = B - A, Dd - C, Dd + C, B + A
    return (E * F % P, G * H % P, F * G % P, E * H % P)


def _mul(s, pt):
    q = (0, 1, 1, 0)
    while s:
        if s & 1:
            q = _add(q, pt)
        pt = _add(pt, pt)
        s >>= 1
    return q


def _decode(b):
    y = int.from_bytes(b, "little")
    sign, y = y >> 255, y & (2**255 - 1)
    x = _x(y, sign)
    return (x, y, 1, x * y % P)


def _eq(a, b):
    return (a[0] * b[2] - b[0] * a[2]) % P == 0 and (a[1] * b[2] - b[1] * a[2]) % P == 0


def verify(public_b64, signature_b64, data):
    """True when `signature_b64` is a valid Ed25519 signature of `data` under `public_b64`."""
    try:
        pub, sig = base64.b64decode(public_b64, validate=True), base64.b64decode(signature_b64, validate=True)
        if len(pub) != 32 or len(sig) != 64:
            return False
        a, r = _decode(pub), _decode(sig[:32])
        s = int.from_bytes(sig[32:], "little")
        if s >= L:
            return False
        h = int.from_bytes(hashlib.sha512(sig[:32] + pub + data).digest(), "little") % L
        return _eq(_mul(s, BASE), _add(r, _mul(h, a)))
    except ValueError:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sign-update", required=True)
    ap.add_argument("--key-file", required=True)
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        prueba = Path(tmp) / "prueba"
        prueba.write_bytes(b"Hunter: comprobacion de la llave de actualizaciones\n")
        try:
            firma, _ = sign_file(a.sign_update, a.key_file, prueba)
        except (SystemExit, OSError) as e:
            print(f"no coincide: sign_update no pudo firmar ({e})", file=sys.stderr)
            return 1
        ok = verify(CLAVE_PUBLICA, firma, prueba.read_bytes())
    print("coincide" if ok else "no coincide: el secreto no es la llave de CLAVE_PUBLICA")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
