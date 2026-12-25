"""The agent inside an opportunity card (tooling/agente_tarjeta.py, agente_tarjeta_ui.py).

Intent sources: the approved part agente-en-la-tarjeta of the Hunter plan and the Vision text on the copilot. At most
eight tool calls per request; the answer and proposals come through the nine harness tools only; the thread lives in
memory for six turns and 60 idle minutes; never emails, phone numbers or contact names (scrub as agente.scrub does);
copiloto.verify_free on every answer; nothing is saved until the person chooses it; the key is read after the
activation and after the worst case is reserved; the Claude plan answers nothing and the card says why, with
claude_code.QUOTA_BLOCK left as it is. The model here is a scripted stand-in: these tests prove what Hunter does with
any reply, not how a real model follows its instructions. Every text is synthetic; the Keychain is the stub.
"""
import json
import os
import re
import time

import pytest

from tooling import (agente_tarjeta as agent, agente_tarjeta_ui as ui, claude_code, second_reader as sr, prep)
from tests.support_providers import KEY
from tests.support_agente_tarjeta import CONTACT, Page, Reads, TODAY, ask, on, script


@pytest.fixture
def mac_zone():
    """Set this Mac's zone: a date button adds the person's own hour when it differs from the invitation's (CI runs in UTC)."""
    before = os.environ.get("TZ")

    def at(zone):
        os.environ["TZ"] = zone
        time.tzset()
    yield at
    if before is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = before
    time.tzset()


def test_nothing_is_read_or_sent_before_the_activation_and_the_key_waits_for_the_reservation(agent_world):
    sr.set_selection(agent.USE, "anthropic", "claude-haiku-5-5")
    keys, api = Reads(), script({"text": "No."})
    with pytest.raises(agent.Unavailable, match="Todavía no activas el agente con Anthropic"):
        ask(agent_world, "¿Acorto la nota?", api=api, keychain=keys)
    assert keys.held == [] and api.sent == []
    agent.activate("anthropic", "claude-haiku-5-5", TODAY)
    ask(agent_world, "¿Acorto la nota?", api=api, keychain=keys)
    assert keys.held == [True]  # the loop's worst case was already held when the key was read
    assert sr._budget_state().get("reserved") == {}  # and released at the end


def test_each_model_is_activated_once_and_switching_everything_off_forgets_them(agent_world):
    agent.activate("anthropic", "claude-haiku-5-5", TODAY)
    assert agent.activated("anthropic", "claude-haiku-5-5") and not agent.activated("anthropic", "claude-sonnet-5-5")
    assert agent.any_activated()
    agent.deactivate()
    assert not agent.activated("anthropic", "claude-haiku-5-5") and not agent.any_activated()
    with pytest.raises(ValueError):
        agent.activate("claude_plan", "sonnet", TODAY)


def test_the_claude_plan_answers_nothing_and_says_why_leaving_its_block_alone(agent_world, monkeypatch):
    sr.set_selection(agent.USE, "claude_plan", "haiku")
    api = script({"text": "No."})
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")
    with pytest.raises(agent.Unavailable, match="no puede contestar") as plain:
        ask(agent_world, "¿Acorto la nota?", api=api)
    assert "bloqueado" not in str(plain.value) and api.sent == []
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "tu plan llegó a su límite")
    with pytest.raises(agent.Unavailable, match="tu plan está bloqueado: tu plan llegó a su límite"):
        ask(agent_world, "¿Acorto la nota?", api=api)
    assert claude_code.QUOTA_BLOCK == "tu plan llegó a su límite" and api.sent == []


def test_what_leaves_has_no_email_phone_link_or_contact_name_and_the_reads_come_back_clean(agent_world):
    on()
    api = script({"calls": [("leer_vacante", {}), ("leer_cv_maestro", {}), ("leer_banco", {"tema": "liderazgo"})]},
                 {"text": "Tu historia de liderazgo con 3 analistas encaja."})
    turn, _ = ask(agent_world, "Dime qué historia sirve para liderazgo, escribe a otra@example.org", api=api)
    everything = "\n".join(text for _, text in turn["sent"]) + json.dumps(api.sent)
    for private in ("hiring@tailspin.example", "81 1234 5678", CONTACT, "marta@example.org", "555-0100-77",
                    "otra@example.org", "Marta Ruiz"):
        assert private not in everything, private
    assert "[email]" in everything and "[phone]" in everything and "una persona" in everything
    assert "Analista de datos en Fabrikam" in everything and "Lideré a 3 analistas" in everything  # real text, not facts
    assert turn["tools"] == ["leer_vacante", "leer_cv_maestro", "leer_banco"]
    assert turn["paragraphs"] == ["Tu historia de liderazgo con 3 analistas encaja."]


