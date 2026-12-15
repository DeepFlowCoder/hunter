"""«Tu copiloto» through the real HTTP routes (approved plan: hunter-copiloto-pestana): activation once, a chat with a
stand-in `claude` that calls Hunter's lookups, the ripples in four states, the provider chosen per use in Ajustes → Claude
y gastos and never in the tab. The synthetic search of tests/test_app.py, a stand-in program, no network, no real model."""
import json
import re
import time

import pytest

from tooling import agente, claude_code, second_reader as sr
from tests import claude_standin
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)


@pytest.fixture
def program(tmp_path, monkeypatch):
    path = claude_standin.install(tmp_path)
    log = tmp_path / "launches.jsonl"
    monkeypatch.setattr(claude_code, "executable", lambda: path)
    monkeypatch.setenv("STANDIN_LOG", str(log))

    def script(**kwargs):
        monkeypatch.setenv("STANDIN_SCRIPT", json.dumps(kwargs))
    script(calls=[["roles_to_decide", {}], ["role", {"label": "vacante A"}]], answer="Empieza por vacante A.")
    return type("Program", (), {"script": staticmethod(script), "launches": staticmethod(lambda: claude_standin.read_log(log))})


def _ask(b, **form):
    status, _, _ = b.post("/copiloto/enviar", {"csrf": b.csrf(), **form})
    assert status == 303
    for _ in range(200):
        page = b.get("/copiloto")[2]
        if "<div class=ripples data-state=looking" not in page:
            return page
        time.sleep(.05)
    raise AssertionError("the copilot never finished")


def _on(b):
    assert b.post("/copiloto/activar", {"csrf": b.csrf()})[0] == 303


def test_the_first_visit_names_what_is_read_who_receives_it_and_the_provider_then_turns_on_once(running, program):
    b = running.browser
    first = b.get("/copiloto")[2]
    assert "Antes de encenderlo" in first and "tus notas" in first and "sueldo mínimo" in first
    assert "correos, nombres de personas y grabaciones" in first and "Anthropic, con tu suscripción de Claude" in first
    assert "name=pregunta" not in first  # nothing can be asked before it is turned on
    _on(b)
    assert sr.selection("asistente") == {"provider": "claude_plan", "model": "sonnet"}
    page = b.get("/copiloto")[2]
    assert "Antes de encenderlo" not in page and "name=pregunta" in page


def test_a_question_runs_the_lookups_inside_hunter_and_the_answer_arrives_whole_with_what_the_model_received(running, program):
    b = running.browser
    _on(b)
    page = _ask(b, sugerida="0")
    assert "Empieza por <a href=" in page and "Marketplace" not in page
    assert "Consultó las vacantes por decidir" in page and "Consultó una vacante" in page
    assert "Ver lo que recibió el modelo" in page and "TEXTO DE LA VACANTE" in page
    assert "<div class=ripples data-state=done" in page
    (launch,) = program.launches()
    assert launch["argv"][launch["argv"].index("--model") + 1] == "sonnet" and "--tools" in launch["argv"]
    assert "¿Con cuál vacante empiezo hoy?" in launch["stdin"] and re.search(r"Hoy: \d{4}-\d\d-\d\d", launch["stdin"])
    assert agente.used_today() == 1 and "Hoy llevas 1 de 50 preguntas" in page
    again = _ask(b, pregunta="¿Y la siguiente?")  # the second turn carries the first in its prompt
    assert "Tú contestaste: Empieza por vacante A." in program.launches()[1]["stdin"] and again.count("class=turn") == 2


def test_a_figure_the_lookups_never_returned_is_dropped_and_said(running, program):
    b = running.browser
    _on(b)
    program.script(calls=[["roles_to_decide", {}]], answer="Tiene 98 de 100 puntos. Revisa la vacante Z.")
    page = _ask(b, pregunta="¿Cómo voy?")
    assert "98 de 100" not in page and "vacante Z" not in page.lower().replace("<b>", "")
    assert "Descarté 2 oraciones" in page and "no alcanza para responder" in page


def test_a_program_that_fails_says_so_and_keeps_the_visit(running, program):
    b = running.browser
    _on(b)
    _ask(b, pregunta="Primera")
    program.script(exit=1)
    page = _ask(b, pregunta="Segunda")
    assert "Claude Code no pudo contestar" in page and "Empieza por" in page and "name=pregunta" in page


