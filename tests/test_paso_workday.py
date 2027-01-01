"""A Workday application step that has no form: the server's identity for it and the standing answers it allows.

Intent: on Workday's steps after sign-in the questions sit in the page and Save and Continue sends them by script, so Mis
respuestas fijas may work there only on the role's own posting path plus /apply/<step>, on the exact host of the role's saved
link and in the window's top frame; a Workday list is answered only by the option whose whole text says the saved answer, which
the browser finds when the list opens. Every other page, frame and system keeps what it had.
"""
import sqlite3

import pytest

from tests.support_formulario_ui import credential, win
from tooling import app_core, paso_workday, prefill, respuestas_fijas

POSTING = "https://example.wd1.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Engineer_JR0001"
STEP = POSTING + "/apply/applyManually"


def page(url, saved=POSTING, official=""):
    return paso_workday.page({"key": "k", "url": saved, "official": official}, url)


@pytest.fixture(autouse=True)
def no_official(monkeypatch):
    """The saved link is the one under test; a role's own file, when a test names one, stands in through `official`."""
    monkeypatch.setattr(prefill, "_official", lambda row: row.get("official") or "")
    monkeypatch.setattr(prefill.a, "official_url", lambda row: row.get("official") or "")


@pytest.mark.parametrize("tail", ["/apply/applyManually", "/apply/autofillWithResume", "/apply/useMyLastApplication"])
def test_each_application_step_of_the_roles_own_posting_is_named_as_the_window_reports_it(tail):
    assert page(POSTING + tail) == POSTING + tail
    assert page(POSTING + tail + "#top") == POSTING + tail  # a fragment names no other page
    assert page(POSTING + tail, saved=POSTING + "/apply") == POSTING + tail  # a saved link that already went into the application
    assert page(POSTING + tail, saved=POSTING + tail) == POSTING + tail


def test_a_language_before_the_site_is_the_same_posting_and_campaign_tags_ride_along():
    bare = "https://example.wd1.myworkdayjobs.com/Careers/job/Mexico-City/Engineer_JR0001"
    assert page(STEP, saved=bare) == STEP
    assert page(bare + "/apply/applyManually") == bare + "/apply/applyManually"
    assert page(STEP + "?utm_source=mail") == STEP + "?utm_source=mail"


@pytest.mark.parametrize("url, why", [
    ("https://example.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Engineer_JR0001/apply/applyManually", "another host of the same tenant"),
    ("https://example.wd1.myworkdayjobs.com./en-US/Careers/job/Mexico-City/Engineer_JR0001/apply/applyManually", "a trailing dot"),
    ("https://example.wd1.myworkdayjobs.com/en-US/careers/job/Mexico-City/Engineer_JR0001/apply/applyManually", "the site's letter case"),
    ("https://example.wd1.myworkdayjobs.com/en-US/Careers/job/Monterrey/Engineer_JR0001/apply/applyManually", "another location segment"),
    ("https://example.wd1.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Engineer_JR0002/apply/applyManually", "another job"),
    ("https://example.wd1.myworkdayjobs.com/en-US/Other/job/Mexico-City/Engineer_JR0001/apply/applyManually", "another site"),
    (POSTING, "the posting itself, which is no step"),
    (POSTING + "/apply", "the choice of how to apply"),
    (POSTING + "/apply/login", "the sign-in"),
    (POSTING + "/apply/applyManually/contact", "a sub-page of the step"),
    (POSTING + "/contact/apply/applyManually", "a sub-page of the posting"),
    (STEP + "?source=x", "an operation in the query"),
    ("http://example.wd1.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Engineer_JR0001/apply/applyManually", "plain http"),
    ("https://example.wd1.myworkdayjobs.com:8443/en-US/Careers/job/Mexico-City/Engineer_JR0001/apply/applyManually", "a port"),
])
def test_any_other_page_names_no_step(url, why):
    assert page(url) is None, why


