"""Intent (plan part reclutadores-fuera-busqueda): a LinkedIn recruiter message copied to Gmail becomes one
«¿Es una oportunidad?» decision with its subject and a company hint from the subject, «Seguir» creates a captured
opportunity through capture_one and follows that company's domain mail (including a meeting invitation's stage and
date from its calendar part), «No me interesa» drops it, a Fuentes switch stops the reading, and no body or link is
stored or fetched. Fixtures are made up; only the real sender form inmail-hit-reply@linkedin.com is used."""

import email
import io
import json
import os
import urllib.parse

import pytest

from tooling import (
    app_core,
    gmail_alerts as gm,
    mail_follow,
    mail_recruiters,
    mail_replies,
    mail_replay,
)
from tests.support_app import _db
from tests.support_decision_cards import button, card, cards_of, press, read
from tests.support_gmail_alerts import _connected
from tests.support_mail_process import CAL, MailboxGoogle, mail

RECRUITER = "inmail-hit-reply@linkedin.com"
SECRET = "CUERPO-PRIVADO-QUE-NO-DEBE-GUARDARSE"
LINKEDIN_LINK = "https://www.linkedin.com/in/persona-inventada/"


@pytest.fixture(autouse=True)
def isolated_recruiters(tmp_path, monkeypatch):
    """Each test gets its own events, followed companies and recruiter proposals; no file from the session leaks."""
    events = tmp_path / "mail_events.json"
    monkeypatch.setenv("MAIL_EVENTS", str(events))
    monkeypatch.setattr(mail_replies, "EVENTS_PATH", str(events))
    monkeypatch.setattr(mail_recruiters, "PATH", str(tmp_path / "mail_recruiters.json"))
    yield
    for path in (mail_follow.path(), mail_recruiters.path()):
        if os.path.exists(path):
            os.remove(path)


def recruiter_raw(subject="Senior Backend Engineer at Example Co", day="Fri, 18 Dec"):
    return mail(
        RECRUITER,
        subject,
        f"Hola, soy una reclutadora inventada. {SECRET} {LINKEDIN_LINK}",
        day,
    )


def meta_of(raw):
    """The Gmail metadata headers the reader asks for: Subject and Date, never the body."""
    msg = email.message_from_bytes(raw)
    return {"subject": msg.get("Subject", ""), "date": msg.get("Date", "")}


def invitation_raw(day="Mon, 24 Nov"):
    """A meeting invitation from a followed company whose words name no interview or scheduling: only its calendar
    part gives the kind and the date."""
    return mail(
        "Persona <tal@iconn.com.mx>",
        "Reunión de equipo",
        "Nos vemos el próximo lunes a las 14:00 por Microsoft Teams.",
        day,
        calendar=CAL,
    )


def home(b):
    return b.get("/")[2]


# ---- what is read and what is never kept ----


def test_only_inmail_recruiters_are_recognised_not_job_alerts_other_linkedin_notices_or_other_senders():
    assert mail_recruiters.is_recruiter(RECRUITER)
    assert mail_recruiters.is_recruiter("Liliana <inmail-hit-reply@linkedin.com>")
    assert not mail_recruiters.is_recruiter(
        "Job Alerts <jobalerts-noreply@linkedin.com>"
    )
    assert not mail_recruiters.is_recruiter("LinkedIn <messages-noreply@linkedin.com>")
    assert not mail_recruiters.is_recruiter("LinkedIn <messaging-digest@linkedin.com>")
    assert not mail_recruiters.is_recruiter("LinkedIn <recruiter-noreply@linkedin.com>")
    assert not mail_recruiters.is_recruiter("recruiter@example.com")


def test_subject_parsing_prefills_a_company_and_role_for_the_person_to_correct():
    assert mail_recruiters.parse_subject("Senior Backend Engineer at Example Co") == (
        "Senior Backend Engineer",
        "Example Co",
    )
    assert mail_recruiters.parse_subject("Contacto Iconn") == ("", "Iconn")
    assert mail_recruiters.parse_subject("Guidepoint - oportunidad de consultoria") == (
        "oportunidad de consultoria",
        "Guidepoint",
    )
    assert mail_recruiters.parse_subject("Project Manager - Mexico City (Remote)") == (
        "Project Manager",
        "",
    )
    assert mail_recruiters.parse_subject("") == ("", "")


