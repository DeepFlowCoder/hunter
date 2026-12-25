"""Hunter's memory of the profile and the conversation that fills it (tooling/memoria.py, memoria_ui.py).

Intent sources: the request that the survey be a conversation with Hunter, who keeps the memory of the
profile, and the plan's local part: eight topics one question at a time, every answer written to the private
file before any reply (so nothing typed is lost), notes only on «Sí, anótalo» with the person's exact words, numbers
read by code, Hunter's own lines never stored, «Pasar a mis perfiles» into the Borrador, and «Lo que Hunter sabe de ti».
Every message and number here is synthetic; no model, network or Keychain is involved.
"""
import json
import os
import stat

import pytest

from tooling import memoria, survey

TODAY = "2026-12-15"


@pytest.fixture(autouse=True)
def private_memory(tmp_path, monkeypatch):
    monkeypatch.setattr(survey, "PATH", str(tmp_path / "private" / "encuesta.json"))
    monkeypatch.setattr(memoria, "PATH", str(tmp_path / "private" / "memoria" / "perfil.json"))


def say(topic, text, step=None):
    """The person says `text` and confirms it, as the screen does in two taps."""
    step = step or memoria.steps(topic)[0]
    mid = memoria.add_message(topic, step, text, TODAY)
    memoria.confirm(memoria.load(), topic, mid)


@pytest.mark.parametrize("words,yearly,currency", [
    ("45 mil al mes", 540000, "MXN"),
    ("540,000 al año", 540000, "MXN"),
    ("80 mil dólares anuales", 80000, "USD"),
    ("6.5 mil USD al mes", 78000, "USD"),
    ("sin mínimo", 0, "MXN"),
])
def test_salary_is_read_into_a_yearly_amount_with_its_currency(words, yearly, currency):
    assert memoria.parse_salary(words) == {"yearly": yearly, "currency": currency}


@pytest.mark.parametrize("words", ["45 mil", "entre 40 y 50 mil al mes", "mucho", "al mes", "999 millones al mes",
                                   "45 mil al mes o 500 mil al año"])
def test_a_salary_without_one_amount_and_one_period_is_refused_with_the_rule(words):
    with pytest.raises(memoria.Rule, match="al mes o al año"):
        memoria.parse_salary(words)


@pytest.mark.parametrize("words,value", [("40", 40), ("un 40%", 40), ("5", 5), ("95", 95), ("12,5", 12.5)])
def test_novelty_is_read_between_5_and_95(words, value):
    assert memoria.parse_new(words) == {"new": value}


@pytest.mark.parametrize("words", ["120", "4", "100%", "casi nada", "30 o 40"])
def test_novelty_out_of_range_or_missing_is_refused_with_the_rule(words):
    with pytest.raises(memoria.Rule, match="entre 5 y 95"):
        memoria.parse_new(words)


def test_a_message_is_on_disk_before_it_is_confirmed_and_the_note_quotes_it_exactly():
    mid = memoria.add_message("do", "text", "  Quiero analizar datos\npara decidir mejor  ", TODAY)
    saved = json.load(open(memoria.PATH, encoding="utf-8"))
    assert saved["topics"]["do"]["messages"][0]["text"] == "Quiero analizar datos\npara decidir mejor"
    assert saved["topics"]["do"]["notes"] == []
    memoria.confirm(memoria.load(), "do", mid)
    note = memoria.load()["topics"]["do"]["notes"][0]
    assert (note["text"], note["quote"], note["at"]) == ("Quiero analizar datos\npara decidir mejor",) * 2 + (TODAY,)


def test_the_file_is_private_and_holds_none_of_hunters_own_lines():
    say("do", "Analizar datos")
    assert stat.S_IMODE(os.stat(memoria.PATH).st_mode) == 0o600
    text = open(memoria.PATH, encoding="utf-8").read()
    assert not any(q in text for q in memoria.QUESTIONS.values())


def test_a_refused_number_keeps_the_message_and_makes_no_note():
    mid = memoria.add_message("learn", "new", "120", TODAY)
    with pytest.raises(memoria.Rule):
        memoria.confirm(memoria.load(), "learn", mid)
    mem = memoria.load()
    assert [m["text"] for m in mem["topics"]["learn"]["messages"]] == ["120"] and mem["topics"]["learn"]["notes"] == []


