"""«Tu copiloto» through the real HTTP routes (approved plan: hunter-copiloto-pestana): activation once, a chat with a
stand-in `claude` that calls Hunter's lookups, the ripples in four states, the provider chosen per use in Ajustes → Claude
y gastos and never in the tab. The synthetic search of tests/test_app.py, a stand-in program, no network, no real model."""
import json
import os
import re
import time

import pytest

from tooling import agente, claude_code, interview_coach as coach, providers, second_reader as sr
from tests import claude_standin

REAL_BLOCK = claude_code.QUOTA_BLOCK
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)


@pytest.fixture
def program(tmp_path, monkeypatch):
    path = claude_standin.install(tmp_path)
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")  # the launch tests stand in for a program that can show its quota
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
        if "data-s=looking data-rest" not in page:
            return page
        time.sleep(.05)
    raise AssertionError("the copilot never finished")


def _db_rows(running, key):
    import sqlite3
    con = sqlite3.connect(running.db)
    try:
        return con.execute("SELECT 1 FROM app_decisions WHERE key=?", (key,)).fetchall()
    finally:
        con.close()


def _on(b):
    assert b.post("/copiloto/activar", {"csrf": b.csrf(), "extra_off": "1"})[0] == 303


def test_the_first_visit_names_what_is_read_who_receives_it_and_the_provider_then_turns_on_once(running, program):
    b = running.browser
    first = b.get("/copiloto")[2]
    assert "Antes de encenderlo" in first and "tus notas" in first and "sueldo mínimo" in first
    assert "correos, nombres de personas y grabaciones" in first and "Anthropic (EE. UU.), con tu suscripción de Claude" in first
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
    assert "Ver lo que recibió el modelo" in page and "Puntaje:" in page and "TEXTO DE LA VACANTE" not in page
    assert "data-s=done data-rest" in page
    (launch,) = program.launches()
    assert launch["argv"][launch["argv"].index("--model") + 1] == "sonnet" and "--tools" in launch["argv"]
    assert "La persona pregunta por las vacantes que tiene por decidir" in launch["stdin"]
    assert "¿Con cuál vacante empiezo hoy?" not in launch["stdin"] and re.search(r"Hoy: \d{4}-\d\d-\d\d", launch["stdin"])
    assert agente.used_today() == 1 and "Hoy llevas 1 de 50 preguntas" in page
    again = _ask(b, pregunta="¿Qué sigue en mis vacantes en curso?")  # the second turn carries the first in its prompt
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
    _ask(b, pregunta="¿Cómo voy?")
    program.script(exit=1)
    page = _ask(b, pregunta="¿Qué vacantes tengo por decidir?")
    assert "Claude Code no pudo contestar" in page and "Empieza por" in page and "name=pregunta" in page
    # the program was launched with the question and the first lookups: the exact text stays readable, worded as attempted, not as read
    assert "Lo que Hunter intentó entregar" in page and "PREGUNTA ACTUAL\nLa persona pregunta por las vacantes que tiene por decidir" in page and "no pudo confirmar" in page


def test_the_first_step_sends_only_hunters_sentences_and_gives_back_a_question_it_cannot_classify(running, program):
    """Policy: while free text is deferred, the model gets Hunter's own sentence for each topic, never the typed words,
    so a name nobody saved cannot leave inside a question."""
    b = running.browser
    _on(b)
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Qué opinas de Ella Rust?"})
    assert program.launches() == [] and "no envié nada" in b.get("/copiloto")[2]
    page = _ask(b, pregunta="¿Qué vacantes decido primero, Ella Rust?")
    (launch,) = program.launches()
    assert "Rust" not in launch["stdin"] and "La persona pregunta por las vacantes que tiene por decidir" in launch["stdin"]
    assert "Rust" not in page.split("Ver lo que recibió el modelo", 1)[1]


def test_the_tab_has_no_model_picker_and_names_the_provider_with_a_link_to_ajustes(running, program):
    b = running.browser
    _on(b)
    page = b.get("/copiloto")[2]
    assert "<select" not in page and "Anthropic (tu plan) · Sonnet" in page and 'href=/ajustes/claude' in page
    assert "lo recibe Anthropic (EE. UU.)" in page
    assert page.count('class="o o') == 5 and "data-s=rest" in page and "prefers-reduced-motion:reduce" in page


def test_only_the_assistant_and_the_profile_voice_offer_the_plan_and_it_is_chosen_in_ajustes(running, program):
    b = running.browser
    settings = b.get("/ajustes/claude")[2]
    options = re.findall(r'<form method=post action=/perfil/modelo>.*?</form>', settings, re.S)
    plan = [o for o in options if "claude_plan|" in o]
    assert sorted(re.search(r'name=uso value="(\w+)"', o).group(1) for o in plan) == ["asistente", "perfil"]
    assert all("en tu plan" in o for o in plan)
    assert "Clave de Anthropic (EE. UU.)" in settings and settings.count("Clave de ") == 2  # the plan has no key form
    assert b.post("/perfil/modelo", {"csrf": b.csrf(), "uso": "calificacion", "opcion": "claude_plan|opus"})[0] == 303
    assert sr.selection("calificacion")["provider"] == "anthropic"
    with pytest.raises(ValueError, match="todavía no sirve para este uso"):
        sr.set_selection("calificacion", "claude_plan", "opus")
    sr.set_selection("asistente", "claude_plan", "opus")
    agente.set_activated(True, extra_off=True, account=claude_code.status()["account"])
    assert "Anthropic (tu plan) · Opus" in b.get("/copiloto")[2]


