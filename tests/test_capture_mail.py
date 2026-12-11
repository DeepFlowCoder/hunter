import base64
import contextlib
from email.message import EmailMessage
import json
import urllib.parse

import pytest

from tooling import app, capture_mail as mail, gmail_alerts as gm
from tooling import app_core
from tests.test_discover import env, fake_client, TODAY  # noqa: F401
from tests.test_gmail_alerts import CLIENT_JSON, FakeGoogle, _connected
from tests.test_triage import make_two_profiles


ACCOUNT = "test.person@example.com"


def message(subject="Vacante Senior Program Manager, Operations at Example Co", sender=ACCOUNT, to=ACCOUNT, html=False):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    if html:
        msg.set_content('<p>Una vacante</p><a href="https://job-boards.greenhouse.io/exampleco/jobs/4001001">Ver</a>', subtype="html")
    else:
        msg.set_content("https://job-boards.greenhouse.io/exampleco/jobs/4001001")
    return msg


class MailGoogle(FakeGoogle):
    def __init__(self, messages):
        super().__init__()
        self.mail = messages
        self.mail_calls = []

    def __call__(self, method, url, headers, body, timeout):
        u = urllib.parse.urlsplit(url)
        q = urllib.parse.parse_qs(u.query)
        if u.path.endswith("/messages"):
            assert method == "GET"
            assert q["q"] == [f"from:{ACCOUNT} to:{ACCOUNT} subject:Vacante newer_than:30d"]
            self.mail_calls.append((method, u.path, q))
            return 200, json.dumps({"messages": [{"id": i} for i in self.mail]}).encode()
        if "/messages/" in u.path:
            assert method == "GET"
            self.mail_calls.append((method, u.path, q))
            msg = self.mail[u.path.rsplit("/", 1)[-1]]
            if q.get("format") == ["metadata"]:
                assert set(q["metadataHeaders"]) == {"From", "To", "Subject"}
                result = {"payload": {"headers": [{"name": k, "value": str(v)} for k, v in msg.items()]}}
            else:
                result = {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}
            return 200, json.dumps(result).encode()
        return super().__call__(method, url, headers, body, timeout)


def test_mail_gates_raw_bodies_and_dedups_locally_using_stub_keychain(env, tmp_path, stub_credential_store):
    google = MailGoogle({"good": message(), "html": message(html=True),
                         "stranger": message(sender="other@example.com"),
                         "not_self": message(to="other@example.com"),
                         "wrong_subject": message(subject="Re: Vacante")})
    state = str(tmp_path / "gmail.json")
    keychain = _connected(google, state)
    calls = []
    def submit(form):
        return app_core.capture_one(form, make_two_profiles(), targets_path=env.targets,
                               http=fake_client(calls), lock=contextlib.nullcontext(), today=TODAY)
    result = mail.sync(submit, keychain=keychain, http=gm.Http(google), state_path=state)
    assert result == {"captured": 2, "pending": 0}
    raw_ids = [path.rsplit("/", 1)[-1] for _, path, q in google.mail_calls if q.get("format") == ["raw"]]
    assert raw_ids == ["good", "html"]
    assert mail.sync(submit, keychain=keychain, http=gm.Http(google), state_path=state)["captured"] == 0
    assert all(method == "GET" for method, _, _ in google.mail_calls)
    assert stub_credential_store.calls()  # every credential read was the test's fake security executable
    assert len(app_core.db_rows("SELECT * FROM opportunities")) == 1
    assert len(app_core.db_rows("SELECT * FROM captured_mail")) == 2
    assert app_core.db_rows("SELECT * FROM captured_roles")
    assert len(calls) == 2


def test_disconnected_mail_reads_no_credentials(tmp_path, stub_credential_store):
    assert mail.sync(lambda form: None, state_path=str(tmp_path / "missing")) == {"captured": 0, "pending": 0}
    assert not stub_credential_store.calls()


def test_revoked_grant_asks_for_a_reconnect_and_reads_no_mail(tmp_path, stub_credential_store):
    google = MailGoogle({"good": message()})
    state = str(tmp_path / "gmail.json")
    keychain = _connected(google, state)
    google.refresh_error = "invalid_grant"

    with pytest.raises(gm.Revoked):
        mail.sync(lambda form: pytest.fail("no capture"), keychain=keychain, http=gm.Http(google), state_path=state)

    assert gm.load_state(state)["needs_reconnect"] is True and not google.mail_calls


def test_failed_capture_is_retryable(env, tmp_path):
    google = MailGoogle({"good": message()})
    state = str(tmp_path / "gmail.json")
    keychain = _connected(google, state)
    def fail(form):
        raise ValueError("Synthetic missing metadata")
    assert mail.sync(fail, keychain=keychain, http=gm.Http(google), state_path=state)["pending"] == 1
    assert not app_core.db_rows("SELECT * FROM captured_mail")
    accepted = []
    assert mail.sync(accepted.append, keychain=keychain, http=gm.Http(google), state_path=state)["captured"] == 1
    assert accepted


def test_multiple_links_and_text_only_are_normalized():
    msg = message()
    msg.set_content("https://jobs.lever.co/co/aaa\nhttps://jobs.ashbyhq.com/co/bbb\nhttps://jobs.lever.co/co/aaa")
    assert len(mail.forms(msg.as_bytes(), ACCOUNT)) == 2
    msg.set_content("Synthetic role description " * 8)
    form, = mail.forms(msg.as_bytes(), ACCOUNT)
    assert form["company"] == "Example Co" and form["title"] == "Senior Program Manager, Operations"
    assert len(form["texto"]) > 80
