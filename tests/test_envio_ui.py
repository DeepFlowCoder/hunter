"""The screen where the person gives one permission, and the window's doors that decide a send.

Intent (the approved plan for sending with permission, the answer «Permiso por vacante, de un solo uso, tras ver su caso»): the permission is given
for one role from a screen that shows its case (the Mac only: tests/test_app_route_marks.py), the window gets the press
script only for a load whose role holds a live permit and passes every condition with the attempt written first, a
refusal leaves the role ready for the person's own click with one line, and the person's own sends unlock a system.
"""
import hashlib
import json
import re
import time
import urllib.parse
from pathlib import Path

import pytest

from tooling import app_core, applications, documents, envio_auto as ea, envio_ui, prefill
from tests.support_formulario_ui import PDF, credential, win
from tests.support_prefill import FIXTURES, FORM_URL

RAW = json.loads((FIXTURES / "greenhouse.fields.json").read_text(encoding="utf-8"))
PDF_NAME = "Program-Regulated.pdf"
UPLOAD_NAME = "CV_Ana_Ficticia.pdf"  # what the fill names the upload: the person's name, never the PDF's file name
DIGEST = hashlib.sha256(PDF).hexdigest()
FILE = f"{UPLOAD_NAME}|{len(PDF)}|{hashlib.sha256(PDF).hexdigest()}"  # name, size and the digest of the bytes the window read


@pytest.fixture(autouse=True)
def private_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(ea, "DIR", tmp_path / "envio")
    monkeypatch.setattr(ea, "WITHDRAWAL_PROVEN", True)  # the press itself is under test; the switch has its own test below


def earn(system="greenhouse", n=20):
    for i in range(n):
        key = f"https://example.test/{system}/{i}"
        ea.record_application(key, system, "persona", 0, 1000.0 + i, load="form")
        assert ea.confirm_application(key, "thanks", 1001.0 + i)


def door(running, name, **body):
    return win(running.app, f"/llenar/ventana/{name}", {"load": "load-1", "url": FORM_URL, **body}, cred=credential(running))


# The Greenhouse fixture asks «Did you use AI tools…» and an SMS consent: both are always the person's, so a page with
# them never sends. `QUIET` is the same form without those two questions.
QUIET = [f for f in RAW if prefill.never(prefill.descriptors([f])[0]) not in ("ia", "consentimiento")]


def reading(**changes):
    """What the window reports once the page is filled: the page's own reading, what is on it and the form's controls."""
    base = {"state": "ready", "reason": "", "touched": False, "forbids": False, "drift": 0, "prefilled": 0, "fields": QUIET,
            "sent": [{"label": "Email", "name": "email", "type": "email", "value": "ana@example.com"},
                     {"label": "CV", "name": "cv", "type": "file", "value": FILE}]}
    return {**base, **changes}


def shown(running, role):
    """The screen as the person sees it, and the view it binds a permission to."""
    page = running.browser.get(f"/envio?k={role}")[2]
    found = re.search(r'name="vista" value="([0-9a-f]{64})"', page)
    return page, found.group(1) if found else None


def permit(running, role, vista=None):
    b = running.browser
    vista = shown(running, role)[1] if vista is None else vista
    return b.post("/envio/permitir", {"csrf": b.csrf(), "k": role, "vista": vista})[0]


def opened(running, role, fields=None, load="load-1"):
    """«Llenar en Hunter», then the page of load-1 fills: what the person has done before a send can begin."""
    win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    body = {"key": role, "load": load, "url": FORM_URL, "main": True, "fields": QUIET if fields is None else fields}
    assert win(running.app, "/llenar/ventana/llenar", body, cred=credential(running))[0] == 200


def test_the_screen_shows_the_whole_case_and_a_permission_is_for_that_one_role(running, role):
    b = running.browser
    page, vista = shown(running, role)
    assert "Permitir que Hunter envíe esta vacante" in page and "Hunter solo envía si todo esto se cumple" in page
    assert PDF_NAME in page and "Ana" in page and "ana@example.com" in page  # the file and the data that would go out
    assert vista and "Permiso activo" not in page
    assert permit(running, role, vista) == 303
    assert list(ea._read("permisos.json", {})) == [role] and "Permiso activo hasta mañana a las" in b.get(f"/envio?k={role}")[2]  # 24 h after granting is always the next day
    assert b.post("/envio/quitar", {"csrf": b.csrf(), "k": role})[0] == 303
    assert ea.live(role, time.time()) is None and "Permiso activo" not in b.get(f"/envio?k={role}")[2]


def test_giving_the_permission_opens_that_roles_page_in_the_window_without_another_click(running, role):
    b = running.browser
    _, vista = shown(running, role)
    answer = b.post("/envio/permitir", {"csrf": b.csrf(), "k": role, "vista": vista})
    assert answer[0] == 303 and answer[1].get("Location", "").endswith("&abrir=1")
    page = b.get(f"/envio?k={role}&abrir=1")[2]
    assert "data-llenar-clave" in page and "messageHandlers.llenar" in page and "postMessage" in page
    assert "messageHandlers.llenar" not in b.get(f"/envio?k={role}")[2]  # only right after giving it, never on a plain visit
    # Intent (the form agent only consults for a visit Hunter registered): the opening registers one, as the button does.
    assert page.count("/formulario/visita") == 1  # one copy of the registration, the button's
    assert '[data-llenar-clave][data-listo]")?.click()' in page  # only the opening presses it; without that line the window stays on this screen
    assert "?.click()" not in b.get(f"/envio?k={role}")[2]


