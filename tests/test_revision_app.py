"""Intent (per-role review, end to end): the running app draws each review notice from the records of a real role
folder, and a role's first send keeps the models that wrote its CV. Everything runs on the recorded job boards of the
other app tests: no network, no model, no real data."""
import os
import urllib.parse
from pathlib import Path

from tooling import app_core, applications, cv_gen, documents, envio_modelo, modelo_borrador, pregunta_envio, second_reader, workflow
from tests.support_app import _key
from tests.support_discover import TODAY
from tests.support_decision_cards import ROLE, card, cards_of, press

OLD = "claude-haiku-5-5"


def _approved_cv(row, model=OLD):
    """A saved, approved full CV as cv_gen keeps it inside the role's own folder."""
    cv_gen._store(row, {"id": f"{TODAY}_cv_completo_abc123", "key": row["key"], "kind": cv_gen.KIND, "created": TODAY,
                        "created_at": "2026-11-18T10:00:00+00:00", "model": model, "effort": "medium",
                        "provider": "anthropic", "variant": "AI-Builder", "pages": 2, "budget": 0, "parent": "",
                        "context_hash": "x", "output": {}, "edited": {}, "layout": {}, "approved": "CV.pdf"})


def _case(running, key):
    return running.browser.get("/?carril=curso&k=" + urllib.parse.quote(key, safe=""))[2]


def test_a_real_role_folder_draws_the_package_notice_and_its_send_keeps_the_models(running):
    key = _key(running, ROLE)
    workflow.decide(key, "To Apply", TODAY)
    row = app_core.find_row(key, running.targets)
    applications.ensure_folder(row, TODAY)
    row = app_core.find_row(key, running.targets)
    _approved_cv(row)
    page = _case(running, key)
    review = [c for c in cards_of(page) if c["kind"] == "revision"]
    assert review and "Haiku" in review[0]["text"] and "Hunter lo rehace primero" in review[0]["text"]
    assert "Va el CV de tu variante, sin ajustar" not in page
    sent = card(page, f"¿Enviaste tu postulación a {ROLE} en Example Co?")
    press(running.browser, sent, "Sí, la envié")
    assert envio_modelo.load()[key]["cv"] == {"model": OLD, "effort": "medium"}
    assert not [c for c in cards_of(_case(running, key)) if c["kind"] == "revision" and "Haiku" in c["text"]]


def test_the_vacante_page_of_an_undecided_role_names_a_doubtful_reading(running, monkeypatch):
    key = _key(running, ROLE)
    monkeypatch.setattr(second_reader, "enabled", lambda **kw: True)
    real = app_core.score_row

    def doubtful(row, profiles, caller=None, **memo):
        jd, res = real(row, profiles, caller, **memo)
        return jd, {**res, "fit": {**(res.get("fit") or {}), "status": "ok", "confidence": "baja", "dropped": [], "criteria": {}}}

    monkeypatch.setattr(app_core, "score_row", doubtful)
    page = running.browser.get("/vacante?k=" + urllib.parse.quote(key, safe=""))[2]
    assert "data-aviso=evaluacion" in page and "Lectura dudosa: la lectura tuvo poca confianza" in page


def test_the_portal_notice_goes_quiet_after_todavia_no_as_preparandos_row_does(running, monkeypatch):
    b = running.browser
    key = _key(running, ROLE)
    workflow.decide(key, "To Apply", TODAY)
    monkeypatch.setattr(pregunta_envio, "asks", lambda row, visits, visit: True)
    assert "no pudo confirmar el envío" in _case(running, key)
    b.post("/por-enviar/elegidas", dict(csrf=b.csrf(), k0=key, accion="todavia", volver="/"))
    assert "no pudo confirmar el envío" not in _case(running, key)


def test_a_receipt_that_moves_the_role_also_keeps_the_models_that_wrote_its_cv(running):
    key = _key(running, ROLE)
    workflow.decide(key, "To Apply", TODAY)
    row = app_core.find_row(key, running.targets)
    applications.ensure_folder(row, TODAY)
    _approved_cv(app_core.find_row(key, running.targets))
    assert workflow.apply_ack(key, TODAY)
    assert envio_modelo.load()[key]["cv"] == {"model": OLD, "effort": "medium"}


def test_the_case_names_the_pdf_hunter_would_upload_when_it_is_not_the_approved_cvs(running, monkeypatch):
    key = _key(running, ROLE)
    workflow.decide(key, "To Apply", TODAY)
    row = app_core.find_row(key, running.targets)
    folder = applications.ensure_folder(row, TODAY)
    row = app_core.find_row(key, running.targets)
    monkeypatch.setattr(modelo_borrador, "check", lambda row, score: {})
    _approved_cv(row, model="claude-opus-5-6")
    cv = Path(folder) / "CV"
    cv.mkdir(exist_ok=True)
    (cv / "CV_approved.pdf").write_bytes(b"%PDF-1.4 synthetic")
    (cv / "Otro.pdf").write_bytes(b"%PDF-1.4 synthetic")
    os.utime(cv / "CV_approved.pdf", (1, 1))
    monkeypatch.setattr(documents, "is_stale", lambda p: False)
    cv_gen._store(row, {**cv_gen.load(row, f"{TODAY}_cv_completo_abc123"), "approved": "CV/CV_approved.md"})
    page = _case(running, key)
    assert "Hunter subiría Otro.pdf, no el PDF de tu CV aprobado (CV_approved.pdf)" in page
    os.utime(cv / "Otro.pdf", (0, 0))
    quiet = _case(running, key)
    assert "Hunter subiría" not in quiet and "no el PDF de tu CV aprobado" not in quiet