def test_a_sentence_with_a_figure_that_was_not_sent_is_dropped_from_the_answer(agent_world):
    on()
    api = script({"calls": [("leer_vacante", {}), ("leer_cv_maestro", {})]},
                 {"text": "Redujiste el reporte en un 30%. Ganaste 450 premios. Tienes 5 años de experiencia."})
    turn, _ = ask(agent_world, "¿Qué logro destaco?", api=api)
    assert turn["paragraphs"] == ["Redujiste el reporte en un 30%."] and turn["dropped"] == 2


# Intent: the card agent reads the posting before it answers from the person's CV or bank (live runs on the
# historia-liderazgo case said which story fits this vacancy from the bank alone).
def test_the_cv_and_the_bank_give_their_text_only_after_the_posting_was_read(agent_world):
    on()
    api = script({"calls": [("leer_banco", {"tema": "liderazgo"}), ("leer_cv_maestro", {})]},
                 {"calls": [("leer_banco", {"tema": "liderazgo"}), ("leer_vacante", {})]}, {"text": "Listo."})
    turn, _ = ask(agent_world, "¿Qué historia mía sirve para liderazgo en esta vacante?", api=api)
    refused, answered = api.sent[1]["history"][-1]["results"], api.sent[2]["history"][-1]["results"]
    assert [r["error"] for r in refused] == [True, True] and all("leer_vacante" in r["text"] for r in refused)
    assert "Lideré a 3 analistas" not in json.dumps(api.sent[1]) and "Fabrikam" not in json.dumps(api.sent[1])
    assert [r["id"] for r in answered] == ["t2-0", "t2-1"] and [r["error"] for r in answered] == [False, False]
    assert "Lideré a 3 analistas" in answered[0]["text"] and "Tailspin Toys busca" in answered[1]["text"]
    assert turn["tools"] == ["leer_vacante", "leer_banco"]

    api = script({"calls": [("leer_cv_maestro", {})]}, {"text": "Listo."})
    turn, _ = ask({**agent_world, "jd_path": None}, "Revisa mi CV", api=api)
    assert turn["tools"] == ["leer_cv_maestro"] and "Fabrikam" in api.sent[1]["history"][-1]["results"][0]["text"]


# Intent: the «Consultó» line under an answer lists only the texts the agent received, never a read that failed; a
# posting read that failed because its saved file is gone still lets the CV be read.
def test_consulted_names_only_the_reads_whose_text_came_back(agent_world, tmp_path):
    on()
    page, row = Page(), {**agent_world, "jd_path": str(tmp_path / "borrada.md")}
    thread = agent.thread_for(page.sess, row["key"])
    api = script({"calls": [("leer_vacante", {}), ("leer_banco", {"temas": "liderazgo"})]},
                 {"calls": [("leer_cv_maestro", {})]}, {"text": "Fuiste analista de datos en Fabrikam."})
    agent.ask(row, "¿Qué de mi experiencia sirve para esta vacante?", thread, TODAY, api=api, keychain=Reads())
    failed, cv = api.sent[1]["history"][-1]["results"], api.sent[2]["history"][-1]["results"]
    assert failed[0] == {"id": "t1-0", "text": "Esta vacante no tiene descripción guardada.", "error": True}
    assert failed[1]["error"] and failed[1]["text"].startswith("Los argumentos no son los de la herramienta")
    assert not cv[0]["error"] and "Analista de datos en Fabrikam" in cv[0]["text"]
    assert "Consultó: Tu CV maestro</p>" in ui.box_html(page, row, "curso")


