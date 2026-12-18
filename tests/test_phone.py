import contextlib
import json
import os
import re

import pytest

from tooling import phone
from tooling.app import PORT
from tooling import qrcode_min
from tests.test_discover import env  # noqa: F401 (fixture used by running)
from tests.test_app import running  # noqa: F401 (fixture)


# ---- phone state and host validation ----

def test_host_validation_accepts_only_a_bare_dotted_hostname(tmp_path):
    assert phone.valid_host("  Mac-Ejemplo.Colas-Alfa.TS.Net. ") == "mac-ejemplo.colas-alfa.ts.net"
    for bad in ("", "sin-puntos", "https://mac.ts.net", "mac.ts.net:443", "user@mac.ts.net",
                "mac.ts.net/extra", "a..ts.net", "-mac.ts.net", "mac.-ts.net"):
        with pytest.raises(ValueError):
            phone.valid_host(bad)


def test_the_network_name_alone_is_refused_naming_the_full_name_to_type():
    # Reported bug: the tailnet's own name was accepted, and its pairing QR opened a site that cannot be reached.
    for network in ("colas-alfa.ts.net", "tail0a1b2c.ts.net"):
        with pytest.raises(ValueError, match=re.escape(f"mac-ejemplo.{network}")):
            phone.valid_host(network)
    assert phone.valid_host("mac-ejemplo.tail0a1b2c.ts.net") == "mac-ejemplo.tail0a1b2c.ts.net"


