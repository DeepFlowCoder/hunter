"""The end-to-end review of one role (tooling/revision.py): what its evaluation, package, portal and mail leave doubtful,
found by code over saved records, drawn in the role's case by decision_cards.build, with no model and no block.

Intent (the approved plan for the per-role review): no opportunity is lost because a doubtful reading, a draft
of another model, a wrong PDF or a receipt nobody tied to a click went unseen. Each notice carries its stage, a sentence and
a button to its screen; the case counts nothing.
"""
from pathlib import Path

import pytest

from tooling import cv_gen, decision_cards, decision_cards_html, drafting, envio_modelo
from tooling import modelo_borrador, prefill, revision, workflow
from tooling import recordings as rec

ROW = {"key": "https://job-boards.greenhouse.io/exampleco/jobs/4001002", "company": "Example Co", "title": "Operations Analyst",
       "status": "To Apply", "jd_path": "Opportunities/example-co/jd.md", "folder": "Opportunities/example-co"}


def _fit(status="ok", confidence="alta", dropped=(), score=82.0):
    return {"final_score": score, "fit": {"status": status, "confidence": confidence, "dropped": list(dropped)}}


def _stages(notices):
    return [n["stage"] for n in notices]


@pytest.mark.parametrize("result,evaluating,stages", [
    (_fit("no_evidence"), True, ["Evaluación"]),                 # a posting, no verified reading
    (_fit("pending"), True, ["Evaluación"]),
    (_fit(confidence="baja"), True, ["Evaluación"]),              # a doubtful reading
    (_fit(dropped=[{"criterion": "role", "problem": "la cita no está en la vacante"}]), True, ["Evaluación"]),
    (_fit(score=57.5), True, ["Evaluación"]),                     # 2.5 under the 60 cutoff
    (_fit(score=72.0), True, ["Evaluación"]),                     # 3 under the 75 cutoff
    (_fit(score=82.0), True, []),                                 # a clear reading
    (_fit(score=64.0), True, []),                                 # far from both cutoffs
    (_fit(score=75.0), True, []),                                 # on the cutoff is above it
    (_fit("no_evidence"), False, []),                             # the evaluation is off: no reading is expected
    (_fit("filtered"), True, []),                                 # a quoted disqualifier is a verified verdict
])
def test_the_evaluation_only_warns_of_a_missing_or_doubtful_reading(result, evaluating, stages):
    assert _stages(revision.evaluation(ROW, result, evaluating)) == stages


def test_a_role_without_a_posting_has_no_evaluation_notice():
    assert revision.evaluation({**ROW, "jd_path": ""}, _fit("no_evidence"), True) == []


def test_every_notice_names_its_stage_its_sentence_and_the_route_of_its_screen():
    [n] = revision.evaluation(ROW, _fit(confidence="baja", score=58), True)
    assert n["stage"] == "Evaluación" and "poca confianza" in n["text"] and "menos de 5 puntos" in n["text"]
    assert n["href"] == "/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001002" and n["label"]


TODAY_SOURCES = {"master": "CV maestro de hoy", "jd": "vacante de hoy"}


def _draft(model, approved="CV/CV_Example_Co_Operaciones_v1.md", effort="high", **more):
    return {"id": "d", "model": model, "effort": effort, "approved": approved, "created_at": "2027-01-01",
            "context_hash": rec.digest("prompt entero"), "sources": drafting.sources_of(TODAY_SOURCES),
            "variant": "Operaciones", **more}


@pytest.fixture
def drafts(monkeypatch):
    """The role's approved CV and note, and the text each would be written from today."""
    state = {"cv": _draft("claude-opus-5-6"), "nota": {**_draft("claude-sonnet-5-6", approved={"cv": "a", "note": "b"})}}
    monkeypatch.setattr(cv_gen, "drafts", lambda row: [state["cv"]] if state["cv"] else [])
    monkeypatch.setattr(drafting, "drafts", lambda row, kind: [state["nota"]] if state["nota"] else [])
    state["now"] = dict(TODAY_SOURCES)
    monkeypatch.setattr(cv_gen, "context", lambda row, result, variant, source=None: ("prompt de hoy", state["now"]))
    monkeypatch.setattr(drafting, "context", lambda row, result, kind: ("prompt de hoy", state["now"]))
    monkeypatch.setattr(modelo_borrador, "check", lambda row, score: state.get("lines", {}))
    return state


