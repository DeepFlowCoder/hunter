import base64
import json
import os
import subprocess
import threading
import urllib.parse
import urllib.request

import pytest

from tooling import gmail_alerts as gm
from tooling import discover
from tests.test_discover import FIXTURES, TODAY, env, fake_client  # noqa: F401 (env is a fixture)

CLIENT_JSON = json.dumps({"installed": {
    "client_id": "123-fake.apps.googleusercontent.com", "client_secret": "GOCSPX-fakesecret",
    "redirect_uris": ["http://localhost"]}})
SECRETS = ("GOCSPX-fakesecret", "1//fake-refresh", "ya29.fake-access")
OTHER_SENDER = "From: Someone <friend@example.com>"


def _eml():
    with open(os.path.join(FIXTURES, "linkedin_alert.eml"), "rb") as f:
        return f.read()


class FakeGoogle:
    """Serves the OAuth token endpoint and the Gmail endpoints sync uses."""

    def __init__(self, scope=gm.SCOPE, history_expired=False, refresh_error=None):
        self.calls, self.scope = [], scope
        self.history_expired, self.refresh_error = history_expired, refresh_error
        self.messages = {"m1": ("LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", _eml()),
                         "m2": ("Someone <friend@example.com>", b"From: friend@example.com\r\n\r\nhi"),
                         "m3": ("LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", _eml())}

    def __call__(self, method, url, headers, body, timeout):
        u = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        form = {k: v[0] for k, v in urllib.parse.parse_qs((body or b"").decode()).items()}
        self.calls.append((method, u.path, q, form, headers.get("Authorization", "")))
        if url.startswith(gm.TOKEN_URL):
            if form["grant_type"] == "authorization_code":
                return 200, json.dumps({"access_token": "ya29.fake-access", "refresh_token": "1//fake-refresh",
                                        "scope": self.scope, "expires_in": 3599}).encode()
            if self.refresh_error:
                return 400, json.dumps({"error": self.refresh_error}).encode()
            return 200, json.dumps({"access_token": "ya29.fake-access", "expires_in": 3599}).encode()
        assert headers.get("Authorization") == "Bearer ya29.fake-access"
        path = u.path.replace("/gmail/v1/users/me", "")
        if path == "/profile":
            return 200, json.dumps({"emailAddress": "test.person@example.com", "historyId": "1000"}).encode()
        if path == "/labels":
            return 200, json.dumps({"labels": [{"id": "Label_7", "name": "LinkedIn/Alertas"}]}).encode()
        if path == "/messages":
            assert q["q"].startswith("from:jobalerts-noreply@linkedin.com newer_than:")
            return 200, json.dumps({"messages": [{"id": "m1"}]}).encode()
        if path == "/history":
            if self.history_expired:
                return 404, b"{}"
            return 200, json.dumps({"history": [{"messagesAdded": [{"message": {"id": "m2"}}]},
                                                {"messagesAdded": [{"message": {"id": "m3"}}]}],
                                    "historyId": "1010"}).encode()
        mid = path.rsplit("/", 1)[-1]
        frm, raw = self.messages[mid]
        if q.get("format") == "metadata":
            return 200, json.dumps({"id": mid, "payload": {"headers": [{"name": "From", "value": frm}]}}).encode()
        return 200, json.dumps({"id": mid, "raw": base64.urlsafe_b64encode(raw).decode().rstrip("=")}).encode()

    def raw_fetched(self):
        return [p.rsplit("/", 1)[-1] for m, p, q, f, a in self.calls if q.get("format") == "raw"]


@pytest.fixture
def state(tmp_path):
    return str(tmp_path / "gmail_state.json")


def _connected(google, state):
    kc = gm.Keychain()
    gm.store_client(kc, CLIENT_JSON, state)
    url, pending = gm.begin_auth(kc, "http://127.0.0.1:5555/")
    gm.finish_auth(kc, pending, {"code": "c0de", "state": pending["state"]},
                   http=gm.Http(google), state_path=state)
    return kc


# ---- client file ----

def test_reads_the_desktop_client_json():
    assert gm.read_client_json(CLIENT_JSON) == ("123-fake.apps.googleusercontent.com", "GOCSPX-fakesecret")


@pytest.mark.parametrize("text,msg", [
    ("not json", "not the JSON"),
    (json.dumps({"web": {"client_id": "x"}}), "Desktop app"),
    (json.dumps({"installed": {"client_id": "x", "client_secret": "y"}}), "no client_id"),
])
def test_rejects_other_client_files(text, msg):
    with pytest.raises(gm.GmailError, match=msg):
        gm.read_client_json(text)


# ---- OAuth ----

