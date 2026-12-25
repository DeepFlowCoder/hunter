"""Helpers and fixtures of test_app.py that other test files share; imported from here, never from the test file."""
import http.client
import os
import re
import socket
import sqlite3
import threading
import time
import urllib.parse
import pytest
import yaml
from tooling import app as appmod
from tooling import applications, retro_watch
from tooling.daily_schedule import Schedule
from tooling import app_core
from tooling import discover
from tooling import gmail_alerts as gm
from tooling import linkedin_alerts as li
from tooling import triage
from tests.support_discover import FIXTURES, TODAY, fake_client
from tests.support_gmail_alerts import FakeGoogle
from tests.support_triage import make_profile
from tests.support_daily_schedule import FakeLaunchd


def _eml():
    with open(os.path.join(FIXTURES, "linkedin_alert.eml"), "rb") as f:
        return f.read()


class Browser:
    """Minimal client: keeps the session cookie, never follows redirects, never leaves 127.0.0.1."""

    def __init__(self, port):
        self.port, self.cookie = port, ""

    def req(self, method, path, form=None, host=None, cookie=True, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}", **(headers or {})}
        if cookie and self.cookie:
            h["Cookie"] = self.cookie
        body = None
        if form is not None:
            body = urllib.parse.urlencode(form)
            h["Content-Type"] = "application/x-www-form-urlencoded"
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        text = r.read().decode("utf-8", errors="replace")  # an export answers with a .zip
        hdrs = dict(r.getheaders())
        c.close()
        if "Set-Cookie" in hdrs:
            self.cookie = hdrs["Set-Cookie"].split(";", 1)[0]
        return r.status, hdrs, text

    def get(self, path, **kw):
        return self.req("GET", path, **kw)

    def post(self, path, form, **kw):
        return self.req("POST", path, form=form, **kw)

    def csrf(self, path="/"):
        return re.search(r'name=csrf value="([^"]+)"', self.get(path)[2]).group(1)


@pytest.fixture
def running(env, tmp_path, monkeypatch, stub_credential_store):
    monkeypatch.setattr(app_core, "_today", lambda: TODAY)
    monkeypatch.setattr(retro_watch, "ROOT", str(tmp_path))
    monkeypatch.setattr(retro_watch, "REC", str(tmp_path / "recordings"))
    monkeypatch.setattr(retro_watch, "EVAL", str(tmp_path / "evaluations"))
    monkeypatch.setattr(applications, "VARIANTS_DIR", tmp_path / "cv-variants")
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "test.yaml").write_text(yaml.safe_dump({**make_profile(), "cv_variant": "Program-Regulated"}), encoding="utf-8")
    monkeypatch.setattr(triage, "PROFILES_DIR", str(profiles))
    monkeypatch.setattr(triage, "PRIVATE_PROFILE", str(tmp_path / "absent-profile.yaml"))
    discover.run(env.targets, client=fake_client(), today=TODAY)
    li.run([_eml()], targets_path=env.targets, client=fake_client(), today=TODAY)
    entry_dir = tmp_path / "entry"
    entry_dir.mkdir(mode=0o700)
    calls = []
    google = FakeGoogle()
    a = appmod.App(0, str(entry_dir / "entrada"), targets_path=env.targets,
                   gmail_state=str(tmp_path / "gmail_state.json"), inbox_dir=str(tmp_path / "inbox"),
                   gmail_http=gm.Http(google), client_factory=lambda: fake_client(calls),
                   schedule=Schedule(tmp_path / "scheduled-repo", tmp_path / "LaunchAgents", FakeLaunchd()))
    a.data_root = str(tmp_path / "mi-busqueda")  # never the checkout's own data/
    # The mechanical F11 rule: a fetch made while the calling thread owns app.lock fails its test.
    # Violations are collected, not raised: a handler's own except would swallow an AssertionError.
    lock_violations = []

    def checking_factory():
        client = fake_client(calls)
        opener = client.opener

        def guarded(url, timeout, **kw):
            if a.lock.depth > 0 and a.lock.owner == threading.get_ident():
                lock_violations.append(url)
            return opener(url, timeout, **kw)

        client.opener = guarded
        return client

    a.client_factory = checking_factory
    a.capture_client_factory = checking_factory
    server = a.serve()
    t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    t.start()
    token = a.mint_entry()
    b = Browser(a.port)
    status, hdrs, _ = b.get(f"/entrar?t={token}")
    assert status == 303
    env.app, env.browser, env.calls, env.google, env.profiles, env.thread = a, b, calls, google, profiles, t
    yield env
    if a.search.thread:  # a first search started by a test shares the temp database with the next test
        a.search.thread.join(30)
    server.shutdown()
    server.server_close()
    # A model reading copies the database pipeline_db names when it opens and saves to the one it names when
    # it saves: one that outlives the test lays this test's rows over the next test's database before that
    # test's discovery run, which then takes every fixture role for a duplicate and maps no folder for it.
    settle_jobs(a)
    assert not lock_violations, f"fetches under the app lock: {lock_violations}"


