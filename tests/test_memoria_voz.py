"""Hunter's voice as the person meets it on /perfil/encuesta (tooling/voz_ui.py through the real app).

Intent sources: Hunter keeps the profile's memory whatever provider answers; one activation per provider and model
names the company, model, data and cost before any key is read; notes save only on «Sí, anótalo»; every Hunter line has
«Ver lo que recibió <empresa>» with the exact text; at most one follow-up per topic; switching provider keeps the memory and
says so; no key, no price, failure or cap: Hunter goes on with the fixed question and says why, losing nothing.
Transports are stand-ins and the Keychain is the suite's stub; every message is synthetic.
"""
import html
import json
import re

import pytest

from tooling import interview_coach as coach, memoria, providers, second_reader as sr, survey, voz
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_providers import KEY

SAID = "Quiero analizar datos para decidir mejor y mejorar procesos."
NOTE = {"text": "Analizar datos para decidir mejor", "source": "analizar datos para decidir mejor"}


@pytest.fixture(autouse=True)
def private(tmp_path, monkeypatch):
    monkeypatch.setattr(survey, "PATH", str(tmp_path / "private" / "encuesta.json"))
    monkeypatch.setattr(memoria, "PATH", str(tmp_path / "private" / "memoria" / "perfil.json"))
    monkeypatch.setattr(voz.documents, "CV_ROOT", tmp_path / "cv")


def reply(**over):
    return {"reflexion": ["Quieres decidir con datos."], "seguimiento": "¿Qué procesos te gustaría mejorar?",
            "notas": [NOTE], **over}


@pytest.fixture
def models(monkeypatch):
    """Stand-ins for both transports; each records what it received and answers with `models.next`."""
    box = type("Box", (), {"calls": [], "next": None, "fail": None})()

    def make(provider):
        def call(text, key, *args, **kw):
            box.calls.append((provider, text, key))
            if box.fail:
                raise box.fail
            kw["usage"].update({"input_tokens": 3000, "output_tokens": 400})
            return json.dumps(box.next or reply())
        return call
    monkeypatch.setattr(coach, "call_api", make("anthropic"))
    monkeypatch.setattr(providers, "_call_deepseek", make("deepseek"))
    return box


def _post(b, form):
    return b.post("/perfil/encuesta", {"csrf": b.csrf("/perfil"), **form})


def say(b, text=SAID, topic="do", step="text"):
    _post(b, {"accion": "responder", "tema": topic, "paso": step, "texto": text})
    return b.get("/perfil/encuesta")[2]


def go(b, provider="anthropic", model="claude-haiku-5-5", keys=True):
    """Pick the model for the use, store its key and activate it, as the person does."""
    sr.set_selection("perfil", provider, model)
    if keys:
        providers.save_key(provider, KEY)
    _post(b, {"accion": "activar", "proveedor": provider, "modelo": model, "confirmo": "si"})


def test_before_activation_the_page_names_company_model_data_and_cost_and_nothing_is_sent(running, models):
    b = running.browser
    page = b.get("/perfil/encuesta")[2]
    assert "Que Hunter te conteste con IA" in page and "Anthropic (EE. UU.)" in page and "Haiku 5.5" in page
    assert "lo que escribes en la conversación" in page and "nunca tu correo ni tu teléfono" in page
    assert "una conversación entera (20 respuestas)" in page and "40 respuestas al día" in page
    page = say(b)
    assert "Lo anoto tal cual" in page and "Ver lo que recibió" not in page
    assert models.calls == [] and memoria.load()["topics"]["do"]["messages"][0]["text"] == SAID


def test_activation_needs_the_confirmation_and_the_exact_selection(running, models):
    b = running.browser
    providers.save_key("anthropic", KEY)
    _post(b, {"accion": "activar", "proveedor": "anthropic", "modelo": "claude-haiku-5-5"})
    assert not voz.activated("anthropic", "claude-haiku-5-5")
    _post(b, {"accion": "activar", "proveedor": "deepseek", "modelo": "deepseek-flash", "confirmo": "si"})
    assert not voz.activated("deepseek", "deepseek-flash") and not voz.activated("anthropic", "claude-haiku-5-5")