def test_a_proposal_keeps_only_the_id_date_subject_and_hints_and_never_the_body_or_link():
    raw = recruiter_raw()
    event = mail_recruiters.judge(
        "r1", RECRUITER, lambda: meta_of(raw), today="2026-11-25"
    )
    assert (
        event["id"] == "r1"
        and event["kind"] == "opportunity"
        and event["state"] == "proposed"
    )
    assert (
        event["at"] == "2026-12-18"
        and event["subject"] == "Senior Backend Engineer at Example Co"
    )
    assert (event["company"], event["title"]) == (
        "Example Co",
        "Senior Backend Engineer",
    )
    stored = json.dumps(event)
    assert (
        SECRET not in stored
        and LINKEDIN_LINK not in stored
        and "linkedin.com" not in stored
    )

    def never(*_a, **_k):
        raise AssertionError("a non-recruiter message must not fetch headers")

    assert mail_recruiters.judge("r0", "recruiter@linkedin.com", never) is None


def test_following_and_dismissing_drop_the_subject_and_hints_leaving_only_id_state_date_and_key():
    mail_recruiters.save(
        [
            mail_recruiters.judge(
                "r1", RECRUITER, lambda: meta_of(recruiter_raw()), today="2026-11-25"
            ),
            mail_recruiters.judge(
                "r2", RECRUITER, lambda: meta_of(recruiter_raw()), today="2026-11-25"
            ),
        ]
    )
    assert mail_recruiters.follow("r1", "nourl::x::0")["state"] == "seguida"
    assert mail_recruiters.dismiss("r2")["state"] == "no"
    for event in mail_recruiters.load():
        assert set(event) <= {"id", "kind", "state", "at", "key"}
        assert (
            "subject" not in event and "company" not in event and "title" not in event
        )
        assert SECRET not in json.dumps(event) and LINKEDIN_LINK not in json.dumps(
            event
        )


# ---- the replay tool and the Gmail reader ----


def test_replay_shows_the_recruiter_message_proposed_and_after_seguir_its_invitation_linked_with_its_date(
    pipeline, tmp_path, stub_credential_store
):
    google = MailboxGoogle(
        {
            "invite1": ("Persona <tal@iconn.com.mx>", invitation_raw()),
            "rec1": (
                f"Liliana <{RECRUITER}>",
                recruiter_raw("Contacto Iconn", "Fri, 18 Dec"),
            ),
            "noise": (
                "friend@unrelated.test",
                mail("friend@unrelated.test", "Lunch", "Tuesday?", "Tue, 15 Dec"),
            ),
        }
    )
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    http = gm.Http(google)
    token = gm.access_token(kc, http)
    seen = mail_replay.replay(http, token, days=45)
    assert [(e["id"], e["kind"]) for e in seen] == [("rec1", "opportunity")]
    assert seen[0]["state"] == "proposed" and seen[0]["key"] == ""
    assert SECRET not in json.dumps(seen)
    assert "rec1" not in google.raw_fetched()

    followed = mail_replay.replay(http, token, days=45, follow=["rec1"])
    by_id = {e["id"]: e for e in followed}
    assert by_id["rec1"]["state"] == "seguida" and by_id["rec1"]["company"] == "Iconn"
    invite = by_id["invite1"]
    assert (invite["kind"], invite["key"], invite["date"], invite["time"]) == (
        "invite",
        by_id["rec1"]["key"],
        "2027-01-04",
        "14:00 America/Monterrey",
    )
    assert "rec1" not in google.raw_fetched()

    out = io.StringIO()
    code = mail_replay.main(
        ["--expected", str(tmp_path / "absent.json"), "--seguir", "rec1"],
        http=http,
        keychain=kc,
        out=out,
    )
    assert code == 0
    lines = [line.split("\t") for line in out.getvalue().splitlines()]
    recruit = [r for r in lines if r[0] == "rec1"][0]
    inv = [r for r in lines if r[0] == "invite1"][0]
    assert (recruit[1], recruit[2]) == ("linkedin.com", "opportunity")
    assert (inv[1], inv[2], inv[4]) == (
        "iconn.com.mx",
        "invite",
        "2027-01-04 14:00 America/Monterrey",
    )
    assert (
        recruit[3] == inv[3]
    )  # the opportunity key the capture would create links the invitation
    assert (
        SECRET not in out.getvalue()
        and LINKEDIN_LINK not in out.getvalue()
        and out.getvalue().count("Iconn") == 1  # only the proposal's company column; never the subject it came from
        and "company=Iconn" in recruit
    )