def test_hunter_resumes_at_the_first_pending_topic_and_learn_asks_how_new_after_its_text():
    assert memoria.current(memoria.load()) == ("do", "text")
    say("do", "Analizar datos")
    assert memoria.current(memoria.load()) == ("avoid", "text")
    say("avoid", "Ventas en frío")
    say("strengths", "SQL y Python")
    say("learn", "Aprendizaje automático")
    assert memoria.current(memoria.load()) == ("learn", "new")
    assert memoria.current(memoria.load(), skipped=("learn",)) == ("level", "text")
    say("learn", "40", "new")
    assert memoria.current(memoria.load()) == ("level", "text")


def test_a_skipped_topic_stays_pending_for_the_next_visit():
    say("do", "Analizar datos")
    assert memoria.current(memoria.load(), skipped=("avoid",)) == ("strengths", "text")
    assert "avoid" in memoria.pending(memoria.load())  # nothing about the skip is stored
    assert "avoid" not in open(memoria.PATH, encoding="utf-8").read().replace('"avoid": {', "")


def test_the_old_survey_comes_in_once_and_not_again_after_an_erase_of_a_note():
    survey.save_answers(survey.clean({"q_do": "análisis de datos", "q_salary": "480000", "q_currency": "USD",
                                      "q_new": "40", "q_mode": "hibrido", "q_places": "CDMX"}))
    mem, now = memoria.open_memory(TODAY)
    assert now and mem["imported"] == {"at": TODAY, "notes": 4}
    assert memoria.open_memory(TODAY)[1] is False
    memoria.erase_note(memoria.load(), memoria.load()["topics"]["do"]["notes"][0]["id"])
    mem, now = memoria.open_memory(TODAY)
    assert not now and mem["topics"]["do"]["notes"] == []
    assert memoria.answers(mem)["salary"] == 480000 and memoria.answers(mem)["currency"] == "USD"


def test_confirmed_notes_make_the_answers_the_borrador_reads():
    say("do", "Analizar datos para decidir mejor\nMejorar procesos")
    say("level", "senior, lead")
    say("learn", "Producto")
    say("learn", "40", "new")
    say("salary", "45 mil dólares al mes")
    say("places", "Híbrido en CDMX, remoto desde México")
    a = memoria.answers(memoria.load())
    assert a["do"] == "Analizar datos para decidir mejor\nMejorar procesos"
    assert a["level"] == "senior\nlead" and a["learn"] == "Producto"
    assert (a["new"], a["salary"], a["currency"], a["mode"]) == (40, 540000, "USD", "")
    assert a["places"] == "CDMX\nMéxico"


@pytest.mark.parametrize("topic,words,items", [
    ("places", "Híbrido en CDMX o remoto desde México", "CDMX\nMéxico"),
    ("places", "Ciudad de México y Monterrey", "Ciudad de México\nMonterrey"),
    ("places", "híbrido o remoto", ""),
    ("level", "Senior, analista de operaciones o analista de datos", "Senior\nanalista de operaciones\nanalista de datos"),
    ("level", "Senior/Lead", "Senior\nLead"),
    ("level", "Analista de compras y abastecimiento", "Analista de compras y abastecimiento"),
])
def test_level_and_places_become_one_item_per_line_from_the_persons_own_words(topic, words, items):
    # The profile's place and level lists are matched item by item against a posting, so a sentence never is one.
    say(topic, words)
    assert memoria.answers(memoria.load())[topic] == items


def test_with_no_notes_there_are_no_answers_to_pass_on():
    assert memoria.answers(memoria.load()) is None


def test_a_single_way_of_working_is_read_by_code():
    say("places", "Remoto, desde Monterrey")
    assert memoria.answers(memoria.load())["mode"] == "remoto"


def test_erasing_a_note_removes_the_words_it_came_from_and_erase_all_removes_the_survey_too():
    say("do", "Analizar datos")
    survey.save_answers(survey.clean({"q_do": "algo"}))
    note = memoria.load()["topics"]["do"]["notes"][0]
    memoria.erase_note(memoria.load(), note["id"])
    assert memoria.load()["topics"]["do"] == {"messages": [], "notes": []}
    say("avoid", "Guardias")
    memoria.erase_all()
    assert not os.path.exists(memoria.PATH) and not os.path.exists(survey.PATH)


