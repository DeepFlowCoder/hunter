"""Copiloto y captura (UX plan, part 3): the agent's activation screen and thread, and the one-field intake sheet.

Intent sources: findings ini10, ini11, ini07, ini08 and ini09 of the approved plan and the Vision's three open
sentences (what it reads, what never leaves, who receives it). Nothing about consent, review or sending changes: the
mechanism folds, the sentences stay open. Every page here is the real rendered HTML of the synthetic app; the model
is the scripted stand-in of tests/test_agente_tarjeta.py and no key or network is used.
"""
import json
import time
import types

import pytest

from tooling import agente_tarjeta as agent, agente_tarjeta_ui as ui, capture, intake_ui, second_reader as sr
from tests.support_agente_tarjeta import Page, Reads, TODAY, on, script
from tests.support_capture_links import A, redirecting
from tests.support_app import _db


class Shown(Page):
    def __init__(self, **q):
        super().__init__()
        self.q, self.html = q, ""

    def page(self, route, title, body):
        self.html = body

    def _example_warning(self):
        return ""


def _activation(agent_world, monkeypatch, key_saved):
    monkeypatch.setattr(ui.core, "find_row", lambda key, targets: agent_world)
    sr.set_selection(agent.USE, "anthropic", "claude-sonnet-5-5")
    if key_saved:
        sr.key_saved("anthropic")
    page = Shown(k=agent_world["key"], carril="curso")
    ui.Views(types.SimpleNamespace(lock=agent.contextlib.nullcontext(), targets_path=None)).activar(page)
    return page.html


def test_activation_opens_with_the_three_sentences_and_folds_only_the_mechanism(agent_world, monkeypatch):
    html = _activation(agent_world, monkeypatch, key_saved=True)
    for label in ("Lee", "Nunca sale", "Lo recibe"):
        assert f"<dt>{label}</dt>" in html
    assert "<dd>Anthropic (EE. UU.), Sonnet 5.5, con tu clave.</dd>" in html  # the company once, no «(Anthropic)» repeat
    fold = html.index("Cómo protege Hunter tus textos")
    assert html.index("Nunca sale") < fold and html.index("Lo recibe") < fold
    assert html.index("Por sus términos comerciales") > fold and "sale tal como está escrito" in html[fold:]
    assert 'name=confirmo' in html and "Activar el agente</button>" in html


def test_without_a_saved_key_the_main_button_saves_the_key_and_switching_on_waits(agent_world, monkeypatch):
    html = _activation(agent_world, monkeypatch, key_saved=False)
    assert 'href=/ajustes/claude>Guardar mi clave de Anthropic</a>' in html
    assert "name=confirmo" not in html and "Activar el agente</button>" not in html


def test_the_thread_uses_the_conversation_chat_with_the_lookups_as_a_faint_line(agent_world, monkeypatch):
    on()
    page = Page()
    thread = agent.thread_for(page.sess, agent_world["key"])
    api = script({"calls": [("leer_vacante", {}), ("leer_cv_maestro", {}), ("leer_banco", {"tema": "liderazgo"})]},
                 {"text": "Mira tu CV."})
    agent.ask(agent_world, "Revisa mi CV", thread, TODAY, api=api, keychain=Reads())
    box = ui.box_html(page, agent_world, "curso")
    assert '<p class="say me">Revisa mi CV</p>' in box
    assert "<div class=say-hunter><p class=who>Hunter</p><div class=reply><p>Mira tu CV.</p>" in box
    assert "Consultó: La vacante · Tu CV maestro · Tu banco de historias</p>" in box
    assert box.index("say me") < box.index("say-hunter") < box.index("Consultó") < box.index("Ver lo que recibió")


# ---------- the intake sheet ----------
def _fields_of(page):
    return [n for n in ("title", "company", "location", "jd") if f'name={n}' in page]


def test_the_sheet_and_the_page_open_with_one_focused_field_and_no_linkedin_sentence(running):
    b = running.browser
    for page, prefix in ((b.get("/")[2], "sheet"), (b.get("/capturar")[2], "capture")):
        assert "Pega el enlace o el texto de la vacante" in page and "Mandar a Hunter</button>" in page
        assert f"<textarea id={prefix}-text name=texto required autofocus>" in page
        assert "Completa lo que falta" not in page and not _fields_of(page.split("<main")[1] if prefix == "capture" else page.split("<dialog")[1])
        assert "data-linkedin hidden>" in page


def test_a_linkedin_link_shows_its_sentence(running):
    page = running.browser.get("/capturar?texto=" + "https%3A%2F%2Fwww.linkedin.com%2Fjobs%2Fview%2F555556%2F")[2]
    assert "data-linkedin>LinkedIn nunca se abre" in page


@pytest.fixture
def shell(running, monkeypatch):
    monkeypatch.setattr(capture, "_check", lambda url: [A])
    page = b"<html><body><div id=root></div><script>window.app=1</script></body></html>"
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/2": (200, {}, page)}, []))
    running.app.capture_client_factory = capture.client
    return running


