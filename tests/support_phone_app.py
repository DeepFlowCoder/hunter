"""Helpers and fixtures of test_phone_app.py that other test files share; imported from here, never from the test file."""
from tests.phone_app_client import AppPhone, raw
from tests.support_phone import HOST, _mac_on


def call(running, method, path, body=None, host=HOST, headers=None):
    return raw(running.app.port, method, path, body, host, headers)[:2]


def mint(running, b, csrf):
    b.post("/telefono/emparejar", dict(csrf=csrf))
    return running.app.pairing[0], running.app.pairing_code[0]


def pair(running, how="t"):
    """Pairs the stand-in app: (Mac browser, csrf, AppPhone)."""
    b, csrf = _mac_on(running)
    token, code = mint(running, b, csrf)
    body = {"t": token} if how == "t" else {"codigo": code}
    status, got = call(running, "POST", "/api/emparejar", body)
    assert status == 200, got
    assert call(running, "POST", "/api/emparejar", body)[0] == 403  # the same token or code, spent by the first use
    return b, csrf, AppPhone(running.app.port, got)