def test_existing_connection_finds_earlier_recruiter_mail_and_seguir_relinks_its_invitation(
    running,
):
    a, b = running.app, running.browser
    google = MailboxGoogle(
        {
            "invite1": ("Persona <tal@iconn.com.mx>", invitation_raw("Mon, 24 Nov")),
            "rec1": (
                f"Liliana <{RECRUITER}>",
                recruiter_raw("Contacto Iconn", "Fri, 18 Dec"),
            ),
        },
        history=[],
    )
    _connected(google, a.gmail_state)
    state = gm.load_state(a.gmail_state)
    state["history_id"] = "1000"
    state.pop("recruiter_rules", None)
    gm.save_state(state, a.gmail_state)
    a.gmail_http = gm.Http(google)
    calls = len(google.calls)
    status, _, _ = b.post("/buscar", {"csrf": b.csrf()})
    assert status == 303
    a.search.thread.join(30)
    assert [p["id"] for p in mail_recruiters.proposals()] == ["rec1"]
    assert not [c for c in google.calls[calls:] if c[1].endswith("/history")]
    assert "rec1" not in google.raw_fetched()
    state = gm.load_state(a.gmail_state)
    assert state["recruiter_rules"] == mail_recruiters.VERSION
    assert not [e for e in mail_replies.load_events() if e["id"] == "invite1"]
    c = card(home(b), "¿Es una oportunidad?")
    assert "Contacto Iconn" in c["text"]
    _, hdrs, _ = press(b, c, "Seguir", empresa="Iconn")
    key = urllib.parse.unquote(hdrs["Location"].split("k=", 1)[1])
    assert gm.load_state(a.gmail_state)["history_id"] == ""
    calls = len(google.calls)
    status, _, _ = b.post("/buscar", {"csrf": b.csrf()})
    assert status == 303
    a.search.thread.join(30)
    assert not [c for c in google.calls[calls:] if c[1].endswith("/history")]
    invite = next(e for e in mail_replies.load_events() if e["id"] == "invite1")
    assert (invite["kind"], invite["key"], invite["date"], invite["time"]) == (
        "invite",
        key,
        "2027-01-04",
        "14:00 America/Monterrey",
    )


# ---- the home card and its answers ----


