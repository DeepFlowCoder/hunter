"""Intent (the person's ask that Hunter notice processes their mail already proves): when mail shows the person applied or was invited for a
role Hunter has not in motion (undecided, To Apply or Hold), Hunter asks «¿Es tu proceso?» instead of staying silent.
Yes records the person's own choice through the apply gate (below the threshold the apply-anyway path with its reason and
the verdict it went against), then sets the stage the mail proves, with the interview's date; No is remembered; an unlinked
mail is assigned to a role of its company with one tap; a company the person is in a process with is added from ＋. Nothing
is ever applied without the tap.

Mail events are stored as mail_replies.process writes them (state, company, day, role and a date; never a subject or a body)."""
import datetime
import os
import sqlite3
import urllib.parse

import pytest

from tooling import app_core, decision_cards, mail_follow, mail_process, mail_replies, prep, workflow
from tests.support_app import _db, _force_recommendation, _key
from tests.support_decision_cards import ROLE, button, card, cards_of, press, read
from tests.support_discover import TODAY

ASK = "¿Es tu proceso? Example Co te escribió sobre " + ROLE
INTERVIEW = {"date": "2027-01-04", "time": "14:00 America/Monterrey", "on": "interview"}


@pytest.fixture(autouse=True)
def forget_followed_companies():
    """MAIL_EVENTS is one file for the whole session: a company a test follows must not reach the next test."""
    yield
    if os.path.exists(mail_follow.path()):
        os.remove(mail_follow.path())


def events(*found):
    mail_replies.save_events([{"id": f"19b3f0c2a1d4e5{n:02x}", "company": "Example Co", "kind": "reply", "at": "2026-11-20",
                               "key": "", "rules": mail_replies.RULES_VERSION, **e} for n, e in enumerate(found)])


def home(b):
    return b.get("/")[2]


def status_of(env, key):
    return _db(env, "SELECT status FROM opportunities WHERE key=?", (key,))[0][0]


@pytest.fixture
def monterrey(monkeypatch):
    import time
    monkeypatch.setenv("TZ", "America/Monterrey")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


# ---- what the mail asks (no page) ----

def role(key, status="", company="Example Co", score=50, title="Backend Engineer"):
    return {"key": key, "company": company, "title": title, "status": status, "score": score, "date_added": "2026-11-01"}


def asks(found, rows, today="2026-11-25"):
    mail_replies.save_events([{"rules": mail_replies.RULES_VERSION, **e} for e in found])
    return mail_process.asks(mail_replies.load_events(), rows, today)


def test_a_role_not_in_motion_with_an_invitation_asks_for_the_stage_its_mail_proves():
    reply = {"id": "a1", "company": "Example Co", "kind": "reply", "at": "2026-11-10", "key": "r"}
    invite = {"id": "a2", "company": "Example Co", "kind": "invite", "at": "2026-11-18", "key": "r", **INTERVIEW}
    (card_,) = asks([reply, invite], [role("r")])
    assert (card_["id"], card_["stage"], card_["applied_on"], card_["interview"]["date"]) == ("process:r", "Phone Screen", "2026-11-10", "2027-01-04")
    (card_,) = asks([reply], [role("r", "To Apply")])
    assert (card_["stage"], card_["invite"]) == ("Applied", None)
    assert [c["kind"] for c in asks([reply], [role("r", "Hold")])] == ["process"]


def test_a_role_already_in_motion_a_closed_process_or_an_answered_mail_asks_nothing():
    reply = {"id": "a1", "company": "Example Co", "kind": "reply", "at": "2026-11-10", "key": "r"}
    assert asks([reply], [role("r", "Applied")]) == []  # it moves by itself, as before
    rejection = {"id": "a3", "company": "Example Co", "kind": "rejection", "at": "2026-11-12", "key": "r"}
    assert asks([reply, rejection], [role("r")]) == []
    assert asks([{**reply, "process": "no"}], [role("r")]) == []
    assert asks([{**reply, "at": "2026-08-01"}], [role("r")]) == []  # older than the days a process stays open


