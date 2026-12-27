"""«Mis respuestas fijas» and the form window's use of them, through the real app's doors.

Intent (the approved form-window plan, part «Respuestas de una vez»): the screen under Mis datos saves what the person decides once; only the
window's /llenar/ventana/llenar applies it, marked «regla» and written to the receipt with the consent text verbatim;
the extension's /llenar/valores is unchanged; a salary for all roles is refused.
"""
from html.parser import HTMLParser
import json
from pathlib import Path
import re

import pytest

from tooling import app_core, prefill
from tests.support_formulario_ui import credential, win
from tests.support_prefill import ANA, FIXTURES, FORM_URL, ext, pair

BASE = "/prellenado/respuestas"
REGLAS = json.loads((FIXTURES / "greenhouse-reglas.fields.json").read_text(encoding="utf-8"))
TERMS = "I agree to the Terms of Use and the Privacy Policy*"
SALARY = "What is your expected salary range?"
PAY = "MXN 90,000 per month"
GREENHOUSE = json.loads((FIXTURES / "greenhouse.fields.json").read_text(encoding="utf-8"))
SPONSORSHIP = "Will you now or in the future require visa sponsorship to work in the United States?*"


def save(b, **form):
    return b.post(BASE, {"csrf": b.csrf(), **form})


def window_fill(running, key, raw=REGLAS, load="l1"):
    status, answer = win(running.app, "/llenar/ventana/abrir", {"key": key}, cred=credential(running))
    assert status == 200
    return win(running.app, "/llenar/ventana/llenar", {"key": key, "load": load, "url": FORM_URL, "main": True, "fields": raw},
               cred=credential(running))


def test_the_screen_saves_once_and_shows_what_was_saved(running, role):
    b = running.browser
    assert save(b, consent_certify_truth="yes", demo_gender="prefer_not", salary=PAY, salary_scope=role)[0] == 303
    stored = prefill.load_data().get("standing", {})
    assert stored["consents"] == {"certify_truth": "yes"} and stored["demographic"] == {"gender": "prefer_not"}
    assert stored["salary"] == {role: PAY}
    page = b.get(BASE)[2]
    assert "Mis respuestas fijas" in page and PAY in page and "Prefiero no decir" in page
    assert 'name=consent_certify_truth' in page and '<option value="yes" selected>' in page


def test_a_salary_for_all_roles_is_refused_with_a_sentence_and_saves_nothing(running, role):
    b = running.browser
    assert save(b, salary=PAY, salary_scope="all")[0] == 303
    assert "solo para una vacante" in b.get(BASE)[2]
    assert prefill.load_data().get("standing", {}) == {}


def test_a_post_without_the_session_token_is_refused(running, role):
    assert running.browser.post(BASE, {"consent_certify_truth": "yes"})[0] == 403
    assert prefill.load_data().get("standing", {}) == {}


def test_eligibility_goes_through_the_one_saved_answers_store_for_all_roles(running, role):
    b = running.browser
    assert b.post(BASE + "/elegibilidad", {"csrf": b.csrf(), "pregunta": "Are you legally authorized to work in Mexico?",
                                           "respuesta": "Yes"})[0] == 303
    assert [(x["question"], x["answer"], x["scope"], x.get("origin")) for x in prefill.load_data()["answers"]] == [
        ("Are you legally authorized to work in Mexico?", "Yes", "all", "regla")]
    assert "tu regla, solo la ventana" in b.get("/prellenado")[2]  # Mis datos tells it apart from a plain saved answer


def test_a_plain_saved_answer_is_not_a_rule_and_a_revoked_eligibility_stops_applying(running, role):
    b = running.browser
    question = "Are you legally authorized to work in Mexico?"
    prefill.save_answer(question, "Yes", "all", "choice")
    assert "origin" not in prefill.load_data()["answers"][0]
    assert b.post(BASE + "/elegibilidad", {"csrf": b.csrf(), "pregunta": "Do you need sponsorship?", "respuesta": "No"})[0] == 303
    aid = prefill.answer_id([a for a in prefill.load_data()["answers"] if a.get("origin")][0])
    assert b.post("/prellenado/respuesta/borrar", {"csrf": b.csrf(), "aid": aid})[0] == 303
    assert [a["question"] for a in prefill.load_data()["answers"]] == [question]