class Model:
    """A scripted provider: one reply per call, whatever Hunter sends is kept, tokens are reported as a real one would."""

    def __init__(self, monkeypatch, *replies):
        self.replies, self.calls, self.keys = list(replies), [], []
        monkeypatch.setattr(providers, "api_key", lambda provider, keychain=None: self.keys.append(provider) or "sk-test")
        monkeypatch.setattr(providers, "call_tools", self)

    def __call__(self, history, tools, key, opener=None, *, usage=None, **kw):
        self.calls.append({"history": json.loads(json.dumps(history)), "tools": [t["name"] for t in tools], "key": key, **kw})
        usage.update({"input_tokens": 1000, "output_tokens": 200})
        reply = self.replies[min(len(self.calls), len(self.replies)) - 1]
        return {"text": reply.get("text", ""), "calls": [{"id": f"t{len(self.calls)}-{i}", "name": n, "args": a}
                                                         for i, (n, a) in enumerate(reply.get("calls", []))],
                "raw": {"turn": len(self.calls)}}


def _key_on(b, provider="anthropic", model="claude-sonnet-5-5"):
    sr.set_selection("asistente", provider, model)
    assert b.post("/copiloto/activar", {"csrf": b.csrf()})[0] == 303


def test_with_a_key_the_tab_names_who_receives_what_and_turns_on_once_for_that_company_without_launching_claude_code(running, program, monkeypatch):
    b = running.browser
    sr.set_selection("asistente", "anthropic", "claude-sonnet-5-5")
    first = b.get("/copiloto")[2]
    assert "Antes de encenderlo" in first and "con tu clave de API" in first and "Anthropic (EE. UU.)" in first
    assert "name=extra_off" not in first and "name=pregunta" not in first and "Encender Tu copiloto con Anthropic" in first
    assert "Antes de encenderlo" not in (b.post("/copiloto/activar", {"csrf": b.csrf()}) and b.get("/copiloto")[2])
    assert agente.key_consent("anthropic") and not agente.key_consent("deepseek") and not agente.activated()
    sr.set_selection("asistente", "deepseek", "deepseek-v4-pro")  # another company is another yes
    other = b.get("/copiloto")[2]
    assert "Antes de encenderlo" in other and "China" in other and "name=pregunta" not in other
    assert program.launches() == []


def test_a_question_with_a_key_runs_the_lookups_inside_hunter_reserves_the_budget_and_logs_tokens_never_text(running, program, monkeypatch):
    b = running.browser
    model = Model(monkeypatch, {"calls": [["roles_to_decide", {}], ["borrar_todo", {}]]},
                  {"text": "Empieza por vacante A. Tiene 98 de 100 puntos."})
    _key_on(b)
    page = _ask(b, sugerida="0")
    assert [c["provider"] for c in model.calls] == ["anthropic", "anthropic"] and model.keys == ["anthropic"]
    assert model.calls[0]["tools"][:2] == ["roles_to_decide", "role"] and model.calls[0]["key"] == "sk-test"
    assert model.calls[0]["model"] == "claude-sonnet-5-5" and model.calls[0]["max_tokens"] == 2000
    results = model.calls[1]["history"][-1]["results"]  # what the model got back, an unknown lookup included
    assert results[0]["error"] is False and "vacante A" in results[0]["text"]
    assert results[1] == {"id": "t1-1", "text": "Esa consulta no existe. Usa solo las consultas de la lista.", "error": True}
    assert "Empieza por <a href=" in page and "98 de 100" not in page and "Descarté 1 oración" in page
    assert "Consultó las vacantes por decidir" in page and "Ver lo que recibió el modelo" in page
    assert "La persona pregunta por las vacantes que tiene por decidir" in page and "¿Con cuál vacante empiezo hoy?" not in model.calls[0]["history"][0]["text"]
    usage = sr.daily_usage()
    assert usage["calls"] == 2 and usage["reserved_usd"] == 0 and usage["usd"] == pytest.approx(2 * (1000 * 2 + 200 * 10) / 1e6)
    log = (sr.DIR / "uso.jsonl").read_text()
    assert '"via": "asistente"' in log and '"provider": "anthropic"' in log and "vacante" not in log and "sk-test" not in log
    assert program.launches() == [] and agente.used_today() == 0
    assert "de tu presupuesto diario" in page and "Hoy llevas 0 de 50" not in page


def test_the_loop_ends_in_text_after_six_calls_with_tools_off_on_the_last(running, program, monkeypatch):
    b = running.browser
    model = Model(monkeypatch, *([{"calls": [["counts", {}]]}] * 5 + [{"text": "Con lo que consulté, vas bien."}]))
    _key_on(b)
    page = _ask(b, pregunta="¿Cómo voy con mis conteos?")
    assert len(model.calls) == agente_key_calls() == 6
    assert [c["last"] for c in model.calls] == [False] * 5 + [True]
    assert "Con lo que consulté, vas bien." in page and page.count("Consultó los conteos") == 5


def agente_key_calls():
    from tooling import agente_key
    return agente_key.MAX_CALLS


def test_a_budget_that_cannot_cover_the_worst_case_stops_the_question_before_the_key_is_read(running, program, monkeypatch):
    b = running.browser
    model = Model(monkeypatch, {"text": "Hola."})
    _key_on(b)
    sr.set_daily_budget(0.05)
    page = _ask(b, pregunta="¿Cómo voy con mis conteos?")
    assert "El presupuesto diario no alcanza" in page and model.calls == [] and model.keys == []
    assert sr.daily_usage()["reserved_usd"] == 0


def test_a_provider_failure_says_why_keeps_the_visit_and_releases_the_reservation(running, program, monkeypatch):
    b = running.browser
    Model(monkeypatch, {"text": "Vas bien."})
    _key_on(b)
    _ask(b, pregunta="¿Cómo voy con mis conteos?")

    def broken(*args, usage=None, **kw):
        raise coach.APIError("http", "x", status=429)
    monkeypatch.setattr(providers, "call_tools", broken)
    page = _ask(b, pregunta="¿Qué vacantes tengo por decidir?")
    assert "limitó las consultas" in page and "Vas bien." in page
    assert sr.daily_usage()["reserved_usd"] == 0 and '"ok": false' in (sr.DIR / "uso.jsonl").read_text()


