"""Helpers and fixtures of test_phone_app.py that other test files share; imported from here, never from the test file."""
import http.client
import json
from tests.support_phone import HOST, _mac_on


def call(running, method, path, body=None, host=HOST, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", running.app.port, timeout=10)
    h = {"Host": host, **(headers or {})}
    raw = None
    if body is not None:
        raw = json.dumps(body)
        h.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=raw, headers=h)
    r = conn.getresponse()
    text = r.read().decode("utf-8")
    conn.close()
    return r.status, (json.loads(text) if text.startswith("{") else text)


def mint(running, b, csrf):
    b.post("/telefono/emparejar", dict(csrf=csrf))
    return running.app.pairing[0], running.app.pairing_code[0]


def pair(running, how="t"):
    b, csrf = _mac_on(running)
    token, code = mint(running, b, csrf)
    body = {"t": token} if how == "t" else {"codigo": code}
    status, got = call(running, "POST", "/api/emparejar", body)
    assert status == 200, got
    assert call(running, "POST", "/api/emparejar", body)[0] == 403  # the same token or code, spent by the first use
    return b, csrf, got
