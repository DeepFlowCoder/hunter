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
import os
import re

try:
    import discover
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover

STATE_PATH = os.environ.get("PHONE_STATE") or os.path.join(discover.ROOT, "data", "phone.json")

_HOST_RX = re.compile(r"^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
                      r"(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")


def load(path=None):
    import json
    try:
        with open(path or STATE_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(state, path=None):
    import json
    discover._write_atomic(path or STATE_PATH, json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))


def valid_host(text):
    """The exact tailnet hostname the person types -> normalized, or ValueError.

    Accepts only a bare dotted hostname: no scheme, port, path or userinfo, so
    the Host-header comparison later is one exact string and nothing else.
    """
    host = (text or "").strip().lower().rstrip(".")
    if not host or not _HOST_RX.match(host):
        raise ValueError("Escribe solo el nombre de tu Mac en la tailnet, por ejemplo "
                         "mac-ejemplo.colas-alfa.ts.net (sin https:// ni puerto).")
    return host


def enable(host, path=None):
    state = load(path)
    state.update({"enabled": True, "host": valid_host(host)})
    save(state, path)
    return state


def disable(path=None):
    state = load(path)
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