# The conversation as the person meets it, through the real app.
def _post(b, form):
    return b.post("/perfil/encuesta", {"csrf": b.csrf("/perfil"), **form})


def _topic_of(page):
    return page.split("Hunter</p>")[1][:400]


def test_the_conversation_asks_one_question_and_notes_only_after_yes(running):
    b = running.browser
    page = b.get("/perfil/encuesta")[2]
    assert "¿Qué quieres hacer en tu próximo trabajo?" in page and "0 de 8 temas" in page
    assert _post(b, {"accion": "responder", "tema": "do", "paso": "text", "texto": "Analizar datos"})[0] == 303
    assert memoria.load()["topics"]["do"]["notes"] == []  # said and written, not yet a note
    page = b.get("/perfil/encuesta")[2]
    assert "Lo anoto tal cual" in page and "Analizar datos" in page and "Sí, anótalo" in page
    mid = memoria.load()["topics"]["do"]["messages"][0]["id"]
    _post(b, {"accion": "anotar", "tema": "do", "mensaje": mid})
    page = b.get("/perfil/encuesta")[2]
    assert "1 de 8 temas" in page and "¿Qué quieres evitar?" in page


def test_corregir_shows_the_words_again_and_a_new_answer_replaces_the_proposal(running):
    b = running.browser
    _post(b, {"accion": "responder", "tema": "do", "paso": "text", "texto": "Analizar datoz"})
    form = b.get("/perfil/encuesta?corregir=1")[2]
    assert ">Analizar datoz</textarea>" in form
    _post(b, {"accion": "responder", "tema": "do", "paso": "text", "texto": "Analizar datos"})
    page = b.get("/perfil/encuesta")[2]
    assert "Analizar datos" in page and "Analizar datoz" not in page
    assert [m["text"] for m in memoria.load()["topics"]["do"]["messages"]] == ["Analizar datoz", "Analizar datos"]


def test_a_refused_number_says_the_rule_keeps_the_text_in_the_field_and_says_nothing_was_lost(running):
    for topic in ("do", "avoid", "strengths", "learn"):
        say(topic, "algo")
    b = running.browser
    _post(b, {"accion": "responder", "tema": "learn", "paso": "new", "texto": "120"})
    page = b.get("/perfil/encuesta")[2]
    assert "entre 5 y 95" in page and "No perdí nada" in page
    assert ">120</textarea>" in page and "Sí, anótalo" not in page
    assert memoria.load()["topics"]["learn"]["messages"][-1]["text"] == "120"


def test_a_salary_is_proposed_as_a_yearly_amount_before_it_is_noted(running):
    b = running.browser
    for topic in ("do", "avoid", "strengths", "learn", "level"):
        say(topic, "algo")
    say("learn", "40", "new")
    _post(b, {"accion": "responder", "tema": "salary", "paso": "salary", "texto": "45 mil al mes"})
    page = b.get("/perfil/encuesta")[2]
    assert "Lo leo como 540,000 MXN al año." in page


def test_skipping_moves_on_and_the_skipped_topic_comes_back_in_a_new_session(running):
    b = running.browser
    _post(b, {"accion": "saltar", "tema": "do"})
    page = b.get("/perfil/encuesta")[2]
    assert "¿Qué quieres evitar?" in page and "Pendiente" not in page
    assert "Faltan 8: " in _panel(page)
    assert memoria.current(memoria.load()) == ("do", "text")


def test_pasar_a_mis_perfiles_opens_the_borrador_filled_from_the_notes(running):
    b = running.browser
    say("do", "Análisis de datos para decisiones")
    say("salary", "45 mil al mes")
    status, hdrs, _ = _post(b, {"accion": "pasar"})
    assert (status, hdrs["Location"]) == (303, "/perfil/borrador")
    assert survey.load()["salary"] == 540000
    page = b.get("/perfil/borrador")[2]
    assert "Análisis de datos para decisiones" in page and "540,000" in page


def test_pasar_without_notes_stays_and_says_so(running):
    status, hdrs, _ = _post(running.browser, {"accion": "pasar"})
    assert (status, hdrs["Location"]) == (303, "/perfil/encuesta") and survey.load() == {}


