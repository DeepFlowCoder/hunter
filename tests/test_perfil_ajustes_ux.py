"""Perfil y Ajustes (approved UX plan, part 4): a readable profile, the profile conversation as text and bubbles, the
memory as a list, Claude y gastos as a table of consent with one daily cap, Fuentes' rows and the phone guide, and
Laboratorio folded into Comparar.

Every page here is the real app's HTML over synthetic data; no model, network or Keychain is involved.
"""
import re

import pytest
import yaml

from tooling import fit_ui, memoria, negociacion_ai, second_reader, survey, triage
from tests.support_recordings import raw_upload
from tests.support_role_fit import profile

TODAY = "2026-12-01"


@pytest.fixture(autouse=True)
def private_memory(tmp_path, monkeypatch):
    monkeypatch.setattr(survey, "PATH", str(tmp_path / "private" / "encuesta.json"))
    monkeypatch.setattr(memoria, "PATH", str(tmp_path / "private" / "memoria" / "perfil.json"))


def _say(topic, text, step=None):
    step = step or memoria.steps(topic)[0]
    mid = memoria.add_message(topic, step, text, TODAY)
    memoria.confirm(memoria.load(), topic, mid)


def _talk(b, form):
    return b.post("/perfil/encuesta", {"csrf": b.csrf("/perfil"), **form})


def _main(page):
    return page[page.index("<main"):page.index("</main>")]


# ---- aju05: Lo que busco as a readable card ----

def test_the_profile_card_reads_in_the_persons_words_and_leads_the_page(running):
    (running.profiles / "test.yaml").write_text(yaml.safe_dump(profile(do=["* Analizar datos", "Mejorar procesos"])), encoding="utf-8")
    page = _main(running.browser.get("/perfil")[2])
    labels = re.findall(r"<div class=prof-row[^>]*><div class=prof-h><h3>([^<]+)</h3>", page)
    assert labels == ["Puestos", "Lo que quieres hacer", "Tus fortalezas", "Lo que quieres evitar", "Lo que quieres aprender",
                      "Dónde", "Sueldo mínimo"]
    assert page.index('class="box resumen"') < page.index("Crea tu perfil de valor con IA") < page.index("Afinar la calificación")
    assert "<span class=chip>principal</span>" in page  # a «*» item shows as a chip, not as a star
    assert page.index("＋ Agregar perfil") < page.index('class="box resumen"')
    assert page.count("Editar</summary>") == len(labels)


def test_each_editar_form_saves_only_its_part_and_keeps_the_rest_of_the_profile(running):
    b = running.browser
    path = running.profiles / "test.yaml"
    path.write_text(yaml.safe_dump(profile()), encoding="utf-8")
    before = triage.load_profile(str(path))
    page = b.get("/perfil")[2]
    # Puestos' form: every field it does not show travels hidden, so saving a title edit changes nothing else.
    form = re.search(r"<form method=post action=/perfil>((?:(?!</form>).)*?<textarea name=titles.*?)</form>", page, re.S).group(1)
    sent = dict(re.findall(r'<input type=hidden name=(\w+) value="([^"]*)"', form))
    assert {"hard_floor", "band_min", "skills", "fit_do"} - set(sent) == {"fit_do"}  # the lists have their own form
    sent = {k: v.replace("&#x27;", "'") for k, v in sent.items()}
    b.post("/perfil", {"csrf": b.csrf("/perfil"), "p": "test.yaml", **sent, "titles": "analista de datos: 25"})
    saved = triage.load_profile(str(path))
    assert saved["aim"]["title_points"] == {"analista de datos": 25}
    assert {k: saved[k] for k in ("comp", "skills", "fit", "geography")} == {k: before[k] for k in ("comp", "skills", "fit", "geography")}


