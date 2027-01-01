"""Helpers and fixtures of test_gmail_alerts.py that other test files share; imported from here, never from the test file."""
import base64
import email
import json
import os
import urllib.parse
import urllib.request
import pytest
from tooling import gmail_alerts as gm
from tests.support_discover import FIXTURES


CLIENT_JSON = json.dumps({"installed": {
    "client_id": "123-fake.apps.googleusercontent.com", "client_secret": "GOCSPX-fakesecret",
    "redirect_uris": ["http://localhost"]}})


WEB_JSON = json.dumps({"web": {
    "client_id": "789-web.apps.googleusercontent.com", "client_secret": "GOCSPX-webfakesecret",
    "redirect_uris": ["http://127.0.0.1:18094/", "https://mac-ejemplo.colas-alfa.ts.net/"]}})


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
        parsed = urllib.parse.parse_qs(u.query)
        q = {k: v[0] for k, v in parsed.items()}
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
            if q["q"].startswith("from:jobalerts-noreply@linkedin.com ") and ("newer_than:" in q["q"] or "after:" in q["q"]):
                return 200, json.dumps({"messages": [{"id": "m1"}]}).encode()
            assert q["q"].startswith(("newer_than:", "after:"))  # the non-alert recent scan
            return 200, json.dumps({"messages": []}).encode()
        if path == "/history":
            if self.history_expired:
                return 404, b"{}"
            return 200, json.dumps({"history": [{"messagesAdded": [{"message": {"id": "m2"}}]},
                                                {"messagesAdded": [{"message": {"id": "m3"}}]}],
                                    "historyId": "1010"}).encode()
        mid = path.rsplit("/", 1)[-1]
        frm, raw = self.messages[mid]
        if q.get("format") == "metadata":
            msg = email.message_from_bytes(raw)
            headers = []
            for name in parsed.get("metadataHeaders") or ["From"]:
                value = str(msg.get(name) or "")
                if not value and name.lower() == "from":
                    value = frm  # fixtures may give a raw body without the From header
                if value:
                    headers.append({"name": name, "value": value})
            return 200, json.dumps({"id": mid, "payload": {"headers": headers}}).encode()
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