def test_allowed_hosts_and_origins_are_exact_and_opt_in(tmp_path):
    path = str(tmp_path / "phone.json")
    plain = phone.allowed_hosts(phone.load(path), PORT)
    assert plain == {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
    phone.enable("mac-ejemplo.colas-alfa.ts.net", path)
    state = phone.load(path)
    hosts = phone.allowed_hosts(state, PORT)
    assert hosts == {f"127.0.0.1:{PORT}", f"localhost:{PORT}",
                     "mac-ejemplo.colas-alfa.ts.net", "mac-ejemplo.colas-alfa.ts.net:443"}
    assert "https://mac-ejemplo.colas-alfa.ts.net" in phone.allowed_origins(state, PORT)
    assert "https://evil-mac-ejemplo.colas-alfa.ts.net" not in phone.allowed_hosts(state, PORT)
    phone.disable(path)
    assert phone.allowed_hosts(phone.load(path), PORT) == plain


def test_pairing_url_is_https_on_the_tailnet_host():
    url = phone.pairing_url({"host": "mac-ejemplo.colas-alfa.ts.net"}, "tok123")
    assert url == "https://mac-ejemplo.colas-alfa.ts.net/emparejar?t=tok123"


# ---- the QR code ----

def test_qr_matrix_structure():
    m = qrcode_min.matrix("x")  # version 1: no alignment patterns
    n = len(m)
    assert n == 21 and all(len(row) == n for row in m)
    finder = [[1, 1, 1, 1, 1, 1, 1], [1, 0, 0, 0, 0, 0, 1], [1, 0, 1, 1, 1, 0, 1],
              [1, 0, 1, 1, 1, 0, 1], [1, 0, 1, 1, 1, 0, 1], [1, 0, 0, 0, 0, 0, 1],
              [1, 1, 1, 1, 1, 1, 1]]
    for cy, cx in ((0, 0), (0, n - 7), (n - 7, 0)):
        assert [row[cx:cx + 7] for row in m[cy:cy + 7]] == finder
    assert m[n - 8][8] == 1  # dark module
    assert all(m[6][x] == int(x % 2 == 0) for x in range(8, n - 8))  # timing row
    assert all(m[y][6] == int(y % 2 == 0) for y in range(8, n - 8))  # timing column


def test_qr_format_info_is_the_known_constant_for_level_m_mask_0():
    m = qrcode_min.matrix("x", mask=0)
    bits = [m[i][8] for i in range(6)] + [m[7][8], m[8][8], m[8][7]] + [m[8][5 - i] for i in range(6)]
    value = sum(b << i for i, b in enumerate(bits))
    assert value == 0x5412  # (level M, mask 0): 101010000010010


def test_qr_refuses_an_overlong_payload():
    with pytest.raises(ValueError, match="demasiado largo"):
        qrcode_min.matrix("a" * 181)


def test_qr_svg_has_quiet_zone_and_escapes():
    markup = qrcode_min.svg('https://mac.ts.net/?t="x"')
    assert markup.startswith("<svg") and 'fill="#000"' in markup
    assert "&quot;" in markup and '"x"' not in markup.split("aria-label")[1].split(">")[0]


# ---- the app's pairing flow ----

def _fuentes_csrf(browser):
    return browser.csrf("/fuentes")


def test_phone_pairing_end_to_end(running, tmp_path):
    b = running.browser
    # off by default: the paired host is refused even before any session
    assert b.get("/", host="mac-ejemplo.colas-alfa.ts.net")[0] == 403
    assert b.get("/emparejar?t=x", host="mac-ejemplo.colas-alfa.ts.net")[0] == 403

    csrf = _fuentes_csrf(b)
    # host validation happens in the form
    b.post("/telefono/activar", dict(csrf=csrf, host="https://evil.example.com"))
    assert "Encendido" not in b.get("/ajustes/telefono")[2]

    b.post("/telefono/activar", dict(csrf=csrf, host="Mac-Ejemplo.Colas-Alfa.TS.net"))
    page = b.get("/ajustes/telefono")[2]
    assert "mac-ejemplo.colas-alfa.ts.net" in page and "Emparejar teléfono" in page

    # minting requires the session + CSRF token
    assert b.post("/telefono/emparejar", dict())[0] == 403
    assert b.post("/telefono/emparejar", dict(csrf=csrf))[0] == 303
    qr = b.get("/telefono")[2]
    assert "<svg" in qr and "emparejar?t=" in qr
    token = running.app.pairing[0]
    url = f"/emparejar?t={token}"

    # a wrong Host or a wrong token reaches nothing; a wrong token also spends the link
    assert b.get(url, host="evil.example.com")[0] == 403
    phone_browser = type(b)(running.app.port)
    assert phone_browser.get("/emparejar?t=wrong", host="mac-ejemplo.colas-alfa.ts.net")[0] == 403
    assert b.get("/telefono")[0] == 400  # spent by the wrong attempt: mint a fresh one

    # the real link works once, from the tailnet host, and pairs a phone session
    b.post("/telefono/emparejar", dict(csrf=csrf))
    token = running.app.pairing[0]
    url = f"/emparejar?t={token}"
    status, hdrs, _ = phone_browser.get(url, host="mac-ejemplo.colas-alfa.ts.net")
    assert status == 303 and "Set-Cookie" in hdrs
    assert phone_browser.get("/", host="mac-ejemplo.colas-alfa.ts.net")[0] == 200
    assert phone.load(running.app.phone_state)["paired_at"]
    assert b.get("/telefono")[0] == 400  # the link is spent

    # the paired phone can post with its own CSRF and tailnet Origin
    phone_csrf = phone_browser.csrf("/fuentes")
    assert phone_browser.post("/telefono/desvincular", dict(csrf=phone_csrf), host="mac-ejemplo.colas-alfa.ts.net",
                              headers={"Origin": "https://mac-ejemplo.colas-alfa.ts.net"})[0] == 303
    assert phone_browser.get("/", host="mac-ejemplo.colas-alfa.ts.net")[0] == 403  # sessions dropped
    assert phone.load(running.app.phone_state).get("paired_at") is None

    # turning access off closes the host again
    b.post("/telefono/apagar", dict(csrf=csrf))
    assert b.get("/", host="mac-ejemplo.colas-alfa.ts.net")[0] == 403
    assert "Apagado" in b.get("/ajustes/telefono")[2]
    assert json.loads(open(running.app.phone_state).read())["enabled"] is False


@contextlib.contextmanager
def unreadable(path):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("running as root: chmod cannot make a file unreadable")
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(0o600)


def test_phone_off_switch_and_unlink_drop_sessions_when_the_state_is_unreadable(running):
    from pathlib import Path
    b = running.browser
    csrf = b.csrf("/fuentes")
    host = "mac-ejemplo.colas-alfa.ts.net"
    b.post("/telefono/activar", dict(csrf=csrf, host=host))
    b.post("/telefono/emparejar", dict(csrf=csrf))
    phone_browser = type(b)(running.app.port)
    assert phone_browser.get(f"/emparejar?t={running.app.pairing[0]}", host=host)[0] == 303
    assert phone_browser.get("/", host=host)[0] == 200
    path = Path(running.app.phone_state)
    with unreadable(path):
        status, _, _ = b.post("/telefono/desvincular", dict(csrf=csrf))
        assert status == 303
        assert phone_browser.get("/", host=host)[0] == 403
    assert "No pude leer phone.json; no lo sobrescribí." in b.get("/ajustes/telefono")[2]
    b.post("/telefono/emparejar", dict(csrf=csrf))
    phone_browser2 = type(b)(running.app.port)
    assert phone_browser2.get(f"/emparejar?t={running.app.pairing[0]}", host=host)[0] == 303
    assert phone_browser2.get("/", host=host)[0] == 200
    b.post("/telefono/emparejar", dict(csrf=csrf))
    assert running.app.pairing
    with unreadable(path):
        assert b.post("/telefono/apagar", dict(csrf=csrf))[0] == 303
        assert phone_browser2.get("/", host=host)[0] == 403
        assert running.app.pairing is None
    assert "No pude leer phone.json; no lo sobrescribí." in b.get("/ajustes/telefono")[2]


def test_settings_refuse_the_network_name_and_mint_no_qr_for_one_saved_before(running):
    b = running.browser
    csrf = _fuentes_csrf(b)
    b.post("/telefono/activar", dict(csrf=csrf, host="colas-alfa.ts.net"))
    page = b.get("/ajustes/telefono")[2]
    assert "colas-alfa.ts.net es el nombre de tu red privada" in page and "action=/telefono/activar" in page
    assert not phone.load(running.app.phone_state).get("enabled")

    # A network name saved by an earlier version: Emparejar says why and mints no QR that would open nothing.
    phone.save({"enabled": True, "host": "colas-alfa.ts.net"}, running.app.phone_state)
    assert b.post("/telefono/emparejar", dict(csrf=csrf))[1]["Location"] == "/ajustes/telefono"
    assert running.app.pairing is None
    assert "pulsa Apagar acceso y enciéndelo otra vez" in b.get("/ajustes/telefono")[2]