def test_a_list_row_saves_that_list_and_keeps_the_weights(running):
    b = running.browser
    path = running.profiles / "test.yaml"
    path.write_text(yaml.safe_dump(profile(weights={"role": 5, "strengths": 4, "learning": 3}, ideal_new=40)), encoding="utf-8")
    before = triage.load_profile(str(path))["fit"]
    page = b.get("/perfil")[2]
    form = re.search(r"<form method=post action=/perfil/encaje/listas>((?:(?!</form>).)*?<textarea name=fit_avoid.*?)</form>", page, re.S).group(1)
    sent = {k: v for k, v in re.findall(r'<input type=hidden name=(\w+) value="([^"]*)"', form)}
    sent = {k: v.replace("&#x27;", "'") for k, v in sent.items()}
    assert "fit_avoid" not in sent and "fit_w_role" in sent
    b.post("/perfil/encaje/listas", {"csrf": b.csrf("/perfil"), "p": "test.yaml", **sent, "fit_avoid": "Guardias nocturnas"})
    fit = triage.load_profile(str(path))["fit"]
    assert fit["avoid"] == ["Guardias nocturnas"] and fit["weights"] == before["weights"] and fit["do"] == before["do"]


def test_weights_and_the_ideal_point_live_under_afinar_and_the_ai_path_has_one_entrance(running):
    (running.profiles / "test.yaml").write_text(yaml.safe_dump(profile()), encoding="utf-8")
    page = _main(running.browser.get("/perfil")[2])
    fine = page.index("<summary>Afinar la calificación</summary>")
    assert page.index('<input name=fit_w_role') > fine and page.index("Punto ideal de novedad") > fine
    assert page.count("Hablar con Hunter") == 1
    assert "Lo que ya domino" not in page and "Lo que quiero hacer" not in page  # one vocabulary


# ---- aju06: the profile conversation ----

def test_hunters_lines_are_plain_text_and_the_persons_answer_is_a_right_hand_bubble(running):
    b = running.browser
    page = b.get("/perfil/encuesta")[2]
    assert "class=say-hunter" not in page and "class=who" not in page and "<p class=hunter-line" not in page
    assert "<div class=hunter-line tabindex=-1 autofocus><p>¿Qué quieres hacer en tu próximo trabajo?" in page
    assert "Paso 1 de 3 · Habla con Hunter" in page and "<b>Hunter</b>" not in page
    _talk(b, {"accion": "responder", "tema": "do", "paso": "text", "texto": "Analizar datos"})
    page = b.get("/perfil/encuesta")[2]
    assert "<p class=said>Analizar datos</p>" in page
    assert page.index("<p class=said>") < page.index("Sí, anótalo")


def test_focus_lands_on_hunters_newest_line_after_each_answer(running):
    b = running.browser
    page = b.get("/perfil/encuesta")[2]
    assert page.count("autofocus") == 1 and "<div class=hunter-line tabindex=-1 autofocus><p>¿Qué quieres hacer" in page
    _talk(b, {"accion": "responder", "tema": "do", "paso": "text", "texto": "Analizar datos"})
    page = b.get("/perfil/encuesta")[2]
    assert page.count("autofocus") == 1
    assert "<div class=hunter-line tabindex=-1 autofocus><p>Lo anoto tal cual." in page


def test_the_composer_sits_under_the_last_line_with_a_quiet_skip_in_its_row(running):
    page = running.browser.get("/perfil/encuesta")[2]
    composer = page[page.index("<form method=post action=/perfil/encuesta class=composer"):]
    row = composer[composer.index("<div class=row>"):composer.index("</form>")]
    assert 'form=saltar class="btn quiet">Saltar por ahora' in row and "Enviar" in row
    assert page.index("¿Qué quieres hacer") < page.index("class=composer")


def test_the_novelty_question_offers_three_answers_that_code_reads_as_20_50_80(running):
    b = running.browser
    for topic in ("do", "avoid", "strengths"):
        _say(topic, "algo")
    _say("learn", "Aprender mucho")
    page = b.get("/perfil/encuesta")[2]
    for words in ("Casi todo conocido", "Mitad y mitad", "Mucho nuevo"):
        assert words in page
    assert page.index("Mucho nuevo") < page.index("Otro número")  # the typed number waits underneath
    for key, percent in (("conocido", 20), ("mitad", 50), ("nuevo", 80)):
        _talk(b, {"accion": "opcion_nuevo", "tema": "learn", "opcion": key})
        assert memoria.load()["topics"]["learn"]["messages"][-1]["text"] == str(percent)
        assert memoria.evaluate("learn", "new", str(percent)) == {"new": percent}
        assert f"Lo leo como {percent} % nuevo." in b.get("/perfil/encuesta")[2]
    before = len(memoria.load()["topics"]["learn"]["messages"])
    _talk(b, {"accion": "opcion_nuevo", "tema": "learn", "opcion": "otro"})  # nothing the code does not know is saved
    assert len(memoria.load()["topics"]["learn"]["messages"]) == before


