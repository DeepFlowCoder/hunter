#!/usr/bin/env python3
"""phone.py — phone access over Tailscale: opt-in state, never a weaker check.

The app keeps listening on 127.0.0.1 only. The person themself runs
`tailscale serve` once (docs/telefono.md has the exact commands, including
checking what else is already served first) so the tailnet hostname reaches
that same loopback port. This module only decides which hostname the app
then accepts, and that decision is exact-match, never a suffix or wildcard.

State lives in data/phone.json (gitignored, per Mac: datos_zip.MACHINE_FILES):
  {"enabled": bool, "host": "mac-ejemplo.colas-alfa.ts.net",
   "devices": [{"id", "label", "hash", "ext_hash"?, "paired_at", "last_seen"}]}

A device's credential (secrets.token_urlsafe(32)) leaves the Mac once, as the
phone's own cookie; only its SHA-256 is stored, so this file alone cannot sign
anyone in. A device that goes DEVICE_DAYS without use expires.

The iPhone app's pairing also mints an extensions credential for the same device (`ext_hash`, again only the
SHA-256). It is not a session: it opens only the routes phone_ui.EXTENSION_ROUTES lists, and it is listed, revoked
and expired with its device because it lives in the device's record.

`apns_token` is the iPhone app's push address (tooling/apns.py). It lives in the device's record, so unlinking,
expiring or turning access off drops it with the device; Apple answering 410 drops it alone (`drop_token`).

Pairing tokens and codes are NOT here: like the desktop entry link they live in the
server's memory, single-use and short-lived (tooling/phone_pairing.py).
"""
import datetime
import hashlib
import json
import os
import re
import secrets
import threading

try:
    import discover
    import state_file
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, state_file

STATE_PATH = os.environ.get("PHONE_STATE") or os.path.join(discover.ROOT, "data", "phone.json")

DEVICE_DAYS = 90
DEVICE_MAX_AGE = DEVICE_DAYS * 86400
LABEL_MAX = 40
# Every read-modify-write of the state takes this; touch() runs on requests that hold no other lock.
LOCK = threading.RLock()

_HOST_RX = re.compile(r"^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
                      r"(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")


def load(path=None):
    """The phone state; a missing file is empty, an unreadable one raises state_file.Unreadable."""
    return state_file.read(path or STATE_PATH, {})


def load_for_write(path=None):
    """The phone state for a write path: a file that fails to parse is moved aside and a fresh one starts."""
    return state_file.read_for_write(path or STATE_PATH, {})


def shown(path=None):
    """The state for a read-only check: an unreadable file turns phone access off instead of failing."""
    try:
        return load(path)
    except state_file.Unreadable:
        return {}


def save(state, path=None):
    state_file.write(path or STATE_PATH, json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))


def valid_host(text):
    """The exact tailnet hostname the person types -> normalized, or ValueError.

    Accepts only a bare dotted hostname: no scheme, port, path or userinfo, so
    the Host-header comparison later is one exact string and nothing else.
    A MagicDNS machine name is <machine>.<tailnet>.ts.net; <tailnet>.ts.net
    alone names the network, which no device answers, so its pairing QR would
    open nothing.
    """
    host = (text or "").strip().lower().rstrip(".")
    if not host or not _HOST_RX.match(host):
        raise ValueError("Escribe solo el nombre de tu Mac en la tailnet, por ejemplo "
                         "mac-ejemplo.colas-alfa.ts.net (sin https:// ni puerto).")
    labels = host.split(".")
    if labels[-2:] == ["ts", "net"] and len(labels) < 4:
        raise ValueError(f"{host} es el nombre de tu red privada, no el de tu Mac, y el QR no abriría. "
                         f"Escribe el nombre completo, con el de tu Mac delante: por ejemplo mac-ejemplo.{host}. "
                         "Sale en tailscale serve status, sin https://.")
    return host


def enable(host, path=None):
    with LOCK:
        state = load_for_write(path)
        state.update({"enabled": True, "host": valid_host(host)})
        save(state, path)
        return state


def disable(path=None):
    """Access off: every paired device goes too, so turning it on again needs a new pairing."""
    with LOCK:
        state = load_for_write(path)
        state["enabled"] = False
        state["devices"] = []
        state.pop("paired_at", None)
        save(state, path)
        return state


# ---- paired devices ----

def digest(credential):
    return hashlib.sha256(credential.encode("utf-8", "surrogatepass")).hexdigest()


def label_for(user_agent):
    """A coarse name from the browser's own User-Agent; nothing else of it is kept."""
    ua = user_agent or ""
    for needle, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android")):
        if needle in ua:
            return name
    return "Teléfono"


def _day(text):
    try:
        return datetime.datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def expired(device, now):
    """A device with no readable last_seen counts as expired: nothing proves it was used."""
    seen = _day(device.get("last_seen") or device.get("paired_at"))
    return seen is None or (now - seen).total_seconds() > DEVICE_MAX_AGE