def test_a_draft_of_another_model_is_read_from_modelo_borrador_as_built_and_redone_first(drafts):
    drafts["lines"] = {"cv": "CV con Haiku 5.5; hoy usas Opus 5.6"}
    [n] = revision.package(ROW, {})
    assert (n["stage"], n["label"]) == ("Paquete", "Rehacerlo en Preparando")
    assert "CV con Haiku 5.5; hoy usas Opus 5.6" in n["text"] and "Hunter lo rehace primero" in n["text"] and n["href"] == revision.PREPARING


def test_a_draft_written_against_another_master_or_posting_names_which_and_a_matching_one_is_not_flagged(drafts):
    assert revision.package(ROW, {}) == []
    drafts["now"]["master"] = "otro CV maestro"
    assert [n["text"] for n in revision.package(ROW, {})] == [
        "El CV se escribió con otro texto del CV maestro que el de hoy.", "La nota se escribió con otro texto del CV maestro que el de hoy."]
    drafts["now"]["jd"] = "otra vacante"
    assert "del CV maestro y de la vacante" in revision.package(ROW, {})[0]["text"]
    drafts["cv"] = _draft("claude-opus-5-6", parent="d0")  # a shortened CV is never judged: its sources are its parent's
    assert [n["text"].split(" se escribió")[0] for n in revision.package(ROW, {})] == ["La nota"]


def test_a_changed_prompt_or_a_draft_saved_before_sources_were_kept_raises_no_notice(drafts):
    drafts["cv"] = {**_draft("claude-opus-5-6"), "context_hash": rec.digest("las instrucciones de estilo cambiaron")}
    drafts["nota"].pop("sources")
    drafts["now"]["master"] = "otro CV maestro"
    assert [n["text"].split(" se escribió")[0] for n in revision.package(ROW, {})] == ["El CV"]
    drafts["cv"]["sources"] = drafting.sources_of(drafts["now"])
    assert revision.package(ROW, {}) == []


def test_a_model_change_and_a_changed_context_of_one_step_give_one_notice_not_two(drafts):
    drafts["lines"] = {"cv": "CV con Haiku 5.5; hoy usas Opus 5.6"}
    drafts["now"]["jd"] = "otra vacante"
    drafts["nota"] = None
    assert len(revision.package(ROW, {})) == 1


def test_the_portal_warns_when_the_pdf_it_would_upload_or_the_last_filled_one_is_not_the_approved_cv(drafts, monkeypatch):
    approved = "CV_Example_Co_Operaciones_v1.pdf"
    monkeypatch.setattr(prefill, "receipts", lambda row: [{"file": {"name": "cv.pdf", "source": f"PDF guardado para esta vacante: CV/{approved}"}}])
    monkeypatch.setattr(prefill, "choose_pdf", lambda row, variant: (Path("Opps/CV") / approved, f"PDF guardado para esta vacante: CV/{approved}"))
    assert revision.portal(ROW, {}) == []
    monkeypatch.setattr(prefill, "choose_pdf", lambda row, variant: (Path("data/cv/variantes/Operaciones.pdf"), "PDF de la variante Operaciones"))
    [n] = revision.portal(ROW, {})
    assert n["stage"] == "Portal" and "Operaciones.pdf" in n["text"] and approved in n["text"]
    monkeypatch.setattr(prefill, "choose_pdf", lambda row, variant: (Path("Opps/CV") / approved, ""))
    monkeypatch.setattr(prefill, "receipts", lambda row: [{"file": {"source": "PDF de la variante Operaciones"}}])
    [n] = revision.portal(ROW, {})
    assert "último formulario" in n["text"]
    drafts["cv"] = None  # no approved CV: the variant PDF is the person's choice, nothing to compare
    assert revision.portal(ROW, {}) == []


