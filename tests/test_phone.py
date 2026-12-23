import contextlib
import json
import os
import re

import pytest

from tooling import phone, ui_text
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


HOST = "mac-ejemplo.colas-alfa.ts.net"
ORIGIN = f"https://{HOST}"
IPHONE = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"}


class Phone:
    """A phone's own cookie jar: keeps every Set-Cookie (a session cookie and the device cookie), like Safari or the
    home-screen app, each of which owns a separate jar. `Set-Cookie` lines of the last answer stay in `.set`."""

    def __init__(self, port, host=HOST):
        self.port, self.host, self.jar, self.set = port, host, {}, []

    def req(self, method, path, form=None, host=None, headers=None, cookies=True):
        import http.client
        import urllib.parse
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or self.host, **IPHONE, **(headers or {})}
        if cookies and self.jar:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.jar.items())
        body = None
        if form is not None:
            body = urllib.parse.urlencode(form)
            h["Content-Type"] = "application/x-www-form-urlencoded"
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        text = r.read().decode("utf-8", errors="replace")
        self.set = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]
        c.close()
        for line in self.set:
            name, _, value = line.split(";", 1)[0].partition("=")
            self.jar[name] = value
        return r.status, dict(r.getheaders()), text

    def get(self, path, **kw):
        return self.req("GET", path, **kw)

    def post(self, path, form, **kw):
        return self.req("POST", path, form=form, headers={"Origin": ORIGIN, **kw.pop("headers", {})}, **kw)

    def csrf(self, path="/fuentes"):
        return re.search(r'name=csrf value="([^"]+)"', self.get(path)[2]).group(1)


def _mac_on(running):
    b = running.browser
    csrf = b.csrf("/fuentes")
    b.post("/telefono/activar", dict(csrf=csrf, host=HOST))
    return b, csrf


def _pair_by_qr(running, b, csrf, phone_client=None):
    b.post("/telefono/emparejar", dict(csrf=csrf))
    phone_client = phone_client or Phone(running.app.port)
    status, _, _ = phone_client.get(f"/emparejar?t={running.app.pairing[0]}")
    assert status == 303
    return phone_client


def _cookie(phone_client, name):
    return next(line for line in phone_client.set if line.startswith(name + "="))


def test_phone_pairing_end_to_end(running, tmp_path):
    b = running.browser
    # off by default: the paired host is refused even before any session
    assert b.get("/", host=HOST)[0] == 403
    assert b.get("/emparejar?t=x", host=HOST)[0] == 403

    csrf = _fuentes_csrf(b)
    # host validation happens in the form
    b.post("/telefono/activar", dict(csrf=csrf, host="https://evil.example.com"))
    assert "Encendido" not in b.get("/ajustes/telefono")[2]

    b.post("/telefono/activar", dict(csrf=csrf, host="Mac-Ejemplo.Colas-Alfa.TS.net"))
    page = b.get("/ajustes/telefono")[2]
    assert HOST in page and "Emparejar teléfono" in page

    # minting requires the session + CSRF token
    assert b.post("/telefono/emparejar", dict())[0] == 403
    assert b.post("/telefono/emparejar", dict(csrf=csrf))[0] == 303
    qr = b.get("/telefono")[2]
    assert "<svg" in qr and "emparejar?t=" in qr
    token = running.app.pairing[0]

    # a wrong Host or a wrong token reaches nothing; a wrong token also spends the link
    assert b.get(f"/emparejar?t={token}", host="evil.example.com")[0] == 403
    phone_browser = Phone(running.app.port)
    assert phone_browser.get("/emparejar?t=wrong")[0] == 403
    assert b.get("/telefono")[0] == 400  # spent by the wrong attempt: mint a fresh one

    # the real link works once and pairs a device with a session
    b.post("/telefono/emparejar", dict(csrf=csrf))
    status, _, _ = phone_browser.get(f"/emparejar?t={running.app.pairing[0]}")
    assert status == 303 and len(phone_browser.set) == 2
    assert phone_browser.get("/")[0] == 200
    device, = phone.load(running.app.phone_state)["devices"]
    assert device["label"] == "iPhone"
    assert b.get("/telefono")[0] == 400  # the link is spent

    # the paired phone can post with its own CSRF and tailnet Origin
    assert phone_browser.post("/telefono/desvincular", dict(csrf=phone_browser.csrf()))[0] == 303
    assert phone_browser.get("/")[0] == 403  # device and sessions dropped
    assert phone.load(running.app.phone_state)["devices"] == []

    # turning access off closes the host again
    b.post("/telefono/apagar", dict(csrf=csrf))
    assert b.get("/", host=HOST)[0] == 403
    assert "Apagado" in b.get("/ajustes/telefono")[2]
    assert json.loads(open(running.app.phone_state).read())["enabled"] is False