def test_what_hunter_remembers_lists_each_line_and_turns_the_star_into_a_chip(running):
    _say("do", "* Analizar datos de operación\nMejorar procesos")
    page = running.browser.get("/perfil/encuesta")[2]
    panel = page[page.index("<aside"):page.index("</aside>")]
    assert "<li>Analizar datos de operación <span class=chip>principal</span></li>" in panel and "<li>Mejorar procesos</li>" in panel
    assert "*" not in panel


# ---- aju10: the memory page ----

def test_the_memory_is_a_list_by_topic_with_dates_and_edit_and_delete_in_place(running):
    b = running.browser
    _say("do", "Analizar datos")
    _say("avoid", "Guardias")
    mid = memoria.add_message("do", "text", "Sin anotar todavía", TODAY)
    page = b.get("/perfil/memoria")[2]
    assert (page.index("<b class=nota-tema>Lo que quieres hacer</b>") < page.index("Analizar datos")
            < page.index("<b class=nota-tema>Lo que quieres evitar</b>"))
    assert "1 dic 2026" in page
    assert "<details class=corregir><summary>Corregir</summary>" in page
    assert "<details class=borrar><summary>Borrar</summary><span>¿Borrar esta nota" in page and "Sí, borrar" in page
    assert "Dicho y sin anotar" in page and "Sin anotar todavía" in page and f"value={mid}" in page.replace('"', "")
    assert "<summary>Borrar todo</summary>" in page


# ---- aju09: consent table and the one daily cap ----

def test_claude_y_gastos_reads_as_a_table_of_consent(running):
    page = running.browser.get("/ajustes/claude")[2]
    models = page.split("Modelos de IA</h3>")[1].split("Claves de Anthropic")[0]
    rows = models.split("<div class=mrow>")[1:]
    assert len(rows) == 10
    for row in rows:
        assert "<div class=mstate>" in row and "<p class=consent><b>" in row and "recibe:" in row  # who receives and what they read
    assert "<span class=\"chip is-ok\">Encendido</span>" in rows[0] and rows[0].count("Apagar la evaluación") == 1
    assert page.count("Apagar la evaluación") == 1  # one «Apagar» on the page: in the row, not also in the folded card
    off = [r for r in rows if "Conversación de perfil" in r][0]
    assert "<span class=chip>Apagado</span>" in off and 'href="/perfil/encuesta">Encender' in off  # links to its own activation
    assert "Solo si lo pides" in [r for r in rows if "Borradores" in r][0]
    line = lambda name: re.search(r"<p class=consent>(.*?)</p>", [r for r in rows if name in r][0])[1]  # noqa: E731
    assert "<b>Anthropic (EE. UU.)</b> recibe: la descripción de la vacante y tu banco completo (historias, preguntas y casos) y, si los agregaste, " \
           "los consejos que pegaste y el texto de la página de la empresa, sin tu nombre completo ni tus datos de contacto (van como " \
           "[phone], [email]…); nunca tu CV" in line("Preparar entrevistas")
    assert "si lo pides desde una vacante, su descripción" in line("CV completo")


def test_turning_the_evaluation_off_stays_one_click_and_on_leads_to_its_screen(running):
    b = running.browser
    on = b.get("/ajustes/claude")[2]
    assert 'action=/perfil/segundo-lector' in on and "Apagar la evaluación" in on and "Encender la evaluación" not in on
    b.post("/perfil/segundo-lector", {"csrf": b.csrf("/perfil"), "estado": "off"})
    page = b.get("/ajustes/claude")[2]
    assert 'href="/ajustes/claude?evaluacion=1">Encender' in page
    opened = b.get("/ajustes/claude?evaluacion=1")[2]
    assert "<details class=box open><summary>Evaluación de vacantes" in opened and "Encender la evaluación" in opened and "Apagar la evaluación" not in opened