def test_the_old_survey_is_mentioned_at_the_start(running):
    survey.save_answers(survey.clean({"q_do": "análisis de datos", "q_avoid": "guardias"}))
    page = running.browser.get("/perfil/encuesta")[2]
    assert "Traje 2 notas de tu encuesta anterior" in page and "2 de 8 temas" in page


def test_lo_que_hunter_sabe_de_ti_reads_corrects_and_erases(running):
    b = running.browser
    say("do", "Analizar datoz")
    say("avoid", "Guardias")
    page = b.get("/perfil/memoria")[2]
    assert "Analizar datoz" in page and "Guardias" in page
    note = memoria.load()["topics"]["do"]["notes"][0]["id"]

    def post(form):
        return b.post("/perfil/memoria", {"csrf": b.csrf("/perfil"), **form})
    post({"accion": "corregir", "nota": note, "texto": "Analizar datos"})
    fixed = memoria.load()["topics"]["do"]["notes"][0]
    assert (fixed["text"], fixed["quote"]) == ("Analizar datos", "Analizar datos")
    post({"accion": "borrar", "nota": note})
    assert memoria.load()["topics"]["do"] == {"messages": [], "notes": []}
    post({"accion": "borrar_todo"})  # without the box ticked nothing is erased
    assert os.path.exists(memoria.PATH)
    post({"accion": "borrar_todo", "confirmo": "si"})
    assert not os.path.exists(memoria.PATH)


def test_lo_que_busco_links_to_the_conversation_and_to_what_hunter_knows(running):
    page = running.browser.get("/perfil")[2]
    assert "href=/perfil/encuesta>Hablar con Hunter" in page and "href=/perfil/memoria>Lo que Hunter sabe de ti" in page


# Screen of the profile conversation: bar, panel line and memory rows (third UX wave, profile and memory part).
def _panel(page):
    return page.split("<aside class=recuerda", 1)[1].split("</aside>", 1)[0]


def test_the_bar_has_a_short_link_to_what_hunter_knows_not_a_button_that_wraps_on_the_phone(running):
    page = running.browser.get("/perfil/encuesta")[2]
    bar = page.split("<header class=fbar>", 1)[1].split("</header>", 1)[0]
    assert '<a href="/perfil">‹ Lo que busco</a>' in bar
    assert '<a class=knows href=/perfil/memoria>Lo que sabe de ti</a>' in bar and "btn" not in bar


def test_the_panel_names_the_missing_topics_in_one_line_instead_of_a_row_each(running):
    say("do", "Analizar datos")
    say("avoid", "Guardias")
    panel = _panel(running.browser.get("/perfil/encuesta")[2])
    assert "Analizar datos" in panel and "Guardias" in panel and "Pendiente" not in panel
    assert panel.count("Faltan 6: En qué eres fuerte, Lo que quieres aprender, Nivel y títulos, "
                       "Sueldo mínimo, Modalidad y lugares, Cómo presentarte.") == 1
    assert "<li class=todo>" not in panel


def test_the_panel_has_no_missing_line_once_every_topic_has_a_note(running):
    for topic in memoria.TOPICS:
        say(topic, "45 mil al mes" if topic == "salary" else "Algo")
    assert "Faltan" not in _panel(running.browser.get("/perfil/encuesta")[2])


def test_what_hunter_knows_has_one_compact_row_per_note_and_a_notice_with_the_missing_topics_on_top(running):
    say("do", "Analizar datos")
    say("avoid", "Guardias")
    page = running.browser.get("/perfil/memoria")[2]
    main = page.split("<main", 1)[1]
    notice = main.split("<h2>Notas</h2>")[0]
    assert "Faltan 6 temas: En qué eres fuerte, Lo que quieres aprender" in notice and "Seguir la conversación" in notice
    assert main.count("<li class=nota>") == 2 and "<section class=box>" not in main
    row = main.split("<li class=nota>")[1].split("</li>")[0]
    for part in ("Lo que quieres hacer", "Analizar datos", "Corregir", "Borrar"):
        assert part in row
    assert main.count('<a class="btn t" href=/perfil/encuesta>Seguir la conversación</a>') == 1


def test_what_hunter_knows_has_no_notice_when_every_topic_is_covered(running):
    for topic in memoria.TOPICS:
        say(topic, "45 mil al mes" if topic == "salary" else "Algo")
    assert "Faltan" not in running.browser.get("/perfil/memoria")[2]
