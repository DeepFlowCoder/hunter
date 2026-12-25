"""Helpers and fixtures of test_phone.py that other test files share; imported from here, never from the test file."""
import re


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