def test_the_counteroffer_row_shows_its_real_state_and_says_where_it_is_switched_on(running):
    b = running.browser
    row = lambda: [r for r in b.get("/ajustes/claude")[2].split("<div class=mrow>")[1:] if "Redactar la contraoferta" in r][0]  # noqa: E731
    off = row()
    assert "<span class=chip>Apagado</span>" in off and "Solo si lo pides" not in off
    assert "Encender</a>" not in off and "Se enciende desde la página Oferta de una vacante." in off
    assert "Apagar la redacción de la contraoferta" not in off
    negociacion_ai.activate("anthropic", "claude-sonnet-5-5", "2026-01-01")
    on = row()
    assert "<span class=\"chip is-ok\">Encendido</span>" in on and "Solo si lo pides" not in on
    assert "Apagar la redacción de la contraoferta" in on and "Se enciende desde" not in on


def test_the_daily_cap_is_one_control_in_dollars_and_read_only_elsewhere(running):
    b = running.browser
    page = b.get("/ajustes/claude")[2]
    assert page.count("<input id=usd") == 1 and page.count("action=/perfil/presupuesto") == 2  # four steps + «Otro»
    for step in ("US$0.50", "US$1.00", "US$2.00", "US$5.00"):
        assert f">{step}</button>" in page
    assert "Tope diario: US$1.00</b>" in page
    assert b.post("/perfil/presupuesto", {"csrf": b.csrf("/perfil"), "usd": "2"})[0] == 303
    assert second_reader.shown_usage()["limit_usd"] == 2.0
    profile_page = b.get("/perfil")[2]
    assert "Tope diario: US$2.00 · <a href=/ajustes/claude#tope>Cambiar en Claude y gastos</a>" in profile_page
    assert "name=usd" not in profile_page


# ---- aju11: Fuentes and the phone guide ----

def test_fuentes_leads_with_the_search_then_the_companies_then_more_sources_as_rows(running):
    page = _main(running.browser.get("/fuentes")[2])
    assert page.index("Buscar ahora") < page.index("Tus empresas") < page.index("Más fuentes")
    rows = re.findall(r"<a class=srow id=(\w+) href=\"([^\"]+)\"><span class=srow-t><b>([^<]+)</b><span class=hint>[^<]+</span></span>"
                      r"<span class=\"chip[^\"]*\">([^<]+)</span><span class=srow-go aria-hidden=true>›</span></a>", page)
    assert [(i, h, n) for i, h, n, _ in rows] == [
        ("gmail", "/fuentes?fuente=gmail", "Gmail"), ("getonboard", "/fuentes?fuente=getonboard", "Get on Board"),
        ("conexiones", "/fuentes?fuente=conexiones", "Tus conexiones de LinkedIn"), ("alerta", "/fuentes?fuente=alerta", "Pegar una alerta")]
    assert dict((i, c) for i, _, _, c in rows)["gmail"] == "Sin conectar"
    # a row opens nothing in place: Gmail's steps live on its own page, so the list never grows
    assert "Elegir el archivo de Google" not in page and "<details class=srow" not in page


def test_a_source_opens_its_own_page_with_a_way_back_its_state_and_one_filled_button(running):
    b = running.browser
    page = b.get("/fuentes?fuente=gmail")[2]
    assert '<a href="/fuentes">‹ Fuentes</a>' in page
    assert "<h1>Gmail</h1>" in page and "Sin conectar" in page
    assert "<summary>¿No puedes elegir el archivo?</summary>" in page and "Elegir el archivo de Google…" in page
    assert len(re.findall(r"<(?:a|button)[^>]* class=\"?btn p|<button class=p", _main(page))) == 1
    assert "Tus empresas" not in page and "Buscar ahora" not in page
    for ident in ("getonboard", "conexiones", "alerta"):
        source = b.get("/fuentes?fuente=" + ident)[2]
        assert '<a href="/fuentes">‹ Fuentes</a>' in source
        assert len(re.findall(r"class=\"?p\b|class=\"btn p", _main(source))) == 1, ident