def _wait_for(b, until, tries=100):
    for _ in range(tries):
        answer = json.loads(b.get("/capturar?estado=1")[2])
        if until(answer):
            return answer
        time.sleep(.05)
    raise AssertionError("the sheet never got its answer")


def test_what_hunter_could_not_read_opens_the_missing_fields_each_reason_under_its_own_field(shell):
    b = shell.browser
    status, hdrs, _ = b.post("/capturar", {"csrf": b.csrf("/capturar"), "texto": "https://jobs.example/p/2", "company": "Fictional Co"})
    assert status == 303 and hdrs["Location"] == "/claude"  # without scripts the redirect stays as it was
    for _ in range(100):
        if b.get("/claude")[0] == 303:
            break
        time.sleep(.05)
    page = b.get("/capturar")[2]
    assert "Completa lo que falta" in page and "Fictional Co" in page
    assert page.count("la página no trae texto de vacante") == 1  # the reason once, not also as a flash on top
    title, company = page.index("capture-title"), page.index("capture-company")
    assert title < page.index("Falta el puesto.") < company and "Falta la empresa." not in page  # only what is missing
    assert page.index("capture-text-error") < page.index("la página no trae texto") < page.index("Completa lo que falta")
    assert "aria-describedby=capture-text-error" in page and page.index("capture-jd") < page.index("Pega la descripción de la vacante (al menos 80")


def test_a_reason_no_field_took_shows_once_under_the_main_field():
    from tooling.cards_html import capture_form_html
    why = "No pude confirmar la descripción. Llené «Puesto» con el título de la página: revísalo."
    draft = {"faltan": ["title"], "title": "Gerente de operaciones", "company": "Example Co", "jd": "x" * 120, "error": why}
    page = capture_form_html("tok", draft, "https://jobs.example/p/2")
    assert "Completa lo que falta" in page and page.count(why) == 1
    assert page.index("id=capture-text-error") < page.index("Completa lo que falta") and "Falta el puesto." not in page
    assert "aria-describedby=capture-text-error" in page
    short = capture_form_html("tok", {**draft, "jd": "corta"}, "https://jobs.example/p/2")
    assert short.count(why) == 1 and short.index("Completa lo que falta") < short.index(why)  # the description field took it


def test_the_sheet_waits_inside_itself_and_shows_the_missing_fields_when_the_link_cannot_be_read(shell):
    b = shell.browser
    form = {"csrf": b.csrf("/capturar"), "texto": "https://jobs.example/p/2", "hoja": "1"}
    status, _, body = b.post("/capturar", form)
    assert status == 200 and json.loads(body)["estado"] == "leyendo"
    answer = _wait_for(b, lambda a: a["estado"] != "leyendo")
    assert answer["estado"] == "error" and "Completa lo que falta" in answer["html"] and "Falta el puesto." in answer["html"]


def test_the_sheet_shows_the_saved_role_with_its_real_score_and_the_way_to_open_it(running):
    b = running.browser
    before = _db(running, "SELECT COUNT(*) FROM opportunities")[0][0]
    form = {"csrf": b.csrf("/capturar"), "texto": "Synthetic operations role with a long description. " * 4,
            "title": "Operations Lead", "company": "Fictional Works", "location": "Madrid", "hoja": "1"}
    status, _, body = b.post("/capturar", form)
    answer = json.loads(body)
    assert status == 200 and answer["estado"] == "listo"
    key, score = _db(running, "SELECT key, score FROM opportunities WHERE company='Fictional Works'")[0]
    assert _db(running, "SELECT COUNT(*) FROM opportunities")[0][0] == before + 1
    html = answer["html"]
    assert f"Mandada. Puntaje por reglas: {round(score)} · " in html and "Operations Lead · Fictional Works" in html
    assert 'class="btn p" href="/vacante?k=' in html and "Abrir la vacante</a>" in html and "class=score" in html.replace('"', "")


# ---------- the page's instructions ----------
def _capturar(via="mac", connected=False, tmp=None):
    app = types.SimpleNamespace(port=1, gmail_state=str(tmp / "gmail.json"))
    views, page = intake_ui.Views(app, None), Shown()
    page.sess["via"] = via
    views.capturar(page)
    return page.html


def test_the_phone_gets_the_mac_instruction_and_gmail_off_says_where_to_connect_it(tmp_path):
    phone, mac = _capturar("phone", tmp=tmp_path), _capturar("mac", tmp=tmp_path)
    assert "Desde tu Mac: arrastra <b>★ Mandar a Hunter</b> a tus marcadores." in phone
    assert "Abrir Hunter en mi navegador" not in phone and "javascript:" not in phone
    assert "Abrir Hunter en mi navegador" in mac and "javascript:" in mac
    assert "Conecta Gmail en <a href=/fuentes>Fuentes y conexiones</a> para mandarte vacantes por correo." in phone
    assert "Pega una vacante que encontraste tú; Hunter la califica con tus perfiles." in phone
