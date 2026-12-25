"""The finished case on the card, its activation screen and the receipts (tooling/caso_ui.py).

Intent: the case-before-deciding goal. Nothing runs until a one-time activation screen names the company, the model
of each step, what each step reads and the cap, with a switch in Ajustes; every send keeps a receipt the person can
open («Ver lo que recibió el modelo»); the card shows the CV, the changes to the variant, the note and any answers,
each marked by its gate; a failed step says why and offers the existing reviewed path; Aplicar goes through
Postular, or opens the prefilled form in «Llenar en Hunter» for a role already being prepared; drafts stay drafts.
Roles and replies are the invented search of tests/fixtures/caso/; expected texts are typed from the goal.
"""
import html
import re
import threading
from types import SimpleNamespace

from tests import eval_caso as ev
from tests.support_caso_auto import DAY, SECRET, set_status, undecided
from tooling import caso, caso_auto, caso_ui, deck_ui, drafting, interview_coach as coach, providers, second_reader as sr

CSRF_PAGE = "/ajustes/caso-listo"


def prepared(caso_world, rid):
    """Prepare one role through the trigger, as a search would, and return its key."""
    undecided(caso_world, rid)
    caso_auto.activate("antes", 5, DAY)
    events = []
    wire = ev.Wire(events, ev.load_replies())
    app = SimpleNamespace(lock=threading.RLock(), targets_path=None)
    app.caso_auto = caso_auto.Runner(app, api=lambda text, k, **kw: providers.call(text, k, wire, **kw),
                                     keychain=ev.Store(events, SECRET))
    assert app.caso_auto.run_antes(DAY) == [caso_world[rid]]
    return caso_world[rid]


def card(caso_world, key, mac=True):
    row = ev.row(key)
    result = {**ev.world()["result"], "recommendation": "APPLY", "final_score": 95}
    return caso_ui.block(row, result, "tok", "nonce", "/decidir", mac)


def test_the_card_shows_each_part_marked_by_its_gate_and_nothing_approved(caso_world, scores):
    key = prepared(caso_world, "wingtip")  # the role with open questions: CV, changes, note and answers
    html = card(caso_world, key)
    for part in ("Su caso, listo", "CV completo", "Cambios a tu variante", "Nota de presentación", "Respuestas abiertas"):
        assert part in html
    assert "Pasó su revisión" in html and "respaldada" in html
    assert "no envió nada ni aprobó nada" in html
    assert "Aprobado por ti" not in html and "Aprobada por ti" not in html
    assert all(not d["approved"] for d in drafting.drafts(ev.row(key), "application"))
    assert f"/cv?k={ev.row(key)['key'].replace(':', '%3A').replace('/', '%2F')}" in html


def test_a_note_edited_into_an_unbacked_claim_is_marked_and_says_it_cannot_be_approved(caso_world, scores):
    key = prepared(caso_world, "lucerne")
    row = ev.row(key)
    saved = drafting.drafts(row, "application")[-1]
    drafting.edit(row, {**ev.world()["result"]}, saved["id"], "note", "Gané 300 premios internacionales de logística.")
    html = card(caso_world, key)
    assert "sin respaldo" in html and "corrígela para poder aprobarla" in html


def test_a_failed_step_says_why_and_offers_the_reviewed_path(caso_world, scores):
    undecided(caso_world, "lucerne")
    caso_auto.activate("antes", 5, DAY)
    app = SimpleNamespace(lock=threading.RLock(), targets_path=None)

    def down(text, key, **kw):
        raise coach.APIError("network", "No se pudo conectar con Anthropic (red, DNS o TLS).")
    app.caso_auto = caso_auto.Runner(app, api=down, keychain=ev.Store([], SECRET))
    app.caso_auto.run_antes(DAY)
    html = card(caso_world, caso_world["lucerne"])
    assert "No pude consultar Claude" in html and "No se guardó nada" in html
    assert "Redactar el CV con revisión" in html and "Redactar la nota con revisión" in html
    assert "/borrador?k=" in html and "/cv?k=" in html


def test_every_send_keeps_a_receipt_with_exactly_what_the_model_received(caso_world, scores):
    key = prepared(caso_world, "lucerne")
    row = ev.row(key)
    run = caso.runs(key)[-1]
    sent = {s["step"]: s for s in run["steps"] if s.get("receipt")}
    assert set(sent) == {"cv", "nota"}
    for step, entry in sent.items():
        text = caso.receipt(key, entry["receipt"])
        snapshot = caso.plan(row, ev.world()["result"], [step])[step]
        assert text == snapshot["text"]  # the exact request text, nothing added or left out
        assert entry["receipt"] not in str(entry.get("inputs"))
    html = card(caso_world, key)
    assert html.count("Ver lo que recibió el modelo") >= 3  # the fold and one link per send
    assert "/caso/recibo?k=" in html and sent["cv"]["receipt"] in html
    assert caso.receipt(key, "../../estado.json") is None and caso.receipt(key, "000000000000-cv.txt") is None
    assert caso.receipt(caso_world["tailspin"], sent["cv"]["receipt"]) is None  # another role's receipt


def test_aplicar_goes_through_postular_for_an_undecided_role_and_opens_the_form_for_a_prepared_one(caso_world, scores):
    key = prepared(caso_world, "lucerne")
    undecided_html = card(caso_world, key)
    assert "name=d value=aplicar" in undecided_html and "data-llenar-clave" not in undecided_html
    set_status(key, "To Apply")
    window = card(caso_world, key)
    assert f'data-llenar-clave="{key}"' in window and "name=d value=aplicar" not in window
    phone = card(caso_world, key, mac=False)
    assert "data-llenar-clave" not in phone


