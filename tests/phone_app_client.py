"""A stand-in for the iPhone app's side of the phone door (ios/HunterCore Signing.swift and MacLink.swift).

It builds the challenge and the signed requests with its own hmac code, apart from tooling/phone_keys.py, so the
server's checks meet a client they share nothing with; tests/test_phone_keys.py pins both to the same vectors.
"""
import base64
import hashlib
import hmac
import http.client
import json
import secrets

from tests.support_phone import HOST


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64url(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def mac(key, text):
    return b64url(hmac.new(key, text.encode("utf-8"), hashlib.sha256).digest())


def raw(port, method, path, body=None, host=HOST, headers=None):
    """(status, JSON or text, response headers) of one request."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {"Host": host, **(headers or {})}
    data = None
    if body is not None:
        data = json.dumps(body)
        h.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=data, headers=h)
    r = conn.getresponse()
    text = r.read().decode("utf-8")
    conn.close()
    return r.status, (json.loads(text) if text.startswith("{") else text), dict(r.getheaders())


class AppPhone:
    def __init__(self, port, paired, host=HOST):
        self.port, self.host = port, host
        self.device = paired["dispositivo"]
        self.keys = {"app": unb64url(paired["llave_app"]), "extensiones": unb64url(paired["llave_extensiones"])}
        self.last = None  # the Authorization header of the newest signed request, as sent

    def challenge(self, purpose, nonce=None):
        """(status, answer): the Mac's answer, checked against the key the phone holds, or None."""
        nonce = nonce or b64url(secrets.token_bytes(18))
        status, answer, _ = raw(self.port, "GET", f"/api/reto?dispositivo={self.device}&nonce={nonce}&uso={purpose}",
                                host=self.host)
        if status != 200:
            return status, None
        text = f"hunter-mac-v1\n{purpose}\n{self.device}\n{nonce}\n{answer['servidor']}\n{answer['hora']}"
        assert hmac.compare_digest(mac(self.keys[purpose], text), answer["firma"]), "the Mac proved it holds the key"
        return status, answer

    def header(self, purpose, method, target, server, at, nonce=None, key=None):
        nonce = nonce or b64url(secrets.token_bytes(18))
        text = f"hunter-request-v1\n{purpose}\n{self.device}\n{method}\n{target}\n{at}\n{nonce}\n{server}"
        signature = mac(key or self.keys[purpose], text)
        return f"Hunter dispositivo={self.device}, hora={at}, nonce={nonce}, servidor={server}, firma={signature}"

    def call(self, method, path, body=None, purpose="extensiones", key=None):
        """Challenge first, then the signed request: (status, answer). A refused challenge sends nothing else."""
        status, proof = self.challenge(purpose)
        if proof is None:
            return status, None
        self.last = self.header(purpose, method, path, proof["servidor"], proof["hora"], key=key)
        return raw(self.port, method, path, body, self.host, {"Authorization": self.last})[:2]

    def resend(self, method, path, body=None, header=None):
        """The newest signed request (or `header`) sent again as is."""
        return raw(self.port, method, path, body, self.host, {"Authorization": header or self.last})[:2]

    def session(self):
        """A session opened with the app key: (status, answer {cookie, sesion})."""
        return self.call("POST", "/api/sesion", purpose="app")