def test_only_the_roles_own_links_name_its_steps_and_other_systems_have_none():
    assert page(STEP, saved="https://example.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Engineer_JR0001") is None
    assert page(STEP, saved="https://job-boards.greenhouse.io/exampleco/jobs/4001001") is None
    assert page(STEP, saved="https://job-boards.greenhouse.io/exampleco/jobs/4001001", official=POSTING) == STEP  # the official link counts too
    assert page(STEP, saved="https://example.wd1.myworkdayjobs.com./en-US/Careers/job/Mexico-City/Engineer_JR0001") is None
    lever = "https://jobs.lever.co/exampleco/0a1b2c3d-0000-4000-8000-000000000001"
    assert page(lever + "/apply", saved=lever) is None
    assert paso_workday.page({"key": "k", "url": POSTING}, "") is None


def test_a_role_file_that_cannot_be_read_names_no_step(monkeypatch):
    def broken(row):
        raise OSError("unreadable")
    monkeypatch.setattr(prefill, "identities", lambda row, source=None, deep=False: broken(row))
    assert page(STEP) is None


def test_a_window_working_ahead_starts_at_the_postings_manual_step_and_no_other_system_has_one():
    """Intent (the approved plan, «Adelanta varias sin ti hasta Revisión»): the window that works ahead opens the manual
    application of the role's own posting, whatever step its saved link names; a role of any other system has no such step."""
    for saved in (POSTING, POSTING + "/apply", POSTING + "/apply/autofillWithResume"):
        assert paso_workday.first_step({"key": "k", "url": saved}) == STEP
    assert paso_workday.first_step({"key": "k", "url": "https://job-boards.greenhouse.io/exampleco/jobs/4001001"}) is None
    assert paso_workday.first_step({"key": "k", "url": ""}) is None


# ---------- the standing answers on a Workday list ----------
def menu(label, type_="listbox", options=(), **extra):
    return {"id": "f1", "kind": "menu", "type": type_, "name": "", "label": label, "options": list(options), **extra}


def left(field, reason):
    return {"id": field["id"], "label": field["label"], "action": "leave", "reason": reason, "note": ""}


def converted(field, reason, standing=None, answers=(), menus=True):
    return respuestas_fijas.apply([field], [left(field, reason)], standing or {}, "k", list(answers), "Example Co", menus=menus)[0]


def test_a_workday_list_takes_every_wording_of_the_saved_answer_for_the_browser_to_match_exactly_once():
    gender = menu("Gender")
    found = converted(gender, "demografica", {"demographic": {"gender": "prefer_not"}})
    assert (found["origin"], found["action"], found["category"]) == ("regla", "fill", "demografica")
    assert found["choices"] == list(respuestas_fijas.DECLINE) and found["value"] == respuestas_fijas.DECLINE[0]
    own = converted(gender, "demografica", {"demographic": {"gender": "Woman"}})
    assert (own["value"], own["choices"]) == ("Woman", ["Woman"])
    consent = converted(menu("I agree to receive marketing emails"), "consentimiento", {"consents": {"marketing": "yes"}})
    assert consent["choices"] == list(respuestas_fijas.YES) and consent["category"] == "marketing"
    refused = converted(menu("I agree to receive marketing emails"), "consentimiento", {"consents": {"marketing": "no"}})
    assert refused["choices"] == list(respuestas_fijas.NO)
    saved = [{"question": "Are you legally authorized to work in Mexico?", "answer": "Yes", "kind": "choice", "origin": "regla", "scope": "all"}]
    eligible = converted(menu("Are you legally authorized to work in Mexico?"), "elegibilidad", answers=saved)
    assert (eligible["value"], eligible["choices"], eligible["category"]) == ("Yes", ["Yes"], "elegibilidad")