def test_the_switch_in_ajustes_turns_off_every_company_and_a_job_started_before_it_cannot_send_again(running, program, monkeypatch):
    b = running.browser
    Model(monkeypatch, {"text": "Hola."})
    _key_on(b)
    assert "<b>Encendido.</b>" in b.get("/ajustes/claude")[2] and "clave de Anthropic" in b.get("/ajustes/claude")[2]
    started = agente.permit("anthropic")
    assert started()
    b.post("/copiloto/interruptor", {"csrf": b.csrf(), "estado": "off"})
    assert not agente.any_on() and not started()
    assert "Antes de encenderlo" in b.get("/copiloto")[2]
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy con mis conteos?"})
    assert agente.used_today() == 0 and sr.daily_usage()["calls"] == 0


def test_the_two_old_review_screens_are_gone(running):
    b = running.browser
    assert b.post("/copiloto/revisar", {"csrf": b.csrf(), "pregunta": "¿Y hoy?"})[0] == 404
    assert b.post("/copiloto/preguntar", {"csrf": b.csrf()})[0] == 404


def test_the_daily_brake_and_six_turns_stop_a_question_before_the_program_runs(running, program):
    b = running.browser
    _on(b)
    for _ in range(agente.DAILY_QUESTIONS):
        agente.count_question()
    page = b.get("/copiloto")[2]
    assert "freno diario" in page and "name=pregunta" not in page
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Qué vacantes tengo por decidir?"})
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
    off = b.get("/ajustes/claude")[2]
    assert "Ver qué lee y encender" in off and "estado=on" not in off
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy?"})
    assert len(program.launches()) == 1


def test_the_conversation_sends_a_line_it_does_not_understand_to_the_tab_already_written_when_the_plan_is_chosen(running, program):
    b = running.browser
    sr.set_selection("asistente", "claude_plan", "sonnet")
    agente.set_activated(True, extra_off=True, account=claude_code.status()["account"])
    typed = b.post("/conversacion", {"csrf": b.csrf(), "texto": "¿Qué piensas de mi semana?", "panel": "proceso"})[2]
    assert "Preguntarle a Tu copiloto" in typed and "action=/copiloto/revisar" not in typed
    assert "?q=" not in typed  # the draft never rides in an address: not in the log, not in the history
    status, headers, _ = b.post("/copiloto/borrador", {"csrf": b.csrf(), "q": "¿Qué piensas de mi semana?"})
    assert status == 303 and headers["Location"] == "/copiloto"
    page = b.get("/copiloto")[2]
    assert "name=pregunta" in page and "Qué piensas de mi semana" in page
    assert "Qué piensas de mi semana" not in b.get("/copiloto")[2]  # shown once, then gone from the session
    assert program.launches() == []


def test_without_claude_code_or_a_session_the_tab_says_what_is_missing(running, program, monkeypatch):
    b = running.browser
    _on(b)
    monkeypatch.setattr(claude_code, "executable", lambda: None)
    from tooling import agente_ui
    agente_ui.forget_status()
    page = b.get("/copiloto")[2]
    assert "No encuentro Claude Code en este Mac" in page and "name=pregunta" not in page


# ---- review round: privacy of typed text, billing, activation, brakes, proposals, ripples
def test_what_the_person_types_never_leaves_only_hunters_sentence_for_its_topic_does(running, program):
    b = running.browser
    _on(b)
    _ask(b, pregunta="Hay que escribir a ana.perez@ejemplo.mx o llamar al +52 55 1234 5678 sobre https://linkedin.com/in/ana y mis vacantes")
    (launch,) = program.launches()
    for typed in ("ana.perez", "1234 5678", "linkedin.com", "Hay que escribir"):
        assert typed not in launch["stdin"]
    assert "La persona pregunta por las vacantes que tiene por decidir" in launch["stdin"]
    page = b.get("/copiloto")[2]
    assert "ana.perez" not in page.split("Ver lo que recibió el modelo", 1)[1]


def test_a_billable_connection_in_the_environment_stops_the_send_and_says_why(running, program, monkeypatch):
    b = running.browser
    _on(b)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    from tooling import agente_ui
    agente_ui.forget_status()
    assert "ANTHROPIC_API_KEY" in b.get("/copiloto")[2]
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy?"})
    assert program.launches() == [] and agente.used_today() == 0


def test_the_first_choice_is_the_plan_with_sonnet_when_claude_code_is_installed_and_anthropic_sonnet_when_it_is_not(
        running, program, monkeypatch):
    b = running.browser
    from tooling import agente_ui
    program.script(signed_in=False)  # installed but not signed in: still the plan, and the tab guides the sign-in
    assert "Anthropic (EE. UU.), con tu suscripción" in b.get("/copiloto")[2]
    _on(b)  # no session names no account to confirm, so it stays off
    assert "Antes de encenderlo" in b.get("/copiloto")[2] and not agente.activated()
    program.script()
    agente_ui.forget_status()
    _on(b)
    assert sr.selection("asistente") == {"provider": "claude_plan", "model": "sonnet"}
    program.script(signed_in=False)
    agente_ui.forget_status()
    assert "inicia sesión" in b.get("/copiloto")[2]
    b.post("/copiloto/interruptor", {"csrf": b.csrf(), "estado": "off"})
    sr._save_state(modelos={})
    monkeypatch.setattr(claude_code, "executable", lambda: None)
    agente_ui.forget_status()
    assert "modelo Sonnet 5.5" in b.get("/copiloto")[2]
    page = b.get("/copiloto")[2]
    assert "name=extra_off" not in page and "con tu clave de API" in page  # nothing to confirm about a plan for a key
    _on(b)
    assert not agente.activated() and agente.key_consent("anthropic")