# Intent: a bank read for one theme answers that theme's stories even when the role's saved posting file is gone
# (it refused «No pude leer tu banco de historias», though a theme pick never compares stories with the posting).
def test_a_theme_bank_read_answers_its_stories_when_the_posting_file_is_gone(agent_world, tmp_path):
    on()
    gone = {**agent_world, "jd_path": str(tmp_path / "vacante-borrada.md")}
    api = script({"calls": [("leer_vacante", {}), ("leer_banco", {"tema": "liderazgo"})]}, {"text": "Listo."})
    ask(gone, "¿Qué historia mía sirve para liderazgo?", api=api)
    posting, stories = api.sent[1]["history"][-1]["results"]
    assert posting["error"] and posting["text"] == "Esta vacante no tiene descripción guardada."
    assert not stories["error"] and "Historia: El tablero de liderazgo" in stories["text"]
    assert "Lideré a 3 analistas." in stories["text"]


# Intent: with the role's saved posting file gone, a bank read without a theme names the missing posting, not the bank
# (it said «No pude leer tu banco de historias»), and the theme pick it points to answers; a bank that cannot be read
# still says so.
def test_a_bank_read_without_a_theme_names_the_missing_posting_file(agent_world, tmp_path, monkeypatch):
    on()
    gone = {**agent_world, "jd_path": str(tmp_path / "vacante-borrada.md")}
    api = script({"calls": [("leer_vacante", {}), ("leer_banco", {})]},
                 {"calls": [("leer_banco", {"tema": "liderazgo"})]}, {"text": "Listo."})
    ask(gone, "¿Qué historia mía encaja con esta vacante?", api=api)
    stories = api.sent[1]["history"][-1]["results"][1]
    assert stories["error"] and stories["text"].startswith("Esta vacante no tiene descripción guardada, así que")
    assert "banco" not in stories["text"] and "vuelve a pedir esta lectura con tema" in stories["text"]
    themed = api.sent[2]["history"][-1]["results"][0]
    assert not themed["error"] and "Historia: El tablero de liderazgo" in themed["text"]

    def unreadable():
        raise OSError("banco")
    monkeypatch.setattr(agent.bank, "library", unreadable)
    api = script({"calls": [("leer_vacante", {}), ("leer_banco", {})]}, {"text": "Listo."})
    ask(agent_world, "¿Qué historia mía encaja con esta vacante?", api=api)
    posting, stories = api.sent[1]["history"][-1]["results"]
    assert not posting["error"] and stories == {"id": "t1-1", "text": "No pude leer tu banco de historias.", "error": True}


def test_at_most_eight_tool_calls_run_per_request_and_the_rest_are_refused(agent_world):
    on()
    calls = [("leer_vacante", {})] * 6 + [("leer_cv_maestro", {})] * 4
    api = script({"calls": calls}, {"text": "Listo."})
    turn, _ = ask(agent_world, "Léelo todo", api=api)
    assert len(turn["tools"]) == agent.MAX_TOOL_CALLS == 8
    refused = [r for r in api.sent[1]["history"][-1]["results"] if r["error"]]
    assert len(refused) == 2 and "Ya usaste las 8" in refused[0]["text"]


def test_only_the_nine_harness_tools_exist_and_a_made_up_one_is_refused(agent_world):
    assert agent.NAMES == ("leer_vacante", "leer_cv_maestro", "leer_banco", "proponer_cv", "proponer_nota",
                           "proponer_respuestas", "proponer_paquete", "proponer_fecha", "proponer_pantalla")
    on()
    api = script({"calls": [("enviar_correo", {"para": "x"}), ("leer_vacante", {"extra": "x"})]}, {"text": "No pude."})
    turn, _ = ask(agent_world, "Envía mi CV", api=api)
    results = api.sent[1]["history"][-1]["results"]
    assert [r["error"] for r in results] == [True, True] and "no existe" in results[0]["text"]
    assert not turn["proposals"]