def test_without_the_workday_page_or_on_any_other_menu_the_plan_stays_the_persons():
    standing = {"demographic": {"gender": "prefer_not"}}
    assert converted(menu("Gender"), "demografica", standing, menus=False)["action"] == "leave"  # another system's page
    assert converted(menu("Gender", type_="prompt"), "demografica", standing)["action"] == "leave"  # a prompt types text: never a rule's
    assert converted(menu("Gender", type_="text"), "demografica", standing)["action"] == "leave"  # a react-select menu
    assert converted(menu("Gender", cut=True), "demografica", standing)["action"] == "leave"  # a label cut short
    assert converted(menu("Did you use AI tools to write this application?"), "desconocida", {"consents": {"certify_truth": "yes"}})["action"] == "leave"
    assert converted(menu("I agree to the arbitration agreement and privacy policy*"), "consentimiento", {"consents": {"consent_required": "yes"}})["action"] == "leave"
    assert converted(menu("Gender"), "demografica", {})["action"] == "leave"  # nothing saved
    select = {"id": "f1", "kind": "select", "type": "select-one", "name": "", "label": "Gender", "options": ["Male", "I don't wish to answer"]}
    assert converted(select, "demografica", standing) == {"id": "f1", "label": "Gender", "origin": "regla", "action": "fill",
                                                           "value": "I don't wish to answer", "category": "demografica"}  # a menu whose options are seen keeps its exact option


def test_a_rule_that_differs_from_an_ordinary_answer_on_a_workday_list_is_reported_only_there():
    field = menu("Are you legally authorized to work in Mexico?")
    plan = [{"id": "f1", "label": field["label"], "action": "fill", "value": "No"}]
    rules = [{"question": field["label"], "answer": "Yes", "kind": "choice", "origin": "regla", "scope": "all"}]
    assert respuestas_fijas.conflicts([field], plan, rules, menus=True) == [field["label"]]
    assert respuestas_fijas.conflicts([field], plan, rules) == []


# ---------- the door: what the window is told on a step ----------
STEP_FIELDS = [menu("Gender") | {"id": "f0"}, menu("Country") | {"id": "f1", "required": True}]


def ask(running, role, url=STEP, main=True, load="paso"):
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    status, answer = win(running.app, "/llenar/ventana/llenar", {"key": role, "load": load, "url": url, "main": main, "fields": STEP_FIELDS},
                         cred=credential(running))
    assert status == 200
    return answer


@pytest.fixture
def workday_role(running, role):
    b = running.browser
    assert b.post("/prellenado/respuestas", {"csrf": b.csrf(), "demo_gender": "prefer_not"})[0] == 303
    sqlite3.connect(running.db).execute("UPDATE opportunities SET url=? WHERE key=?", (POSTING, role)).connection.commit()
    return role


def test_the_window_is_told_of_the_step_and_its_standing_answers_only_in_its_top_frame(running, workday_role):
    answer = ask(running, workday_role)
    assert answer["system"] == "workday" and answer["vacancy"] == {"page": STEP}
    gender, country = answer["fields"]
    assert (gender["origin"], gender["choices"]) == ("regla", list(respuestas_fijas.DECLINE))
    assert country["action"] == "leave"
    receipt = prefill.receipts(app_core.find_row(workday_role, running.targets))[-1]
    assert receipt["rules"] == [["Gender", "demografica"]] and "Gender" not in receipt["filled"]
    framed = ask(running, workday_role, main=False, load="marco")
    assert "vacancy" not in framed and framed["fields"][0]["action"] == "leave"


def test_another_host_of_the_tenant_or_the_posting_itself_tells_the_window_of_no_step(running, workday_role):
    elsewhere = ask(running, workday_role, url=STEP.replace(".wd1.", ".wd5."), load="otro")
    assert "vacancy" not in elsewhere and elsewhere["fields"][0]["action"] == "leave"
    posting = ask(running, workday_role, url=POSTING, load="vacante")
    assert posting["vacancy"] == {"destinations": [POSTING]}  # the posting keeps the form identity it had, and no page
