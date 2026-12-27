"""«Mis respuestas fijas» and the form window's use of them, through the real app's doors.

Intent (the approved form-window plan, part «Respuestas de una vez»): the screen under Mis datos saves what the person decides once; only the
window's /llenar/ventana/llenar applies it, marked «regla» and written to the receipt with the consent text verbatim;
the extension's /llenar/valores is unchanged; a salary for all roles is refused.
"""
import json

from tooling import app_core, prefill
from tests.support_formulario_ui import credential, win
from tests.support_prefill import ANA, FIXTURES, FORM_URL, ext, pair

BASE = "/prellenado/respuestas"
REGLAS = json.loads((FIXTURES / "greenhouse-reglas.fields.json").read_text(encoding="utf-8"))
TERMS = "I agree to the Terms of Use and the Privacy Policy"


def save(b, **form):
    return b.post(BASE, {"csrf": b.csrf(), **form})


def window_fill(running, key, raw=REGLAS, load="l1"):
    status, answer = win(running.app, "/llenar/ventana/abrir", {"key": key}, cred=credential(running))
    assert status == 200
    return win(running.app, "/llenar/ventana/llenar", {"key": key, "load": load, "url": FORM_URL, "main": True, "fields": raw},
               cred=credential(running))


def test_the_screen_saves_once_and_shows_what_was_saved(running, role):
    b = running.browser
    assert save(b, consent_certify_truth="yes", demo_gender="prefer_not", salary="MXN 90,000", salary_scope=role)[0] == 303
    stored = prefill.load_data().get("standing", {})
    assert stored["consents"] == {"certify_truth": "yes"} and stored["demographic"] == {"gender": "prefer_not"}
    assert stored["salary"] == {role: "MXN 90,000"}
    page = b.get(BASE)[2]
    assert "Mis respuestas fijas" in page and "MXN 90,000" in page and "Prefiero no decir" in page
    assert 'name=consent_certify_truth' in page and '<option value="yes" selected>' in page


def test_a_salary_for_all_roles_is_refused_with_a_sentence_and_saves_nothing(running, role):
    b = running.browser
    assert save(b, salary="MXN 90,000", salary_scope="all")[0] == 303
    assert "solo para una vacante" in b.get(BASE)[2]
    assert prefill.load_data().get("standing", {}) == {}


def test_a_post_without_the_session_token_is_refused(running, role):
    assert running.browser.post(BASE, {"consent_certify_truth": "yes"})[0] == 403
    assert prefill.load_data().get("standing", {}) == {}


def test_eligibility_goes_through_the_one_saved_answers_store_for_all_roles(running, role):
    b = running.browser
    assert b.post(BASE + "/elegibilidad", {"csrf": b.csrf(), "pregunta": "Are you legally authorized to work in Mexico?",
                                           "respuesta": "Yes"})[0] == 303
    assert [(x["question"], x["answer"], x["scope"]) for x in prefill.load_data()["answers"]] == [
        ("Are you legally authorized to work in Mexico?", "Yes", "all")]


def test_the_window_gets_the_saved_answers_marked_regla_and_the_receipt_keeps_the_consent_text(running, role):
    b = running.browser
    assert save(b, consent_consent_required="yes", consent_certify_truth="yes", salary="MXN 90,000", salary_scope=role)[0] == 303
    status, answer = window_fill(running, role)
    assert status == 200
    got = {d["label"]: d for d in answer["fields"]}
    assert (got[TERMS]["action"], got[TERMS]["origin"]) == ("tick", "regla")
    assert got["What are your expected salary and compensation?"]["value"] == "MXN 90,000"
    assert got["Did you use AI tools to help write this application?"]["action"] == "leave"
    assert got["I agree to resolve disputes through binding arbitration"]["action"] == "leave"
    receipt, = prefill.receipts(app_core.find_row(role, running.targets))
    assert [TERMS, "consent_required"] in receipt["rules"]
    assert TERMS in receipt["filled"] and "MXN 90,000" not in json.dumps(receipt)


def test_the_extensions_own_door_never_applies_the_saved_answers(running, role, stub_credential_store):
    b = running.browser
    assert save(b, consent_consent_required="yes", consent_certify_truth="yes", salary="MXN 90,000", salary_scope=role)[0] == 303
    token = pair(running)
    status, answer = ext(running.app, "/llenar/valores", {"url": FORM_URL, "fields": REGLAS}, token=token)
    assert status == 200
    assert {d["action"] for d in answer["fields"]} <= {"fill", "leave", "file"} and not any("origin" in d for d in answer["fields"])
    left = {d["label"]: d["reason"] for d in answer["fields"] if d["action"] == "leave"}
    assert left[TERMS] == "consentimiento" and left["What are your expected salary and compensation?"] == "sueldo"
    assert "rules" not in prefill.receipts(app_core.find_row(role, running.targets))[-1]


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