def test_a_permission_is_bound_to_the_case_the_person_was_shown(running, role):
    _, vista = shown(running, role)
    (Path(applications.VARIANTS_DIR) / PDF_NAME).write_bytes(PDF + b"edited")  # changes between the screen and the press
    assert permit(running, role, vista) == 303 and ea.live(role, time.time()) is None
    assert permit(running, role, "0" * 64) == 303 and ea.live(role, time.time()) is None  # no view, an old view: no permit


def test_a_permit_is_not_given_without_a_cv_pdf_to_send(running, role):
    (Path(applications.VARIANTS_DIR) / PDF_NAME).unlink()
    permit(running, role)
    assert ea.live(role, time.time()) is None


def test_a_page_whose_system_hunter_does_not_know_gets_an_explanation_not_an_error(running, role, monkeypatch):
    monkeypatch.setattr(prefill, "apply_url", lambda row: "https://careers.fictional.example/jobs/1")
    status, _, page = running.browser.get(f"/envio?k={role}")
    assert status == 200 and "No conozco el sistema de esta página" in page
    assert permit(running, role) == 303 and ea.live(role, time.time()) is None


def test_the_press_script_comes_back_only_for_a_load_with_a_live_permit_and_every_condition(running, role):
    earn()
    opened(running, role)
    assert door(running, "enviar", key=role, reading=reading())[0] == 403  # no permit: silence, nothing written
    assert ea.attempts() == []
    permit(running, role)
    assert door(running, "enviar", key=role) == (200, {"need": "reading"}) and ea.attempts() == []  # asked first, nothing spent
    status, answer = door(running, "enviar", key=role, reading=reading())
    assert status == 200 and answer["ok"] is True and "HunterEnviar.press(" in answer["script"]
    attempt, = ea.attempts()
    assert attempt["key"] == role and attempt["outcome"] is None and attempt["load"] == "load-1"
    assert answer["script"].endswith(f'void HunterEnviar.press("{attempt["id"]}");')
    assert door(running, "enviar", key=role, reading=reading())[0] == 403  # single use: the permit is spent
    assert len(ea.attempts()) == 1
    row = app_core.find_row(role, running.targets)
    receipt, = json.loads((documents.role_root(row) / ".envio.json").read_text())  # written before the script went out
    assert receipt["sent"] == reading()["sent"] and receipt["outcome"] == "desconocida"


def test_the_last_word_before_the_click_arms_the_attempt_once_and_only_for_what_the_receipt_says(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    attempt = ea.attempt_of(role)
    assert door(running, "clic", key=role, attempt="not-it", sent=reading()["sent"], forbids=False, fields=QUIET)[0] == 403
    assert door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)[1] == {"ok": True, "reason": ""}
    assert door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)[1]["ok"] is False  # never twice


def test_removing_the_permit_before_the_click_cancels_the_press(running, role):
    b = running.browser
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    attempt = ea.attempt_of(role)
    assert b.post("/envio/quitar", {"csrf": b.csrf(), "k": role})[0] == 303
    answer = door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)
    assert answer[0] == 403 and ea.attempt_of(role) is None  # the press was cancelled: nothing is left to arm