def test_a_saved_salary_is_deleted_by_its_own_button_even_for_a_role_no_longer_listed(running, role):
    b = running.browser
    assert save(b, salary=PAY, salary_scope=role)[0] == 303
    standing = prefill.load_data()["standing"]
    prefill._write_data({**prefill.load_data(), "standing": {**standing, "salary": {**standing["salary"], "old-role": "1"}}})
    assert "old-role" in b.get(BASE)[2]
    assert b.post(BASE + "/sueldo/borrar", {"csrf": b.csrf(), "k": "old-role"})[0] == 303
    assert prefill.load_data()["standing"]["salary"] == {role: PAY}


def test_a_bad_demographic_entry_is_said_in_a_sentence_and_saves_nothing(running, role):
    b = running.browser
    assert save(b, demo_race="text")[0] == 303  # «other» with no text
    assert "texto" in b.get(BASE)[2].lower() and prefill.load_data().get("standing", {}) == {}


def test_a_damaged_standing_block_answers_a_page_and_keeps_the_file_and_the_form_still_fills(running, role):
    Path(prefill.DATA_PATH).write_text("standing:\n  consents: yes\n", encoding="utf-8")
    b = running.browser
    status, _, page = b.get(BASE)
    assert status == 200 and "no son válidas" in page
    assert save(b, consent_certify_truth="yes")[0] == 303
    assert Path(prefill.DATA_PATH).read_text(encoding="utf-8") == "standing:\n  consents: yes\n"  # never overwritten
    status, answer = window_fill(running, role)
    assert status == 200 and not any(d.get("origin") for d in answer["fields"])
    assert any("no son válidas" in w for w in answer.get("warnings", []))


def test_the_window_gets_the_saved_answers_marked_regla_and_the_receipt_keeps_the_consent_text(running, role):
    b = running.browser
    assert save(b, consent_consent_required="yes", consent_certify_truth="yes", salary=PAY, salary_scope=role)[0] == 303
    status, answer = window_fill(running, role)
    assert status == 200
    got = {d["label"]: d for d in answer["fields"]}
    assert (got[TERMS]["action"], got[TERMS]["origin"]) == ("tick", "regla")
    assert got[SALARY]["value"] == PAY
    assert got["Did you use AI tools to help write this application?"]["action"] == "leave"
    assert got["I agree to resolve disputes through binding arbitration"]["action"] == "leave"
    receipt, = prefill.receipts(app_core.find_row(role, running.targets))
    assert [TERMS, "consent_required"] in receipt["rules"]
    assert TERMS not in receipt["filled"] and PAY not in json.dumps(receipt)  # proposed to the window, not «filled»


def test_the_extensions_own_door_never_applies_the_saved_answers(running, role, stub_credential_store):
    b = running.browser
    assert save(b, consent_consent_required="yes", consent_certify_truth="yes", salary=PAY, salary_scope=role)[0] == 303
    token = pair(running)
    status, answer = ext(running.app, "/llenar/valores", {"url": FORM_URL, "fields": REGLAS}, token=token)
    assert status == 200
    assert {d["action"] for d in answer["fields"]} <= {"fill", "leave", "file"} and not any("origin" in d for d in answer["fields"])
    left = {d["label"]: d["reason"] for d in answer["fields"] if d["action"] == "leave"}
    assert left[TERMS] == "consentimiento" and left["What are your expected salary and compensation?"] == "sueldo"
    assert left[SALARY] == "sueldo" and SALARY not in {d["label"] for d in answer["fields"] if d["action"] == "fill"}
    assert "rules" not in prefill.receipts(app_core.find_row(role, running.targets))[-1]


def test_another_recognised_ad_of_the_same_site_gets_no_standing_answer(running, role):
    b = running.browser
    assert save(b, consent_consent_required="yes", salary=PAY, salary_scope=role)[0] == 303
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    status, answer = win(running.app, "/llenar/ventana/llenar",
                         {"key": role, "load": "l8", "url": "https://job-boards.greenhouse.io/exampleco/jobs/9999999",
                          "main": True, "fields": REGLAS}, cred=credential(running))
    assert status == 200 and not any(d.get("origin") for d in answer["fields"])
    left = {d["label"]: d["reason"] for d in answer["fields"] if d["action"] == "leave"}
    assert left[TERMS] == "consentimiento" and left[SALARY] == "sueldo"  # still the person's, with nothing typed for them
    assert PAY not in json.dumps(answer["fields"])