def test_the_tab_has_no_model_picker_and_names_the_provider_with_a_link_to_ajustes(running, program):
    b = running.browser
    _on(b)
    page = b.get("/copiloto")[2]
    assert "<select" not in page and "Anthropic (tu plan) · Claude Sonnet" in page and 'href=/ajustes/claude' in page
    assert "lo recibe Anthropic (EE. UU.)" in page
    assert page.count("<i></i>") == 4 and "<div class=ripples data-state=rest" in page and "prefers-reduced-motion:reduce" in page


def test_only_the_assistant_offers_the_plan_and_it_is_chosen_in_ajustes(running, program):
    b = running.browser
    settings = b.get("/ajustes/claude")[2]
    options = re.findall(r'<form method=post action=/perfil/modelo>.*?</form>', settings, re.S)
    plan = [o for o in options if "claude_plan|" in o]
    assert len(plan) == 1 and 'value=uso' not in plan[0] and "asistente" in plan[0] and "sin cobro por pregunta" in plan[0]
    assert "Clave de Anthropic (EE. UU.)" in settings and settings.count("Clave de ") == 2  # the plan has no key form
    assert b.post("/perfil/modelo", {"csrf": b.csrf(), "uso": "calificacion", "opcion": "claude_plan|opus"})[0] == 303
    assert sr.selection("calificacion")["provider"] == "anthropic"
    with pytest.raises(ValueError, match="todavía no sirve para este uso"):
        sr.set_selection("calificacion", "claude_plan", "opus")
    sr.set_selection("asistente", "claude_plan", "opus")
    agente.set_activated(True)
    assert "Anthropic (tu plan) · Claude Opus" in b.get("/copiloto")[2]


def test_with_a_key_provider_chosen_the_tab_says_the_key_loop_is_not_here_yet_and_sends_nothing(running, program):
    b = running.browser
    agente.set_activated(True)
    page = b.get("/copiloto")[2]
    assert "todavía no sirve con clave de API" in page and "name=pregunta" not in page
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "Hola"})
    assert program.launches() == []


def test_the_daily_brake_and_six_turns_stop_a_question_before_the_program_runs(running, program):
    b = running.browser
    _on(b)
    for _ in range(agente.DAILY_QUESTIONS):
        agente.count_question()
    page = b.get("/copiloto")[2]
    assert "freno diario" in page and "name=pregunta" not in page
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "Otra"})
    assert program.launches() == []


def test_a_new_conversation_forgets_the_thread_and_the_switch_in_ajustes_turns_the_copilot_off(running, program):
    b = running.browser
    _on(b)
    _ask(b, sugerida="1")
    assert "Nueva conversación" in b.get("/copiloto")[2]
    b.post("/copiloto/nueva", {"csrf": b.csrf()})
    assert "class=turn" not in b.get("/copiloto")[2]
    assert "<b>Encendido.</b>" in b.get("/ajustes/claude")[2]
    b.post("/copiloto/interruptor", {"csrf": b.csrf(), "estado": "off"})
    assert "Antes de encenderlo" in b.get("/copiloto")[2] and not agente.activated()
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "Hola"})
    assert len(program.launches()) == 1


def test_the_conversation_sends_a_line_it_does_not_understand_to_the_tab_already_written_when_the_plan_is_chosen(running, program):
    b = running.browser
    sr.set_selection("asistente", "claude_plan", "sonnet")
    agente.set_activated(True)
    typed = b.post("/conversacion", {"csrf": b.csrf(), "texto": "¿Qué piensas de mi semana?", "panel": "proceso"})[2]
    assert "Preguntarle a Tu copiloto" in typed and "action=/copiloto/revisar" not in typed
    link = re.search(r'href="(/copiloto\?q=[^"]+)"', typed).group(1)
    assert "name=pregunta" in b.get(link)[2] and "Qué piensas de mi semana" in b.get(link)[2]
    assert program.launches() == []


def test_without_claude_code_or_a_session_the_tab_says_what_is_missing(running, program, monkeypatch):
    b = running.browser
    _on(b)
    monkeypatch.setattr(claude_code, "executable", lambda: None)
    from tooling import agente_ui
    agente_ui.forget_status()
    page = b.get("/copiloto")[2]
    assert "No encuentro Claude Code en este Mac" in page and "name=pregunta" not in page