def test_a_mail_naming_no_role_offers_the_companys_roles_in_motion_first_then_the_best_scored():
    loose = {"id": "a1", "company": "Example Co", "kind": "invite", "at": "2026-11-18", "key": ""}
    rows = [role("a", score=40), role("b", score=90), role("c", "Applied", score=10), role("d", score=70), role("e", score=60),
            role("z", company="DemoOrg", score=99)]
    (card_,) = asks([loose], rows)
    assert (card_["id"], [r["key"] for r in card_["roles"]], card_["count"]) == ("assign:exampleco", ["c", "b", "d", "e"], 5)


def test_asking_whether_a_role_was_sent_gives_way_to_the_question_the_mail_raises():
    rows = [role("p", "To Apply"), role("q", "To Apply")]
    reply = {"id": "a1", "company": "Example Co", "kind": "reply", "at": "2026-11-20", "key": "p",
             "rules": mail_replies.RULES_VERSION}
    mail_replies.save_events([reply])
    sit = {"today": "2026-11-25", "interviews": [], "stuck": []}
    built = decision_cards.build(sit, rows, [], mail_replies.load_events())
    assert [c["id"] for c in built if c["kind"] in ("process", "sent")] == ["process:p", "sent:q"]


# ---- the home ----

def test_yes_below_the_threshold_applies_anyway_with_its_reason_and_sets_the_phone_screen(running, monkeypatch, monterrey):
    b, key = running.browser, _key(running, ROLE)
    _force_recommendation(monkeypatch, "SKIP", 52.0)
    events({"kind": "reply", "key": key, "at": "2026-11-10"}, {"kind": "invite", "key": key, "at": "2026-11-18", **INTERVIEW})
    asked = card(home(b), ASK)
    assert "Hunter tiene esta vacante en «Por decidir»" in asked["text"] and "Primera llamada" in asked["text"]
    assert "entrevista el lun 4 ene, 14:00 America/Monterrey" in asked["text"]
    assert status_of(running, key) in (None, "")  # asking applies nothing
    assert press(b, asked, "Sí, es mi proceso")[0] == 303
    assert status_of(running, key) == "Phone Screen"
    decision = _db(running, "SELECT choice, reason, against FROM app_decisions WHERE key=?", (key,))
    assert decision == [("To Apply", "Postulé fuera de Hunter el 10 nov 2026; lo prueba su correo.", "SKIP")]
    history = _db(running, "SELECT status, snapshot_date FROM status_history WHERE key=? ORDER BY id", (key,))
    assert history[-2:] == [("Applied", "2026-11-10"), ("Phone Screen", "2026-11-18")]
    row = app_core.find_row(key, running.app.targets_path)
    assert prep.agenda(row)["Phone Screen"] == {"date": "2027-01-04", "time": "14:00", "zone": "America/Monterrey"}
    page = b.get("/?carril=curso&k=" + urllib.parse.quote(key, safe=""))[2]
    assert "Anotado: tu proceso con Example Co está en «Primera llamada»." in page
    assert "del correo: entrevista el lun 4 ene, 14:00 America/Monterrey" in page
    assert not [c for c in cards_of(home(b)) if c["kind"] == "process"]


def test_yes_on_a_role_found_only_in_a_mail_records_the_verdict_stored_for_it_and_keeps_its_interview(running, monterrey):
    b, key = running.browser, _key(running, "Head of Operations")
    company = app_core.find_row(key)["company"]
    row = app_core.find_row(key)
    if row.get("jd_path"):
        os.remove(row["jd_path"])  # no description: the gate of Postular could not score or prepare it
    con = sqlite3.connect(running.db)
    con.execute("UPDATE opportunities SET rec='SKIP', jd_path=NULL WHERE key=?", (key,))
    con.commit()
    con.close()
    assert not app_core.find_row(key).get("jd_path")
    events({"company": company, "kind": "invite", "key": key, "at": "2026-11-18", **INTERVIEW})
    press(b, card(home(b), f"¿Es tu proceso? {company} te escribió sobre Head of Operations"), "Sí, es mi proceso")
    assert status_of(running, key) == "Phone Screen"
    assert _db(running, "SELECT choice, against FROM app_decisions WHERE key=?", (key,)) == [("To Apply", "SKIP")]
    assert prep.agenda(app_core.find_row(key))["Phone Screen"]["date"] == "2027-01-04"