def test_a_saved_provider_choice_is_never_replaced_by_turning_the_copilot_on(running, program):
    b = running.browser
    sr.set_selection("asistente", "claude_plan", "opus")
    _on(b)
    assert sr.selection("asistente") == {"provider": "claude_plan", "model": "opus"}


def test_turning_it_on_from_ajustes_always_goes_through_the_informed_screen(running, program):
    b = running.browser
    status, headers, _ = b.post("/copiloto/interruptor", {"csrf": b.csrf(), "estado": "on"})
    assert status == 303 and headers["Location"] == "/copiloto" and not agente.activated()
    assert "Antes de encenderlo" in b.get("/copiloto")[2]


def test_a_question_that_the_session_could_not_start_is_not_charged_to_the_daily_brake(running, program):
    b = running.browser
    _on(b)
    program.script(sleep=1, answer="Hola.")
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy?"})
    # another model job of this session is running: the second question is refused before it is counted
    with running.app.lock:
        sess = next(iter(running.app.sessions.values()))
        sess["llm_job"] = {"running": True, "label": "x", "back": "/", "key": "x"}
        sess["copiloto_hilo"].running = False
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Qué vacantes tengo por decidir?"})
    for _ in range(100):
        if agente.used_today() >= 1 and len(program.launches()) >= 1:
            break
        time.sleep(.05)
    assert agente.used_today() == 1 and len(program.launches()) == 1


def test_both_proposals_reach_the_page_with_the_cards_own_buttons_and_a_working_link(running, program):
    b = running.browser
    _on(b)
    program.script(calls=[["roles_to_decide", {}], ["propose_decision_card", {"label": "vacante A"}],
                          ["propose_view", {"view": "decidir"}]], answer="Mira la vacante A.")
    page = _ask(b, pregunta="¿Qué vacantes decido primero?")
    assert "action=/disposicion" in page and 'href="/decidir"' in page and "Ir a Decidir" in page
    assert agente.used_today() == 1


def test_the_ripples_name_each_lookup_and_the_state_is_text_without_javascript(running, program):
    b = running.browser
    first = b.get("/copiloto")[2]
    assert ".mark" in first.split("<style>", 1)[1] and 'role=status aria-live=polite' in first  # the screen before turning on too
    _on(b)
    program.script(sleep=2, calls=[["roles_to_decide", {}]], answer="Listo.")
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy?"})
    page = b.get("/copiloto")[2]
    assert "data-s=looking data-rest" in page and "¿Cómo voy?" in page  # the pending question is on screen
    assert 'href=/copiloto>Ver si ya contestó' in page and "Consultando tus datos" in page
    for _ in range(200):
        if "data-s=done data-rest" in b.get("/copiloto")[2]:
            break
        time.sleep(.05)


def test_the_claude_status_is_read_outside_the_app_lock(running, program, monkeypatch):
    b = running.browser
    _on(b)
    from tooling import agente_ui
    seen = []

    def probe():
        got = []

        def take():
            with running.app.lock:
                got.append(True)
        t = __import__("threading").Thread(target=take)
        t.start(); t.join(2)
        seen.append(bool(got))
        return {"installed": True, "signed_in": True, "blocked": "", "detail": "ok", "account": "x"}
    monkeypatch.setattr(claude_code, "status", probe)
    agente_ui.forget_status()
    b.get("/copiloto")
    assert seen == [True]  # another thread could take the lock while the program was being asked


def test_an_idle_thread_of_a_session_that_never_returns_is_released():
    class Clock:
        now = 1000.0
    sessions = {"a": {"copiloto_hilo": agente.Thread(lambda: Clock.now)}, "b": {}}
    thread = sessions["a"]["copiloto_hilo"]
    Clock.now += agente.IDLE_SECONDS - 1
    agente.expire_threads(sessions)
    assert "copiloto_hilo" in sessions["a"]
    thread.running = True
    Clock.now += 2
    agente.expire_threads(sessions)
    assert "copiloto_hilo" in sessions["a"]  # a question in progress keeps its visit until it ends
    thread.running = False
    agente.expire_threads(sessions)
    assert "copiloto_hilo" not in sessions["a"]


def test_a_refusal_before_the_program_starts_keeps_the_receipt_of_the_last_real_delivery(running, program):
    b = running.browser
    _on(b)
    program.script(exit=1, calls=[["roles_to_decide", {}]])
    page = _ask(b, pregunta="¿Cómo voy?")
    assert "Lo que Hunter intentó entregar" in page and "PREGUNTA ACTUAL\nLa persona pregunta cómo va su búsqueda y qué sigue." in page
    program.script(auth={"authMethod": "apiKey"})  # the account changed after the tab last looked: refused at launch
    page = _ask(b, pregunta="¿Qué vacantes tengo por decidir?")
    # nothing of the second question was sent: the page still shows the delivery of the first, not a new one
    assert "suscripción" in page and "PREGUNTA ACTUAL\nLa persona pregunta cómo va su búsqueda y qué sigue." in page and "PREGUNTA ACTUAL\nLa persona pregunta por las vacantes que tiene por decidir" not in page
    assert len(program.launches()) == 1