def test_the_portal_says_so_when_no_pdf_can_be_uploaded(drafts, monkeypatch):
    monkeypatch.setattr(prefill, "receipts", lambda row: [])
    monkeypatch.setattr(prefill, "choose_pdf", lambda row, variant: (None, "Tu CV cambió después de generar su PDF."))
    [n] = revision.portal(ROW, {})
    assert "no tiene un PDF que subir" in n["text"]


def test_a_receipt_nobody_tied_to_a_click_and_a_gmail_to_reconnect_each_get_their_notice():
    event = {"id": "a1", "key": ROW["key"], "acuse": "dudoso", "at": "2026-12-27", "kind": "reply"}
    [n] = revision.mail(ROW, [event], {})
    assert n["stage"] == "Correo" and "acuse de recibo el 27 dic 2026" in n["text"] and "si la enviaste" in n["text"] and n["label"] == "Abrir la vacante"
    assert revision.mail(ROW, [{**event, "handled": "2026-12-28"}], {}) == []
    sent = {**ROW, "status": "Applied"}
    [n] = revision.mail(sent, [], {"needs_reconnect": True, "last_sync": "2026-12-20T06:31:00"})
    assert "no hay seguimiento del correo de esta vacante desde el 20 dic 2026" in n["text"] and n["href"] == "/fuentes"
    assert revision.mail(sent, [], {"needs_reconnect": False}) == []
    assert revision.mail(ROW, [], {"needs_reconnect": True}) == []  # nothing is waiting for mail before the send


def test_the_case_draws_the_notices_as_one_card_of_buttons_and_no_counter(drafts):
    drafts["lines"] = {"nota": "Nota con Haiku 5.5; hoy usas Sonnet 5.6"}
    notices = revision.evaluation(ROW, _fit("no_evidence"), True) + revision.package(ROW, {})
    sit = {"today": "2026-12-27", "interviews": [], "stuck": [], "search": None}
    cards = decision_cards.build(sit, [ROW], [], revision={ROW["key"]: notices})
    card = next(c for c in cards if c["kind"] == "revision")
    html = decision_cards_html.card_html(card, "tok", "2026-12-27", 0, "p")
    assert "Revisión de Operations Analyst en Example Co" in html
    assert html.count("<li>") == 2 and "Evaluación." in html and "Paquete." in html
    assert html.count('class="btn p"') == 1 and "Rehacerla en Preparando" in html
    assert not any(c["kind"] == "revision" for c in decision_cards.build(sit, [ROW], [], revision={ROW["key"]: []}))


def test_postulada_keeps_the_model_and_effort_of_the_cv_and_the_note_that_went_out_and_the_funnel_counts_them(drafts, monkeypatch, tmp_path):
    from tooling import envio_auto
    monkeypatch.setattr(envio_auto, "DIR", tmp_path / "envio")
    monkeypatch.setattr(envio_modelo, "_row", lambda key: {**ROW, "key": key})
    assert envio_modelo._hook in workflow.SENT_HOOKS  # importing the module registers it with the stage move
    assert envio_modelo.record(ROW["key"], "2026-12-27") is True
    assert envio_modelo.load()[ROW["key"]] == {"on": "2026-12-27", "cv": {"model": "claude-opus-5-6", "effort": "high"},
                                               "nota": {"model": "claude-sonnet-5-6", "effort": "high"}}
    drafts["cv"] = _draft("claude-haiku-5-5")  # the first send of a role is the fact: a later one never replaces it
    assert envio_modelo.record(ROW["key"], "2026-12-30") is False
    assert envio_modelo.load()[ROW["key"]]["cv"]["model"] == "claude-opus-5-6"
    monkeypatch.setattr(envio_modelo, "_row", lambda key: {**ROW, "key": "sin-cv"})
    drafts["cv"] = None
    envio_modelo.record("sin-cv", "2026-12-28")
    assert envio_modelo.load()["sin-cv"]["cv"] is None