# ---- the per-device credential (a paired phone stays signed in) ----

def test_a_restart_keeps_the_device_and_only_its_hash_is_stored(running):
    b, csrf = _mac_on(running)
    p = _pair_by_qr(running, b, csrf)
    device_cookie = _cookie(p, running.app.device_cookie)
    # The cookie the phone keeps: its own, 90 days, never readable by page script, only over https, never cross-site.
    assert device_cookie.split("; ")[1:] == ["HttpOnly", "Secure", "SameSite=Strict", "Path=/", "Max-Age=7776000"]
    credential = p.jar[running.app.device_cookie]
    stored = open(running.app.phone_state).read()
    assert credential not in stored and phone.digest(credential) in stored

    # What a restart loses is every in-memory session; the device list lives in the state file.
    running.app.drop_phone_sessions()
    p.jar.pop(running.app.cookie)
    status, _, page = p.get("/")
    assert status == 200 and "<h1" in page
    assert len(p.set) == 1 and p.set[0].startswith(running.app.cookie + "=")  # a fresh session, not a new device
    assert len(phone.load(running.app.phone_state)["devices"]) == 1
    assert p.post("/telefono/emparejar", dict(csrf=p.csrf()))[0] == 303  # same CSRF and Origin rules as any session
    assert p.post("/telefono/emparejar", dict(csrf="forged"))[0] == 403
    assert p.post("/telefono/emparejar", dict(csrf=p.csrf()), headers={"Origin": "https://evil.example.com"})[0] == 403


def test_a_forged_cookie_or_one_on_another_host_opens_nothing(running):
    b, csrf = _mac_on(running)
    p = _pair_by_qr(running, b, csrf)
    credential = p.jar[running.app.device_cookie]
    running.app.drop_phone_sessions()

    forged = Phone(running.app.port)
    forged.jar[running.app.device_cookie] = credential[:-1] + ("A" if credential[-1] != "A" else "B")
    assert forged.get("/")[0] == 403

    stolen = Phone(running.app.port)
    stolen.jar[running.app.device_cookie] = credential
    # The loopback Host is the Mac's own door: a device credential never opens it, and an unknown Host is refused outright.
    assert stolen.get("/", host=f"127.0.0.1:{running.app.port}")[0] == 403
    assert stolen.get("/", host="evil.example.com")[0] == 403
    assert stolen.get("/")[0] == 200  # the paired tailnet Host still does

    # With access off the same cookie opens nothing: turning access off also empties the device list.
    phone.disable(running.app.phone_state)
    assert stolen.get("/")[0] == 403
    assert phone.load(running.app.phone_state)["devices"] == []


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def _field(page, name):
    """(label, description) of the input named `name` as a screen reader resolves them: the text of the <label>
    whose `for` is its id, and the text of the element its aria-describedby names."""
    from html.parser import HTMLParser
    inputs, labels, texts = [], {}, {}

    class Reader(HTMLParser):
        def __init__(self):
            super().__init__()
            self.open = []  # (tag, id, the id a label is for)

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "input":
                inputs.append(a)
            if tag not in VOID:
                self.open.append((tag, a.get("id"), a.get("for") if tag == "label" else None))

        def handle_endtag(self, tag):
            while self.open and self.open.pop()[0] != tag:
                pass

        def handle_data(self, data):
            for _, ident, bound in self.open:
                if ident:
                    texts[ident] = texts.get(ident, "") + data
                if bound:
                    labels[bound] = labels.get(bound, "") + data

    Reader().feed(page)
    field = next(i for i in inputs if i.get("name") == name)
    return labels.get(field.get("id")), texts.get(field.get("aria-describedby"))