def test_home_shows_the_subject_prefilled_company_and_both_buttons_and_seguir_captures_and_scores(
    running,
):
    b = running.browser
    mail_recruiters.save(
        [
            {
                "id": "rec1",
                "kind": "opportunity",
                "state": "proposed",
                "at": "2026-11-24",
                "subject": "Senior Backend Engineer at Wrong Co",
                "company": "Wrong Co",
                "title": "Senior Backend Engineer",
            }
        ]
    )
    page = home(b)
    c = card(page, "¿Es una oportunidad?")
    assert "Senior Backend Engineer at Wrong Co" in c["text"]
    follow, _ = button(c, "Seguir")
    assert follow["action"] == "/correo/oportunidad"
    # the prefilled company is editable: the form requires it and sends its value
    assert follow["fields"]["empresa"] == "Wrong Co" and "empresa" in follow["required"]
    assert "No me interesa" in [
        btn["label"] for f in c["forms"] for btn in f["buttons"]
    ]
    assert "linkedin.com" not in page

    status, hdrs, _ = press(b, c, "Seguir", empresa="Iconn")
    assert status == 303 and hdrs["Location"].startswith("/vacante?k=")
    key = urllib.parse.unquote(hdrs["Location"].split("k=", 1)[1])
    row = app_core.find_row(key, running.app.targets_path)
    assert (row["company"], row["title"]) == ("Iconn", "Senior Backend Engineer")
    assert _db(running, "SELECT route FROM captured_roles WHERE key=?", (key,)) == [
        ("text",)
    ]
    assert "Iconn" in mail_follow.names()
    stored = mail_recruiters.load()
    assert (
        len(stored) == 1 and stored[0]["state"] == "seguida" and stored[0]["key"] == key
    )
    assert "subject" not in stored[0] and "company" not in stored[0]
    assert not [c for c in cards_of(home(b)) if c["kind"] == "opportunity"]

    # Paste the role's description later: the captured opportunity is scored like any other.
    jd = ("Lead the payments platform team. " * 12).strip()
    status, hdrs, _ = b.post("/pegar", {"csrf": b.csrf(), "k": key, "jd": jd})
    assert status == 303
    row = app_core.find_row(key, running.app.targets_path)
    assert row["jd_path"]
    assert (
        _db(running, "SELECT score FROM opportunities WHERE key=?", (key,))[0][0]
        is not None
    )


def test_seguir_creates_the_opportunity_for_a_short_company_name_that_cannot_be_followed(
    running,
):
    b = running.browser
    mail_recruiters.save(
        [
            {
                "id": "rec-short",
                "kind": "opportunity",
                "state": "proposed",
                "at": "2026-11-24",
                "subject": "Contacto IBM",
                "company": "IBM",
                "title": "",
            }
        ]
    )
    c = card(home(b), "¿Es una oportunidad?")
    assert button(c, "Seguir")[0]["fields"]["empresa"] == "IBM"
    status, hdrs, _ = press(b, c, "Seguir", empresa="IBM")
    assert status == 303 and hdrs["Location"].startswith("/vacante?k=")
    key = urllib.parse.unquote(hdrs["Location"].split("k=", 1)[1])
    row = app_core.find_row(key, running.app.targets_path)
    assert (row["company"], row["title"]) == ("IBM", "Oportunidad de IBM")
    assert _db(running, "SELECT route FROM captured_roles WHERE key=?", (key,)) == [
        ("text",)
    ]
    assert mail_follow.names() == []
    assert mail_recruiters.find("rec-short") is None
    assert not [c for c in cards_of(home(b)) if c["kind"] == "opportunity"]


def test_no_me_interesa_drops_the_message_without_creating_a_role_or_following_the_company(
    running,
):
    b = running.browser
    mail_recruiters.save(
        [
            {
                "id": "rec2",
                "kind": "opportunity",
                "state": "proposed",
                "at": "2026-11-24",
                "subject": "Contacto Iconn",
                "company": "Iconn",
                "title": "",
            }
        ]
    )
    c = card(home(b), "¿Es una oportunidad?")
    status, _, _ = press(b, c, "No me interesa")
    assert status == 303
    assert mail_recruiters.load() == [
        {"id": "rec2", "kind": "opportunity", "state": "no", "at": "2026-11-24"}
    ]
    assert mail_follow.names() == []
    assert not _db(running, "SELECT key FROM opportunities WHERE company='Iconn'")
    assert not [c for c in cards_of(home(b)) if c["kind"] == "opportunity"]


