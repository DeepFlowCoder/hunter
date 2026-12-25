"""phone_keys.py — the iPhone app's keys on the Mac, and the two proofs built on them.

Another account on the same Mac can listen on Hunter's loopback port while Hunter is off, and `tailscale serve`
then hands it the phone's requests with valid TLS. So the app never sends anything that works twice:

1. Before anything else it sends a challenge (`GET /api/reto`) with a fresh nonce. Only the Mac that paired it
   holds the device's keys, so only that Mac can answer with `proof()`. The answer also names this server run
   (`server`, random per start) and the Mac's clock.
2. Every request it then makes carries `Authorization: Hunter dispositivo=, hora=, nonce=, servidor=, firma=`:
   an HMAC over the method, the request target, the time, the nonce and the server run. `verify()` refuses an
   old time, another server run and a nonce it has already seen, so a copied request opens nothing.

Each app pairing mints two random keys for its device: `app` (the phone keeps it behind Face ID; it opens a
session) and `extensiones` (the widget, the notice and the share sheet can read it; it opens only
phone_ui.EXTENSION_ROUTES). The Mac keeps every device's keys in ONE login Keychain item, read once per server
run and kept in memory, never in a file: phone.json only says which devices are paired. One item rather than one
per device so the erase in Ajustes (paquete.key_services) names it, and every write keeps only the devices the
caller says are still paired. The item's value is standard base64 of the JSON, because the Keychain wrapper only
stores [A-Za-z0-9._~+/=-].

The canonical texts are shared with ios/HunterCore/Sources/HunterCore/Signing.swift and pinned by the vectors in
ios/HunterCore/Tests/HunterCoreTests/Fixtures/signing.json, which both test suites read.
"""
import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import threading
import time

try:
    import gmail_alerts
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import gmail_alerts

SERVICE = "job-search-as-a-process.telefono"
ACCOUNT = "llaves"
PURPOSES = ("app", "extensiones")
# Seconds a signed request stays acceptable on either side of the Mac's clock; the phone signs with the clock the
# challenge's answer gave it, so only the trip itself counts. Nonces are remembered for as long as this.
WINDOW = 300

ID_RX = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
NONCE_RX = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
SIGNATURE_RX = re.compile(r"^[A-Za-z0-9_-]{43}$")
_HEADER_RX = re.compile(r"^Hunter dispositivo=([A-Za-z0-9_-]{1,32}), hora=([0-9]{1,12}), nonce=([A-Za-z0-9_-]{16,64}), "
                        r"servidor=([A-Za-z0-9_-]{1,64}), firma=([A-Za-z0-9_-]{43})$")


class Unavailable(Exception):
    """The Keychain could not be read or written (locked, timed out, refused)."""


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64url(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def proof_text(purpose, device, nonce, server, at):
    return f"hunter-mac-v1\n{purpose}\n{device}\n{nonce}\n{server}\n{at}"


def request_text(purpose, device, method, target, at, nonce, server):
    return f"hunter-request-v1\n{purpose}\n{device}\n{method}\n{target}\n{at}\n{nonce}\n{server}"


def sign(key, text):
    return b64url(hmac.new(key, text.encode("utf-8"), hashlib.sha256).digest())


def parse_header(value):
    """`Authorization: Hunter …` -> {device, time, nonce, server, signature}, or None for anything else."""
    found = _HEADER_RX.match(value or "")
    if not found:
        return None
    device, at, nonce, server, signature = found.groups()
    return {"device": device, "time": int(at), "nonce": nonce, "server": server, "signature": signature}


class Store:
    def __init__(self, keychain=None, clock=time.time):
        self.keychain = keychain or gmail_alerts.Keychain(service=SERVICE)
        self.clock = clock
        self.server = secrets.token_urlsafe(16)
        self._keys = None  # {device: {"app": bytes, "extensiones": bytes}} once read
        self._io = threading.Lock()  # one Keychain read or write at a time, and the cache with it
        self._seen = {}  # (device, nonce) -> when it may be forgotten
        self._seen_lock = threading.Lock()

    # ---- the Keychain item ----
    def _read(self):
        """Called with self._io held. A value that does not parse counts as no keys: those phones pair again."""
        if self._keys is not None:
            return self._keys
        try:
            stored = self.keychain.get(ACCOUNT)
        except gmail_alerts.GmailError as e:
            raise Unavailable(str(e)) from None
        keys = {}
        if stored:
            try:
                data = json.loads(base64.b64decode(stored, validate=True))
                for device, pair in (data.get("dispositivos") or {}).items():
                    if ID_RX.match(device) and all(isinstance(pair.get(p), str) for p in PURPOSES):
                        keys[device] = {p: unb64url(pair[p]) for p in PURPOSES}
            except (ValueError, TypeError, AttributeError, binascii.Error):
                keys = {}
        self._keys = keys
        return keys

    def _write(self, keys):
        """Called with self._io held; the cache changes only once the Keychain took the new value."""
        try:
            if keys:
                data = {"v": 1, "dispositivos": {d: {p: b64url(k[p]) for p in PURPOSES} for d, k in keys.items()}}
                self.keychain.set(ACCOUNT, base64.b64encode(json.dumps(data, sort_keys=True).encode()).decode())
            else:
                self.keychain.delete(ACCOUNT)
        except gmail_alerts.GmailError as e:
            raise Unavailable(str(e)) from None
        self._keys = keys

    def mint(self, device, keep):
        """New keys for `device`, kept beside those of `keep` (the devices still paired; any other is dropped).
        Returns (app key, extensions key) as base64url: they leave the Mac once, in the pairing's answer."""
        fresh = {p: secrets.token_bytes(32) for p in PURPOSES}
        keep = set(keep)
        with self._io:
            current = self._read()
            keys = {d: k for d, k in current.items() if d in keep and d != device}
            keys[device] = fresh
            self._write(keys)
        return b64url(fresh["app"]), b64url(fresh["extensiones"])

    def keep_only(self, keep):
        """Forgets the keys of every device not in `keep`; writes only when that drops something."""
        keep = set(keep)
        with self._io:
            current = self._read()
            keys = {d: k for d, k in current.items() if d in keep}
            if len(keys) != len(current):
                self._write(keys)

    def _key(self, device, purpose):
        with self._io:
            return (self._read().get(device) or {}).get(purpose)

    # ---- the two proofs ----
    def proof(self, device, purpose, nonce):
        """The challenge's answer {servidor, hora, firma}, or None when this Mac holds no key for the device."""
        key = self._key(device, purpose)
        if key is None:
            return None
        at = int(self.clock())
        return {"servidor": self.server, "hora": at,
                "firma": sign(key, proof_text(purpose, device, nonce, self.server, at))}

    def verify(self, signed, purpose, method, target):
        """True once for a request signed with the device's key for this server run, inside WINDOW."""
        now = self.clock()
        if (signed["server"] != self.server or abs(signed["time"] - now) > WINDOW
                or not SIGNATURE_RX.match(signed["signature"])):
            return False
        key = self._key(signed["device"], purpose)
        if key is None:
            return False
        wanted = sign(key, request_text(purpose, signed["device"], method, target, signed["time"],
                                        signed["nonce"], self.server))
        if not hmac.compare_digest(wanted, signed["signature"]):
            return False
        seen = (signed["device"], signed["nonce"])
        with self._seen_lock:
            self._seen = {k: until for k, until in self._seen.items() if until > now}
            if seen in self._seen:
                return False
            self._seen[seen] = signed["time"] + WINDOW
        return True