def test_the_phone_screen_names_its_field_asks_to_pair_first_and_returns_to_ajustes(running):
    b = running.browser
    # Turned off, the Mac's name field is named by its own label, and the example is its description.
    label, hint = _field(b.get("/ajustes/telefono")[2], "host")
    assert label == "Nombre completo de tu Mac en tu red privada"
    assert hint and "mac-ejemplo.colas-alfa.ts.net" in hint and "tailscale serve status" in hint

    # Turned on with no phone paired, the screen asks to pair and offers nothing to unlink.
    b, csrf = _mac_on(running)
    page = b.get("/ajustes/telefono")[2]
    assert "Sin teléfono emparejado todavía" in page and "Emparejar teléfono" in page and "Apagar acceso" in page
    assert "Desvincular" not in page
    _pair_by_qr(running, b, csrf)
    page = b.get("/ajustes/telefono")[2]
    assert page.count("Desvincular</button>") == 1 and page.count("Desvincular todos</button>") == 1

    # The QR screen lives in Ajustes and goes back to Teléfono, where the new phone is listed.
    b.post("/telefono/emparejar", dict(csrf=csrf))
    qr = b.get("/telefono")[2]
    assert "<a class=btn href=/ajustes/telefono>Volver a Teléfono</a>" in qr and "Fuentes" not in qr
    assert "<a aria-current=page href=/ajustes>" in qr
    # A spent link, on the phone and on the Mac, says where to ask for a new one.
    assert "Ajustes → Teléfono → Emparejar teléfono" in Phone(running.app.port).get("/emparejar?t=wrong")[2]
    status, _, text = b.get("/telefono")
    assert status == 400 and "Ajustes → Teléfono" in text and "Fuentes" not in text


def test_unlinking_one_device_ends_only_that_one(running):
    b, csrf = _mac_on(running)
    first = _pair_by_qr(running, b, csrf)
    second = _pair_by_qr(running, b, csrf)
    page = b.get("/ajustes/telefono")[2]
    assert page.count("Desvincular</button>") == 2 and "iPhone" in page
    devices = phone.load(running.app.phone_state)["devices"]
    for d in devices:  # the dates the list shows: when each was paired and last used
        assert ui_text.date(d["paired_at"]) in page and ui_text.date(d["last_seen"]) in page
    first_id = next(d["id"] for d in phone.load(running.app.phone_state)["devices"]
                    if d["hash"] == phone.digest(first.jar[running.app.device_cookie]))

    assert b.post("/telefono/desvincular", dict(csrf=csrf, id=first_id))[0] == 303
    assert first.get("/")[0] == 403
    assert second.get("/")[0] == 200
    # The unlinked credential is dead for good, also after a restart.
    running.app.drop_phone_sessions()
    first.jar.pop(running.app.cookie, None)
    assert first.get("/")[0] == 403
    assert b.get("/ajustes/telefono")[2].count("Desvincular</button>") == 1
    # Unlinking a device that is already gone says so and changes nothing.
    b.post("/telefono/desvincular", dict(csrf=csrf, id=first_id))
    assert "ya no estaba emparejado" in b.get("/ajustes/telefono")[2]
    assert second.get("/")[0] == 200


def test_unlink_all_and_turning_access_off_drop_every_device(running):
    b, csrf = _mac_on(running)
    phones = [_pair_by_qr(running, b, csrf) for _ in range(2)]
    b.post("/telefono/desvincular", dict(csrf=csrf))
    assert [p.get("/")[0] for p in phones] == [403, 403]
    assert phone.load(running.app.phone_state)["devices"] == []

    phones = [_pair_by_qr(running, b, csrf) for _ in range(2)]
    b.post("/telefono/apagar", dict(csrf=csrf))
    assert [p.get("/")[0] for p in phones] == [403, 403]
    b.post("/telefono/activar", dict(csrf=csrf, host=HOST))
    assert [p.get("/")[0] for p in phones] == [403, 403]  # turning it on again does not bring them back