def test_a_question_the_session_refuses_keeps_the_receipt_of_the_earlier_failed_attempt(running, program):
    b = running.browser
    _on(b)
    program.script(exit=1, calls=[["roles_to_decide", {}]])
    assert "Lo que Hunter intentó entregar" in _ask(b, pregunta="¿Cómo voy?")
    with running.app.lock:
        sess = next(iter(running.app.sessions.values()))
        sess["llm_job"] = {"running": True, "label": "x", "back": "/", "key": "x"}
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Qué vacantes tengo por decidir?"})
    page = b.get("/copiloto")[2]
    assert "Lo que Hunter intentó entregar" in page and "PREGUNTA ACTUAL\nLa persona pregunta cómo va su búsqueda y qué sigue." in page
    assert len(program.launches()) == 1


def test_a_failure_after_lookups_also_shows_the_refusals_the_model_was_told(running, program):
    b = running.browser
    _on(b)
    program.script(exit=1, calls=[["roles_to_decide", {}], ["role", {"label": "vacante ZZ"}]])
    page = _ask(b, pregunta="¿Y esa vacante?")
    assert "Respuestas de rechazo" in page and "No conozco esa etiqueta" in page


def test_the_proposed_decision_card_works_through_its_own_gate_to_the_recorded_decision(running, program):
    b = running.browser
    _on(b)
    program.script(calls=[["roles_to_decide", {}], ["propose_decision_card", {"label": "vacante A"}]], answer="Mira la vacante A.")
    page = _ask(b, pregunta="¿Qué vacantes decido primero?")
    form = re.search(r'<form method=post action=/disposicion>(.*?)</form>', page, re.S)[1]
    fields = dict(re.findall(r'name=(\w+) value="?([^">]*)"?', form))
    assert fields["d"] == "aplicar" and fields["k"].startswith("https://")
    status, headers, _ = b.post("/disposicion", {**fields, "csrf": b.csrf()})
    assert status == 303
    assert _db_rows(running, fields["k"])


def test_a_line_from_the_conversation_waits_in_the_session_not_in_an_address_and_shows_once(running, program):
    b = running.browser
    _on(b)
    status, headers, _ = b.post("/copiloto/borrador", {"csrf": b.csrf(), "q": "¿Qué hago hoy?"})
    assert status == 303 and "q=" not in str(headers.get("Location", ""))
    assert "¿Qué hago hoy?" in b.get("/copiloto")[2]
    assert "¿Qué hago hoy?" not in b.get("/copiloto")[2]


def test_seven_questions_stop_at_the_sixth_turn_and_the_seventh_never_launches(running, program):
    b = running.browser
    _on(b)
    for n in range(agente.MAX_TURNS):
        _ask(b, pregunta="¿Cómo voy?")
    assert len(program.launches()) == agente.MAX_TURNS
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Qué vacantes tengo por decidir?"})
    assert "seis vueltas" in b.get("/copiloto")[2] and len(program.launches()) == agente.MAX_TURNS
    assert agente.used_today() == agente.MAX_TURNS


def test_the_ripples_carry_each_lookup_by_name_for_the_page_to_play_once(running, program):
    b = running.browser
    _on(b)
    program.script(calls=[["roles_to_decide", {}], ["counts", {}]], answer="Listo.")
    page = _ask(b, pregunta="¿Cómo voy?")
    names = re.search(r'data-names="([^"]*)"', page)[1]
    assert json.loads(names.replace("&quot;", '"')) == ["las vacantes por decidir", "los conteos"]


def test_an_internal_error_in_a_lookup_never_reaches_the_model_or_the_receipt(running, program, monkeypatch):
    from tooling import agente_ui
    secret = "SUELDO-PRIVADO-91827"
    monkeypatch.setattr(agente_ui.Source, "counts", lambda self: (_ for _ in ()).throw(ValueError(f"no puedo convertir {secret}")))
    b = running.browser
    _on(b)
    program.script(exit=1, calls=[["counts", {}]])
    page = _ask(b, pregunta="¿Cómo voy?")
    assert secret not in page and "No pude leer esa consulta ahora" in page


def test_switching_it_off_while_the_account_is_confirmed_stops_the_text_before_it_is_handed_over(running, program, monkeypatch):
    b = running.browser
    _on(b)
    real = claude_code._auth

    def confirm_then_off(exe):
        auth = real(exe)
        assert b.post("/copiloto/interruptor", {"csrf": b.csrf(), "estado": "off"})[0] == 303  # the person switches it off
        return auth
    monkeypatch.setattr(claude_code, "_auth", confirm_then_off)
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy?"})
    for _ in range(100):
        if not agente.activated() and not _running(running):
            break
        time.sleep(.05)
    assert program.launches() == [] and not agente.activated()


def _running(running):
    with running.app.lock:
        return any(getattr(s.get("copiloto_hilo"), "running", False) for s in running.app.sessions.values())


def test_a_first_draft_nobody_sends_expires_by_the_cleanup_alone(running, program, monkeypatch):
    from tooling import agente_ui
    monkeypatch.setattr(agente, "IDLE_SECONDS", 0.2)
    monkeypatch.setattr(agente_ui, "REAP_SECONDS", 0.1)
    b = running.browser
    _on(b)
    assert b.post("/copiloto/borrador", {"csrf": b.csrf(), "q": "¿Qué hago hoy?"})[0] == 303
    for _ in range(100):
        with running.app.lock:
            if not any("copiloto_borrador" in s for s in running.app.sessions.values()):
                break
        time.sleep(.05)
    with running.app.lock:
        assert not any("copiloto_borrador" in s for s in running.app.sessions.values())
    assert "¿Qué hago hoy?" not in b.get("/copiloto")[2]


def test_a_role_that_left_the_search_is_no_longer_offered_for_preparation(running, program, monkeypatch):
    from tooling import agente_ui
    monkeypatch.setattr(agente_ui.Source, "current", lambda self, row: None)
    b = running.browser
    _on(b)
    program.script(exit=1, calls=[["roles_to_decide", {}], ["propose_view", {"view": "preparar", "label": "vacante A"}]])
    page = _ask(b, pregunta="¿Prepara algo?")
    assert "ya no está en tu búsqueda" in page and "/preparar?k=" not in page


