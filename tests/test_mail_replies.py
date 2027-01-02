import email.header
import json
import sqlite3
import urllib.parse

import pytest

from tooling import gmail_alerts as gm
from tooling import mail_replies as mr
from tooling import daily_notice, workflow, ui_text
from tests.support_discover import TODAY, fake_client
from tests.support_gmail_alerts import FakeGoogle, _connected


def _mail(frm, subject, body):
    return (f"From: {frm}\r\nSubject: {subject}\r\nDate: Tue, 24 Nov 2026 09:00:00 -0600\r\n"
            f"Content-Type: text/plain; charset=utf-8\r\n\r\n{body}").encode()


class RepliesGoogle(FakeGoogle):
    """The fixture mailbox plus senders from the pipeline and outside it."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.mail = ["r1", "r2", "r3", "r4"]
        self.messages.update({
            "r1": ("Talent Team <talent@exampleco.com>",
                   _mail("talent@exampleco.com", "Your application",
                         "Thank you for applying. Unfortunately we are not moving forward. Role: Senior Program Manager, Operations.")),
            "r2": ("Greenhouse <no-reply@us.greenhouse-mail.io>",
                   _mail("no-reply@us.greenhouse-mail.io", "Example Co — next step",
                         "We would like to schedule an interview with Example Co for Senior Program Manager, Operations.")),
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
            return 200, json.dumps({"history": [{"messagesAdded": [{"message": {"id": m}} for m in self.mail]}],
                                    "historyId": "2020"}).encode()
        if path == "/messages" and not q.get("q", "").startswith("from:"):
            ids = [{"id": m} for m in ["m1", *self.mail]]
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
    # r3 shares SampleCorp's domain but says nothing of an application: read in memory, never recorded
    assert kinds == {"r1": "rejection", "r2": "invite"}
    # only pipeline/ATS bodies were read (plus the LinkedIn alert itself)
    assert set(google.raw_fetched()) == {"m1", "r1", "r2", "r3"}
    # the rejection moved the applied role; the event file holds state, never text
    assert _db(env, "SELECT status FROM opportunities WHERE key=?", (env.applied_key,)) == [("Rejected",)]
    stored = env.events.read_text()
    assert "Unfortunately" not in stored and "schedule an interview" not in stored
    by_id = {e["id"]: e for e in json.loads(stored)}
    assert by_id["r1"]["company"] == "Example Co" and by_id["r1"]["at"] == "2026-11-24"
    assert by_id["r2"]["company"] == "Example Co" and by_id["r2"]["kind"] == "invite"
    assert "r3" not in by_id
    assert all(e["key"] for e in events)


def test_sync_is_idempotent_per_message(env, pipeline_with_applied, stub_credential_store, tmp_path):
    google = RepliesGoogle()
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    handler = mr.handler()
    gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY,
            targets_path=str(tmp_path / "absent.yaml"), state_path=state, on_other=handler)
    # a second handler run over the same message ids stores nothing twice
    again = mr.process("r1", "talent@exampleco.com", lambda: RepliesGoogle().messages["r1"][1],
                       companies=mr.pipeline_companies())
    assert again is None
    assert len(json.loads(env.events.read_text())) == 2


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
    fuentes = b.get("/fuentes?fuente=gmail")[2]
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


# ---- only mail about an application counts (approved plan «Hunter 1.9», part mail-signal) ----

def _eml(frm, subject, body, *, date="Tue, 24 Nov 2026 16:02:11 -0600", extra=""):
    """A message as Gmail's raw format gives it: headers, then a plain and an HTML part."""
    return (f"From: {frm}\r\nTo: person@example.test\r\nSubject: {subject}\r\nDate: {date}\r\n{extra}"
            f"MIME-Version: 1.0\r\nContent-Type: multipart/alternative; boundary=\"b1\"\r\n\r\n"
            f"--b1\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n{body}\r\n"
            f"--b1\r\nContent-Type: text/html; charset=UTF-8\r\n\r\n<html><body><p>{body}</p></body></html>\r\n--b1--\r\n").encode()