def test_a_code_minted_before_apagar_acceso_does_not_pair_after_turning_access_on_again(running):
    b, csrf = _mac_on(running)
    b.post("/telefono/emparejar", dict(csrf=csrf))
    code = running.app.pairing_code[0]
    b.post("/telefono/apagar", dict(csrf=csrf))
    b.post("/telefono/activar", dict(csrf=csrf, host=HOST))
    assert Phone(running.app.port).post("/emparejar", dict(codigo=code))[0] == 403
    assert phone.load(running.app.phone_state)["devices"] == []


def test_a_last_seen_that_cannot_be_written_does_not_stop_the_phone(running, monkeypatch):
    import datetime
    b, csrf = _mac_on(running)
    p = _pair_by_qr(running, b, csrf)
    state = phone.load(running.app.phone_state)
    state["devices"][0]["last_seen"] = (datetime.datetime.now() - datetime.timedelta(days=2)).isoformat(timespec="seconds")
    phone.save(state, running.app.phone_state)
    real = phone.save

    def full_disk(state, path=None):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(phone, "save", full_disk)
    assert p.get("/")[0] == 200 and p.set == []  # served, and no renewed cookie for a stamp that did not land
    monkeypatch.setattr(phone, "save", real)
    assert p.get("/")[0] == 200 and p.set and p.set[0].startswith(running.app.device_cookie)  # retried next request


def test_a_device_expires_after_90_days_without_use(running):
    import datetime
    b, csrf = _mac_on(running)
    p = _pair_by_qr(running, b, csrf)
    state = phone.load(running.app.phone_state)

    def age(days):
        when = (datetime.datetime.now() - datetime.timedelta(days=days)).isoformat(timespec="seconds")
        state["devices"][0]["last_seen"] = when
        phone.save(state, running.app.phone_state)

    age(89)
    running.app.drop_phone_sessions()
    p.jar.pop(running.app.cookie)
    assert p.get("/")[0] == 200
    age(91)
    assert p.get("/")[0] == 403  # the live session ends with its device
    running.app.drop_phone_sessions()
    p.jar.pop(running.app.cookie, None)
    assert p.get("/")[0] == 403
    assert "Sin teléfono emparejado todavía" in b.get("/ajustes/telefono")[2]


def test_last_seen_is_written_at_most_once_a_day_and_slides_the_cookie(running):
    import datetime
    b, csrf = _mac_on(running)
    p = _pair_by_qr(running, b, csrf)
    stamp = lambda: phone.load(running.app.phone_state)["devices"][0]["last_seen"]  # noqa: E731
    first = stamp()
    for _ in range(3):
        assert p.get("/")[0] == 200
    assert stamp() == first and p.set == []  # same day: nothing written, nothing re-sent

    state = phone.load(running.app.phone_state)
    yesterday = (datetime.datetime.now() - datetime.timedelta(days=1)).isoformat(timespec="seconds")
    state["devices"][0]["last_seen"] = yesterday
    phone.save(state, running.app.phone_state)
    assert p.get("/")[0] == 200
    assert stamp() != yesterday and datetime.datetime.fromisoformat(stamp()).date() == datetime.date.today()
    assert _cookie(p, running.app.device_cookie).endswith("Max-Age=7776000")
    assert p.get("/")[0] == 200 and p.set == []


def test_a_device_session_is_still_a_phone_session_and_cannot_export_the_data(running):
    b, csrf = _mac_on(running)
    p = _pair_by_qr(running, b, csrf)
    running.app.drop_phone_sessions()
    p.jar.pop(running.app.cookie)
    status, _, text = p.post("/ajustes/exportar", dict(csrf=p.csrf()))
    assert status == 403 and "solo desde la Mac" in text
    assert [v.get("via") for v in running.app.sessions.values()].count("phone") == 1