def test_proposals_are_buttons_to_the_screens_that_own_each_step_and_save_nothing(agent_world, monkeypatch, tmp_path, mac_zone):
    mac_zone("Europe/Madrid")
    on()
    monkeypatch.setattr(agent.caso, "open_questions_left", lambda row: [{"pid": "p1"}])
    api = script({"calls": [
        ("proponer_cv", {}), ("proponer_nota", {}), ("proponer_respuestas", {}),
        ("proponer_fecha", {"ronda": "Technical", "fecha": "2026-12-28", "hora": "10:30", "zona": "Europe/Madrid"})]},
        {"text": "Te dejé los pasos."})
    before = sorted(str(p) for p in tmp_path.rglob("*") if p.is_file())
    turn, _ = ask(agent_world, "Prepara todo para la ronda técnica del 28 de diciembre a las 10:30", api=api)
    assert [(p["kind"], p.get("href")) for p in turn["proposals"]] == [
        ("cv", "/cv"), ("nota", "/borrador"), ("respuestas", "/borrador"), ("fecha", None)]
    assert turn["proposals"][3] == {"kind": "fecha", "label": "Guardar lun 28 dic, 10:30 Madrid",
                                    "ronda": "Technical", "fecha": "2026-12-28", "hora": "10:30", "zona": "Europe/Madrid"}
    after = sorted(str(p) for p in tmp_path.rglob("*") if p.is_file())
    assert [p for p in after if p not in before and "uso.jsonl" not in p and "estado.json" not in p
            and ".lock" not in p and "cupo" not in p] == []
    assert prep.agenda(agent_world) == {}  # the date is only saved by the person's click on /preparar/agenda


def test_a_date_that_is_invalid_or_already_passed_and_a_step_already_drafted_are_refused(agent_world, monkeypatch):
    on()
    monkeypatch.setattr(agent.cv_gen, "drafts", lambda row: [{"id": "d1"}])
    api = script({"calls": [
        ("proponer_fecha", {"ronda": "Technical", "fecha": "2026-12-01", "hora": "10:30", "zona": "Europe/Madrid"}),
        ("proponer_fecha", {"ronda": "Technical", "fecha": "2026-13-40", "hora": "10:30", "zona": "Europe/Madrid"}),
        ("proponer_fecha", {"ronda": "Technical", "fecha": "2026-12-28", "hora": "10:30", "zona": "Mars/Base"}),
        ("proponer_pantalla", {"pantalla": "ajustes"}),
        ("proponer_respuestas", {}), ("proponer_cv", {})]}, {"text": "Nada que proponer."})
    turn, _ = ask(agent_world, "Agenda la entrevista", api=api)
    results = api.sent[1]["history"][-1]["results"]
    assert [r["error"] for r in results] == [True, True, True, True, True, False]
    assert "ya pasó" in results[0]["text"] and "ya tiene un CV" in results[5]["text"]
    assert turn["proposals"] == []


def test_a_proposed_date_needs_its_day_hour_and_minute_in_what_was_sent(agent_world, mac_zone):
    """Intent: a date saved with one click may only carry numbers the person or a read sent."""
    mac_zone("Europe/Madrid")
    on()
    fecha = lambda day, hour: ("proponer_fecha", {"ronda": "Technical", "fecha": f"2026-12-{day}", "hora": hour, "zona": "Europe/Madrid"})
    api = script({"calls": [fecha("28", "10:30"), fecha("29", "15:00"), fecha("27", "10:00")]}, {"text": "Dime la fecha."})
    turn, _ = ask(agent_world, "Agenda la técnica el lunes a las 10:30 o el 29 a las 3 pm", api=api)
    results = api.sent[1]["history"][-1]["results"]
    assert [r["error"] for r in results] == [True, False, True]
    assert "El día (28)" in results[0]["text"] and "pregúntale" in results[0]["text"]
    assert "El día (27)" in results[2]["text"]
    assert [p["label"] for p in turn["proposals"]] == ["Guardar mar 29 dic, 15:00 Madrid"]


def test_a_date_button_names_the_day_and_the_invitation_s_city_as_preparar_does(agent_world, mac_zone, monkeypatch, tmp_path):
    """Intent: the button reads like Preparar's heading, never an ISO date or a zone's code; the form still carries
    the round, date, hour and zone that /preparar/agenda saves."""
    mac_zone("America/Mexico_City")
    (tmp_path / "rol").mkdir()
    monkeypatch.setattr(prep.documents, "role_root", lambda row: tmp_path / "rol")  # the role's application folder
    on()
    api = script({"calls": [
        ("proponer_fecha", {"ronda": "Technical", "fecha": "2026-12-28", "hora": "10:30", "zona": "Europe/Madrid"}),
        ("proponer_fecha", {"ronda": "Onsite", "fecha": "2026-12-29", "hora": "09:00", "zona": "America/Mexico_City"})]},
        {"text": "Guarda la que confirmen."})
    page = Page()
    turn = agent.ask(agent_world, "La técnica el 28 a las 10:30 en Madrid; la final el 29 a las 9 en Ciudad de México",
                     agent.thread_for(page.sess, agent_world["key"]), TODAY, api=api, keychain=Reads())
    assert [p["label"] for p in turn["proposals"]] == [
        "Guardar lun 28 dic, 10:30 Madrid (03:30 tu hora)",  # a Mac in Mexico City: the person's own hour too
        "Guardar mar 29 dic, 09:00 Ciudad de México"]  # the Mac's own clock: no second hour
    buttons = re.findall(r'<form method=post action=/preparar/agenda>.*?<button class=t>(.*?)</button>', ui.box_html(page, agent_world, "curso"))
    assert [b.replace("\u00a0", " ") for b in buttons] == [p["label"] for p in turn["proposals"]]
    assert buttons[0].endswith("Madrid (03:30\u00a0tu\u00a0hora)")  # never «hora)» alone on a phone
    for p in turn["proposals"]:
        prep.set_agenda(agent_world, p["ronda"], p["fecha"], p["hora"], p["zona"])  # what /preparar/agenda does on the click
        assert "Guardar " + prep.when(prep.agenda(agent_world)[p["ronda"]]) == p["label"]