def test_auth_url_asks_only_for_read_only_gmail_with_pkce(stub_credential_store):
    kc = gm.Keychain()
    gm.store_client(kc, CLIENT_JSON)

    url, pending = gm.begin_auth(kc, "http://127.0.0.1:5555/")

    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
    assert url.startswith(gm.AUTH_URL)
    assert q["scope"] == "https://www.googleapis.com/auth/gmail.readonly"
    assert q["code_challenge_method"] == "S256" and q["code_challenge"] and q["state"] == pending["state"]
    assert q["access_type"] == "offline" and q["redirect_uri"] == "http://127.0.0.1:5555/"
    assert "GOCSPX" not in url and pending["verifier"] not in url


def test_finish_keeps_the_refresh_token_only_in_the_keychain(stub_credential_store, state):
    google = FakeGoogle()

    _connected(google, state)

    items = stub_credential_store.items()
    assert items["job-search-as-a-process.gmail|refresh_token"] == "1//fake-refresh"
    assert items["job-search-as-a-process.gmail|client_secret"] == "GOCSPX-fakesecret"
    text = open(state).read()
    assert not any(s in text for s in SECRETS)
    st = json.loads(text)
    assert st["connected"] is True and st["email"] == "test.person@example.com"
    exchange = [f for m, p, q, f, a in google.calls if f.get("grant_type") == "authorization_code"][0]
    assert exchange["code_verifier"] and exchange["code"] == "c0de"


def test_a_broader_grant_is_refused_and_nothing_stored(stub_credential_store, state):
    google = FakeGoogle(scope=gm.SCOPE + " https://www.googleapis.com/auth/gmail.modify")

    with pytest.raises(gm.GmailError, match="read-only"):
        _connected(google, state)
    assert "job-search-as-a-process.gmail|refresh_token" not in stub_credential_store.items()


def test_a_wrong_state_is_refused(stub_credential_store, state):
    kc = gm.Keychain()
    gm.store_client(kc, CLIENT_JSON)
    _, pending = gm.begin_auth(kc, "http://127.0.0.1:5555/")
    google = FakeGoogle()

    with pytest.raises(gm.GmailError, match="does not match"):
        gm.finish_auth(kc, pending, {"code": "c", "state": "forged"}, http=gm.Http(google), state_path=state)
    assert google.calls == []


def test_connect_cli_catches_the_loopback_redirect(stub_credential_store, state):
    google = FakeGoogle()

    def browser(url):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
        back = q["redirect_uri"] + "?" + urllib.parse.urlencode({"code": "c0de", "state": q["state"]})
        threading.Thread(target=lambda: urllib.request.urlopen(back, timeout=5).read()).start()

    address = gm.connect_cli(gm.Keychain(), CLIENT_JSON, http=gm.Http(google), open_browser=browser,
                             timeout=10, state_path=state, out=open(os.devnull, "w"))

    assert address == "test.person@example.com"
    assert stub_credential_store.items()["job-search-as-a-process.gmail|refresh_token"] == "1//fake-refresh"


def test_only_google_hosts_are_ever_called():
    with pytest.raises(gm.GmailError, match="refused"):
        gm.Http(lambda *a: (200, b"{}")).call("GET", "https://www.linkedin.com/jobs/view/1/")


# ---- sync ----

def test_first_sync_reads_alerts_by_query_and_ingests_them(env, stub_credential_store, state):
    google = FakeGoogle()
    kc = _connected(google, state)
    calls = []

    s = gm.sync(kc, http=gm.Http(google), client=fake_client(calls), today=TODAY,
                targets_path=str(env.tmp_path / "absent.yaml"), state_path=state)

    assert google.raw_fetched() == ["m1"]
    assert s["messages"] == 1 and s["cards"] == 5 and len(s["new"]) == 5
    assert calls and all(not discover.is_never_fetch(u) for u in calls)
    assert s["needs_jd"] == 5  # candidate boards have no verified company identity
    st = json.loads(open(state).read())
    assert st["history_id"] == "1000" and st["last_messages"] == 1 and st["last_new"] == 5
    assert not any(x in open(state).read() for x in SECRETS)
    # bodies are parsed in memory, never saved
    assert not any(p.suffix == ".eml" for p in env.tmp_path.rglob("*") if "fixtures" not in str(p))


def test_next_sync_is_incremental_and_skips_other_senders(env, stub_credential_store, state):
    google = FakeGoogle()
    kc = _connected(google, state)
    gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY,
            targets_path=str(env.tmp_path / "absent.yaml"), state_path=state)
    google.calls.clear()

    s = gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY,
                targets_path=str(env.tmp_path / "absent.yaml"), state_path=state)

    paths = [p for m, p, q, f, a in google.calls]
    assert any(p.endswith("/history") for p in paths) and not any(p.endswith("/messages") for p in paths)
    assert google.raw_fetched() == ["m3"]  # m2 is not from the alert sender: body never read
    assert s["known"] == 5 and s["new"] == []
    assert json.loads(open(state).read())["history_id"] == "1010"