def test_after_seguir_a_calendar_part_makes_the_meeting_an_invite_linked_with_its_date(
    running,
):
    b = running.browser
    mail_recruiters.save(
        [
            {
                "id": "rec3",
                "kind": "opportunity",
                "state": "proposed",
                "at": "2026-11-20",
                "subject": "Contacto Iconn",
                "company": "Iconn",
                "title": "",
            }
        ]
    )
    _, hdrs, _ = press(
        b, card(home(b), "¿Es una oportunidad?"), "Seguir", empresa="Iconn"
    )
    key = urllib.parse.unquote(hdrs["Location"].split("k=", 1)[1])
    raw = invitation_raw("Mon, 24 Nov")
    # The words name no interview or scheduling; only the calendar part makes it an invite.
    assert (
        mail_replies.classify(mail_replies._text(raw), "reunión de equipo") == "reply"
    )
    event = mail_replies.judge(
        "inv1",
        "tal@iconn.com.mx",
        lambda: raw,
        companies=mail_replies.pipeline_companies(),
        prior=[],
        today="2026-11-25",
    )
    assert event and event["key"] == key and event["kind"] == "invite"
    assert (event["date"], event["time"], event["on"]) == (
        "2027-01-04",
        "14:00 America/Monterrey",
        "interview",
    )
    mail_replies.save_events([event])
    page = home(b)
    c = card(page, "¿Es tu proceso? Iconn te escribió sobre Oportunidad de Iconn")
    assert "entrevista el lun 4 ene, 14:00 America/Monterrey" in c["text"]


def test_followed_company_mail_keeps_person_mail_and_calendar_invites_but_not_receipts_or_bulk(
    running,
):
    b = running.browser
    mail_recruiters.save(
        [
            {
                "id": "rec4",
                "kind": "opportunity",
                "state": "proposed",
                "at": "2026-11-20",
                "subject": "Contacto Iconn",
                "company": "Iconn",
                "title": "",
            }
        ]
    )
    press(b, card(home(b), "¿Es una oportunidad?"), "Seguir", empresa="Iconn")
    raw = mail(
        "tal@iconn.com.mx", "Reunión", "Nos vemos el próximo martes.", "Mon, 24 Nov"
    )
    assert mail_replies.judge(
        "inv2",
        "tal@iconn.com.mx",
        lambda: raw,
        companies=mail_replies.pipeline_companies(),
        prior=[],
        today="2026-11-25",
    )
    for mid, sender, subject, body in (
        (
            "receipt1",
            "ana@iconn.com.mx",
            "Your order has shipped",
            "Order 112-998 is on its way.",
        ),
        (
            "auto1",
            "no-reply@iconn.com.mx",
            "Account notice",
            "Your account settings changed.",
        ),
    ):
        receipt = mail(sender, subject, body, "Mon, 24 Nov")
        assert (
            mail_replies.judge(
                mid,
                sender,
                lambda raw=receipt: raw,
                companies=mail_replies.pipeline_companies(),
                prior=[],
                today="2026-11-25",
            )
            is None
        )
    newsletter = mail(
        "ana@iconn.com.mx",
        "Novedades",
        "Boletín del mes.",
        "Mon, 24 Nov",
        extra="List-Unsubscribe: <mailto:baja@iconn.com.mx>\r\n",
    )
    assert (
        mail_replies.judge(
            "bulk1",
            "ana@iconn.com.mx",
            lambda: newsletter,
            companies=mail_replies.pipeline_companies(),
            prior=[],
            today="2026-11-25",
        )
        is None
    )
    auto_calendar = mail(
        "no-reply@iconn.com.mx",
        "Reunión de equipo",
        "Nos vemos el próximo lunes a las 14:00 por Microsoft Teams.",
        "Mon, 24 Nov",
        calendar=CAL,
    )
    event = mail_replies.judge(
        "auto-calendar",
        "no-reply@iconn.com.mx",
        lambda: auto_calendar,
        companies=mail_replies.pipeline_companies(),
        prior=[],
        today="2026-11-25",
    )
    assert event and (event["kind"], event["date"]) == ("invite", "2027-01-04")


