"""The browser's key for the server tests: the ECDSA P-256 signing that phone_ui.KEY_SCRIPT does with WebCrypto, done
in Python so the server's checks meet real signatures without a browser (tests/test_phone_key_browser.py drives the
real one). Signing with plain big integers leaks timing; these keys are throwaway and never leave the test.
"""
import base64
import hashlib
import secrets

from tooling import p256, phone


def _affine(point):
    x, y, z = point
    inverse = pow(z, -1, p256.P)
    return x * inverse * inverse % p256.P, y * inverse * inverse * inverse % p256.P


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class Key:
    def __init__(self):
        self.secret = secrets.randbelow(p256.N - 1) + 1
        x, y = _affine(p256._multiply(self.secret, p256.G))
        self.raw = b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")

    def sign(self, *parts):
        """r ‖ s over phone.SIGNED and `parts`, one per line: the text the page script signs."""
        e = int.from_bytes(hashlib.sha256("\n".join((phone.SIGNED, *parts)).encode("utf-8")).digest(), "big")
        while True:
            k = secrets.randbelow(p256.N - 1) + 1
            r = _affine(p256._multiply(k, p256.G))[0] % p256.N
            s = pow(k, -1, p256.N) * (e + r * self.secret) % p256.N
            if r and s:
                return r.to_bytes(32, "big") + s.to_bytes(32, "big")