def test_expired_history_falls_back_to_the_query(env, stub_credential_store, state):
    google = FakeGoogle()
    kc = _connected(google, state)
    gm.save_state({**gm.load_state(state), "history_id": "5"}, state)
    google.history_expired = True

    gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY,
            targets_path=str(env.tmp_path / "absent.yaml"), state_path=state)

    assert google.raw_fetched()[-1] == "m1"
    assert json.loads(open(state).read())["history_id"] == "1000"


def test_label_narrows_the_query(env, stub_credential_store, state):
    google = FakeGoogle()
    kc = _connected(google, state)

    gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY, label="linkedin/alertas",
            targets_path=str(env.tmp_path / "absent.yaml"), state_path=state)

    listed = [q for m, p, q, f, a in google.calls if p.endswith("/messages")]
    assert listed[0]["labelIds"] == "Label_7"
    assert gm.load_state(state)["label"] == "linkedin/alertas"


def test_revoked_access_marks_disconnected(env, stub_credential_store, state):
    google = FakeGoogle()
    kc = _connected(google, state)
    gm.save_state({**gm.load_state(state), "label": "LinkedIn/Alertas"}, state)
    google.refresh_error = "invalid_grant"

    with pytest.raises(gm.Revoked):
        gm.sync(kc, http=gm.Http(google), client=fake_client(), state_path=state)
    st = gm.load_state(state)
    assert st["connected"] is False and st["needs_reconnect"] is True
    assert "connect Gmail again" in st["error"]
    assert st["email"] == "test.person@example.com" and st["label"] == "LinkedIn/Alertas"


def test_reconnecting_clears_the_reconnect_prompt(stub_credential_store, state):
    gm.store_client(gm.Keychain(), CLIENT_JSON, state)
    gm.mark_reconnect(gm.Revoked("revoked"), state)

    _connected(FakeGoogle(), state)

    st = gm.load_state(state)
    assert st["connected"] is True and st["needs_reconnect"] is False and st["error"] == ""


def test_daily_sync_records_a_revoked_grant_and_exits_cleanly(env, stub_credential_store, monkeypatch, capsys):
    # The daily step (gmail_alerts.py sync --if-connected) on the day Google revokes
    # the Testing-mode token, and on the days after it until the reconnect.
    google = FakeGoogle()
    _connected(google, gm.STATE_PATH)
    google.refresh_error = "invalid_grant"
    real_http = gm.Http
    monkeypatch.setattr(gm, "Http", lambda *a, **k: real_http(google))
    monkeypatch.setattr(gm.linkedin_alerts, "run", lambda *a, **k: pytest.fail("nothing to ingest"))

    assert gm.main(["sync", "--if-connected"]) == 0
    assert "reconnect needed" in capsys.readouterr().err
    assert gm.load_state()["needs_reconnect"] is True
    refreshes = len(google.calls)

    assert gm.main(["sync", "--if-connected"]) == 0
    assert "reconnect needed" in capsys.readouterr().err
    assert len(google.calls) == refreshes   # no retry against a known-revoked token


def test_not_connected_without_a_token(env, stub_credential_store, state):
    with pytest.raises(gm.NotConnected):
        gm.sync(gm.Keychain(), http=gm.Http(FakeGoogle()), state_path=state)


def test_disconnect_removes_the_token(stub_credential_store, state):
    kc = _connected(FakeGoogle(), state)

    gm.disconnect(kc, state_path=state)

    assert "job-search-as-a-process.gmail|refresh_token" not in stub_credential_store.items()
    assert gm.load_state(state)["connected"] is False


def test_keychain_calls_go_to_the_stub_never_the_real_tool(stub_credential_store, state):
    _connected(FakeGoogle(), state)

    cmds = {c[0] for c in stub_credential_store.calls()}
    assert cmds <= {"find-generic-password", "add-generic-password", "delete-generic-password"}
    assert all(c[c.index("-s") + 1] == "job-search-as-a-process.gmail" for c in stub_credential_store.calls())


def test_a_stalled_keychain_times_out_into_the_read_error():
    # llm-2: a locked Keychain waits on a system dialog; the call gets a timeout instead of waiting forever.
    def stalled(args, **kw):
        assert kw.get("timeout") == gm.KEYCHAIN_TIMEOUT
        raise subprocess.TimeoutExpired(args, kw["timeout"])

    kc = gm.Keychain(run=stalled)
    with pytest.raises(gm.GmailError, match="timed out"):
        kc.get("api-key")
    with pytest.raises(gm.GmailError, match="timed out"):
        kc.set("api-key", "sk-abcdef123456")
    with pytest.raises(gm.GmailError, match="timed out"):
        kc.delete("api-key")