@pytest.mark.skipif(not __import__("os").path.exists(__import__("tests.chrome_pipe", fromlist=["CHROME"]).CHROME), reason="needs Chrome")
def test_the_page_plays_every_lookup_once_in_order_then_the_mark_rests(running, program, tmp_path):
    """The page's own script, in headless Chrome: three lookups arrive between two refreshes."""
    from tests.chrome_pipe import Chrome
    b = running.browser
    _on(b)
    program.script(calls=[["roles_to_decide", {}], ["counts", {}], ["history", {}]], answer="Listo.")
    page = _ask(b, pregunta="¿Cómo voy?")
    html = re.sub(r"<script nonce=\"[^\"]*\">", "<script>", page)
    file = tmp_path / "done.html"
    file.write_text(html.replace('data-s=done data-rest=done', 'data-s=done data-rest=done'), encoding="utf-8")
    chrome = Chrome(tmp_path / "profile")
    try:
        tab = chrome.open(f"file://{file}")
        q = tab.eval("document.querySelector('.mark').dataset.q")
        tab.eval(f"sessionStorage.setItem('copilotQ', '{q}'); sessionStorage.setItem('copilotSeen', '1')")  # one was played already
        tab.eval("location.reload()")
        tab.wait("document.readyState === 'complete'")
        seen = []
        for _ in range(60):
            seen.append(tab.eval("document.querySelector('.ripple-note').textContent"))
            time.sleep(.1)
        order = [t for i, t in enumerate(seen) if i == 0 or t != seen[i - 1]]
        assert order[:2] == ["Consulta los conteos…", "Consulta el historial reciente…"]
        assert "Listo." in order and order[-1] == "Pregúntame lo que quieras de tu búsqueda."
    finally:
        chrome.close()


def test_every_failed_delivery_of_the_visit_stays_readable_not_only_the_last(running, program):
    b = running.browser
    _on(b)
    program.script(exit=1, calls=[["counts", {}]])
    _ask(b, pregunta="¿Cómo voy?")
    page = _ask(b, pregunta="¿Qué vacantes tengo por decidir?")
    assert page.count("Lo que Hunter intentó entregar (intento fallido)") == 2
    assert "PREGUNTA ACTUAL\nLa persona pregunta cómo va su búsqueda y qué sigue." in page and "PREGUNTA ACTUAL\nLa persona pregunta por las vacantes que tiene por decidir" in page


def test_switching_off_and_on_again_during_the_check_does_not_authorise_the_job_already_running(running, program, monkeypatch):
    b = running.browser
    _on(b)
    real = claude_code._auth

    def off_then_on(exe):
        auth = real(exe)
        assert b.post("/copiloto/interruptor", {"csrf": b.csrf(), "estado": "off"})[0] == 303
        assert b.post("/copiloto/activar", {"csrf": b.csrf(), "extra_off": "1"})[0] == 303  # back on before the job reaches the hand-over
        return auth
    monkeypatch.setattr(claude_code, "_auth", off_then_on)
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy?"})
    for _ in range(100):
        if not _running(running):
            break
        time.sleep(.05)
    assert agente.activated() and program.launches() == []


def _chrome_page(running, program, tmp_path, name, **script):
    from tests.chrome_pipe import Chrome
    b = running.browser
    _on(b)
    program.script(**script)
    page = _ask(b, pregunta="¿Cómo voy?")
    file = tmp_path / f"{name}.html"
    file.write_text(re.sub(r"<script nonce=\"[^\"]*\">", "<script>", page), encoding="utf-8")
    chrome = Chrome(tmp_path / f"profile-{name}")
    return chrome, chrome.open(f"file://{file}")


@pytest.mark.skipif(not __import__("os").path.exists(__import__("tests.chrome_pipe", fromlist=["CHROME"]).CHROME), reason="needs Chrome")
def test_an_answer_opened_with_no_progress_still_says_done_and_then_rests(running, program, tmp_path):
    chrome, tab = _chrome_page(running, program, tmp_path, "direct", calls=[["counts", {}]], answer="Listo.")
    try:
        seen = []
        for _ in range(45):
            seen.append(tab.eval("document.querySelector('.ripple-note').textContent"))
            time.sleep(.1)
        assert "Listo." in seen and seen[-1] == "Pregúntame lo que quieras de tu búsqueda."
        assert not any(t.startswith("Consulta ") for t in seen)  # a visit that did not watch it live does not replay it
    finally:
        chrome.close()


@pytest.mark.skipif(not __import__("os").path.exists(__import__("tests.chrome_pipe", fromlist=["CHROME"]).CHROME), reason="needs Chrome")
def test_typing_during_the_closing_passes_is_never_overwritten_by_the_page(running, program, tmp_path):
    chrome, tab = _chrome_page(running, program, tmp_path, "typing", calls=[["counts", {}], ["history", {}]], answer="Listo.")
    try:
        q = tab.eval("document.querySelector('.mark').dataset.q")
        tab.eval(f"sessionStorage.setItem('copilotQ', '{q}'); sessionStorage.setItem('copilotSeen', '0')")
        tab.eval("location.reload()")
        tab.wait("document.readyState === 'complete'")
        tab.eval("const f = document.querySelector('[data-copilot-field]'); f.value = 'hola'; f.dispatchEvent(new Event('input'))")
        time.sleep(3.5)  # longer than the passes and the rest timer
        assert tab.eval("document.querySelector('.ripple-note').textContent") == "Te escucho."
    finally:
        chrome.close()