def test_the_deck_card_carries_the_prepared_case_inside_its_fold_with_no_second_postular(caso_world, scores):
    key = prepared(caso_world, "lucerne")
    role = {**ev.row(key), "result": {**ev.world()["result"], "recommendation": "APPLY", "final_score": 95, "deltas": []}}
    html = deck_ui.card_html(role, "tok", "/", [])
    fold = html[html.index("<details class=deck-more>"):html.index("<div class=deck-form>")]
    assert "Su caso, listo" in fold and "Nota de presentación" in fold
    assert html.count("value=aplicar") == 1  # the deck's own Postular; the case adds no Aplicar form
    bare = {**ev.row(caso_world["tailspin"]), "result": role["result"]}
    assert "Su caso, listo" not in deck_ui.card_html(bare, "tok", "/", [])


def test_a_role_nothing_was_prepared_for_draws_nothing(caso_world, scores):
    assert card(caso_world, caso_world["tailspin"]) == ""


# ---------- the activation screen ----------
def test_the_cv_step_lists_every_part_of_the_person_its_request_carries(caso_world):
    # Each heading the CV request opens a part with, beside the words the activation screen uses for that part.
    parts = {"INSTRUCCIONES DE ESTILO": "instrucciones de estilo", "CV MAESTRO": "CV maestro", "\nVARIANTE ": "variante",
             "\nVACANTE (": "descripción de la vacante"}
    text = caso.plan(ev.row(caso_world["lucerne"]), ev.world()["result"], ["cv"])["cv"]["text"]
    cv_row = next(r for r in caso_ui._steps_table(caso_ui._selections()).split("</tr>") if caso_ui.STEP_LABELS["cv"] in r)
    carried = [words for heading, words in parts.items() if heading in text]
    assert len(carried) == len(parts)
    assert [words for words in carried if words not in cv_row] == []


def test_the_activation_screen_names_the_company_models_reads_and_cap_and_switches_off(running):
    b = running.browser
    status, _, page = b.get(CSRF_PAGE)
    assert status == 200 and "Apagado" in page
    company = providers.PROVIDERS[sr.selection("cv")["provider"]]["company"]
    for step in caso.STEPS:
        assert providers.model_name(sr.selection(caso.USE[step])["model"]) in page
    for text in (company, "tu CV maestro", "historias de tu banco", "preguntas abiertas", "Tope diario", 'value=5'):
        assert text in page
    csrf = b.csrf(CSRF_PAGE)
    assert b.post(CSRF_PAGE, {"csrf": csrf, "accion": "activar", "modo": "antes", "tope": "3", "firma": shown(page)})[0] == 303
    page = b.get(CSRF_PAGE)[2]
    assert "Encendido" in page and "Tope diario: 3 vacantes" in page
    assert caso_auto.active()["modo"] == "antes"
    # An out-of-range cap is refused and the saved one stays.
    b.post(CSRF_PAGE, {"csrf": csrf, "accion": "activar", "modo": "antes", "tope": "0", "firma": shown(page)})
    assert "va de 1 a" in b.get(CSRF_PAGE)[2] and caso_auto.config()["tope"] == 3
    sr.set_selection("cv", "anthropic", "claude-sonnet-5-5")
    assert "Cambiaste el modelo de un paso" in b.get(CSRF_PAGE)[2] and caso_auto.active() is None
    b.post(CSRF_PAGE, {"csrf": csrf, "accion": "apagar"})
    assert caso_auto.config() is None
    assert CSRF_PAGE in b.get("/ajustes")[2]  # the switch lives in Ajustes


def shown(page):
    """The provider and model of each step the activation form carries, as the screen drew them."""
    return html.unescape(re.search(r'name=firma value="([^"]*)"', page).group(1))


def test_activating_refuses_a_model_changed_after_the_screen_named_another(running):
    # Intent: the security review's finding that activating took the models chosen at the click, not the ones the
    # screen named; a model changed in another tab must be seen on this screen before it runs unattended.
    b = running.browser
    page = b.get(CSRF_PAGE)[2]
    assert shown(page) == ("cv=anthropic/claude-opus-5-5;nota=anthropic/claude-sonnet-5-5;"
                           "respuestas=anthropic/claude-sonnet-5-5")
    sr.set_selection("borradores", "anthropic", "claude-opus-5-5")  # chosen in another tab after the screen loaded
    form = {"csrf": b.csrf(CSRF_PAGE), "accion": "activar", "modo": "antes", "tope": "3"}
    assert b.post(CSRF_PAGE, {**form, "firma": shown(page)})[0] == 303
    page = b.get(CSRF_PAGE)[2]
    assert "Cambió el modelo de un paso desde que abriste esta pantalla" in page and caso_auto.config() is None
    assert b.post(CSRF_PAGE, {**form, "firma": shown(page)})[0] == 303
    assert caso_auto.active()["firma"]["nota"] == "anthropic/claude-opus-5-5"


def test_opening_the_home_looks_for_a_search_the_scheduled_process_finished(running, monkeypatch):
    seen = []
    monkeypatch.setattr(running.app.caso_auto, "after_scheduled", lambda: seen.append(1))
    assert running.browser.get("/")[0] == 200
    assert seen == [1]


def test_a_scheduled_check_that_cannot_write_its_state_does_not_take_the_home_down(running, monkeypatch):
    def broken():
        raise OSError("disk full")
    monkeypatch.setattr(running.app.caso_auto, "after_scheduled", broken)
    assert running.browser.get("/")[0] == 200
