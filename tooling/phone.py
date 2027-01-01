#!/usr/bin/env python3
"""phone.py — phone access over Tailscale: opt-in state, never a weaker check.

The app keeps listening on 127.0.0.1 only. The person themself runs
`tailscale serve` once (docs/telefono.md has the exact commands, including
checking what else is already served first) so the tailnet hostname reaches
that same loopback port. This module only decides which hostname the app
then accepts, and that decision is exact-match, never a suffix or wildcard.

State lives in data/phone.json (gitignored, per Mac: datos_zip.MACHINE_FILES):
  {"enabled": bool, "host": "mac-ejemplo.colas-alfa.ts.net",
   "devices": [{"id", "label", "key" | "signed": true, "paired_at", "last_seen"}]}

A phone paired in the browser (Safari or the home-screen web app) is `key`: the public half, base64url, of an
ECDSA P-256 key its browser made and will not export. It signs in by signing a fresh challenge of the running
server (phone_ui), so nothing it sends can open a session later, and this file holds nothing that signs anyone in.
A browser record of the earlier pairing (a `hash` alone: the SHA-256 of a 90-day cookie the phone sent as is to
whatever answered on the Mac's port) is no longer a device: that phone pairs again. A device that goes DEVICE_DAYS
without use expires.

The iPhone app's device is `signed`: it holds no credential here at all. Its keys live in the Keychain
(tooling/phone_keys.py) and every request it makes is signed and single-use. A record of the app's earlier
pairing (a `hash` beside an `ext_hash`, a fixed credential the app sent as is) is no longer a device: that
phone pairs again.

`apns_token` is the iPhone app's push address (tooling/apns.py). It lives in the device's record, so unlinking,
expiring or turning access off drops it with the device; Apple answering 410 drops it alone (`drop_token`).

Pairing tokens and codes are NOT here: like the desktop entry link they live in the
server's memory, single-use and short-lived (tooling/phone_pairing.py).
"""
import base64
import datetime
import json
import os
import re
import secrets
import threading

from tooling import discover, p256, state_file

STATE_PATH = os.environ.get("PHONE_STATE") or os.path.join(discover.ROOT, "data", "phone.json")

DEVICE_DAYS = 90
DEVICE_MAX_AGE = DEVICE_DAYS * 86400
LABEL_MAX = 40
KEY_RX = re.compile(r"^[A-Za-z0-9_-]{87}$")  # 65 bytes of base64url without its padding
SIGNATURE_RX = re.compile(r"^[A-Za-z0-9_-]{86}$")  # 64 bytes
# The first line of every text a browser key signs (phone_ui.KEY_SCRIPT writes the same), so a signature made for
# this can never pass for anything else the key might sign.
SIGNED = "hunter-telefono-v1"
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


def _paired(device):
    return isinstance(device, dict) and (bool(device.get("key")) or device.get("signed") is True)


def devices(state, now=None):
    """The paired devices still within their 90 days, as stored: browsers by their public key, the app as `signed`."""
    now = now or datetime.datetime.now()
    return [d for d in state.get("devices") or [] if _paired(d) and not expired(d, now)]


def new_device_id():
    return secrets.token_urlsafe(6)


def encode_key(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def decode_key(text):
    """A browser's raw public key from its base64url text, or ValueError: anything but a point on P-256 is refused."""
    if not isinstance(text, str) or not KEY_RX.match(text):
        raise ValueError("not a public key")
    raw = base64.urlsafe_b64decode(text + "=")
    p256.public_key(raw)
    return raw


def signed(key, signature, *parts):
    """Whether `signature` (base64url r ‖ s) is the browser key's signature of SIGNED and `parts`, one per line.
    `key` is the device's stored base64url public key; a damaged one verifies nothing."""
    if not isinstance(signature, str) or not SIGNATURE_RX.match(signature):
        return False
    try:
        point = p256.public_key(decode_key(key))
    except ValueError:
        return False
    text = "\n".join((SIGNED, *parts)).encode("utf-8")
    return p256.verify(point, text, base64.urlsafe_b64decode(signature + "=="))


def _add(device, path, now):
    stamp = now.isoformat(timespec="seconds")
    device.update({"paired_at": stamp, "last_seen": stamp})
    with LOCK:
        state = load_for_write(path)
        state["devices"] = devices(state, now) + [device]
        state.pop("paired_at", None)
        save(state, path)
    return device


def add_device(label, device_id, key, path=None, now=None):
    """Pairs one browser under the id its key signed for; `key` is the raw public point decode_key returned."""
    return _add({"id": device_id, "label": (label or "Teléfono")[:LABEL_MAX], "key": encode_key(key)},
                path, now or datetime.datetime.now())


def key_device(state, device_id, now=None):
    """The live browser device with this id while access is on, or None."""
    if not (state.get("enabled") and state.get("host")) or not device_id:
        return None
    for device in devices(state, now):
        if device.get("key") and device.get("id") == device_id:
            return device
    return None


def add_app_device(label, device_id, path=None, now=None):
    """Records the iPhone app's pairing under the id its keys were minted for (phone_keys.Store.mint)."""
    return _add({"id": device_id, "label": (label or "Teléfono")[:LABEL_MAX], "signed": True},
                path, now or datetime.datetime.now())


def app_device(state, device_id, now=None):
    """The live signed device with this id while access is on, or None."""
    if not (state.get("enabled") and state.get("host")) or not device_id:
        return None
    for device in devices(state, now):
        if device.get("signed") is True and device.get("id") == device_id:
            return device
    return None


def app_device_ids(state, now=None):
    """Ids of the signed devices still paired: the only ones whose keys the Keychain keeps."""
    if not state.get("enabled"):
        return []
    return [d["id"] for d in devices(state, now) if d.get("signed") is True and d.get("id")]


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


def address(state):
    """The Mac's tailnet https address while phone access is on (a Web-application Gmail credential registers it), or
    None."""
    return f"https://{state['host']}/" if state.get("enabled") and state.get("host") else None