def test_a_whole_hour_needs_no_minutes_and_today_s_date_does_not_count_as_sent(agent_world):
    on()
    day = "2026-12-" + TODAY[-2:]
    api = script({"calls": [("proponer_fecha", {"ronda": "Technical", "fecha": "2026-12-30", "hora": "10:00", "zona": "Europe/Madrid"}),
                            ("proponer_fecha", {"ronda": "Technical", "fecha": day, "hora": "10:00", "zona": "Europe/Madrid"})]},
                 {"text": "Listo."})
    turn, _ = ask(agent_world, "La técnica es el día 30 a las 10", api=api)
    results = api.sent[1]["history"][-1]["results"]
    assert [r["error"] for r in results] == [False, True]
    assert f"El día ({int(TODAY[-2:])})" in results[1]["text"]  # HOY holds today's day, and it is not a source
    assert [p["fecha"] for p in turn["proposals"]] == ["2026-12-30"]


def test_a_compact_date_or_hour_is_traced_by_its_parsed_values_and_offered_in_canonical_form(agent_world):
    on()
    api = script({"calls": [("proponer_fecha", {"ronda": "Technical", "fecha": "20261228", "hora": "1030", "zona": "Europe/Madrid"}),
                            ("proponer_fecha", {"ronda": "Technical", "fecha": "20261230", "hora": "1015", "zona": "Europe/Madrid"})]},
                 {"text": "Listo."})
    turn, _ = ask(agent_world, "La técnica es el 28 a las 10:30; la otra, el 30 a las 10", api=api)
    results = api.sent[1]["history"][-1]["results"]
    assert [r["error"] for r in results] == [False, True] and "Los minutos (15)" in results[1]["text"]
    assert [(p["fecha"], p["hora"]) for p in turn["proposals"]] == [("2026-12-28", "10:30")]


def test_the_thread_keeps_six_turns_in_memory_and_forgets_after_sixty_idle_minutes(agent_world, tmp_path):
    on()
    now = [1000.0]
    thread = agent.Thread(clock=lambda: now[0])
    api = script(*[{"text": f"Respuesta {n}."} for n in range(1, 10)])
    for n in range(1, 9):
        agent.ask(agent_world, f"Petición número {n}", thread, TODAY, api=api, keychain=Reads())
    assert [t["person"] for t in thread.turns] == [f"Petición número {n}" for n in range(3, 9)]
    last = api.sent[-1]["history"][0]["text"]  # the 8th request carries the six turns before it
    assert "Petición número 7" in last and "Petición número 2" in last and "Petición número 1" not in last
    assert not any("Petición número" in p.read_text(errors="ignore") for p in tmp_path.rglob("*") if p.is_file())
    now[0] += 59 * 60
    assert not thread.fresh() and len(thread.turns) == 6
    now[0] += 2 * 60
    assert thread.fresh() and thread.turns == []