def test_two_different_saved_answers_to_one_question_are_announced_in_the_panel(running, role):
    question = "Are you legally authorized to work in Mexico?"
    prefill.save_answer(question, "Yes", "all", "choice")
    prefill.save_answer(question, "No", "all", "choice", origin="regla")
    raw = [{"id": "f0", "kind": "select", "type": "select", "name": "q", "label": question, "options": ["Yes", "No"]}]
    status, answer = window_fill(running, role, raw)
    assert status == 200 and answer["fields"][0]["value"] == "Yes" and "origin" not in answer["fields"][0]
    assert any("dos respuestas distintas" in w for w in answer["warnings"])


def test_an_application_sub_page_of_the_same_posting_gets_no_standing_answer(running, role):
    b = running.browser
    assert save(b, consent_consent_required="yes", salary=PAY, salary_scope=role)[0] == 303
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    status, answer = win(running.app, "/llenar/ventana/llenar",
                         {"key": role, "load": "l7", "url": FORM_URL + "/contact", "main": True, "fields": REGLAS},
                         cred=credential(running))
    assert status == 200 and not any(d.get("origin") for d in answer["fields"]) and PAY not in json.dumps(answer["fields"])


def test_the_receipt_lists_a_rule_as_proposed_with_its_text_and_never_as_filled(running, role):
    b = running.browser
    assert save(b, consent_marketing="no", consent_certify_truth="yes")[0] == 303
    assert window_fill(running, role)[0] == 200
    receipt, = prefill.receipts(app_core.find_row(role, running.targets))
    news = "Send me the marketing newsletter"
    assert news not in receipt["filled"] and [news, "marketing"] in receipt["rules"]  # a «no» is a proposal, never done
    assert ["I certify that the information in this application is true and complete", "certify_truth"] in receipt["rules"]


def test_the_screen_has_no_form_inside_another_and_the_buttons_belong_to_their_own(running, role):
    b = running.browser
    assert save(b, salary=PAY, salary_scope=role)[0] == 303
    page = b.get(BASE)[2]
    depth, deepest = 0, 0
    for tag in re.findall(r"</?form\b", page):
        depth += -1 if tag.startswith("</") else 1
        deepest = max(deepest, depth)
    assert deepest == 1 and page.count("<form") == page.count("</form>")
    main = page[page.index("<form"):page.index("</form>")]
    assert "Guardar mis respuestas" in main and "sueldo/borrar" not in main


@pytest.mark.parametrize("raw", ["standing: [1, 2]\nfirst_name: [unclosed\n", "standing: []\nfirst_name: Ana\n",
                                 "standing: yes\nfirst_name: Ana\n", "standing:\n  consents:\n    sms: [maybe]\nfirst_name: Ana\n"])
def test_a_damaged_file_is_said_and_never_overwritten_by_any_writer_of_mis_datos(running, role, raw):
    Path(prefill.DATA_PATH).write_text(raw, encoding="utf-8")
    b = running.browser
    assert b.get(BASE)[0] == 200 and b.get("/prellenado")[0] == 200
    for path, form in ((BASE, {"consent_certify_truth": "yes"}), ("/prellenado/datos", ANA),
                       (BASE + "/elegibilidad", {"pregunta": "Q?", "respuesta": "Yes"}), (BASE + "/sueldo/borrar", {"k": "x"}),
                       ("/prellenado/respuesta/borrar", {"aid": "abc"})):
        assert b.post(path, {"csrf": b.csrf(), **form})[0] == 303
    assert Path(prefill.DATA_PATH).read_text(encoding="utf-8") == raw


