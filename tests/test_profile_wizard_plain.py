"""Intent (approved plan «Auditar la UX de Hunter», part primeros-minutos): Bienvenida's step 3 asks in everyday
words (a row per title with three choices stored as 25, 18 and 10, skills as pills, one yearly minimum salary with its
currency, the text form under «Afinar») and writes the same profile file as before; the name the person typed is the
name every screen shows for the profile."""
import os
import re

import yaml

from tests.chrome_pipe import Chrome, needs_chrome

from tests.test_app import _wizard_form, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)


def step_3_form(b, page, **extra):
    """What the browser sends from step 3 as `page` draws it: its hidden fields, the ticked pills, the picked weights
    and the texts under «Afinar»; `extra` wins over all of them."""
    form = {"csrf": b.csrf("/bienvenida"), "disqualifiers": "", "band_min": "0", "band_max": "0", "hard_floor": "0"}
    for name, value in re.findall(r"<input type=hidden name=([a-z_0-9]+) value=\"?([^\">]*)\"?>", page):
        form.setdefault(name, value.replace("&#x27;", "'").replace("&amp;", "&"))
    for name, value in re.findall(r'<input type=checkbox name=(hab_\d+_\d+) value="([^"]*)" checked>', page):
        form[name] = value.replace("&#x27;", "'").replace("&amp;", "&")
    for name, value in re.findall(r"<input type=radio name=(peso_\d+) value=(\w+) checked>", page):
        form[name] = value
    form["titles"] = re.search(r'name=titles>(.*?)</textarea>', page, re.S).group(1).replace("&#x27;", "'")
    form["skills"] = re.search(r'name=skills>(.*?)</textarea>', page, re.S).group(1).replace("&#x27;", "'")
    return {**form, **extra}


def _plain(b, **extra):
    """What the browser sends from step 3 of the ai-fde example: its first three title rows and one pill per skill."""
    page = b.get("/bienvenida?paso=3&base=ai-fde&pais=MX")[2]
    return step_3_form(b, page, **{"base": "ai-fde", "pais": "MX", "ciudades": "Monterrey", "name": "Datos y analítica",
                                   "plain": "1", **extra})


def _profile(running, name):
    return yaml.safe_load(open(os.path.join(running.profiles, name + ".yaml"), encoding="utf-8"))


def test_step_three_asks_in_plain_words_and_keeps_the_text_form_under_afinar(running):
    page = running.browser.get("/bienvenida?paso=3&base=ai-fde&pais=MX")[2]
    assert page.count("<span>Lo que más busco</span>") >= 3 and "<span>También me sirve</span>" in page
    assert "<span>Solo si encaja muy bien</span>" in page
    assert "Sueldo mínimo al año (MXN)" in page and "Sueldo mínimo que aceptas" not in page
    shown, afinar = re.sub(r"<input type=hidden[^>]*>", "", page).split("<summary>Afinar</summary>")
    assert "ai building" in shown.lower() and "ai_building" not in shown and "forward deployed: 25" not in shown
    assert "name=titles>" in afinar and "name=skills>" in afinar and "name=band_min" in afinar


def test_the_three_choices_are_stored_as_25_18_and_10_and_the_file_keeps_its_shape(running):
    b = running.browser
    form = _plain(b, peso_0="mas", peso_1="tambien", peso_2="solo", hard_floor="480000")
    assert b.post("/bienvenida", form)[0] == 303
    plain = _profile(running, "datos-y-analitica")
    first = [form["puesto_0"], form["puesto_1"], form["puesto_2"]]
    assert [plain["aim"]["title_points"][t] for t in first] == [25, 18, 10]
    assert plain["comp"]["hard_floor"] == 480000
    b.post("/bienvenida", _wizard_form(b, name="Texto", titles="a: 25", skills="datos: sql", hard_floor="480000", pais="MX", ciudades="Monterrey"))
    legacy = _profile(running, "texto")
    assert sorted(plain) == sorted({**legacy, "label": plain["label"]})  # the same keys, plus the typed name


def test_a_pill_the_person_drops_and_one_they_add_change_the_saved_skills(running):
    b = running.browser
    form = _plain(b, nueva_habilidad="power bi")
    dropped = form.pop("hab_0_0")
    assert b.post("/bienvenida", form)[0] == 303
    skills = _profile(running, "datos-y-analitica")["skills"]["groups"]
    first = next(iter(skills.values()))
    assert dropped not in first and "power bi" in first