# The reported case: a ride receipt from a company that also has a role open, with the hiring line its footer carries.
# Its mailbox is one the automated-sender rule does not know, so only the receipt's subject can drop it.
RECEIPT = ("Example Co <trips@exampleco.com>", _eml(
    "Example Co <trips@exampleco.com>", "Your Tuesday evening trip with Example Co",
    "Thanks for riding with Example Co.\r\nTotal MX$84.00\r\nTrip fare MX$71.20 - Booking fee MX$12.80\r\n"
    "Example Co is hiring drivers and engineers: see open positions."))
RECRUITER = ("Laura Mendez <laura.mendez@exampleco.com>", _eml(
    "Laura Mendez <laura.mendez@exampleco.com>", "Re: Your application for Operations Manager",
    "Hi, thanks for your application. I'm reviewing it with the hiring manager and will write again "
    "next week with next steps.\r\nLaura Mendez | Example Co"))
COLLEAGUE = ("Diego Ruiz <diego.ruiz@exampleco.com>", _eml(
    "Diego Ruiz <diego.ruiz@exampleco.com>", "Lunch on Friday?",
    "Are you around for lunch on Friday? There's a new taco place near the office."))
NEWSLETTER = ("Example Co <news@exampleco.com>", _eml(
    "Example Co <news@exampleco.com>", "Inside Example Co: what we shipped in November",
    "We're hiring across operations and engineering. See our open positions and apply today.",
    extra="List-Unsubscribe: <mailto:unsubscribe@exampleco.com?subject=unsubscribe>\r\nPrecedence: bulk\r\n"))
ATS_REJECTION = ("Example Co Recruiting <no-reply@us.greenhouse-mail.io>", _eml(
    "Example Co Recruiting <no-reply@us.greenhouse-mail.io>", "Your application to Example Co",
    "Thank you for your interest in Example Co and for applying to the Operations Manager role. "
    "Unfortunately, we have decided not to move forward with your application at this time. Senior Program Manager, Operations."))
ATS_INVITE = ("Example Co <no-reply@us.greenhouse-mail.io>", _eml(
    "Example Co <no-reply@us.greenhouse-mail.io>", "Interview invitation: Example Co",
    "Hi, thank you for applying to Example Co. We'd like to invite you to a 45-minute video interview "
    "with the hiring team on Thursday, December 3 at 10:00 AM CST. Reply to this email if that time does not work. Senior Program Manager, Operations."))
DEADLINE = ("Talent Team <talent@exampleco.com>", _eml(
    "Talent Team <talent@exampleco.com>", "Next step: take-home exercise",
    "Thanks for your time on the call. The next step is a short take-home exercise. "
    "Please send it back no later than December 10, 2026. Senior Program Manager, Operations."))


def _sync(google, tmp_path):
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    return gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY,
                   targets_path=str(tmp_path / "absent.yaml"), state_path=state, on_other=mr.handler())["mail_events"]


def _mailbox(**mail):
    google = RepliesGoogle()
    google.mail = list(mail)
    google.messages.update(mail)
    return google


def test_a_receipt_from_a_pipeline_companys_domain_records_nothing(pipeline_with_applied, stub_credential_store, tmp_path):
    env = pipeline_with_applied
    google = _mailbox(receipt=RECEIPT)
    assert _sync(google, tmp_path) == []
    assert "receipt" in google.raw_fetched()  # judged in memory, then dropped
    assert mr.load_events() == []
    assert _db(env, "SELECT status FROM opportunities WHERE key=?", (env.applied_key,)) == [("Applied",)]


def test_a_shared_domain_alone_never_makes_a_reply(pipeline_with_applied, stub_credential_store, tmp_path):
    events = _sync(_mailbox(recruiter=RECRUITER, colleague=COLLEAGUE, newsletter=NEWSLETTER), tmp_path)
    assert [(e["id"], e["kind"]) for e in events] == [("recruiter", "reply")]
    assert [e["id"] for e in mr.load_events()] == ["recruiter"]