def devices(state, now=None):
    """The paired devices still within their 90 days, as stored."""
    now = now or datetime.datetime.now()
    return [d for d in state.get("devices") or [] if isinstance(d, dict) and d.get("hash") and not expired(d, now)]


def _new_device(label, extensions, path, now):
    now = now or datetime.datetime.now()
    credential = secrets.token_urlsafe(32)
    stamp = now.isoformat(timespec="seconds")
    device = {"id": secrets.token_urlsafe(6), "label": (label or "Teléfono")[:LABEL_MAX], "hash": digest(credential),
              "paired_at": stamp, "last_seen": stamp}
    ext_credential = None
    if extensions:
        ext_credential = secrets.token_urlsafe(32)
        device["ext_hash"] = digest(ext_credential)
    with LOCK:
        state = load_for_write(path)
        state["devices"] = devices(state, now) + [device]
        state.pop("paired_at", None)
        save(state, path)
    return credential, ext_credential, device


def add_device(label, path=None, now=None):
    """Pairs one device: returns (credential, device). The credential is not kept anywhere on the Mac."""
    credential, _, device = _new_device(label, False, path, now)
    return credential, device


def add_app_device(label, path=None, now=None):
    """Pairs the iPhone app: returns (credential, extensions_credential, device); neither credential is kept."""
    return _new_device(label, True, path, now)


def extension_device(state, credential, now=None):
    """The live device an extensions credential belongs to, or None. Compared on SHA-256, with no early exit."""
    if not credential:
        return None
    wanted = digest(credential)
    found = None
    for device in devices(state, now):
        if device.get("ext_hash") and secrets.compare_digest(device["ext_hash"], wanted):
            found = device
    return found


TOKEN_RX = re.compile(r"^[0-9a-f]{64,200}$")


def _with_device(device_id, path, change):
    """Applies `change(device)` to one live record under the lock and saves when it returned True."""
    with LOCK:
        state = load_for_write(path)
        for device in state.get("devices") or []:
            if isinstance(device, dict) and device.get("id") == device_id:
                if change(device):
                    save(state, path)
                    return True
                return False
    return False


def set_token(device_id, token, path=None):
    """Keeps the push address Apple gave the app; ValueError when it is not a hex device token."""
    token = (token or "").strip().lower()
    if not TOKEN_RX.match(token):
        raise ValueError("Dirección de aviso no válida.")

    def change(device):
        device["apns_token"] = token
        return True
    return _with_device(device_id, path, change)


def clear_token(device_id, path=None):
    """The person turned notices off on that iPhone."""
    return _with_device(device_id, path, lambda d: d.pop("apns_token", None) is not None)


def drop_token(device_id, token, path=None):
    """Apple said the address is gone (410). Only that address: an app that already sent a fresh one keeps it."""
    return _with_device(device_id, path, lambda d: d.get("apns_token") == token and bool(d.pop("apns_token")))


def tokens(state, now=None):
    """(device id, push address) of every live device that allowed notices."""
    return [(d["id"], d["apns_token"]) for d in devices(state, now) if d.get("apns_token")]


def remove_device(device_id, path=None):
    """Unlinks one device; returns whether it was there."""
    with LOCK:
        state = load_for_write(path)
        rest = [d for d in state.get("devices") or [] if isinstance(d, dict) and d.get("id") != device_id]
        found = len(rest) != len(state.get("devices") or [])
        if found:
            state["devices"] = rest
            save(state, path)
        return found


def remove_all_devices(path=None):
    with LOCK:
        state = load_for_write(path)
        state["devices"] = []
        state.pop("paired_at", None)
        save(state, path)


def touch(device_id, path=None, now=None):
    """Writes last_seen at most once a day; returns True when it wrote, so the cookie's 90 days can slide with it."""
    now = now or datetime.datetime.now()
    with LOCK:
        try:
            state = load_for_write(path)
        except state_file.Unreadable:
            return False
        for device in state.get("devices") or []:
            if isinstance(device, dict) and device.get("id") == device_id:
                seen = _day(device.get("last_seen"))
                if seen is not None and seen.date() == now.date():
                    return False
                device["last_seen"] = now.isoformat(timespec="seconds")
                try:
                    save(state, path)
                except OSError:
                    return False  # a stamp that cannot be written must not become a phone outage; it retries next request
                return True
    return False


def allowed_hosts(state, port):
    """Host-header values the app answers to: loopback always, the paired
    tailnet hostname (with and without the 443 `tailscale serve` proxies from)
    only while phone access is on."""
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if state.get("enabled") and state.get("host"):
        hosts |= {state["host"], f"{state['host']}:443"}
    return hosts


def allowed_origins(state, port):
    origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    if state.get("enabled") and state.get("host"):
        origins.add(f"https://{state['host']}")
    return origins


def pairing_url(state, token):
    return f"https://{state['host']}/emparejar?t={token}"