def test_text_edited_under_afinar_wins_over_the_rows(running):
    b = running.browser
    form = _plain(b, titles="analista de datos: 21", peso_0="solo")
    assert b.post("/bienvenida", form)[0] == 303
    assert _profile(running, "datos-y-analitica")["aim"]["title_points"] == {"analista de datos": 21}


def test_a_refused_salary_comes_back_with_the_choices_the_person_made(running):
    b = running.browser
    form = _plain(b, peso_1="solo", hard_floor="480,000 MXN")
    status, _, page = b.post("/bienvenida", form)
    assert status == 200 and "Escribe solo el número" in page
    assert "name=peso_1 value=solo checked" in page
    assert not os.path.exists(os.path.join(running.profiles, "datos-y-analitica.yaml"))


def test_a_skill_group_the_person_names_under_afinar_keeps_its_capitals_on_step_3(running):
    """Intent: step 3 draws a group name with the capitals it was written with; «SQL y BI» used to read «Sql y bi»."""
    form = _plain(running.browser, skills="SQL y BI: power bi, tableau", hard_floor="480,000 MXN")
    status, _, page = running.browser.post("/bienvenida", form)
    assert status == 200 and "Escribe solo el número" in page  # the refused salary brings step 3 back
    assert re.findall(r"<fieldset><legend>([^<]*)</legend>", page) == ["SQL y BI"]


def test_the_name_the_person_typed_is_what_every_screen_calls_the_profile(running):
    b = running.browser
    assert b.post("/bienvenida", _plain(b))[0] == 303
    assert _profile(running, "datos-y-analitica")["name"] == "datos-y-analitica"  # the slug stays the file's identity
    assert "Datos y analítica" in b.get("/perfil?p=datos-y-analitica.yaml")[2]
    step_one = b.get("/bienvenida")[2]
    assert "Plantilla en blanco" in step_one and "Tipo de puesto" not in step_one
    switcher = b.get("/perfil")[2]
    assert ">Datos y analítica</a>" in switcher and "Tipo de puesto 1" not in switcher


def test_text_edited_under_afinar_keeps_its_exact_points_after_a_refused_send(running):
    b = running.browser
    status, _, page = b.post("/bienvenida", _plain(b, titles="analista de datos: 21", hard_floor="480,000 MXN"))
    assert status == 200 and "<details open><summary>Afinar</summary>" in page
    bases = dict(re.findall(r"<input type=hidden name=(titles_base|skills_base) value=\"([^\"]*)\"", page))
    again = _plain(b, titles="analista de datos: 21", hard_floor="480000", **{k: v.replace("&#x27;", "'") for k, v in bases.items()})
    assert b.post("/bienvenida", again)[0] == 303
    assert _profile(running, "datos-y-analitica")["aim"]["title_points"] == {"analista de datos": 21}


def test_the_salary_hint_says_what_the_minimum_does_for_the_currency_and_the_switch(running):
    from tooling import role_fit
    b = running.browser
    here = lambda pais: b.get(f"/bienvenida?paso=3&base=ai-fde&pais={pais}")[2]
    off_read = "Hunter les quita puntos a las vacantes que publican un sueldo anual menor a este número en MXN."
    on_read = ("Hunter deja fuera las vacantes que Claude lee con una cita de un sueldo anual menor a este número en MXN; "
               "mientras no hay lectura, las reglas solo les quitan puntos.")
    off_unread = "Solo entra en la calificación cuando también escribes el rango"
    on_unread = "Hunter solo lee sueldos en USD, EUR o MXN"
    role_fit.set_enabled(False)
    page = here("MX")
    assert off_read in page and on_read not in page and off_unread not in page
    page = here("CO")
    assert off_unread in page and on_unread not in page and "quita puntos" not in page
    role_fit.set_enabled(True)
    page = here("MX")
    assert on_read in page and off_read not in page
    page = here("CO")
    assert on_unread in page and on_read not in page


@needs_chrome
def test_a_ticked_skill_pill_shows_a_check_mark_in_the_browser(running, tmp_path):
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Page.navigate", {"url": f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"}, page.session)
        page.wait("location.protocol === 'http:' && document.readyState === 'complete'")
        page.eval("location.href = '/bienvenida?paso=3&base=ai-fde&pais=MX'")
        page.wait("location.pathname === '/bienvenida' && document.readyState === 'complete' && document.querySelector('input[name=hab_0_0]')")
        shown = page.eval("getComputedStyle(document.querySelector('input[name=hab_0_0]:checked + span'), '::before').content")
        assert shown == '"\u2713\u00a0"'
    finally:
        chrome.close()