def test_an_ats_no_reply_rejection_still_closes_the_role(pipeline_with_applied, stub_credential_store, tmp_path):
    env = pipeline_with_applied
    events = _sync(_mailbox(rejection=ATS_REJECTION), tmp_path)
    assert [(e["id"], e["kind"], e["company"]) for e in events] == [("rejection", "rejection", "Example Co")]
    assert _db(env, "SELECT status FROM opportunities WHERE key=?", (env.applied_key,)) == [("Rejected",)]


@pytest.mark.parametrize("frm,subject,body", [
    ("Example Co Recruiting <no-reply@us.greenhouse-mail.io>", "Your application for Payments Operations Manager",
     "Thank you for applying to the Payments Operations Manager role at Example Co. "
     "Unfortunately, we will not be moving forward."),
    ("Talent Team <talent@exampleco.com>", "Tu postulación a Líder de Facturación y Pagos",
     "Gracias por tu interés. Lamentamos informarte que decidimos no continuar con tu postulación."),
    ("Laura Mendez <laura.mendez@exampleco.com>", "Re: Your application for Payments Operations Manager",
     "Hi, thank you for your time. Unfortunately, we decided to move forward with other candidates."),
    ("Laura Mendez <laura.mendez@exampleco.com>", "Equipo de Prepago",
     "Gracias por tu postulación. Lamentamos informarte que no continuaremos con tu proceso."),
])
def test_the_rejection_for_a_payments_or_billing_role_is_not_taken_for_a_receipt(
        pipeline_with_applied, stub_credential_store, tmp_path, frm, subject, body):
    env = pipeline_with_applied
    subject = email.header.Header(subject, "utf-8").encode()  # as mail carries a subject with accents
    events = _sync(_mailbox(rejection=(frm, _eml(frm, subject, body + " Senior Program Manager, Operations."))), tmp_path)
    assert [(e["id"], e["kind"]) for e in events] == [("rejection", "rejection")]
    assert _db(env, "SELECT status FROM opportunities WHERE key=?", (env.applied_key,)) == [("Rejected",)]


def test_the_dates_a_mail_names_are_kept_without_its_text(pipeline_with_applied, stub_credential_store, tmp_path):
    env = pipeline_with_applied
    _sync(_mailbox(invite=ATS_INVITE, deadline=DEADLINE), tmp_path)
    stored = env.events.read_text()
    assert "video interview" not in stored and "take-home" not in stored
    by_id = {e["id"]: e for e in json.loads(stored)}
    assert {k: by_id["invite"][k] for k in ("kind", "date", "time", "on")} == {
        "kind": "invite", "date": "2026-12-03", "time": "10:00 CST", "on": "interview"}
    assert {k: by_id["deadline"][k] for k in ("kind", "date", "time", "on")} == {
        "kind": "reply", "date": "2026-12-10", "time": "", "on": "deadline"}
    assert [ui_text.mail_date(d) for d in mr.dates_for(env.applied_key, TODAY)] == [
        "entrevista el jue 3 dic, 10:00 CST", "plazo el jue 10 dic"]
    # the daily notice names what falls in the coming week: on 1 Dec the interview, not yet the deadline
    line = daily_notice.summary("2026-12-01", str(env.events))
    assert line.endswith(" · Example Co: entrevista el jue 3 dic, 10:00 CST")
    assert mr.dates_for(env.applied_key, "2026-12-11") == []  # once past, a date is no longer shown


@pytest.mark.parametrize("closing", ["rejection mail", "withdrawn"])
def test_a_closed_role_announces_no_date_its_mail_named(pipeline_with_applied, stub_credential_store, tmp_path, closing):
    env = pipeline_with_applied
    mail = dict(invite=ATS_INVITE, deadline=DEADLINE, **({"rejection": ATS_REJECTION} if closing == "rejection mail" else {}))
    _sync(_mailbox(**mail), tmp_path)
    if closing == "withdrawn":
        stage = _db(env, "SELECT status FROM opportunities WHERE key=?", (env.applied_key,))[0][0]
        workflow.transition(env.applied_key, "Withdrawn", stage, TODAY)
    assert _db(env, "SELECT status FROM opportunities WHERE key=?", (env.applied_key,))[0][0] in ("Rejected", "Withdrawn")
    assert [e["on"] for e in json.loads(env.events.read_text()) if e.get("on")] == ["interview", "deadline"]  # still kept
    assert mr.dates_for(env.applied_key, TODAY) == []
    assert "entrevista el" not in daily_notice.summary("2026-12-01", str(env.events))