def test_a_page_nobody_listed_gets_no_standing_answer(running, role):
    b = running.browser
    assert save(b, consent_consent_required="yes")[0] == 303
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    host = "careers.fictional.example"
    status, answer = win(running.app, "/llenar/ventana/llenar",
                         {"key": role, "load": "l9", "url": f"https://{host}/jobs/1", "main": True, "fields": REGLAS,
                          "confirm": host}, cred=credential(running))
    assert status == 200 and not any(d.get("origin") for d in answer["fields"])
    assert TERMS in {d["label"] for d in answer["fields"] if d["action"] == "leave"}


def test_saving_mis_datos_afterwards_keeps_the_standing_answers(running, role):
    b = running.browser
    assert save(b, consent_certify_truth="yes")[0] == 303
    assert b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA, "phone": "+52 55 1111 1111"})[0] == 303
    assert prefill.load_data()["phone"] == "+52 55 1111 1111"
    assert prefill.load_data()["standing"]["consents"] == {"certify_truth": "yes"}


def test_por_enviar_calls_a_rule_a_proposal_to_check_and_never_nothing_pending(running, role):
    b = running.browser
    assert save(b, consent_marketing="no", consent_certify_truth="yes")[0] == 303
    assert window_fill(running, role)[0] == 200
    page = b.get("/por-enviar")[2]
    assert "propuestas por comprobar en la ventana" in page and "nada pendiente" not in page


class Forms(HTMLParser):
    """The forms of a page as a browser would send them: action, the named fields with their values, and each button's text."""
    def __init__(self, html):
        super().__init__()
        self.forms, self.open = [], None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.open = {"action": attrs.get("action"), "fields": {}, "buttons": [], "text": ""}
            self.forms.append(self.open)
        elif self.open is not None and tag in {"input", "select"} and attrs.get("name"):
            self.open["fields"][attrs["name"]] = attrs.get("value", "")
        elif self.open is not None and tag == "button":
            self.open["buttons"].append("")

    def handle_data(self, data):
        if self.open is not None and self.open["buttons"] is not None:
            self.open["text"] += data

    def handle_endtag(self, tag):
        if tag == "form":
            self.open = None


def press(page, label, **typed):
    """What pressing the button named `label` sends: its own form's action and fields, with what the person typed."""
    found = [f for f in Forms(page).forms if label in f["text"]]
    assert len(found) == 1, (label, len(found))
    return found[0]["action"], {**found[0]["fields"], **typed}


def send(b, page, label, **typed):
    action, fields = press(page, label, **typed)
    assert b.post(action, fields)[0] == 303
    return b.get(BASE)[2]


def test_save_edit_and_delete_a_salary_and_an_eligibility_rule_with_the_real_buttons_and_see_the_window_follow(running, role):
    b = running.browser
    page = send(b, b.get(BASE)[2], "Guardar mis respuestas", salary=PAY, salary_scope=role)
    assert PAY in page
    got = {d["label"]: d for d in window_fill(running, role, load="l2")[1]["fields"]}
    assert (got[SALARY]["action"], got[SALARY]["value"]) == ("fill", PAY)
    page = send(b, page, "Guardar mis respuestas", salary="MXN 100,000 per month", salary_scope=role)  # the edit
    got = {d["label"]: d for d in window_fill(running, role, load="l3")[1]["fields"]}
    assert got[SALARY]["value"] == "MXN 100,000 per month"
    page = send(b, page, "Borrar")  # the saved salary's own button
    assert "MXN 100,000" not in page
    got = {d["label"]: d for d in window_fill(running, role, load="l4")[1]["fields"]}
    assert got[SALARY]["action"] == "leave" and "value" not in got[SALARY]  # revoked: the window leaves it to the person
    send(b, page, "Guardar respuesta", pregunta=SPONSORSHIP.rstrip("*"), respuesta="No")
    got = {d["label"]: d for d in window_fill(running, role, raw=GREENHOUSE, load="l5")[1]["fields"]}
    assert (got[SPONSORSHIP]["action"], got[SPONSORSHIP]["value"], got[SPONSORSHIP]["origin"]) == ("fill", "No", "regla")
    mis_datos = b.get("/prellenado")[2]
    assert b.post(*press(mis_datos, "Borrar"))[0] == 303
    got = {d["label"]: d for d in window_fill(running, role, raw=GREENHOUSE, load="l6")[1]["fields"]}
    assert got[SPONSORSHIP]["action"] == "leave"  # revoked from Mis datos, and the window stops applying it