def test_an_answer_shows_hunters_lines_with_the_exact_text_received_and_a_proposal_that_saves_nothing_yet(running, models):
    b = running.browser
    go(b)
    page = say(b)
    assert "Quieres decidir con datos." in page and "¿Qué procesos te gustaría mejorar?" in page
    assert "Ver lo que recibió Anthropic" in page and html.escape(models.calls[0][1]) in page
    assert page.count("Ver lo que recibió Anthropic") == 2  # the reflection and the follow-up each carry it
    assert "Sí, anótalo" in page and "Tus palabras: «analizar datos para decidir mejor»" in page
    assert memoria.load()["topics"]["do"]["notes"] == []
    _post(b, {"accion": "anotar_ia", "tema": "do", "n0": "si"})
    note = memoria.load()["topics"]["do"]["notes"][0]
    assert note["text"] == NOTE["text"] and note["quote"] == "analizar datos para decidir mejor" and note["from"]
    assert "1 de 8 temas" in b.get("/perfil/encuesta")[2]


def test_focus_lands_on_hunters_first_line_of_the_turn_even_with_a_follow_up(running, models):
    b = running.browser
    go(b)
    page = say(b)
    assert page.count("autofocus") == 1
    assert "<div class=hunter-line tabindex=-1 autofocus><p>Quieres decidir con datos." in page
    assert page.index("autofocus") < page.index("¿Qué procesos te gustaría mejorar?") and page.index("autofocus") < page.index("Sí, anótalo")


def test_a_note_the_model_made_up_never_appears_and_the_page_says_how_many_were_dropped(running, models):
    b = running.browser
    go(b)
    models.next = reply(notas=[NOTE, {"text": "Dirigir cohetes", "source": "dirigir cohetes"}],
                        reflexion=["Cobrarás 90000."])
    page = say(b)
    assert "Dirigir cohetes" not in page and "Cobrarás" not in page and "Descarté 2 cosas" in page


def test_hunter_asks_at_most_one_follow_up_per_topic(running, models):
    b = running.browser
    go(b)
    assert "¿Qué procesos te gustaría mejorar?" in say(b)
    second = say(b, "Procesos de operación, sobre todo logística.")
    shown = re.sub(r"<pre.*?</pre>", "", second, flags=re.S)  # what Hunter received is not what he says
    assert "¿Qué procesos te gustaría mejorar?" not in shown and "Quieres decidir con datos." in shown


def test_numbers_are_read_by_code_and_the_model_is_not_called_for_them(running, models):
    b = running.browser
    go(b)
    for topic in ("do", "avoid", "strengths", "learn"):
        memoria.add_message(topic, "text", "algo", "2026-12-15")
        memoria.confirm(memoria.load(), topic, memoria.load()["topics"][topic]["messages"][0]["id"])
    page = say(b, "120", topic="learn", step="new")
    assert "entre 5 y 95" in page and models.calls == []


def test_switching_provider_keeps_the_memory_asks_a_new_activation_and_says_so(running, models):
    b = running.browser
    go(b)
    say(b)
    _post(b, {"accion": "anotar_ia", "tema": "do", "n0": "si"})
    sr.set_selection("perfil", "deepseek", "deepseek-flash")
    page = b.get("/perfil/encuesta")[2]
    assert "DeepSeek (Hangzhou, China)" in page and "Activar a Hunter con DeepSeek" in page
    go(b, "deepseek", "deepseek-flash")
    page = say(b, "Guardias nocturnas.", topic="avoid")
    assert models.calls[-1][0] == "deepseek" and "Lo que quieres hacer: " + NOTE["text"] in models.calls[-1][1]
    assert "Cambiaste a DeepSeek" not in page  # the answer was given by the new model: the notice is for the first visit after the switch
    assert "Ver lo que recibió DeepSeek" in page
    assert memoria.load()["topics"]["do"]["notes"][0]["text"] == NOTE["text"]


def test_the_page_says_when_the_model_changed_since_the_last_answer(running, models):
    b = running.browser
    go(b)
    say(b)
    sr.set_selection("perfil", "anthropic", "claude-sonnet-5-5")
    voz.activate("anthropic", "claude-sonnet-5-5", "2026-12-15")
    page = b.get("/perfil/encuesta")[2]
    assert "Cambiaste a Anthropic · Sonnet 5.5 (antes Haiku 5.5)" in page and "Mi memoria sigue igual" in page


def test_without_a_key_hunter_says_so_keeps_the_words_and_notes_them_as_written(running, models):
    b = running.browser
    go(b, keys=False)
    page = say(b)
    assert "Falta tu clave de Anthropic" in page and "no perdiste nada" in page
    assert models.calls == [] and "Sí, anótalo" in page
    mid = memoria.load()["topics"]["do"]["messages"][0]["id"]
    _post(b, {"accion": "anotar", "tema": "do", "mensaje": mid})
    assert memoria.load()["topics"]["do"]["notes"][0]["text"] == SAID


