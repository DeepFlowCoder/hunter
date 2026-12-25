"""Helpers and fixtures of test_phone.py that other test files share; imported from here, never from the test file."""
import json
import re

from tests.phone_key import Key, b64


HOST = "mac-ejemplo.colas-alfa.ts.net"


ORIGIN = f"https://{HOST}"


IPHONE = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"}


class Phone:
    """A phone's browser: its own cookie jar (Safari and the home-screen app each own one) and, once paired, the key
    its page script keeps (tests/phone_key.py). `Set-Cookie` lines of the last answer stay in `.set`."""

    def __init__(self, port, host=HOST):
        self.port, self.host, self.jar, self.set = port, host, {}, []
        self.key, self.device = None, None

    def req(self, method, path, form=None, host=None, headers=None, cookies=True, body=None):
        import http.client
        import urllib.parse
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or self.host, **IPHONE, **(headers or {})}
        if cookies and self.jar:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.jar.items())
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
            if "Max-Age=0" in line:
                self.jar.pop(name, None)
            else:
                self.jar[name] = value
        return r.status, dict(r.getheaders()), text

    def get(self, path, **kw):
        return self.req("GET", path, **kw)

    def post(self, path, form, **kw):
        return self.req("POST", path, form=form, headers={"Origin": ORIGIN, **kw.pop("headers", {})}, **kw)

    def post_json(self, path, data, headers=None, **kw):
        """What the page script's fetch sends: JSON with the tailnet Origin. Returns (status, answer)."""
        status, _, text = self.req("POST", path, body=json.dumps(data), headers={
            "Origin": ORIGIN, "Content-Type": "application/json", **(headers or {})}, **kw)
        return status, json.loads(text)

    def csrf(self, path="/fuentes"):
        return re.search(r'name=csrf value="([^"]+)"', self.get(path)[2]).group(1)

    def enroll(self, page, key=None):
        """The enrollment page's script: a new key, its public half sent with its signature of the enrollment."""
        key = key or Key()
        token, device_id, host = (_data(page, n) for n in ("inscripcion", "dispositivo", "host"))
        status, answer = self.post_json("/emparejar/llave", dict(
            inscripcion=token, llave=b64(key.raw), firma=b64(key.sign("emparejar", host, device_id, token))))
        if status == 200:
            self.key, self.device = key, device_id
        return status, answer

    def sign_in(self, page):
        """The sign-in page's script: this run's challenge, signed with the key the phone kept."""
        challenge, host = _data(page, "reto"), _data(page, "host")
        return self.post_json("/emparejar/entrar", dict(
            dispositivo=self.device, reto=challenge, firma=b64(self.key.sign("entrar", host, self.device, challenge))))

    def open(self, path="/"):
        """A page as the phone's browser shows it: with no session, the page's script signs in with the kept key and
        loads the page again."""
        status, headers, text = self.get(path)
        if status == 403 and self.key is not None and "data-modo=entrar" in text:
            if self.sign_in(text)[0] == 200:
                return self.get(path)
        return status, headers, text


def _data(page, name):
    return re.search(rf'data-{name}="([^"]*)"', page).group(1)


def _mac_on(running):
    b = running.browser
    csrf = b.csrf("/fuentes")
    b.post("/telefono/activar", dict(csrf=csrf, host=HOST))
    return b, csrf


def _pair_by_qr(running, b, csrf, phone_client=None):
    b.post("/telefono/emparejar", dict(csrf=csrf))
    phone_client = phone_client or Phone(running.app.port)
    status, _, page = phone_client.get(f"/emparejar?t={running.app.pairing[0]}")
    assert status == 200 and "data-modo=emparejar" in page
    assert phone_client.enroll(page) == (200, {"ok": True})
    return phone_client


def _restart(app):
    """What stopping and starting Hunter loses: everything the server keeps only in memory."""
    app.drop_phone_sessions()
    app.challenges.clear()
    app.enrollments.clear()
