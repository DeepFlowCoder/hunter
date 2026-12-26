import contextlib

import pytest

from tooling import capture_mail as mail, gmail_alerts as gm
from tooling import app_core
from tests.support_capture_mail import ACCOUNT, MailGoogle, message
from tests.support_discover import fake_client, TODAY
from tests.support_gmail_alerts import _connected
from tests.support_triage import make_two_profiles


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


def test_a_bare_href_in_an_html_mail_does_not_stop_the_sync():
    # Intent: a valueless <a href> in a job mail (HTML only) must not crash the mail read; the real link still counts.
    msg = message()
    msg.set_content('<p><a href>apply</a> <a href="https://jobs.lever.co/co/aaa">see the role</a></p>', subtype="html")
    form, = mail.forms(msg.as_bytes(), ACCOUNT)
    assert form["texto"].startswith("https://jobs.lever.co/co/aaa · ")


def test_multiple_links_and_text_only_are_normalized():
    msg = message()
    msg.set_content("https://jobs.lever.co/co/aaa\nhttps://jobs.ashbyhq.com/co/bbb\nhttps://jobs.lever.co/co/aaa")
    assert len(mail.forms(msg.as_bytes(), ACCOUNT)) == 2
    msg.set_content("Synthetic role description " * 8)
    form, = mail.forms(msg.as_bytes(), ACCOUNT)
    assert form["company"] == "Example Co" and form["title"] == "Senior Program Manager, Operations"
    assert len(form["texto"]) > 80