def test_six_kept_deliveries_stop_a_seventh_before_it_could_push_the_first_receipt_out(running, program):
    b = running.browser
    _on(b)
    program.script(exit=1, calls=[["counts", {}]])
    for n in range(agente.MAX_TURNS):
        page = _ask(b, pregunta="¿Cómo voy?")
    assert page.count("Lo que Hunter intentó entregar (intento fallido)") == agente.MAX_TURNS
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Qué entrevistas tengo en curso?"})
    page = b.get("/copiloto")[2]
    assert "PREGUNTA ACTUAL\nLa persona pregunta cómo va su búsqueda y qué sigue." in page and "su etapa y su siguiente paso" not in page.split("Lo que Hunter intentó entregar", 1)[-1]
    assert len(program.launches()) == agente.MAX_TURNS and "seis vueltas o intentos" in page


def test_five_answers_and_one_kept_failure_stop_a_seventh_delivery(running, program):
    b = running.browser
    _on(b)
    program.script(answer="Hay datos.", calls=[["counts", {}]])
    for n in range(5):
        _ask(b, pregunta="¿Cómo voy?")
    program.script(exit=1, calls=[["counts", {}]])
    _ask(b, pregunta="¿Cómo voy?")
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Qué entrevistas tengo en curso?"})
    page = b.get("/copiloto")[2]
    assert len(program.launches()) == agente.MAX_TURNS and "seis vueltas o intentos" in page


def test_a_new_conversation_gets_its_own_ripple_progress_even_at_the_same_question_number(running, program):
    b = running.browser
    _on(b)
    first = re.search(r"data-q=(\S+)", _ask(b, pregunta="¿Cómo voy?"))[1]
    b.post("/copiloto/nueva", {"csrf": b.csrf()})
    second = re.search(r"data-q=(\S+)", _ask(b, pregunta="¿Qué vacantes tengo por decidir?"))[1]
    assert first.endswith("-1") and second.endswith("-1") and first != second


@pytest.mark.skipif(not __import__("os").path.exists(__import__("tests.chrome_pipe", fromlist=["CHROME"]).CHROME), reason="needs Chrome")
def test_after_a_failure_the_last_readings_still_play_and_the_mark_ends_at_rest(running, program, tmp_path):
    chrome, tab = _chrome_page(running, program, tmp_path, "failed", exit=1, calls=[["counts", {}], ["history", {}]])
    try:
        q = tab.eval("document.querySelector('.mark').dataset.q")
        assert tab.eval("document.querySelector('.mark').dataset.s") == "rest"
        tab.eval(f"sessionStorage.setItem('copilotQ', '{q}'); sessionStorage.setItem('copilotSeen', '0')")
        tab.eval("location.reload()")
        tab.wait("document.readyState === 'complete'")
        seen = []
        for _ in range(40):
            seen.append(tab.eval("document.querySelector('.ripple-note').textContent"))
            time.sleep(.1)
        order = [t for i, t in enumerate(seen) if i == 0 or t != seen[i - 1]]
        assert order[:2] == ["Consulta los conteos…", "Consulta el historial reciente…"] and "Listo." not in order
        assert order[-1] == "Pregúntame lo que quieras de tu búsqueda."
    finally:
        chrome.close()


@pytest.mark.skipif(not __import__("os").path.exists(__import__("tests.chrome_pipe", fromlist=["CHROME"]).CHROME), reason="needs Chrome")
def test_clearing_the_field_after_the_closing_timer_returns_to_rest_not_to_done(running, program, tmp_path):
    chrome, tab = _chrome_page(running, program, tmp_path, "clear", calls=[["counts", {}]], answer="Listo.")
    try:
        tab.eval("(() => { const f = document.querySelector('[data-copilot-field]'); f.value = 'hola'; f.dispatchEvent(new Event('input')); })()")
        time.sleep(3)  # past the timer that would have returned to rest
        tab.eval("(() => { const f = document.querySelector('[data-copilot-field]'); f.value = ''; f.dispatchEvent(new Event('input')); })()")
        assert tab.eval("document.querySelector('.ripple-note').textContent") == "Pregúntame lo que quieras de tu búsqueda."
    finally:
        chrome.close()


def test_apagar_from_ajustes_with_text_waiting_stops_every_byte_and_reactivating_resumes_nothing(running, program, monkeypatch):
    b = running.browser
    _on(b)
    monkeypatch.setattr(agente, "prompt", lambda *args: "w" * 1_000_000)  # far past the pipe, so text is left waiting
    written = [0]
    real_write = os.write

    def counted(fd, data):
        n = real_write(fd, data)
        written[0] += n
        return n
    monkeypatch.setattr(claude_code.os, "write", counted)
    program.script(read_delay=4, answer="ok")  # the program reads nothing until the switch has been used
    assert b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy?"})[0] == 303
    steady = -1
    for _ in range(100):  # the writer is pending once nothing more fits and the count stops moving
        time.sleep(.1)
        if written[0] and written[0] == steady and written[0] < 1_000_000:
            break
        steady = written[0]
    else:
        raise AssertionError("the writer never stalled")
    token = b.csrf()  # read before the clock: it is a GET of the home page, not the property measured
    start = time.monotonic()
    assert b.post("/copiloto/interruptor", {"csrf": token, "estado": "off"})[0] == 303
    answered, at_off = time.monotonic() - start, written[0]
    _on(b)  # switching on again must not authorise the attempt that was running
    for _ in range(200):
        if program.launches():
            break
        time.sleep(.1)
    time.sleep(.5)
    assert answered < 0.5 and at_off == written[0]
    assert len(program.launches()[0]["stdin"]) == at_off  # exactly what had left before Apagar, nothing after