@pytest.mark.parametrize("text,kind,expected", [
    # the day the mail was sent, 24 Nov 2026, is the earliest date it can mean
    ("Te invitamos a una entrevista el jueves 3 de diciembre a las 15:30 h.", "invite",
     {"date": "2026-12-03", "time": "15:30", "on": "interview"}),
    ("Entrevista: mar 1 dic, 9:00 a.m. por videollamada", "invite",  # «mar» is Tuesday, not March
     {"date": "2026-12-01", "time": "09:00", "on": "interview"}),
    ("Thanks for applying on November 20. Can we schedule an interview on January 5 at 2 pm?", "invite",
     {"date": "2027-01-05", "time": "14:00", "on": "interview"}),
    ("Completa la prueba a más tardar el 30 de noviembre.", "reply", {"date": "2026-11-30", "time": "", "on": "deadline"}),
    ("Due to high volume we will write again on December 10.", "reply", None),
    ("After your interview on December 3, unfortunately we are not moving forward.", "rejection", None),
])
def test_a_mail_names_an_interview_or_a_deadline_only_ahead_and_only_when_it_says_which(text, kind, expected):
    assert mr.read_date(mr._fold(text), kind, "2026-11-24") == expected


def test_the_open_case_and_vacante_show_the_dates_the_mail_named(running, monkeypatch, tmp_path):
    monkeypatch.setattr(mr, "EVENTS_PATH", str(tmp_path / "mail_events.json"))
    key = _db(running, "SELECT key FROM opportunities WHERE company='Example Co' LIMIT 1")[0][0]
    workflow.decide(key, "To Apply", TODAY)
    workflow.transition(key, "Applied", "To Apply", TODAY)
    for mid, (frm, raw) in (("invite", ATS_INVITE), ("deadline", DEADLINE)):
        mr.process(mid, frm.split("<")[1].rstrip(">"), lambda raw=raw: raw, companies=mr.pipeline_companies(), today=TODAY)
    # a date already behind today, as a mail read before it passed would have left it
    mr.save_events(mr.load_events() + [{"id": "old", "company": "Example Co", "kind": "invite", "at": "2026-11-18",
                                       "key": key, "date": "2026-11-24", "time": "", "on": "interview"}])
    q = urllib.parse.quote(key, safe="")
    case = running.browser.get(f"/?carril=curso&k={q}")[2].split("<section class=case")[1].split("</section>")[0]
    assert "del correo: entrevista el jue 3 dic, 10:00 CST · del correo: plazo el jue 10 dic" in case
    page = running.browser.get(f"/vacante?k={q}")[2]
    assert "✉ Del correo: entrevista el jue 3 dic, 10:00 CST" in page and "✉ Del correo: plazo el jue 10 dic" in page
    assert "mar 24 nov" not in case + page


def test_the_switch_stops_company_mail_and_turning_it_on_resumes(running, monkeypatch, tmp_path, stub_credential_store):
    monkeypatch.setattr(mr, "EVENTS_PATH", str(tmp_path / "mail_events.json"))
    a, b = running.app, running.browser
    google = _mailbox(recruiter=RECRUITER)
    _connected(google, a.gmail_state)
    a.gmail_http = gm.Http(google)
    assert b.post("/gmail/empresas", {"csrf": b.csrf(), "estado": "off"})[0] == 303
    fuentes = b.get("/fuentes?fuente=gmail")[2]
    assert "Hunter ya no lee correos de empresas." in fuentes
    assert "<button role=switch aria-checked=false>Leer correos de empresas</button>" in fuentes
    b.post("/buscar", {"csrf": b.csrf()})
    a.search.thread.join(30)
    assert google.raw_fetched() == ["m1"] and mr.load_events() == []  # the alert is read, no company mail
    b.post("/gmail/empresas", {"csrf": b.csrf(), "estado": "on"})
    assert "<button role=switch aria-checked=true>Dejar de leer correos de empresas</button>" in b.get("/fuentes?fuente=gmail")[2]
    b.post("/buscar", {"csrf": b.csrf()})
    a.search.thread.join(30)
    assert "recruiter" in google.raw_fetched() and [e["id"] for e in mr.load_events()] == ["recruiter"]