def test_yes_on_a_role_above_the_threshold_with_only_a_reply_marks_it_applied(running):
    b, key = running.browser, _key(running, ROLE)
    events({"kind": "reply", "key": key, "at": "2026-11-20"})
    press(b, card(home(b), ASK), "Sí, es mi proceso")
    assert status_of(running, key) == "Applied"
    assert _db(running, "SELECT choice, reason, against FROM app_decisions WHERE key=?", (key,)) == [("To Apply", "", None)]


def test_no_is_remembered_for_that_mail_and_a_new_one_asks_again(running):
    b, key = running.browser, _key(running, ROLE)
    events({"kind": "reply", "key": key})
    press(b, card(home(b), ASK), "No es mío")
    assert status_of(running, key) in (None, "") and not [c for c in cards_of(home(b)) if c["kind"] == "process"]
    assert [e["process"] for e in mail_replies.load_events()] == ["no"]
    mail_replies.save_events(mail_replies.load_events() + [{"id": "19b3f0c2a1d4e5ff", "company": "Example Co", "kind": "reply",
                                                            "at": "2026-11-24", "key": key,
                                                            "rules": mail_replies.RULES_VERSION}])
    assert card(home(b), ASK)  # the later mail is not the one that was refused


def test_a_form_from_an_old_page_cannot_apply_a_role_whose_mail_no_longer_asks(running):
    b, key = running.browser, _key(running, ROLE)
    events({"kind": "reply", "key": key})
    form, _ = button(card(home(b), ASK), "Sí, es mi proceso")
    mail_replies.save_events([])  # the mail is gone
    status, hdrs, _ = b.post(form["action"], form["fields"])
    assert status == 303 and status_of(running, key) in (None, "")
    forged = {**form["fields"], "k": _key(running, "Head of Operations")}
    b.post(form["action"], forged)
    assert status_of(running, forged["k"]) in (None, "")


def test_a_paused_role_is_taken_back_and_decided_by_the_same_gate(running):
    b, key = running.browser, _key(running, ROLE)
    workflow.decide(key, "Hold", TODAY)
    events({"kind": "reply", "key": key})
    asked = card(home(b), ASK)
    assert "«En pausa»" in asked["text"]
    press(b, asked, "Sí, es mi proceso")
    assert status_of(running, key) == "Applied"


def test_a_role_hunter_expired_for_lack_of_a_description_asks_too_and_comes_back_to_be_decided(running):
    b, key = running.browser, _key(running, ROLE)
    workflow.expire([{"key": key, "company": "Example Co", "title": ROLE, "score": 70}], datetime.date(2026, 11, 20), "app-missing-jd-5d")
    assert status_of(running, key) == "Expired"
    events({"kind": "reply", "key": key})
    asked = card(home(b), ASK)
    assert "«Caducada»" in asked["text"]
    press(b, asked, "Sí, es mi proceso")
    assert status_of(running, key) == "Applied"
    assert [h[0] for h in _db(running, "SELECT status FROM status_history WHERE key=? ORDER BY id", (key,))][-4:] == ["Expired", "", "To Apply", "Applied"]