# ---- pairing inside the home-screen app: the typed code ----

def test_the_home_screen_app_pairs_with_the_code_shown_beside_the_qr(running):
    b, csrf = _mac_on(running)
    b.post("/telefono/emparejar", dict(csrf=csrf))
    shown = b.get("/telefono")[2]
    code = running.app.pairing_code[0]
    assert len(code) == 8 and code.isdigit() and f"{code[:4]} {code[4:]}" in shown

    app_jar = Phone(running.app.port)  # the home-screen app: a jar of its own, no cookie from Safari
    status, _, page = app_jar.get("/")
    assert status == 403 and "name=codigo" in page and "Emparejar este teléfono" in page
    assert app_jar.post("/emparejar", dict(codigo="00000000"))[0] == 403
    status, hdrs, _ = app_jar.post("/emparejar", dict(codigo=f"{code[:4]} {code[4:]}"))
    assert status == 303 and hdrs["Location"] == "/" and len(app_jar.set) == 2
    assert app_jar.get("/")[0] == 200
    assert app_jar.post("/emparejar", dict(codigo=code))[0] == 403  # single use
    device, = phone.load(running.app.phone_state)["devices"]
    assert device["hash"] == phone.digest(app_jar.jar[running.app.device_cookie])


def test_a_code_is_spent_after_five_wrong_tries_and_by_the_qr_link(running):
    b, csrf = _mac_on(running)
    b.post("/telefono/emparejar", dict(csrf=csrf))
    code = running.app.pairing_code[0]
    wrong = "0" * 8 if code != "0" * 8 else "1" * 8
    attacker = Phone(running.app.port)
    for _ in range(5):
        assert attacker.post("/emparejar", dict(codigo=wrong))[0] == 403
    assert attacker.post("/emparejar", dict(codigo=code))[0] == 403  # the right code, too late
    assert running.app.pairing is None and running.app.pairing_code is None

    b.post("/telefono/emparejar", dict(csrf=csrf))
    code = running.app.pairing_code[0]
    assert attacker.get(f"/emparejar?t={running.app.pairing[0]}")[0] == 303
    assert attacker.post("/emparejar", dict(codigo=code))[0] == 403  # redeeming the QR spent the code


def test_the_code_is_refused_on_the_mac_host_with_a_foreign_origin_or_when_expired(running):
    b, csrf = _mac_on(running)
    b.post("/telefono/emparejar", dict(csrf=csrf))
    code = running.app.pairing_code[0]
    p = Phone(running.app.port)
    assert p.post("/emparejar", dict(codigo=code), host=f"127.0.0.1:{running.app.port}")[0] == 403
    assert p.post("/emparejar", dict(codigo=code), headers={"Origin": "https://evil.example.com"})[0] == 403
    running.app.pairing_code[1] -= 400
    assert p.post("/emparejar", dict(codigo=code))[0] == 403
    assert running.app.pairing_code is None
    assert p.get("/")[0] == 403 and p.jar == {}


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
    b, csrf = _mac_on(running)
    phone_browser = _pair_by_qr(running, b, csrf)
    assert phone_browser.get("/")[0] == 200
    path = Path(running.app.phone_state)
    with unreadable(path):
        status, _, _ = b.post("/telefono/desvincular", dict(csrf=csrf))
        assert status == 303
        assert phone_browser.get("/")[0] == 403
    assert "No pude leer phone.json; no lo sobrescribí." in b.get("/ajustes/telefono")[2]
    phone_browser2 = _pair_by_qr(running, b, csrf)
    assert phone_browser2.get("/")[0] == 200
    b.post("/telefono/emparejar", dict(csrf=csrf))
    assert running.app.pairing
    with unreadable(path):
        assert b.post("/telefono/apagar", dict(csrf=csrf))[0] == 303
        assert phone_browser2.get("/")[0] == 403
        assert running.app.pairing is None and running.app.pairing_code is None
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