def test_a_failure_adds_no_turn_releases_the_budget_and_an_empty_or_long_request_sends_nothing(agent_world):
    on()
    thread, api = agent.Thread(), script({"text": "x"})
    for bad, match in (("   ", "Escribe qué quieres"), ("x" * (agent.MAX_REQUEST + 1), "acórtala")):
        with pytest.raises(agent.Unavailable, match=match):
            agent.ask(agent_world, bad, thread, TODAY, api=api, keychain=Reads())
    assert api.sent == [] and thread.turns == []

    def broken(*a, **k):
        raise agent.coach.APIError("rate", "Anthropic dijo que esperes.", company="Anthropic", service="Claude")
    with pytest.raises(agent.Unavailable, match="No pude consultar Claude"):
        agent.ask(agent_world, "Hola", thread, TODAY, api=broken, keychain=Reads())
    assert thread.turns == [] and sr._budget_state().get("reserved") == {}
    assert [json.loads(l)["ok"] for l in (sr.DIR / "uso.jsonl").read_text().splitlines()] == [False]


def test_every_call_logs_its_tokens_as_asistente_and_spend_counts_toward_the_budget(agent_world):
    on()
    api = script({"calls": [("leer_vacante", {})]}, {"text": "Ya la leí."})
    ask(agent_world, "Resume la vacante", api=api)
    lines = [json.loads(l) for l in (sr.DIR / "uso.jsonl").read_text().splitlines()]
    assert [(l["via"], l["provider"], l["input_tokens"], l["output_tokens"]) for l in lines] == [
        ("asistente", "anthropic", 2000, 300)] * 2
    assert "asistente" in sr.BUDGET_VIAS


def test_the_box_asks_for_the_activation_then_shows_the_form_the_answer_and_what_the_model_received(agent_world):
    page = Page()
    sr.set_selection(agent.USE, "anthropic", "claude-haiku-5-5")
    box = ui.box_html(page, agent_world, "curso")
    assert "Revisar y activar el agente" in box and "<textarea" not in box
    on()
    assert "<textarea" in ui.box_html(page, agent_world, "curso")
    thread = agent.thread_for(page.sess, agent_world["key"])
    api = script({"calls": [("leer_vacante", {}), ("leer_cv_maestro", {}), ("proponer_cv", {})]}, {"text": "Mira tu CV."})
    agent.ask(agent_world, "Revisa mi CV", thread, TODAY, api=api, keychain=Reads())
    box = ui.box_html(page, agent_world, "curso")
    assert "<p>Mira tu CV.</p>" in box and "Escribir el CV completo" in box
    assert "Ver lo que recibió Anthropic" in box and "Analista de datos en Fabrikam" in box
    assert "marta@example.org" not in box and "Borrar esta conversación" in box


def test_the_box_says_why_the_claude_plan_cannot_answer_instead_of_offering_a_form(agent_world):
    page = Page()
    sr.set_selection(agent.USE, "claude_plan", "haiku")
    box = ui.box_html(page, agent_world, "despues")
    assert "no puede contestar" in box and "<textarea" not in box and "/agente/activar" not in box


def test_a_request_that_fails_keeps_what_was_typed_and_leaves_the_return_path_to_the_lane(agent_world, monkeypatch):
    on()
    page = Page()
    views = ui.Views(type("App", (), {"lock": agent.contextlib.nullcontext(), "targets_path": None})())
    monkeypatch.setattr(ui.core, "find_row", lambda key, targets: agent_world)
    monkeypatch.setattr(ui.core, "_today", lambda: TODAY)

    def fail(*a, **k):
        raise agent.coach.APIError("rate", "Anthropic dijo que esperes.", company="Anthropic", service="Claude")
    monkeypatch.setattr(agent.providers, "call_tools", fail)
    monkeypatch.setattr(agent.providers, "api_key", lambda provider, keychain=None: KEY)
    views.pedir(page, {"k": agent_world["key"], "carril": "todas", "texto": "Acorta mi nota"})
    thread = agent.thread_for(page.sess, agent_world["key"])
    assert page.redirected.startswith("/decidir?caso=") and page.redirected.endswith("#agente")
    assert thread.typed == "Acorta mi nota" and "No pude consultar Claude" in thread.failure and thread.turns == []
    assert "Acorta mi nota</textarea>" in ui.box_html(page, agent_world, "todas")
    views.pedir(page, {"k": agent_world["key"], "carril": "https://evil.example", "texto": "x"})
    assert page.redirected.startswith("/?carril=curso&k=")  # a lane the form carries is never trusted as a path
    views.pedir(page, {"k": agent_world["key"], "carril": "curso", "accion": "olvidar"})
    assert thread.turns == [] and thread.failure == "" and thread.typed == ""