def test_one_tap_assigns_an_unlinked_mail_to_a_role_of_its_company_and_never_to_another_company(running):
    b, key = running.browser, _key(running, ROLE)
    events({"kind": "reply"}, {"kind": "invite", "at": "2026-11-18"})
    asked = card(home(b), "¿De qué vacante es? Example Co te escribió")
    assert "2 correos de Example Co, el último del 20 nov 2026" in asked["text"]
    press(b, asked, f"Es de {ROLE}")
    assert [e["key"] for e in mail_replies.load_events()] == [key, key]
    assert card(home(b), ASK)  # the role is not in motion: now it asks the other question
    other = _key(running, "Head of Operations")
    form, _ = button(asked, f"Es de {ROLE}")
    mail_replies.save_events([{**e, "key": ""} for e in mail_replies.load_events()])
    b.post(form["action"], {**form["fields"], "k": other})  # Head of Operations is DemoOrg's
    assert [e["key"] for e in mail_replies.load_events()] == ["", ""]


def test_a_company_added_from_the_plus_page_is_followed_and_a_bad_name_is_refused(running):
    b = running.browser
    assert "Un proceso que ya llevas" in b.get("/capturar")[2]
    form, _ = button(read(b.get("/capturar")[2]), "Seguir su correo")
    assert b.post(form["action"], {**form["fields"], "empresa": "  Acme   Robotics "})[1]["Location"] == "/capturar"
    assert mail_follow.names() == ["Acme Robotics"] and "acmerobotics" in mail_replies.pipeline_companies()
    assert "Hunter ya sigue el correo de: Acme Robotics." in b.get("/capturar")[2]
    b.post(form["action"], {**form["fields"], "empresa": "AI"})
    assert mail_follow.names() == ["Acme Robotics"]


def test_a_followed_company_with_no_role_asks_to_add_the_vacancy(running):
    b = running.browser
    mail_follow.add("Acme Robotics")
    events({"company": "Acme Robotics", "kind": "invite", "at": "2026-11-22"})
    asked = card(home(b), "¿De qué vacante es? Acme Robotics te escribió")
    assert [a["label"] for a in asked["links"]] == ["Añadir la vacante desde ＋"]


# ---- what the mail's own words become ----

@pytest.mark.parametrize("time, zone", [
    ("14:00 America/Monterrey", "America/Monterrey"),  # a zone's own name is used as written
    ("14:00 CST", "America/Monterrey"),  # an abbreviation, when this Mac's zone wears it that day
    ("14:00", "America/Monterrey"),  # no zone: the clock of the person who got the mail
    ("14:00 UTC", "UTC")])
def test_an_interview_hour_becomes_an_agenda_entry(monterrey, time, zone):
    assert mail_process.booking({"date": "2027-01-04", "time": time}) == {"date": "2027-01-04", "time": "14:00", "zone": zone}


def test_an_hour_whose_zone_cannot_be_told_sets_no_agenda(monterrey):
    assert mail_process.booking({"date": "2027-01-04", "time": "14:00 IST"}) is None  # IST is no zone name and not the one this Mac wears
    assert mail_process.booking({"date": "2027-01-04", "time": ""}) is None


def test_a_followed_company_must_have_a_name_a_domain_could_match(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_EVENTS", str(tmp_path / "mail_events.json"))
    assert mail_follow.add(" Acme  Robotics ") == "Acme Robotics" and mail_follow.add("acme robotics") == "acme robotics"
    assert mail_follow.names() == ["Acme Robotics"]  # the same company once
    for bad in ("", "AI", "x" * 61):
        with pytest.raises(ValueError):
            mail_follow.add(bad)


def test_the_recheck_keeps_a_no_the_person_gave(process_env):
    from tests.support_mail_process import NOISE, PROCESS, MailboxGoogle
    google = MailboxGoogle({**NOISE, **PROCESS})
    mail_replies.save_events([{"id": "p10", "company": "Example Co", "kind": "invite", "at": "2026-12-22",
                               "key": process_env.advanced_key, "process": "no"}], str(process_env.events))
    mail_replies.recheck_events(lambda mid: google.messages[mid][1], events_path=str(process_env.events), today="2026-12-25")
    (event,) = mail_replies.load_events(str(process_env.events))
    assert (event["process"], event["key"]) == ("no", process_env.role_key)