def test_the_copilot_stays_off_and_sends_nothing_until_the_person_confirms_extra_usage_is_off(running, program):
    """Intent: block sends whose cost is uncertain: Claude Code cannot report whether the
    account has extra usage on, so only the person's confirmation unlocks a send."""
    b = running.browser
    page = b.get("/copiloto")[2]
    assert "uso adicional" in page and "name=extra_off" in page and "required" in page
    assert b.post("/copiloto/activar", {"csrf": b.csrf()})[0] == 303  # the checkbox was not ticked
    assert not agente.activated() and "Antes de encenderlo" in b.get("/copiloto")[2]
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy?"})
    assert program.launches() == []
    agente.set_activated(True)  # an activation made before this confirmation existed
    assert not agente.activated()
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy?"})
    assert program.launches() == []
    _on(b)
    assert agente.activated()
    _ask(b, pregunta="¿Cómo voy?")
    assert len(program.launches()) == 1


def test_a_confirmation_given_for_one_account_is_asked_again_and_refused_at_launch_for_another(running, program):
    """Intent: block sends whose cost is uncertain; the person's word about extra usage covers one account only."""
    from tooling import agente_ui
    b = running.browser
    agente_ui.forget_status()
    _on(b)
    assert "name=pregunta" in b.get("/copiloto")[2]
    program.script(auth={"email": "otra@example.test"})
    agente_ui.forget_status()
    page = b.get("/copiloto")[2]
    assert "Antes de encenderlo" in page and "name=extra_off" in page and "name=pregunta" not in page
    before = len(program.launches())
    b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Cómo voy?"})
    assert len(program.launches()) == before  # the form is not even offered, and a posted question sends nothing
    _on(b)
    page = b.get("/copiloto")[2]
    assert "name=pregunta" in page


def test_the_tab_shows_the_quota_block_from_the_first_visit_and_asks_for_nothing(running, program, monkeypatch):
    """Policy: show the tab and explain the block; no switch, sign-in, account probe or consent for a chat that stays blocked."""
    from tooling import agente_ui
    b = running.browser
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", REAL_BLOCK)
    monkeypatch.setattr(claude_code, "status", lambda: pytest.fail("the account must not be probed while the block stands"))
    agente_ui.forget_status()
    keyed = b.get("/copiloto")[2]  # the default selection is a key: the tab says so, names it and points to Ajustes, never invites typing
    assert "con tu clave de API" in keyed and "Anthropic" in keyed and "Encender Tu copiloto con Anthropic" in keyed
    assert "uso adicional" not in keyed and "name=pregunta" not in keyed  # the block is about the plan, not about a key
    sr.set_selection("asistente", "claude_plan", "sonnet")
    page = b.get("/copiloto")[2]
    assert "uso adicional" in page and "Sonnet" in page and "/ajustes/claude" in page
    assert "Antes de encenderlo" not in page and "name=pregunta" not in page
    assert "Pregúntame" not in page and "Ahora no puedo responder" in page  # the ripples' own line, in the HTML and the script
    assert "name=extra_off" not in page and "Encender Tu copiloto" not in page
    assert b.post("/copiloto/activar", {"csrf": b.csrf(), "extra_off": "1"})[0] == 303
    assert not agente.activated()
    status, _, _ = b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Qué vacantes decido hoy?"})
    assert status == 303 and "uso adicional" in b.get("/copiloto")[2]
    assert "Ver qué lee y encender" not in b.get("/ajustes/claude")[2]
    assert program.launches() == []


def test_a_question_with_a_possible_name_is_refused_for_rewording_before_it_counts_or_launches(running, program):
    """Policy: the person rewords it locally; nothing is counted, launched or sent."""
    b = running.browser
    _on(b)
    before = agente.used_today()
    status, _, _ = b.post("/copiloto/enviar", {"csrf": b.csrf(), "pregunta": "¿Qué le digo a Fernando?"})
    assert status == 303 and "No sé qué quieres consultar" in b.get("/copiloto")[2]
    assert program.launches() == [] and agente.used_today() == before
    assert "Empieza por" in _ask(b, pregunta="¿Con cuál vacante empiezo?")


def test_a_refused_question_reads_no_data_and_an_accepted_one_reads_it_once(running, program, monkeypatch):
    """Policy: the cheap refusals come before any source is prepared, and the check and the answer share one source."""
    from tooling import agente_ui
    b = running.browser
    _on(b)
    built = []
    real = agente_ui.Source.__init__
    monkeypatch.setattr(agente_ui.Source, "__init__", lambda self, *a: (built.append(1), real(self, *a))[1])
    _ask(b, pregunta="")
    _ask(b, pregunta="Hola, ¿me ayudas?")  # no topic: given back before any data is read
    assert built == []
    _ask(b, pregunta="¿Cómo voy?")
    assert built == [1]


def test_the_activation_does_not_say_the_typed_words_both_leave_and_stay_home(running, program):
    """Intent: the consent screen tells one story about what a question sends in the first step."""
    page = running.browser.get("/copiloto")[2]
    assert "tus palabras tampoco" in page and "solo sale cada frase" not in page


def test_the_answer_shows_the_sentence_hunter_asked_beside_the_question_the_person_typed(running, program):
    """Intent: the model answers Hunter's sentence, so the page says which one without opening the receipt."""
    b = running.browser
    _on(b)
    page = _ask(b, pregunta="¿Qué vacantes tengo de Globant por decidir?")
    asked = "Hunter preguntó: La persona pregunta por las vacantes que tiene por decidir y cuál conviene priorizar."
    assert asked in page.split("<details", 1)[0] and "Globant" not in page.split("Hunter preguntó", 1)[1]
    page = _ask(b, pregunta="¿Cómo voy?")  # the Conversación's own shortcut is a question the tab answers
    assert "Hunter preguntó: La persona pregunta cómo va su búsqueda y qué sigue." in page
