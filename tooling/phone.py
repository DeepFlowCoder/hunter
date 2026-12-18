#!/usr/bin/env python3
"""phone.py — phone access over Tailscale: opt-in state, never a weaker check.

The app keeps listening on 127.0.0.1 only. The person themself runs
`tailscale serve` once (docs/telefono.md has the exact commands, including
checking what else is already served first) so the tailnet hostname reaches
that same loopback port. This module only decides which hostname the app
then accepts, and that decision is exact-match, never a suffix or wildcard.

State is non-secret and lives in data/phone.json (gitignored):
  {"enabled": bool, "host": "mac-ejemplo.colas-alfa.ts.net", "paired_at": "..."}

Pairing tokens are NOT here: like the desktop entry link they live in the
server's memory, single-use and short-lived (tooling/app.py).
"""
import json
import os
import re

try:
    import discover
    import state_file
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, state_file

STATE_PATH = os.environ.get("PHONE_STATE") or os.path.join(discover.ROOT, "data", "phone.json")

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
    state = load_for_write(path)
    state.update({"enabled": True, "host": valid_host(host)})
    save(state, path)
    return state


def disable(path=None):
    state = load_for_write(path)
    state["enabled"] = False
    save(state, path)
    return state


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