def test_a_failed_condition_answers_one_line_writes_no_attempt_and_keeps_the_permit(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    status, answer = door(running, "enviar", key=role, reading=reading(touched=True))
    assert status == 200 and answer["ok"] is False and "script" not in answer
    assert answer["reason"] == ea.VERDICTS["tocada"] and ea.attempts() == [] and ea.live(role, time.time())


@pytest.mark.parametrize("change, code", [
    (dict(forbids=True), "prohibido"),
    (dict(drift=1), "cambio"),
    (dict(prefilled=1), "cambio"),
    (dict(sent=[{"label": "CV", "name": "cv", "type": "file", "value": f"other.pdf|{len(PDF)}|{DIGEST}"}]), "archivo"),
    (dict(sent=[{"label": "CV", "name": "cv", "type": "file", "value": f"{UPLOAD_NAME}|{len(PDF) + 1}|{DIGEST}"}]), "archivo"),
    (dict(sent=[{"label": "CV", "name": "cv", "type": "file", "value": f"{PDF_NAME}|{len(PDF)}|{DIGEST}"}]), "archivo"),
])
def test_what_is_on_the_page_now_must_be_what_hunter_filled_and_the_cv_that_was_shown(running, role, change, code):
    earn()
    opened(running, role)
    permit(running, role)
    answer = door(running, "enviar", key=role, reading=reading(**change))[1]
    assert answer["ok"] is False and answer["code"] == code and ea.attempts() == []


def test_the_ai_use_question_and_an_unsaved_consent_are_read_from_the_form_on_screen_now(running, role):
    earn()
    opened(running, role)  # filled while the page had none of them
    permit(running, role)
    answer = door(running, "enviar", key=role, reading=reading(fields=RAW))[1]  # added after the fill
    assert answer["ok"] is False and answer["code"] == "ia" and ea.attempts() == []
    assert door(running, "enviar", key=role, reading=reading(fields=[]))[1]["ok"] is True  # and an old receipt decides nothing


def test_a_system_that_has_not_earned_sending_is_left_for_the_person(running, role):
    earn(n=19)
    opened(running, role)
    permit(running, role)
    answer = door(running, "enviar", key=role, reading=reading())[1]
    assert answer["ok"] is False and answer["code"] == "sin_ganar" and ea.attempts() == []


def test_changing_the_cv_after_the_permission_ends_it(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    (Path(applications.VARIANTS_DIR) / PDF_NAME).write_bytes(PDF + b"edited")
    answer = door(running, "enviar", key=role, reading=reading())[1]
    assert answer["ok"] is False and answer["code"] == "llenado_previo" and ea.attempts() == []  # this load was filled with the old PDF
    opened(running, role)  # a second pass of the same load: its first answers came from the old PDF, so the form is mixed
    assert door(running, "enviar", key=role, reading=reading())[1]["code"] == "llenado_previo"
    opened(running, role, load="load-2")  # a fresh load filled from the new PDF, but the permit still names the old one
    answer = door(running, "enviar", key=role, reading=reading(), load="load-2")[1]
    assert answer["ok"] is False and answer["code"] == "caso_cambio" and ea.attempts() == []


def save_standing(standing):
    data = prefill.load_data()
    data["standing"] = standing
    prefill._write_data(data)


def test_the_saved_standing_answers_of_this_vacancy_are_on_the_permit_screen(running, role):
    # Intent: a permit covers what the window fills from the saved answers; the person sees them before giving it.
    save_standing({"demographic": {"gender": "prefer_not", "pronouns": "ella"}, "salary": {role: "55 000 MXN", "otra-vacante": "99 999 MXN"},
                   "consents": {"marketing": "yes"}})
    page, _ = shown(running, role)
    assert "Género: Prefiero no contestar" in page and "Pronombres: ella" in page and "Sueldo esperado: 55 000 MXN" in page
    assert "99 999" not in page and "marketing" not in page  # another role's salary is never this role's; a consent is never decided by a send


def test_the_saved_truth_certification_is_on_the_screen_and_a_damaged_block_does_not_break_it(running, role):
    # Intent: the window ticks the certification, which no consent stop recognises, so the permit lists it.
    save_standing({"consents": {"certify_truth": "yes", "marketing": "yes"}})
    assert "Certifico que lo que escribí es verdad: Sí" in shown(running, role)[0]
    Path(prefill.DATA_PATH).write_text("standing: yes\n", encoding="utf-8")
    page, vista = shown(running, role)  # a damaged block reads as none, as the window's fill does
    assert vista and "Certifico" not in page


def test_changing_the_saved_truth_certification_ends_the_permit(running, role):
    earn()
    save_standing({"consents": {"certify_truth": "yes"}})
    opened(running, role)
    permit(running, role)
    save_standing({"consents": {"certify_truth": "no"}})
    opened(running, role, load="load-2")
    answer = door(running, "enviar", key=role, reading=reading(), load="load-2")[1]
    assert answer["ok"] is False and answer["code"] == "caso_cambio" and ea.attempts() == []


def test_changing_a_standing_answer_after_the_permission_ends_it(running, role):
    earn()
    save_standing({"demographic": {"gender": "prefer_not"}, "salary": {role: "55 000 MXN"}})
    opened(running, role)
    permit(running, role)
    assert ea.live(role, time.time()) is not None
    save_standing({"demographic": {"gender": "prefer_not"}, "salary": {role: "60 000 MXN"}})
    opened(running, role, load="load-2")
    answer = door(running, "enviar", key=role, reading=reading(), load="load-2")[1]
    assert answer["ok"] is False and answer["code"] == "caso_cambio" and ea.attempts() == []


def test_a_decision_to_discard_with_a_reason_is_not_a_reason_to_apply():
    """Intent: the exception to the score is the person's own reason for applying, never a reason for discarding."""
    from tooling import envio_ui
    decisions = [{"key": "k", "choice": "Skipped", "reason": "No me interesa", "against": None}]
    below = type("Scores", (), {"score": staticmethod(lambda row: {"recommendation": "SKIP"})})()
    views = envio_ui.Views(None, below, lambda: decisions)
    assert views.gate_ok({"key": "k"}) is False
    decisions.append({"key": "k", "choice": "To Apply", "reason": "Conozco al equipo", "against": "SKIP"})
    assert views.gate_ok({"key": "k"}) is True


def test_a_role_whose_folder_already_holds_a_send_of_hunters_gets_no_new_permission(running, role):
    """Tus datos carries the receipt to another Mac, where the attempts file is not: the receipt still stops a second send."""
    earn()
    row = app_core.find_row(role, running.targets)
    (documents.role_root(row) / ".envio.json").write_text(json.dumps([{"id": "x", "by": "hunter", "outcome": "confirmada"}]))
    assert permit(running, role) == 303 and ea.live(role, time.time()) is None
    receipt = documents.role_root(row) / ".envio.json"
    receipt.unlink()
    opened(running, role)
    assert permit(running, role) == 303 and ea.live(role, time.time())  # the same valid case, so the receipt is the only obstacle
    receipt.write_text(json.dumps([{"id": "x", "by": "hunter", "outcome": "confirmada"}]))
    answer = door(running, "enviar", key=role, reading=reading())[1]
    assert answer["ok"] is False and answer["code"] == "intento_previo" and ea.attempts() == []


def test_a_load_that_took_no_pass_or_another_page_gets_no_script(running, role):
    earn()
    win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    permit(running, role)
    assert door(running, "enviar", key=role, reading=reading())[0] == 403  # the pass was never spent by a fill of this load
    opened(running, role)
    other = door(running, "enviar", key=role, reading=reading(), url="https://job-boards.greenhouse.io/exampleco/jobs/4001001/contact")
    assert other[1]["ok"] is False and other[1]["code"] == "pagina"


def test_the_doors_answer_only_the_window_and_only_a_well_formed_reading(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    assert win(running.app, "/llenar/ventana/enviar", {"key": role, "load": "load-1", "url": FORM_URL, "reading": reading()}, cred="wrong")[0] == 401
    assert door(running, "enviar", key=role, reading=reading(touched="no"))[0] == 422
    assert door(running, "enviar", key=role, reading=reading(state="go"))[0] == 422
    assert door(running, "enviar", key=role, reading=reading(sent=[]))[0] == 422
    assert door(running, "enviar", key=role, reading=reading(drift=True))[0] == 422
    assert ea.attempts() == []


def test_the_outcome_comes_from_the_page_that_stayed_or_from_a_later_load_of_the_same_site_and_is_written_once(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    attempt = ea.attempt_of(role)
    assert door(running, "resultado", key=role, attempt="not-it", outcome="confirmada")[0] == 422
    assert door(running, "resultado", key=role, confirmed=True)[0] == 403  # the page of the same load is not «the next page»
    assert door(running, "resultado", key=role, load="load-2", confirmed=True)[0] == 403  # the press was never armed: nothing to settle
    door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)
    other_site = door(running, "resultado", key=role, load="load-2", confirmed=True, url="https://evil.example/thanks")
    assert other_site[0] == 403 and ea.attempt_of(role)["outcome"] is None
    assert door(running, "resultado", key=role, load="load-2", confirmed=True,
                url="https://job-boards.greenhouse.io/exampleco/jobs/4001001/confirmation")[1] == {"ok": True, "outcome": "desconocida", "by": "hunter"}
    assert door(running, "resultado", key=role, load="load-3", confirmed=True)[0] == 403  # a second report changes nothing
    row = app_core.find_row(role, running.targets)
    mine = json.loads((documents.role_root(row) / ".envio.json").read_text())
    assert [(x["id"], x["outcome"], x["by"]) for x in mine] == [(attempt["id"], "desconocida", "hunter")]


def test_a_page_that_stays_reports_its_own_outcome_with_the_attempt_id(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    attempt = ea.attempt_of(role)
    assert door(running, "resultado", key=role, attempt=attempt["id"], outcome="rechazada")[0] == 422  # never armed: nothing was pressed
    door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)
    assert door(running, "resultado", key=role, attempt=attempt["id"], outcome="rechazada")[1]["outcome"] == "rechazada"
    assert ea.attempt_of(role)["outcome"] == "rechazada"


def test_the_persons_own_click_keeps_no_content_even_when_a_page_sends_one(running, role):
    """Intent: «Mostrar solo lo que salió, cuando pueda comprobarse»: the window cannot read what left, so a click keeps only itself and its corrections."""
    opened(running, role)
    assert door(running, "medida", key=role, changed=0, load="load-1", click="c1", sent=reading()["sent"])[1]["recorded"] is True
    door(running, "medida", key=role, changed=1, load="load-1", click="c1")
    entry, = ea.registro()
    assert "sent" not in entry and entry["click"] == "c1" and entry["confirmed"] is False and entry["unknown"] is True
    assert ea.unlock_progress("greenhouse") == (0, 0)
    page = running.browser.get(f"/envio?k={role}")[2]
    assert "Lo que el formulario tenía al preparar tu envío" not in page and "+52 555 0100 77" not in page


def test_after_a_manual_click_a_stored_permit_never_invites_another_click(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "medida", key=role, changed=0, load="load-1", click="c1")
    answer = door(running, "enviar", key=role)[1]
    assert answer["ok"] is False and answer["uncertain"] is True and answer["code"] == "incierto" and "No lo repitas" in answer["reason"]


def test_a_click_already_on_record_is_answered_as_uncertain_even_when_no_permit_is_live(running, role):
    """Intent: after the person's own click a later load must hear «no lo repitas», never silence, whether or not a permit lives."""
    opened(running, role)
    door(running, "medida", key=role, changed=0, load="load-1", click="c1")
    answer = door(running, "enviar", key=role, load="load-2")[1]
    assert answer["ok"] is False and answer["uncertain"] is True and "No lo repitas" in answer["reason"]


def test_what_hunter_wrote_down_before_its_own_press_only_blocks_a_second_send(running, role):
    """Intent: an attempt's or a restored folder's record stops a second send and shows no content."""
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    folder = documents.role_root(app_core.find_row(role, running.targets))
    assert ea.attempt_of(role)["sent"] and json.loads((folder / ".envio.json").read_text())[0]["sent"]  # written down for the press
    ea.revoke(role)
    (folder / ".envio.json").write_text(json.dumps([{"id": "other-mac", "by": "hunter", "outcome": "desconocida", "sent": reading()["sent"]}]))
    assert ea.has_receipt(folder)
    page = running.browser.get(f"/envio?k={role}")[2]
    assert "Lo que el formulario tenía al preparar tu envío" not in page


def test_a_second_manual_click_never_replaces_the_first_clicks_record(running, role):
    """Intent: the record belongs to the click that made it; a later click's corrections are never merged into it."""
    opened(running, role)
    door(running, "medida", key=role, changed=2, load="load-1", click="c1")
    door(running, "medida", key=role, changed=0, load="load-1", click="c2")
    entry, = ea.registro()
    assert entry["click"] == "c1" and entry["changed"] == 2 and entry["unknown"]
    with pytest.raises(ValueError, match="intento"):
        ea.grant(role, ea.case_hashes(PDF, "", {}), time.time())  # the uncertain click still blocks another permit


def test_a_measure_with_an_answer_nobody_wrote_is_stored_as_unmeasured_not_as_corrections(running, role):
    """Intent: the unlock rule counts only fully measured manual sends; an unexplained answer is no correction and no clean sample."""
    opened(running, role)
    door(running, "medida", key=role, changed=1, complete=False, load="load-1", click="c1")
    assert ea.registro()[0]["changed"] is None


def test_after_yes_today_nothing_of_the_manual_click_is_kept_or_linked(running, role):
    """Intent: «Mostrar solo lo que salió, cuando pueda comprobarse»: after «Sí, hoy» the vacancy keeps no content and no link for a click."""
    opened(running, role)
    b = running.browser
    door(running, "medida", key=role, changed=0, load="load-1", click="c1", sent=reading()["sent"])
    b.post("/etapa", {"csrf": b.csrf(), "k": role, "actual": app_core.find_row(role, running.targets)["status"], "etapa": "Applied"})
    assert app_core.find_row(role, running.targets)["status"] == "Applied"
    sheet = b.get(f"/vacante?k={urllib.parse.quote(role, safe='')}")[2]
    assert "Postulada" in sheet and "/envio?k=" not in sheet
    assert b.get(f"/envio?k={role}")[0] == 404
    entry, = ea.registro()
    assert "sent" not in entry and ea.applied(role)
    assert "Ana" not in json.dumps(entry)


def test_the_persons_own_click_is_never_credited_by_a_later_page_that_may_be_an_old_thank_you(running, role):
    opened(running, role)
    assert door(running, "medida", key=role, changed=2)[1] == {"ok": True, "recorded": True}
    assert [(x["system"], x["by"], x["changed"], x["confirmed"]) for x in ea.registro()] == [("greenhouse", "persona", 2, False)]
    assert ea.unlock_progress("greenhouse") == (0, 0)  # a click the site may have refused earns nothing yet
    assert ea.uncertain(role) and ea.applied(role)  # on record from the click itself: closing the window frees nothing
    with pytest.raises(ValueError, match="intento"):
        ea.grant(role, ea.case_hashes(PDF, "", {}), time.time())
    assert "Guardar el permiso" not in running.browser.get(f"/envio?k={role}")[2]
    assert door(running, "resultado", key=role, load="load-2", confirmed=True)[1]["outcome"] == "desconocida"
    assert [(x["confirmed"], x.get("unknown")) for x in ea.registro()] == [(False, True)]  # not credited, but kept as an uncertain send
    assert ea.unlock_progress("greenhouse") == (0, 0) and ea.uncertain(role)
    assert envio_ui.Views(running.app, None, lambda: []).state_of({"key": role}) == "desconocida"
    with pytest.raises(ValueError, match="intento"):
        ea.grant(role, ea.case_hashes(PDF, "", {}), time.time())  # an uncertain click is never a ground for sending it again
    assert door(running, "medida", key=role, changed=-1)[0] == 422
    assert door(running, "medida", key=role, changed=True)[0] == 422
    assert door(running, "medida", key=role, changed=0, url="https://careers.fictional.example/jobs/1")[1]["recorded"] is False


def test_the_last_word_refuses_a_page_that_now_forbids_automation_and_records_the_cancellation(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    attempt = ea.attempt_of(role)
    answer = door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=True, fields=QUIET)[1]
    assert answer == {"ok": False, "reason": ea.VERDICTS["prohibido"]}
    assert ea.attempt_of(role) is None and not ea.attempts()[0]["armed"]  # cancelled, nothing was pressed
    before = json.dumps(ea.attempts())
    assert door(running, "resultado", key=role, attempt=attempt["id"], outcome="cancelada")[1] == {"ok": True, "outcome": "cancelada"}  # the window asks to close it again: the refusal on record is answered
    assert json.dumps(ea.attempts()) == before
    assert door(running, "resultado", key=role, attempt=attempt["id"], outcome="confirmada")[0] == 422  # but nothing else can reopen it


def test_removing_the_permit_before_the_press_writes_the_cancellation_into_the_roles_receipt(running, role):
    b = running.browser
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    b.post("/envio/quitar", {"csrf": b.csrf(), "k": role})
    row = app_core.find_row(role, running.targets)
    receipt, = json.loads((documents.role_root(row) / ".envio.json").read_text())
    assert receipt["outcome"] == "cancelada" and not ea.has_receipt(documents.role_root(row))  # nothing was sent: not blocked as sent


def test_a_role_the_person_already_sent_and_a_later_page_confirmed_never_gets_a_press(running, role):
    earn()
    opened(running, role)
    ea.record_application(role, "greenhouse", "persona", 0, 2000.0, load="form")
    assert ea.confirm_application(role, "thanks", 2001.0)
    assert permit(running, role) == 303 and ea.live(role, time.time()) is None  # no permit is even given
    assert "ya tuvo un intento de envío" in running.browser.get(f"/envio?k={role}")[2]


def test_a_form_that_no_longer_shows_what_the_receipt_says_cancels_the_press_for_good(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    attempt = ea.attempt_of(role)
    answer = door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"][:1], forbids=False, fields=QUIET)[1]
    assert answer == {"ok": False, "reason": ea.VERDICTS["cambio"]} and ea.attempt_of(role) is None


def test_a_press_that_never_reported_stops_reading_as_sending_and_a_role_without_a_folder_has_no_receipt(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    assert "Hunter está enviándola ahora" in running.browser.get(f"/envio?k={role}")[2]
    old = ea.attempts()
    old[0]["at"] -= 3600
    ea._write("intentos.json", old)  # the window closed an hour ago and nothing reported
    page = running.browser.get(f"/envio?k={role}")[2]
    assert "No pude saber si llegó" in page and "enviándola ahora" not in page  # not «sending now» for ever
    assert envio_ui.Views._earlier({"key": "https://nowhere.example/jobs/1"}) is False


def test_a_second_ask_for_the_last_word_never_cancels_a_press_already_authorized(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    attempt = ea.attempt_of(role)
    assert door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)[1]["ok"] is True
    again = door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)[1]
    assert again["ok"] is False and ea.attempt_of(role)["armed"] and ea.attempt_of(role)["outcome"] is None


def test_unreadable_private_records_show_their_reason_and_never_a_permission_form(running, role):
    (ea.DIR).mkdir(parents=True, exist_ok=True)
    (ea.DIR / "permisos.json").write_bytes(b"\xff\xfe not json")
    (ea.DIR / "permisos.json").chmod(0)
    try:
        status, _, page = running.browser.get(f"/envio?k={role}")
    finally:
        (ea.DIR / "permisos.json").chmod(0o600)
    assert status == 200 and "No pude leer tus registros de envío" in page and "Permitir que Hunter envíe" not in page


def test_the_last_word_applies_the_expiry_of_the_permit_the_attempt_came_from(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    attempt = ea.attempt_of(role)
    items = ea.attempts()
    items[0]["expires"] = time.time() - 1  # the permit ran out while the press waited
    ea._write("intentos.json", items)
    answer = door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)[1]
    assert answer == {"ok": False, "reason": ea.VERDICTS["sin_permiso"]} and ea.attempt_of(role) is None


def test_an_unarmed_attempt_can_be_cancelled_from_the_screen_however_old_it_is(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    old = ea.attempts()
    old[0]["at"] -= 7200
    ea._write("intentos.json", old)
    page = running.browser.get(f"/envio?k={role}")[2]
    assert "Cancelar el envío antes del clic" in page
    running.browser.post("/envio/quitar", {"csrf": running.browser.csrf(), "k": role})
    assert ea.attempt_of(role) is None


def test_another_load_cannot_close_an_attempt_it_does_not_own(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    attempt = ea.attempt_of(role)
    answer = win(running.app, "/llenar/ventana/resultado", {"key": role, "load": "load-2", "url": FORM_URL,
                                                          "attempt": attempt["id"], "outcome": "cancelada"}, cred=credential(running))
    assert answer[0] >= 400 and ea.attempt_of(role)["outcome"] is None


@pytest.mark.parametrize("sent, code", [
    ([{"label": "CV", "name": "cv", "type": "file", "value": FILE}, {"label": "Cover", "name": "cover", "type": "file", "value": "extra.pdf|9"}], "archivo"),
    ([{"label": "Email", "name": "email", "type": "email", "value": "ana@example.com"}], "archivo"),  # no file at all
])
def test_the_only_file_that_goes_out_is_the_cv_that_was_shown(running, role, sent, code):
    earn()
    opened(running, role)
    permit(running, role)
    answer = door(running, "enviar", key=role, reading=reading(sent=sent))[1]
    assert answer["ok"] is False and answer["code"] == code and ea.attempts() == []


def test_a_value_the_receipt_would_have_to_cut_is_not_sent_at_all(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    long = [*reading()["sent"], {"label": "Why", "name": "why", "type": "text", "value": "x" * 3001}]
    status, _ = door(running, "enviar", key=role, reading=reading(sent=long))
    assert status >= 400 and ea.attempts() == []


def test_the_permit_screen_offers_the_exact_pdf_and_says_what_it_checks(running, role):
    page, _ = shown(running, role)
    assert "/envio/pdf?k=" in page and "Ver este PDF" in page and "enviar nunca decide uno" in page
    version = re.search(r"/envio/pdf\?k=[^&\"]*&(?:amp;)?v=([0-9a-f]{64})", page).group(1)
    assert version == hashlib.sha256(PDF).hexdigest()
    status, headers, body = running.browser.get(f"/envio/pdf?k={role}&v={version}")
    assert status == 200 and (bytes(body) if isinstance(body, (bytes, bytearray)) else body.encode("latin-1")) == PDF


def started(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    return ea.attempt_of(role)


@pytest.mark.parametrize("sent", [
    [{"label": "CV", "name": "resume", "type": "file", "value": f"{UPLOAD_NAME}|{len(PDF)}|{'0' * 64}"}],  # another PDF, same name and size
    [{"label": "CV", "name": "resume", "type": "file", "value": FILE}, {"label": "CV", "name": "again", "type": "file", "value": FILE}],
])
def test_only_one_file_with_the_bytes_of_the_shown_cv_goes_out(running, role, sent):
    earn()
    opened(running, role)
    permit(running, role)
    answer = door(running, "enviar", key=role, reading=reading(sent=sent))[1]
    assert answer["ok"] is False and answer["code"] == "archivo" and ea.attempts() == []


def test_a_thank_you_of_another_vacancy_on_the_same_site_confirms_nothing(running, role):
    attempt = started(running, role)
    door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)
    other = door(running, "resultado", key=role, load="load-2", confirmed=True, url="https://job-boards.greenhouse.io/exampleco/jobs/9999999/confirmation")
    assert other[0] == 403 and ea.attempt_of(role)["outcome"] is None
    opened_again = door(running, "medida", key=role, changed=0)
    assert opened_again[1]["recorded"] is True  # the person's own click is still noted, but pending
    stray = door(running, "resultado", key=role, load="load-3", confirmed=True, url="https://job-boards.greenhouse.io/exampleco/jobs/9999999")
    assert stray[0] == 403 and not any(x["confirmed"] for x in ea.registro() if x["key"] == role)


def test_a_repeated_refusal_never_closes_an_armed_press(running, role):
    attempt = started(running, role)
    door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)
    again = door(running, "resultado", key=role, load="load-1", attempt=attempt["id"], outcome="cancelada")[1]
    assert again["outcome"] == "enviando" and ea.attempt_of(role)["outcome"] is None and ea.attempt_of(role)["armed"] is True


def test_the_last_word_applies_the_brakes_that_can_still_change_until_the_click(running, role):
    attempt = started(running, role)
    ea.record_application("https://example.test/greenhouse/0", "greenhouse", "persona", 3, 5000.0, load="form")  # a measured send with fields corrected
    registry = ea.registro()
    for entry in registry:
        entry["changed"] = 3
    ea._write("registro.json", registry)  # the run that earned the system is broken
    answer = door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)[1]
    assert answer["ok"] is False and answer["reason"].startswith("Este sistema aún no gana el envío") and ea.attempt_of(role) is None


def test_a_receipt_of_another_send_in_the_roles_folder_stops_the_press(running, role):
    attempt = started(running, role)
    row = app_core.find_row(role, running.targets)
    other = {"id": "elsewhere", "at": 1.0, "system": "greenhouse", "url": FORM_URL, "case": {}, "sent": [], "outcome": "confirmada", "by": "hunter"}
    receipts = json.loads((documents.role_root(row) / ".envio.json").read_text())
    (documents.role_root(row) / ".envio.json").write_text(json.dumps([*receipts, other]))
    answer = door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)[1]
    assert answer == {"ok": False, "reason": ea.VERDICTS["intento_previo"]}


def test_the_daily_cap_counts_the_send_on_the_day_of_the_click(running, role):
    attempt = started(running, role)
    items = ea.attempts()
    items[0]["day"] = "2000-01-01"  # begun the day before the click
    ea._write("intentos.json", items)
    for i in range(ea.cap()):  # the cap is already full today
        ea._write("intentos.json", ea.attempts() + [{"id": f"x{i}", "key": f"other-{i}", "load": "l", "system": "greenhouse", "url": "", "at": 1.0,
                                                    "day": ea._day(time.time()), "case": {}, "expires": 0, "sent": [], "armed": True, "outcome": None}])
    answer = door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)[1]
    assert answer["ok"] is False and answer["reason"] == ea.VERDICTS["tope"].format(cap=ea.cap())


def test_a_pdf_version_that_is_no_longer_the_one_in_the_case_is_not_served(running, role):
    status, _, _ = running.browser.get(f"/envio/pdf?k={role}&v={'0' * 64}")
    assert status == 404


def test_a_check_after_the_last_word_that_proves_no_click_cancels_the_armed_press_and_the_receipt_says_so(running, role):
    attempt = started(running, role)
    door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, fields=QUIET)
    assert door(running, "resultado", key=role, attempt=attempt["id"], outcome="sin_clic")[1]["outcome"] == "cancelada"
    row = app_core.find_row(role, running.targets)
    assert [x["outcome"] for x in json.loads((documents.role_root(row) / ".envio.json").read_text())] == ["cancelada"]


def test_a_second_pass_of_the_same_load_with_another_case_is_a_mixed_form_left_to_the_person(running, role):
    earn()
    opened(running, role)
    permit(running, role)
    (Path(applications.VARIANTS_DIR) / PDF_NAME).write_bytes(PDF + b"edited")
    opened(running, role)  # a Workday step pass: the first answers stay, the new ones come from the new case
    permit(running, role)
    answer = door(running, "enviar", key=role, reading=reading())[1]
    assert answer["ok"] is False and answer["code"] == "llenado_previo" and ea.attempts() == []


def test_a_page_filled_from_one_pdf_is_not_sent_under_a_permit_for_another_version_of_it(running, role):
    """Intent: «tras ver su caso»: the permit covers what the fill really read, through the real fill door and two distinct PDFs."""
    earn()
    opened(running, role)  # the window fills from the PDF on disk now (version one)
    (Path(applications.VARIANTS_DIR) / PDF_NAME).write_bytes(PDF + b"version two")  # the person edits the CV afterwards
    assert permit(running, role) == 303 and ea.live(role, time.time()) is not None  # the screen shows version two and the permit binds it
    answer = door(running, "enviar", key=role, reading=reading())[1]
    assert answer["ok"] is False and answer["code"] == "llenado_previo" and ea.attempts() == []
    opened(running, role, load="load-2")  # a page filled after the edit holds version two
    assert permit(running, role) == 303
    edited = PDF + b"version two"
    second_reading = reading(sent=[reading()["sent"][0], {"label": "CV", "name": "cv", "type": "file",
                                                          "value": f"{UPLOAD_NAME}|{len(edited)}|{hashlib.sha256(edited).hexdigest()}"}])
    second = door(running, "enviar", key=role, load="load-2", reading=second_reading)[1]
    assert second["ok"] is True and ea.attempt_of(role)["load"] == "load-2"  # the second load's own reading, authorized in full


def test_while_the_withdrawal_up_to_the_press_is_not_proven_hunter_leaves_the_click_and_keeps_the_permit(running, role, monkeypatch):
    """Intent: the person chose «dejarme el clic hasta garantizar la retirada»: nothing is armed and the permit is not spent."""
    monkeypatch.setattr(ea, "WITHDRAWAL_PROVEN", False)
    earn()
    opened(running, role)
    permit(running, role)
    status, answer = door(running, "enviar", key=role, reading=reading())
    assert status == 200 and answer["ok"] is False and answer["code"] == "retirada"
    assert ea.attempts() == [] and ea.live(role, time.time())


def test_a_permit_is_bound_to_the_inputs_the_fill_was_made_from_not_to_a_second_reading(running, role):
    """Intent: «tras ver su caso»: a load's case is what its fill read; two different readings in one load are a mixed form."""
    ui = envio_ui.Views(running.app, None, lambda: [])
    row = {"key": role}
    ui.filled(row, "load-1", {"pdf": PDF, "note": None, "data": {"answers": []}})
    assert ui.fills[(role, "load-1")]["cv"] == hashlib.sha256(PDF).hexdigest()  # typed from the bytes the fill read, not from the function that stores it
    ui.filled(row, "load-1", {"pdf": PDF + b"edited", "note": None, "data": {"answers": []}})
    assert ui.fills[(role, "load-1")] is None


@pytest.mark.parametrize("fields", [RAW, None])
def test_a_question_the_person_always_answers_that_shows_up_before_the_click_or_a_missing_reading_cancels_the_press(running, role, fields):
    """Intent: the plan's brake «no AI-use question or unsaved consent in the form on screen now» holds until the click."""
    earn()
    opened(running, role)
    permit(running, role)
    door(running, "enviar", key=role, reading=reading())
    attempt = ea.attempt_of(role)
    body = {} if fields is None else {"fields": fields}
    answer = door(running, "clic", key=role, attempt=attempt["id"], sent=reading()["sent"], forbids=False, **body)[1]
    assert answer == {"ok": False, "reason": ea.VERDICTS["restriccion"]} and ea.attempt_of(role) is None


def test_while_the_click_is_the_persons_the_screen_offers_to_keep_the_permit_and_promises_no_send(running, role, monkeypatch):
    """Intent: «dejarme el clic hasta garantizar la retirada»: nothing on the screen promises a send that this build never starts."""
    monkeypatch.setattr(ea, "WITHDRAWAL_PROVEN", False)
    page, _ = shown(running, role)
    assert "Guardar el permiso (enviar sigue siendo tu clic por ahora)" in page and "Permitir que Hunter envíe" not in page
    assert "pulsa Enviar una sola vez" not in page
    page, vista = shown(running, role)
    assert permit(running, role, vista) == 303
    page = running.browser.get(f"/envio?k={role}")[2]
    assert "Permiso activo hasta mañana a las" in page and "enviar todavía te toca a ti" in page and "Hunter envía solo" not in page
    assert "<form method=post action=/envio/quitar class=row>" in page and "<form method=post action=/envio/permitir class=row>" in page


def test_the_size_of_the_pdf_comes_from_the_bytes_that_were_identified_not_from_the_disk(tmp_path):
    """Intent: the case's PDF is one reading: a file that changes or vanishes between two accesses never gives a case that mixes them."""
    pdf = tmp_path / PDF_NAME
    pdf.write_bytes(PDF)
    raw = pdf.read_bytes()
    pdf.unlink()
    hashes, files, _ = envio_ui.Views.case_of({"key": "k"}, pdf, raw, None, {})
    assert files["size"] == len(PDF) and hashes["cv"] == hashlib.sha256(PDF).hexdigest()


def test_a_permit_stored_before_an_uncertain_click_can_still_be_taken_back(running, role):
    opened(running, role)
    assert permit(running, role) == 303 and ea.live(role, time.time())
    door(running, "medida", key=role, changed=0)
    page = running.browser.get(f"/envio?k={role}")[2]
    assert "Quitar el permiso guardado" in page and "No pude saber si llegó" in page
    assert running.browser.post("/envio/quitar", {"csrf": running.browser.csrf(), "k": role})[0] == 303
    assert ea.live(role, time.time()) is None


def test_the_vacancys_link_names_the_uncertain_click_and_the_stored_permit_that_can_be_taken_back(running, role):
    from tooling import fill_window
    opened(running, role)
    assert fill_window.permit_line(role) == "Permiso para que Hunter la envíe"
    permit(running, role)
    door(running, "medida", key=role, changed=0)
    assert fill_window.permit_line(role) == "Resultado de tu clic: ver cómo quedó o quitar el permiso guardado"