def test_an_unknown_source_goes_back_to_the_list_with_a_sentence(running):
    b = running.browser
    status, hdrs, _ = b.get("/fuentes?fuente=nada")
    assert status == 303 and hdrs["Location"] == "/fuentes"
    assert "Esa fuente no existe." in b.get("/fuentes")[2]


def test_a_source_action_comes_back_to_that_sources_page(running):
    b = running.browser
    csrf = b.csrf("/fuentes")
    status, hdrs, _ = b.post("/gmail/etiqueta", {"csrf": csrf, "label": "LinkedIn/Alertas"})
    assert (status, hdrs["Location"]) == (303, "/fuentes?fuente=gmail")
    status, hdrs, _ = b.post("/fuentes/getonboard", {"csrf": csrf})
    assert (status, hdrs["Location"]) == (303, "/fuentes?fuente=getonboard")
    status, hdrs, _ = b.post("/alerta", {"csrf": csrf, "texto": "nada que leer"})
    assert (status, hdrs["Location"]) == (303, "/fuentes?fuente=alerta")


def test_fuentes_names_the_daily_search_that_left_only_its_report(running):
    b = running.browser
    for report in running.reports.glob("*-discovery.json"):
        report.unlink()
    assert "Todavía no has buscado" in b.get("/fuentes")[2]
    (running.reports / "2026-11-25-discovery.json").write_text('{"time": "06:30", "failed": [], "new": []}', encoding="utf-8")
    page = b.get("/fuentes")[2]
    assert "Última búsqueda: hoy, 06:30" in page.replace("\u00a0", " ") and "Todavía no has buscado" not in page


def test_the_credential_file_picked_in_the_browser_is_stored_in_the_keychain_stand_in(running):
    b = running.browser
    csrf = b.csrf("/fuentes")
    data = b'{"installed": {"client_id": "abc.apps.googleusercontent.com", "client_secret": "s3cret"}}'
    status, _ = raw_upload(b, "/gmail/cliente/subir?nombre=client_secret.json", data, csrf)
    assert status == 200
    page = b.get("/fuentes?fuente=gmail")[2]
    assert "Conectar Gmail" in page and "Credencial guardada" in page
    # a wrong credential can still be replaced: both ways in stay, folded under one summary
    assert "<details><summary>Cambiar la credencial</summary>" in page
    assert "Elegir el archivo de Google…" in page and "<textarea name=texto id=ct>" in page
    status, _ = raw_upload(b, "/gmail/cliente/subir?nombre=client_secret.json", b"no es un JSON", csrf)
    assert status == 400


def test_the_phone_has_a_guide_of_three_steps_and_the_screens_link_to_it(running):
    b = running.browser
    page = b.get("/telefono/guia")[2]
    steps = re.findall(r"<li><b>([^<]+)</b>", page)
    assert steps == ["Instala Tailscale en tu Mac y tu teléfono", "Copia el nombre de tu Mac", "Enciende el acceso"]
    assert f"tailscale serve --bg {running.app.port}</code>" in page and "18094" not in page  # the port this app listens on
    assert "tailscale serve status" in page and "mac-ejemplo.colas-alfa.ts.net" in page
    assert "<a href=/telefono/guia>la guía</a>" in b.get("/ajustes/telefono")[2]


# ---- aju12: Laboratorio inside Comparar ----

def test_comparar_names_where_the_lists_live_and_says_diagnostics_in_words(running):
    b = running.browser
    b.post("/ajustes/laboratorio/mostrar", {"csrf": b.csrf("/ajustes"), "estado": "on"})
    page = b.get("/comparar")[2]
    assert "<a href=/perfil#encaje>Lo que busco › Encaje por rol</a>" in page
    # triage's own English diagnostic, as the filter writes it, said as a sentence
    check = triage.filters({"geography": {"tier1": ["Lima"]}}, location="CDMX", jd_text="")[0]
    assert check["detail"] == "'CDMX' is not in the profile's places"
    assert fit_ui.say_failed(f"geography: {check['detail']}") == "Ubicación: CDMX no está entre los lugares de este perfil"