def test_a_failed_call_says_why_and_loses_nothing(running, models):
    b = running.browser
    go(b)
    models.fail = coach.APIError("network", "x")
    page = say(b)
    assert "No pude conectar con Claude" in page and "No se guardó nada" not in page and "no perdiste nada" in page
    assert memoria.load()["topics"]["do"]["messages"][0]["text"] == SAID


def test_a_code_error_in_the_transport_leaves_its_trace_and_hunter_goes_on_with_the_fixed_question(running, models):
    b = running.browser
    go(b, "deepseek", "deepseek-flash")
    models.fail = TypeError("_call_deepseek() missing 1 required keyword-only argument: 'reasoning'")
    page = say(b)
    assert ("No pude consultar DeepSeek. Hunter falló antes de recibir la respuesta; la falla quedó anotada en su "
            "registro. (internal)") in page
    assert "no se pudo usar" not in page and "No se guardó nada" not in page and "no perdiste nada" in page
    assert "Sí, anótalo" in page and memoria.load()["topics"]["do"]["messages"][0]["text"] == SAID
    log = (running.tmp_path / "search-errors.log").read_text(encoding="utf-8")
    assert "[model call perfil]" in log and "missing 1 required keyword-only argument: 'reasoning'" in log


def test_after_forty_answers_today_hunter_goes_on_with_the_fixed_question_and_the_running_cost_shows(running, models):
    b = running.browser
    go(b)
    for _ in range(voz.DAILY_CAP):
        sr._log_usage({"input_tokens": 3000, "output_tokens": 400}, "claude-haiku-5-5", True, via="perfil")
    page = say(b)
    assert "tope diario" in page and models.calls == []
    assert "Hoy 40 de 40 respuestas" in page and "US$0.0" in page


def test_a_forged_proposal_saves_nothing(running, models):
    b = running.browser
    go(b)
    say(b)
    _post(b, {"accion": "anotar_ia", "tema": "avoid", "n0": "si"})
    _post(b, {"accion": "anotar_ia", "tema": "do", "n7": "si"})
    assert memoria.load()["topics"]["do"]["notes"] == [] and memoria.load()["topics"]["avoid"]["notes"] == []
    with pytest.raises(ValueError):
        memoria.confirm_proposed(memoria.load(), "do", "Dirigir cohetes", "dirigir cohetes")


def test_without_ia_drops_every_activation_from_the_conversation_and_ajustes_keeps_the_memory_and_stops_sending(running, models):
    b = running.browser
    go(b)
    say(b)
    _post(b, {"accion": "anotar_ia", "tema": "do", "n0": "si"})
    assert "Apagar la voz de Hunter" in b.get("/ajustes/claude")[2]
    assert "Sin IA: que Hunter pregunte sin enviar nada" in b.get("/perfil/encuesta")[2]
    _post(b, {"accion": "desactivar"})
    assert not voz.activated("anthropic", "claude-haiku-5-5")
    assert "Apagar la voz de Hunter" not in b.get("/ajustes/claude")[2]
    sent = len(models.calls)
    page = say(b, "Guardias nocturnas.", topic="avoid")
    assert len(models.calls) == sent and "Que Hunter te conteste con IA" in page
    assert memoria.load()["topics"]["do"]["notes"][0]["text"] == NOTE["text"]


def test_ajustes_can_switch_the_voice_off_too(running, models):
    b = running.browser
    go(b)
    b.post("/perfil/modelo", {"csrf": b.csrf("/ajustes/claude"), "uso": "perfil", "apagar_voz": "1"})
    assert not voz.activated("anthropic", "claude-haiku-5-5")


def test_words_the_person_erases_or_corrects_are_not_sent_with_the_next_answer(running, models):
    b = running.browser
    go(b)
    say(b, "Odio las guardias nocturnas.", topic="avoid")
    mid = memoria.load()["topics"]["avoid"]["messages"][0]["id"]
    b.post("/perfil/memoria", {"csrf": b.csrf("/perfil"), "accion": "borrar_mensaje", "tema": "avoid", "mensaje": mid})
    say(b)
    assert "guardias nocturnas" not in models.calls[-1][1]


def test_the_disclosure_shows_even_when_every_sentence_of_the_reply_was_dropped(running, models):
    b = running.browser
    go(b)
    models.next = reply(reflexion=["Cobrarás 90000."], seguimiento="", notas=[])
    page = say(b)
    assert "Cobrarás" not in page and "Ver lo que recibió Anthropic" in page and "Descarté 1 cosa" in page


def test_the_screen_keeps_one_filled_button_when_notes_are_proposed(running, models):
    b = running.browser
    go(b)
    page = say(b)
    assert "Sí, anótalo" in page and page.count('class="btn p"') == 1