# ---- an application receipt moves the stage, and never confirms the send ----

ACK_BODY = ("Thank you for applying to the Payments Operations Manager role at Example Co. "
           "We received your application and will be in touch.")


def _ack(env, click_day, monkeypatch, *, other_unconfirmed=False, tmp_path=None):
    """One role of Example Co left to send, whose send the person's own click left unconfirmed on `click_day`; returns
    the event the receipt (dated 24 Nov 2026) makes, and the role's key."""
    import datetime
    from tooling import discover, envio_auto as ea
    monkeypatch.setattr(ea, "DIR", tmp_path / "envio")
    discover.run(env.targets, client=fake_client(), today=TODAY)
    keys = [r[0] for r in _db(env, "SELECT key FROM opportunities WHERE company='Example Co' AND (status IS NULL OR status='') ORDER BY key")]
    for k in keys[:1] + ([env.applied_key] if other_unconfirmed else []):
        if k == keys[0]:
            workflow.decide(k, "To Apply", TODAY)
        ea.record_application(k, "greenhouse", "persona", 0, datetime.datetime.fromisoformat(click_day + "T10:00:00").timestamp(),
                              load="form", unsure=True)
    event = mr.process("a1", "talent@exampleco.com", lambda: _mail("talent@exampleco.com", "Application received", ACK_BODY + " " + keys[0]),
                       companies=mr.pipeline_companies(), events_path=str(env.events), today="2026-11-24")
    return event, keys[0]


def test_a_receipt_tied_to_the_only_unconfirmed_send_moves_the_role_to_postulada_and_confirms_nothing(pipeline_with_applied, tmp_path, monkeypatch):
    from tooling import envio_auto as ea
    env = pipeline_with_applied
    event, key = _ack(env, "2026-11-24", monkeypatch, tmp_path=tmp_path)
    assert event["kind"] == "reply" and event["ack"] is True and event["acuse"] == "ligado"
    assert _db(env, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("Applied",)]
    assert _db(env, "SELECT status FROM status_history WHERE key=? ORDER BY id DESC LIMIT 1", (key,)) == [("Applied",)]
    entry = next(x for x in ea.registro() if x["key"] == key)
    assert entry["confirmed"] is False and entry["unknown"] is True  # the person's own answer stays theirs
    assert ea.unlock_progress("greenhouse") == (0, 0)


@pytest.mark.parametrize("click_day,other", [("2026-11-25", False), ("2026-11-23", True)])
def test_a_receipt_before_the_click_or_with_two_unconfirmed_roles_is_only_noted_and_the_role_stays(pipeline_with_applied, tmp_path, monkeypatch, click_day, other):
    env = pipeline_with_applied
    event, key = _ack(env, click_day, monkeypatch, other_unconfirmed=other, tmp_path=tmp_path)
    assert event["acuse"] == "dudoso"
    assert _db(env, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("To Apply",)]


def test_a_receipt_for_a_role_with_no_unconfirmed_send_changes_nothing(pipeline_with_applied, tmp_path, monkeypatch):
    from tooling import discover, envio_auto as ea
    env = pipeline_with_applied
    monkeypatch.setattr(ea, "DIR", tmp_path / "envio")
    discover.run(env.targets, client=fake_client(), today=TODAY)
    event = mr.process("a2", "talent@exampleco.com", lambda: _mail("talent@exampleco.com", "Application received", ACK_BODY),
                       companies=mr.pipeline_companies(), events_path=str(env.events), today="2026-11-24")
    assert "acuse" not in event