def settle_jobs(app, timeout=30):
    """Wait for every session's model job (llm_jobs) to end, including one a finished job starts in its place."""
    deadline = time.monotonic() + timeout
    while True:
        # A job ends and starts the next one in a single step under this lock. Only llm_jobs' own jobs carry
        # `done`: a stand-in a test puts in the session to keep it busy has no worker to wait for.
        with app.lock:
            waiting = [job for s in app.sessions.values()
                       if (job := s.get("llm_job")) and "done" in job and not job["done"].is_set()]
        if not waiting:
            return
        for job in waiting:
            if not job["done"].wait(deadline - time.monotonic()):
                raise AssertionError(f"a model job outlived its test: {job['label']}")


def wait_reading(b):
    """Wait for the session's background reading (llm_jobs) to finish: /claude answers 200 while one runs."""
    for _ in range(200):
        if b.get("/claude")[0] != 200:
            return
        time.sleep(.05)
    raise AssertionError("the background reading did not finish")


def _db(env, sql, params=()):
    con = sqlite3.connect(env.db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _key(env, title):
    return _db(env, "SELECT key FROM opportunities WHERE title=?", (title,))[0][0]


def _force_recommendation(monkeypatch, rec, score, disqualifiers=()):
    real = app_core.score_row
    def fake(row, profiles, caller=None, **memo):
        jd, res = real(row, profiles, caller, **memo)
        return jd, {**res, "recommendation": rec, "final_score": score,
                    "disqualifiers": list(disqualifiers)}
    monkeypatch.setattr(app_core, "score_row", fake)


def _unfolded(html):
    """The page without its «Postular de todos modos» folds: under the gate, the only Postular waits in one of them."""
    return re.sub(r"<details class=anyway>.*?</details>", "", html, flags=re.S)


def _confirm_referral(b, key):
    form = dict(csrf=b.csrf(), k=key, tipo="referral", actual="", desde="")
    b.post("/mensaje/confirmar", {**form, "accion": "sent"})
    b.post("/mensaje/confirmar", {**form, "accion": "confirmed"})


@pytest.fixture
def mac_zone(monkeypatch):
    # The agenda shows a start in this Mac's own zone. The booking is 10:00 in Mexico City, so the
    # test pins a Mac there: a runner on UTC would show 16:00 and fail for the zone, not the app.
    monkeypatch.setenv("TZ", "America/Mexico_City")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _contrast(a, b):
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _tokens(css):
    return {k: v if len(v) == 7 else "#" + "".join(c * 2 for c in v[1:])
            for k, v in re.findall(r"--([\w-]+):(#[0-9a-f]{6}|#[0-9a-f]{3})\b", css)}


def _wizard_form(b, **extra):
    return {"csrf": b.csrf("/bienvenida"), "base": "ai-fde", "name": "datos", "titles": "analista de datos: 25",
            "skills": "datos: sql, python", "tier2": "", "relocation": "", "band_min": "0", "band_max": "0",
            "hard_floor": "0", "disqualifiers": "", "apply": "70", "consider": "50", **extra}


def _raw_request(port, request, timeout=30):
    """One raw request: (status, headers, body); status None when the server just closes."""
    s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    try:
        s.sendall(request)
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = s.recv(4096)
            if not chunk:
                return None, {}, b""
            response += chunk
        head, body = response.split(b"\r\n\r\n", 1)
        lines = head.decode("iso-8859-1").split("\r\n")
        status = int(lines[0].split(" ")[1])
        headers = {k.lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
        # The body can arrive in later packets: read it whole (the replies here always carry a length).
        left = int(headers.get("content-length", 0)) - len(body)
        while left > 0:
            chunk = s.recv(left)
            if not chunk:
                break
            body += chunk
            left -= len(chunk)
        return status, headers, body
    finally:
        s.close()


def _post_while_sending(port, path, headers, payload, timeout=3):
    """POST `payload` through a send buffer too small to hold it, so the body is still arriving when the server answers,
    and read to the close: (status, body). A reset connection raises. The 3 s timeout sits under uploads.DRAIN_TIMEOUT,
    so a server waiting for body bytes a handler already read fails the read instead of closing."""
    lines = "".join(f"{k}: {v}\r\n" for k, v in {**headers, "Content-Length": len(payload)}.items())
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
    s.settimeout(timeout)
    try:
        s.connect(("127.0.0.1", port))
        s.sendall(f"POST {path} HTTP/1.1\r\n{lines}\r\n".encode() + payload)
        raw = b""
        while chunk := s.recv(65536):
            raw += chunk
    finally:
        s.close()
    head, _, body = raw.partition(b"\r\n\r\n")
    return int(head.split(b" ", 2)[1]), body