def test_two_followed_roles_of_one_company_keep_its_invitation_unlinked(running):
    b = running.browser
    mail_recruiters.save(
        [
            {
                "id": "recA",
                "kind": "opportunity",
                "state": "proposed",
                "at": "2026-11-20",
                "subject": "Senior Backend Engineer at Iconn",
                "company": "Iconn",
                "title": "Senior Backend Engineer",
            },
            {
                "id": "recB",
                "kind": "opportunity",
                "state": "proposed",
                "at": "2026-11-21",
                "subject": "Data Analyst at Iconn",
                "company": "Iconn",
                "title": "Data Analyst",
            },
        ]
    )
    keys = []
    for _ in range(2):
        waiting = [c for c in cards_of(home(b)) if c["kind"] == "opportunity"]
        _, hdrs, _ = press(b, waiting[0], "Seguir", empresa="Iconn")
        keys.append(urllib.parse.unquote(hdrs["Location"].split("k=", 1)[1]))
    assert len(set(keys)) == 2
    raw = invitation_raw()
    event = mail_replies.judge(
        "inv-two",
        "tal@iconn.com.mx",
        lambda: raw,
        companies=mail_replies.pipeline_companies(),
        prior=[],
        today="2026-11-25",
    )
    assert event and (event["kind"], event["key"]) == ("invite", "")


def test_replay_two_follows_of_one_company_keep_its_invitation_unlinked(
    pipeline, tmp_path, stub_credential_store
):
    google = MailboxGoogle(
        {
            "invite1": ("Persona <tal@iconn.com.mx>", invitation_raw()),
            "rec1": (
                f"Liliana <{RECRUITER}>",
                recruiter_raw("Contacto Iconn", "Fri, 18 Dec"),
            ),
            "rec2": (
                f"Liliana <{RECRUITER}>",
                recruiter_raw("Data Analyst at Iconn", "Sat, 19 Dec"),
            ),
        }
    )
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    http = gm.Http(google)
    token = gm.access_token(kc, http)
    kept = mail_replay.replay(http, token, days=45, follow=["rec1", "rec2"])
    by_id = {e["id"]: e for e in kept}
    assert by_id["rec1"]["state"] == "seguida"
    assert by_id["rec2"]["state"] == "seguida"
    assert by_id["rec1"]["key"] != by_id["rec2"]["key"]
    invite = by_id["invite1"]
    assert (invite["kind"], invite["key"], invite["date"]) == (
        "invite",
        "",
        "2027-01-04",
    )
    assert "rec1" not in google.raw_fetched()


# ---- the Fuentes switch ----


def test_fuentes_switch_off_means_a_gmail_read_proposes_no_recruiter_message_and_turning_it_on_reads_recent_mail(
    running,
):
    a, b = running.app, running.browser
    google = MailboxGoogle(
        {
            "rec1": (
                f"Liliana <{RECRUITER}>",
                recruiter_raw("Contacto Iconn", "Fri, 18 Dec"),
            )
        }
    )
    _connected(google, a.gmail_state)
    a.gmail_http = gm.Http(google)
    page = b.get("/fuentes?fuente=gmail")[2]
    assert "Dejar de leer mensajes de reclutadores" in page
    press(b, read(page), "Dejar de leer mensajes de reclutadores")
    state = gm.load_state(a.gmail_state)
    assert state["recruiter_mail"] is False and not mail_recruiters.reads(state)
    page = b.get("/fuentes?fuente=gmail")[2]
    assert (
        "Leer mensajes de reclutadores" in page
        and "Hunter ya no lee los mensajes de reclutadores." in page
    )
    calls_before = len(google.calls)
    b.post("/buscar", {"csrf": b.csrf()})
    a.search.thread.join(30)
    assert mail_recruiters.load() == []
    assert "rec1" not in google.raw_fetched()
    rec_calls = [
        c
        for c in google.calls[calls_before:]
        if c[1].endswith("/rec1") and c[2].get("format") == "metadata"
    ]
    assert rec_calls and all(
        c[2].get("metadataHeaders") == "From" for c in rec_calls
    )  # only the sender was read; no subject/date, no body
    press(b, read(page), "Leer mensajes de reclutadores")
    state = gm.load_state(a.gmail_state)
    assert state["recruiter_mail"] is True and state["history_id"] == ""
    assert state["recruiter_rules"] == mail_recruiters.VERSION