def test_a_sent_role_has_no_package_and_no_would_upload_notice_but_keeps_the_last_form_notice(drafts, monkeypatch):
    sent = {**ROW, "status": "Applied"}
    drafts["lines"] = {"cv": "CV con Haiku 5.5; hoy usas Opus 5.6"}
    monkeypatch.setattr(prefill, "choose_pdf", lambda row, variant: (Path("Opps/CV/CV_Example_Co_Operaciones_v1_enviado.pdf"), ""))
    monkeypatch.setattr(prefill, "receipts", lambda row: [{"file": {"source": "PDF de la variante Operaciones"}}])
    assert revision.package(sent, {}) == []
    assert [n["text"][:22] for n in revision.portal(sent, {})] == ["El último formulario q"]


def test_the_context_notice_leads_to_the_screen_that_writes_a_new_draft_not_to_a_redo_that_does_not_exist(drafts):
    drafts["now"]["jd"] = "otra vacante"
    assert [n["href"] for n in revision.package(ROW, {})] == [
        "/cv?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001002",
        "/borrador?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001002"]


def test_the_cutoffs_of_the_winning_profile_decide_what_is_near_one():
    profiles = [("Operaciones", {}), ("Producto", {"rubric": {"thresholds": {"apply": 70, "consider_floor": 50}}})]
    assert revision.cuts_of({"profile": "Operaciones"}, profiles) == (60, 75)
    assert revision.cuts_of({"profile": "Producto"}, profiles) == (50, 70)  # the profile that won, not the default
    result = _fit(score=68.0)
    assert revision.evaluation(ROW, result, True, revision.cuts_of({"profile": "Operaciones"}, profiles)) == []
    assert revision.evaluation(ROW, result, True, revision.cuts_of({"profile": "Producto"}, profiles))  # asks 70 to apply


def test_the_plans_three_other_notices_a_press_nobody_answered_the_receipt_that_moved_the_stage_and_none_after_a_press(drafts, monkeypatch):
    monkeypatch.setattr(prefill, "apply_url", lambda row: row.get("url") or "")  # the real one reads the posting file
    [n] = revision.portal(ROW, {}, asked=True)
    assert n["stage"] == "Portal" and "Abriste el formulario desde Hunter" in n["text"]  # a system Hunter does not measure
    measured = {**ROW, "url": ROW["key"]}
    monkeypatch.setattr(revision.envio_auto, "SYSTEMS", (prefill.route(prefill.apply_url(measured))[0],))
    [n] = revision.portal(measured, {}, asked=True)
    assert "Presionaste Enviar en el formulario" in n["text"]
    linked = {"id": "a1", "key": ROW["key"], "acuse": "ligado", "at": "2026-12-27", "kind": "reply", "ack": True}
    [n] = revision.mail({**ROW, "status": "Applied"}, [linked], {})
    assert "movió la vacante a Postulada" in n["text"] and "cambia su etapa en esta pantalla" in n["text"]
    from datetime import date
    live = {"connected": True}
    [n] = revision.mail(ROW, [], live, click=date(2026, 12, 20), today="2026-12-27")
    assert "Presionaste Enviar el 20 dic 2026 y el correo no trae ningún acuse" in n["text"]
    assert revision.mail(ROW, [], live, click=date(2026, 12, 26), today="2026-12-27") == []  # one day is not yet late
    assert revision.mail(ROW, [linked], live, click=date(2026, 12, 20), today="2026-12-27") == []
    # the sentence is true only where Hunter reads the company's mail, and only while the send can still be followed
    for quiet in ({}, {"connected": False}, {"connected": True, "needs_reconnect": True}, {"connected": True, "company_mail": False}):
        assert revision.mail(ROW, [], quiet, click=date(2026, 12, 20), today="2026-12-27") == [], quiet
    assert revision.mail({**ROW, "status": "Phone Screen"}, [], live, click=date(2026, 12, 20), today="2026-12-27") == []
    assert revision.mail({**ROW, "status": "Applied"}, [], live, click=date(2026, 12, 20), today="2026-12-27")
