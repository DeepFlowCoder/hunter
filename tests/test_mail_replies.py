import json
import sqlite3
import urllib.parse

import pytest

from tooling import gmail_alerts as gm
from tooling import mail_replies as mr
from tooling import workflow, ui_text
from tests.test_discover import TODAY, env, fake_client  # noqa: F401 (env is a fixture)
from tests.test_gmail_alerts import FakeGoogle, _connected
from tests.test_app import running  # noqa: F401 (fixture)


def _mail(frm, subject, body):
    return (f"From: {frm}\r\nSubject: {subject}\r\nDate: Tue, 24 Nov 2026 09:00:00 -0600\r\n"
            f"Content-Type: text/plain; charset=utf-8\r\n\r\n{body}").encode()


class RepliesGoogle(FakeGoogle):
    """The fixture mailbox plus senders from the pipeline and outside it."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.messages.update({
            "r1": ("Talent Team <talent@exampleco.com>",
                   _mail("talent@exampleco.com", "Your application",
                         "Thank you for applying. Unfortunately we are not moving forward.")),
            "r2": ("Greenhouse <no-reply@us.greenhouse-mail.io>",
                   _mail("no-reply@us.greenhouse-mail.io", "Example Co — next step",
                         "We would like to schedule an interview with Example Co.")),
            "r3": ("Ana <ana@samplecorp.com>",
                   _mail("ana@samplecorp.com", "Hola",
                         "Gracias por tu mensaje, te cuento la próxima semana.")),
            "r4": ("Someone <friend@totally-unrelated.net>",
                   _mail("friend@totally-unrelated.net", "hi", "call me")),
        })

    def __call__(self, method, url, headers, body, timeout):
        import urllib.parse
        u = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        path = u.path.replace("/gmail/v1/users/me", "")
        if path == "/history":
            return 200, json.dumps({"history": [{"messagesAdded": [{"message": {"id": m}} for m in
                                                              ("r1", "r2", "r3", "r4")]}],
                                    "historyId": "2020"}).encode()
        if path == "/messages" and not q.get("q", "").startswith("from:"):
            ids = [{"id": m} for m in ("m1", "r1", "r2", "r3", "r4")]
            return 200, json.dumps({"messages": ids}).encode()
        return super().__call__(method, url, headers, body, timeout)


@pytest.fixture
def pipeline_with_applied(env, monkeypatch):
    """The discover fixtures plus one role at Applied, so a rejection can move it."""
    from tooling import discover
    discover.run(env.targets, client=fake_client(), today=TODAY)
    key = _db(env, "SELECT key FROM opportunities WHERE company='Example Co' LIMIT 1")[0][0]
    workflow.decide(key, "To Apply", TODAY)
    workflow.transition(key, "Applied", "To Apply", TODAY)
    events = env.tmp_path / "mail_events.json"
    monkeypatch.setattr(mr, "EVENTS_PATH", str(events))
    env.events = events
    env.applied_key = key
    return env


def _db(env, sql, params=()):
    con = sqlite3.connect(env.db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


# ---- units ----

def test_sender_company_matches_pipeline_domains_only():
    companies = {"exampleco": "Example Co", "wrenai": "Wren AI", "kiln": "Kiln"}
    assert mr.sender_company("talent@exampleco.com", companies) == "Example Co"
    assert mr.sender_company("ana@wren.ai", companies) == "Wren AI"
    assert mr.sender_company("jobs@kiln.dev", companies) == "Kiln"
    assert mr.sender_company("someone@unrelated.io", companies) == ""
    # only the label before the TLD counts: lookalikes and suffix tricks do not match
    assert mr.sender_company("someone@exampleco.com.evil.net", companies) == ""
    assert mr.sender_company("x@evil-exampleco.com", companies) == ""
    # known heuristic limit: a short public domain that prefixes the folded
    # company name matches (example.com ~ "Example Co"); documented, bounded
    # to reading and discarding that body in memory
    assert mr.sender_company("someone@example.com", companies) == "Example Co"


def test_pipeline_companies_uses_folded_tokens(pipeline_with_applied):
    companies = mr.pipeline_companies()
    # OwnSite Inc has no board adapter in the fixtures, so it never enters the pipeline
    assert companies == {"exampleco": "Example Co", "samplecorp": "SampleCorp", "demoorg": "DemoOrg"}


def test_is_ats():
    assert mr.is_ats("no-reply@us.greenhouse-mail.io")
    assert mr.is_ats("notifications@lever.co")
    assert mr.is_ats("noreply@ashbyhq.com")
    assert not mr.is_ats("talent@exampleco.com")


def test_classify_rejection_wins_over_invite_words():
    assert mr.classify(mr._fold("after the interview, unfortunately we are not moving forward")) == "rejection"
    assert mr.classify(mr._fold("we would like to schedule an interview next week")) == "invite"
    assert mr.classify(mr._fold("lamentamos informarte que no seguiremos con tu proceso")) == "rejection"
    assert mr.classify(mr._fold("gracias, te cuento la próxima semana")) == "reply"


# ---- end to end, through gmail sync ----

def test_sync_detects_and_moves_stages_without_storing_bodies(env, pipeline_with_applied, stub_credential_store, tmp_path):
    google = RepliesGoogle()
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)

    summary = gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY,
                      targets_path=str(tmp_path / "absent.yaml"), state_path=state,
                      on_other=mr.handler())

    events = summary["mail_events"]
    kinds = {e["id"]: e["kind"] for e in events}
    assert kinds == {"r1": "rejection", "r2": "invite", "r3": "reply"}
    # only pipeline/ATS bodies were read (plus the LinkedIn alert itself)
    assert set(google.raw_fetched()) == {"m1", "r1", "r2", "r3"}
    # the rejection moved the applied role; the event file holds state, never text
    assert _db(env, "SELECT status FROM opportunities WHERE key=?", (env.applied_key,)) == [("Rejected",)]
    stored = env.events.read_text()
    assert "Unfortunately" not in stored and "schedule an interview" not in stored
    by_id = {e["id"]: e for e in json.loads(stored)}
    assert by_id["r1"]["company"] == "Example Co" and by_id["r1"]["at"] == "2026-11-24"
    assert by_id["r2"]["company"] == "Example Co" and by_id["r2"]["kind"] == "invite"
    assert by_id["r3"]["company"] == "SampleCorp" and by_id["r3"]["kind"] == "reply"
    assert all(e["key"] for e in events)


def test_sync_is_idempotent_per_message(env, pipeline_with_applied, stub_credential_store, tmp_path):
    google = RepliesGoogle()
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    handler = mr.handler()
    gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY,
            targets_path=str(tmp_path / "absent.yaml"), state_path=state, on_other=handler)
    # a second handler run over the same message ids stores nothing twice
    again = mr.process("r3", "ana@samplecorp.com", lambda: RepliesGoogle().messages["r3"][1],
                       companies=mr.pipeline_companies())
    assert again is None
    assert len(json.loads(env.events.read_text())) == 3


def test_no_pipeline_means_no_reads(env, stub_credential_store, tmp_path):
    google = RepliesGoogle()
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    summary = gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY,
                      targets_path=str(tmp_path / "absent.yaml"), state_path=state,
                      on_other=mr.handler())
    assert summary["mail_events"] == []
    assert google.raw_fetched() == ["m1"]  # empty pipeline -> handler is None, only alerts are read


def test_apply_mail_rules(pipeline_with_applied):
    env = pipeline_with_applied
    assert workflow.apply_mail(env.applied_key, "reply", TODAY) == ""
    assert _db(env, "SELECT status FROM opportunities WHERE key=?", (env.applied_key,)) == [("Applied",)]
    assert workflow.apply_mail(env.applied_key, "invite", TODAY) == "Phone Screen"
    assert workflow.apply_mail(env.applied_key, "invite", TODAY) == ""  # already past Applied
    assert workflow.apply_mail(env.applied_key, "rejection", TODAY) == "Rejected"
    assert workflow.apply_mail(env.applied_key, "invite", TODAY) == ""  # closed stays closed


# ---- the app shows the state, never the text ----

def test_vacante_shows_mail_events_and_fuentes_says_the_new_promise(running, monkeypatch, tmp_path):
    events = tmp_path / "mail_events.json"
    monkeypatch.setattr(mr, "EVENTS_PATH", str(events))
    key = _db(running, "SELECT key FROM opportunities WHERE company='Example Co' LIMIT 1")[0][0]
    workflow.decide(key, "To Apply", TODAY)
    workflow.transition(key, "Applied", "To Apply", TODAY)
    workflow.apply_mail(key, "rejection", TODAY)
    mr.save_events([{"id": "x1", "company": "Example Co", "kind": "rejection",
                     "at": TODAY, "key": key}], str(events))
    b = running.browser
    page = b.get("/vacante?k=" + urllib.parse.quote(key, safe=""))[2]
    assert "Rechazo detectado en el correo" in page and ui_text.date(TODAY) in page
    assert "solo se guarda el estado" in page
    assert "Unfortunately" not in page  # never the text
    fuentes = b.get("/fuentes")[2]
    assert "nunca el texto del correo" in fuentes and "empresas de tu" in fuentes


@pytest.mark.parametrize("payload,expected", [
    ("Content-Type: multipart/alternative; boundary=x\r\n\r\n"
     "--x\r\nContent-Type: text/html\r\n\r\n<p>HTML only</p>\r\n--x--\r\n", "invitacion"),
    ("Content-Type: multipart/mixed; boundary=x\r\n\r\n--x--\r\n", "invitacion"),
    ("Content-Type: text/plain\r\n\r\nSchedule an interview", "schedule an interview"),
    ("Content-Type: multipart/mixed; boundary=x\r\n\r\n"
     "--x\r\nContent-Type: multipart/alternative; boundary=y\r\n\r\n"
     "--y\r\nContent-Type: text/plain; charset=iso-8859-1\r\n\r\n"
     "Invitaci\xf3n\r\n--y--\r\n--x--\r\n", "invitacion"),
    ("Content-Type: text/plain; charset=unknown-charset\r\n\r\nInterview", "interview"),
])
def test_reply_mime_shapes_without_charset_and_encoded_subject(payload, expected):
    raw = ("Subject: =?utf-8?q?Invitaci=C3=B3n?=\r\nMIME-Version: 1.0\r\n" + payload).encode("latin-1")
    assert expected in mr._text(raw)


def test_gmail_sync_handles_html_only_multipart_reply(pipeline_with_applied, tmp_path):
    google = RepliesGoogle()
    google.messages["r2"] = ("Greenhouse <no-reply@us.greenhouse-mail.io>",
        b"Subject: Example Co interview invitation\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: multipart/alternative; boundary=x\r\n\r\n"
        b"--x\r\nContent-Type: text/html\r\n\r\n<p>Private body</p>\r\n--x--\r\n")
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    result = gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY,
                     targets_path=str(tmp_path / "absent.yaml"), state_path=state,
                     on_other=mr.handler())
    assert any(e["id"] == "r2" and e["kind"] == "invite" for e in result["mail_events"])
    assert "Private body" not in pipeline_with_applied.events.read_text()


def test_settling_a_mail_marks_it_and_the_roles_earlier_ones_and_keeps_only_states(tmp_path):
    """Intent (approved plan «Hunter como usuario», part tarjetas-de-decision): «Ya respondí» closes the card; states and dates only."""
    path = str(tmp_path / "events.json")
    first = {"id": "1", "company": "Example Co", "kind": "reply", "at": "2026-11-20", "key": "a"}
    asked = {"id": "2", "company": "Example Co", "kind": "invite", "at": "2026-11-22", "key": "a"}
    later = {"id": "3", "company": "Example Co", "kind": "reply", "at": "2026-11-24", "key": "a"}
    other = {"id": "4", "company": "SampleCorp", "kind": "reply", "at": "2026-11-21", "key": "b"}
    mr.save_events([first, asked, later, other], path)
    assert mr.settle("2", "answered", "2026-11-25", path) == {**asked, "handled": "2026-11-25", "how": "answered"}
    assert mr.load_events(path) == [{**first, "handled": "2026-11-25", "how": "earlier"},
                                    {**asked, "handled": "2026-11-25", "how": "answered"}, later, other]
    assert mr.settle("2", "closed", "2026-11-26", path) is None  # already dealt with: nothing changes
    assert mr.load_events(path)[1]["how"] == "answered"
    with pytest.raises(ValueError, match="No encuentro ese correo"):
        mr.settle("9", "answered", "2026-11-25", path)
    with pytest.raises(ValueError, match="No reconozco esa respuesta"):
        mr.settle("3", "borrado", "2026-11-25", path)


def test_the_mail_a_reply_would_answer_is_the_newest_unhandled_one_and_never_a_rejection(tmp_path):
    path = str(tmp_path / "events.json")
    mr.save_events([{"id": "1", "kind": "reply", "at": "2026-11-20", "key": "a"},
                    {"id": "2", "kind": "invite", "at": "2026-11-22", "key": "a"},
                    {"id": "3", "kind": "rejection", "at": "2026-11-23", "key": "a"},
                    {"id": "4", "kind": "reply", "at": "2026-11-24", "key": "a", "handled": "2026-11-24", "how": "answered"}], path)
    assert mr.waiting("a", path=path)["id"] == "2" and mr.waiting("a", "1", path)["id"] == "1"
    assert mr.waiting("a", "3", path) is None and mr.waiting("a", "4", path) is None and mr.waiting("b", path=path) is None


@pytest.mark.parametrize("mail_id,url", [("19b3f0c2a1d4e5f0", "https://mail.google.com/mail/#all/19b3f0c2a1d4e5f0"),
                                         ("r2\"><script>", "https://mail.google.com/mail/"), ("", "https://mail.google.com/mail/")])
def test_the_gmail_link_opens_that_message_only_for_a_gmail_shaped_id(mail_id, url):
    assert mr.gmail_url({"id": mail_id}) == url
