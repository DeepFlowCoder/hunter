"""Encuesta y borrador de Lo que busco (Hunter en la Mac, nada sale).

Intent sources: the approved plan (seven questions kept in the private folder; Borrador with the
four lists and each filter change accepted separately; Guardar en mis perfiles with one box per profile and
a backup) and the Vision's rule that personal data stays on the Mac.
"""
import html.parser

import yaml
import pytest

from tooling import fit_ui, memoria, profile_edit, role_fit, second_reader, survey, triage
from tests.test_app import running, wait_reading  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_role_fit import JD, profile

FORM = {
    "q_do": "* análisis de datos para decisiones\nmejora de procesos\n* análisis de datos para decisiones",
    "q_avoid": "ventas en frío",
    "q_strengths": "* SQL\nPython\ncoordinación de equipos",
    "q_learn": "aprendizaje automático aplicado",
    "q_new": "40",
    "q_level": "senior\nlead",
    "q_salary": "480,000",
    "q_currency": "MXN",
    "q_mode": "hibrido",
    "q_places": "CDMX\nremote mexico",
}


@pytest.fixture(autouse=True)
def private_survey(tmp_path, monkeypatch):
    monkeypatch.setattr(survey, "PATH", str(tmp_path / "private" / "encuesta.json"))


def test_clean_keeps_the_seven_answers_and_drops_repeated_lines():
    a = survey.clean(FORM)
    assert a["do"] == "* análisis de datos para decisiones\nmejora de procesos"
    assert (a["new"], a["salary"], a["currency"], a["mode"]) == (40, 480000, "MXN", "hibrido")
    assert a["places"] == "CDMX\nremote mexico"


def test_clean_refuses_an_empty_survey():
    with pytest.raises(ValueError, match="al menos una pregunta"):
        survey.clean({})


def test_accepting_a_survey_salary_saves_its_currency_with_the_minimum(tmp_path):
    prof = profile()
    prof["comp"].update(band_min=0, band_max=0, hard_floor=600000, currency="MXN")
    path = str(tmp_path / "perfil.yaml")
    profile_edit.save_profile(path, prof)

    answers = survey.clean({"q_do": "análisis de datos", "q_salary": "80000", "q_currency": "USD"})
    survey.save({"Perfil": path}, ["Perfil"], {}, "", answers, {"salary"})

    saved = triage.load_profile(path)
    assert (saved["comp"]["hard_floor"], saved["comp"]["currency"]) == (80000, "USD")
    assert triage.score_jd("Salary: USD 90,000 per year", profile=saved)["fractions"]["comp"] == 15.0


@pytest.mark.parametrize("form,field", [({"q_salary": "mucho"}, "q_salary"), ({"q_do": "x", "q_new": "100"}, "q_new"),
                                        ({"q_do": "x", "q_new": "la mitad"}, "q_new")])
def test_clean_names_the_field_an_invalid_answer_belongs_to(form, field):
    # The screen marks that field and puts the reason beside it.
    with pytest.raises(fit_ui.FieldError) as refused:
        survey.clean(form)
    assert refused.value.field == field


def test_proposals_list_only_filters_that_would_change():
    prof = {"geography": {"tier1": ["CDMX", "remote mexico"]}, "comp": {"hard_floor": 60000},
            "seniority": {"points": {"senior": 10, "lead": 10}}}
    assert survey.proposals(survey.clean(FORM), prof) == {"salary": (60000, 480000)}


def _post(b, path, form):
    return b.post(path, {"csrf": b.csrf("/perfil"), **form})


def _answered():
    """The saved survey the Borrador reads, as «Pasar a mis perfiles» leaves it."""
    survey.save_answers(survey.clean(FORM))


def test_survey_then_draft_saves_only_picked_profiles_and_changes(running):
    b, calls = running.browser, len(running.calls)
    other = running.profiles / "otro.yaml"
    other.write_text(yaml.safe_dump({"aim": {"title_points": {"analyst": 25}}}), encoding="utf-8")
    before_other = other.read_bytes()

    _answered()
    assert survey.load()["salary"] == 480000
    page = b.get("/perfil/borrador")[2]
    assert "Paso 2 de 3" in page
    assert "análisis de datos para decisiones" in page and "60,000 → " in page and "480,000" in page

    status, hdrs, _ = _post(b, "/perfil/borrador", {
        "fit_do": "* análisis de datos para decisiones\nmejora de procesos", "fit_avoid": "ventas en frío",
        "fit_strengths": "* SQL\nPython", "fit_learn": "aprendizaje automático aplicado", "fit_ideal": "40",
        "perfil_test.yaml": "1", "cambio_salary": "1"})
    assert status == 303 and hdrs["Location"] == "/perfil/valor?p=test.yaml"  # «Guardar en mis perfiles» leads to step 3
    saved = yaml.safe_load((running.profiles / "test.yaml").read_text(encoding="utf-8"))
    assert saved["fit"]["do"] == ["* análisis de datos para decisiones", "mejora de procesos"]
    assert saved["fit"]["ideal_new"] == 40
    assert saved["comp"]["hard_floor"] == 480000
    assert saved["geography"]["tier1"] == ["remote us", "mexico"]  # level and place were not accepted
    assert saved["seniority"]["points"] == {"senior": 10, "manager": 8, "lead": 9, "junior": 3}
    assert other.read_bytes() == before_other
    backups = list((running.profiles / ".backups").glob("test.yaml.*.bak"))
    assert len(backups) == 1 and "hard_floor: 60000" in backups[0].read_text(encoding="utf-8")
    assert len(running.calls) == calls


def test_a_bad_list_value_writes_no_profile(running):
    b = running.browser
    before = (running.profiles / "test.yaml").read_bytes()
    _answered()
    status, hdrs, _ = _post(b, "/perfil/borrador", {"fit_do": "x", "fit_ideal": "200", "perfil_test.yaml": "1"})
    assert (status, hdrs["Location"]) == (303, "/perfil/borrador")
    assert (running.profiles / "test.yaml").read_bytes() == before
    assert not (running.profiles / ".backups").exists()


def test_saving_with_no_profile_checked_is_refused(running):
    b = running.browser
    _answered()
    before = (running.profiles / "test.yaml").read_bytes()
    sent = {"fit_do": "Diseñar tableros para dirección", "fit_avoid": "", "fit_strengths": "", "fit_learn": "",
            "fit_ideal": "40"}
    _post(b, "/perfil/borrador", sent)
    assert (running.profiles / "test.yaml").read_bytes() == before
    page = _Form.read(b.get("/perfil/borrador")[2], "/perfil/borrador")
    assert page.sends == sent
    assert "Marca al menos un perfil donde guardar. No se guardó nada; lo que escribiste sigue aquí." in page.text


class _Form(html.parser.HTMLParser):
    """A screen as the person meets it: what the form posting to `action` would send if pressed now (`sends`, plus
    its hidden fields but the token in `hidden`), each of its fields' attributes, the order of fields and notes, and
    the words of each note with an id."""

    def __init__(self, action):
        super().__init__()
        self.action, self.inside = action, False
        self.sends, self.hidden, self.attrs, self.notes, self.order, self.text = {}, {}, {}, {}, [], ""
        self.textarea = self.select = self.note = None
        self.options = []

    @classmethod
    def read(cls, page, action):
        form = cls(action)
        form.feed(page)
        return form

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        name = a.get("name")
        if tag == "form":
            self.inside = a.get("action") == self.action
        elif tag == "input" and name and self.inside and a.get("type") == "hidden":
            if name != "csrf":
                self.hidden[name] = a.get("value", "")
        elif tag in ("input", "textarea", "select") and name and self.inside:
            self.attrs[name] = a
            self.order.append(name)
            if tag == "textarea":
                self.textarea, self.sends[name] = name, ""
            elif tag == "select":
                self.select, self.options = name, []
            elif a.get("type") != "checkbox" or "checked" in a:  # a box travels only when ticked
                self.sends[name] = a.get("value", "")
        elif tag == "option" and self.select:
            self.options.append({"value": a.get("value"), "selected": "selected" in a, "text": ""})
        elif tag == "p" and a.get("id"):
            self.note = a["id"]
            self.notes[self.note] = ""
            self.order.append(self.note)

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False
        elif tag == "textarea":
            self.textarea = None
        elif tag == "select" and self.select:
            # The selected option, else the first; an option without a value sends its words.
            chosen = next((o for o in self.options if o["selected"]), self.options[0])
            self.sends[self.select] = chosen["text"] if chosen["value"] is None else chosen["value"]
            self.select = None
        elif tag == "p":
            self.note = None

    def handle_data(self, data):
        self.text += data
        if self.textarea:
            self.sends[self.textarea] += data
        if self.select and self.options:
            self.options[-1]["text"] += data
        if self.note:
            self.notes[self.note] += data


def test_a_refused_draft_comes_back_with_its_lists_ideal_and_ticks(running):
    # Intent: as above, on step 2's «Cuánto debe ser nuevo (%)», where the four lists are typed by hand.
    b = running.browser
    _answered()
    before = (running.profiles / "test.yaml").read_bytes()
    drawn = _Form.read(b.get("/perfil/borrador")[2], "/perfil/borrador")
    assert "perfil_test.yaml" in drawn.sends  # ticked at first
    assert {"cambio_places", "cambio_salary", "cambio_level"} <= set(drawn.attrs) - set(drawn.sends)  # unticked
    sent = {"fit_do": "* Diseñar tableros para dirección\nmejora de procesos", "fit_avoid": "ventas en frío\nguardias",
            "fit_strengths": "* SQL\nPython", "fit_learn": "pronósticos con aprendizaje automático",
            "fit_ideal": "200", "cambio_salary": "1", "perfil_test.yaml": "1"}
    status, hdrs, _ = _post(b, "/perfil/borrador", sent)
    assert (status, hdrs["Location"]) == (303, "/perfil/borrador")
    assert (running.profiles / "test.yaml").read_bytes() == before
    page = _Form.read(b.get("/perfil/borrador")[2], "/perfil/borrador")
    assert page.sends == sent
    assert [name for name, a in page.attrs.items() if a.get("aria-invalid") == "true"] == ["fit_ideal"]
    note = page.attrs["fit_ideal"]["aria-describedby"]
    assert page.order[page.order.index("fit_ideal") + 1] == note
    assert page.notes[note] == "Escribe un porcentaje entre 5 y 95."
    assert "Corrige la pregunta «Cuánto debe ser nuevo (%)», marcada abajo. No se guardó nada" in page.text


def test_a_filter_changes_only_when_ticked_and_places_and_levels_are_saved_as_lists(running):
    # From the conversation as the person meets it: each filter change replaces a whole list, so none arrives
    # ticked, and a ticked place or level list holds items a posting can contain, never the sentence said.
    b = running.browser
    for topic, step, words in (("level", "text", "Senior, analista de operaciones o analista de datos"),
                               ("salary", "salary", "45 mil al mes"),
                               ("places", "text", "Híbrido en CDMX o remoto desde México")):
        said = memoria.add_message(topic, step, words, "2026-12-15")
        memoria.confirm(memoria.load(), topic, said)  # «Sí, anótalo»
    assert b.post("/perfil/encuesta", {"csrf": b.csrf("/perfil"), "accion": "pasar"})[1]["Location"] == "/perfil/borrador"
    path = running.profiles / "test.yaml"
    before = triage.load_profile(str(path))
    html, page, pressed = _drawn(b)
    assert {"cambio_places", "cambio_salary", "cambio_level"} <= set(page.attrs) - set(pressed)
    assert "remote us, mexico → <mark>CDMX, México</mark>" in html
    assert "→ <mark>Senior, analista de operaciones, analista de datos</mark>" in html

    _post(b, "/perfil/borrador", pressed)
    saved = triage.load_profile(str(path))
    assert [saved[k] for k in ("geography", "comp", "seniority")] == [before[k] for k in ("geography", "comp", "seniority")]

    _post(b, "/perfil/borrador", {**pressed, "cambio_places": "1", "cambio_level": "1"})
    saved = triage.load_profile(str(path))
    assert saved["geography"]["tier1"] == ["CDMX", "México"]
    assert saved["seniority"]["points"] == {"Senior": 10, "analista de operaciones": 10, "analista de datos": 10}
    assert saved["comp"] == before["comp"]
    scored = triage.score_jd("Buscamos analista de operaciones Sr.", title="Analista de operaciones Sr",
                             location="Ciudad de México, CDMX", profile=saved)
    assert (scored["fractions"]["seniority"], scored["fractions"]["geography"]) == (10, 15)


# Saving the Borrador never erases a profile's fit lists, also after a conversation whose notes hold no list.
def _profile_with_lists(running, name="test.yaml", **fit):
    path = running.profiles / name
    path.write_text(yaml.safe_dump(profile(**fit)), encoding="utf-8")
    return path


def _lists():
    """The fit lists `_profile_with_lists` writes."""
    return {name: list(items) for name, items in profile()["fit"].items()}


def _fit(path):
    return {name: yaml.safe_load(path.read_text(encoding="utf-8"))["fit"][name] for name in role_fit.LISTS}


def _conversation_without_lists():
    """What «Pasar a mis perfiles» writes when the confirmed notes are only how new and the salary."""
    survey.save_answers(survey.clean({"q_new": "30", "q_salary": "480000"}))


def _drawn(b):
    """The Borrador as drawn and what pressing «Guardar en mis perfiles» on it would send."""
    html = b.get("/perfil/borrador")[2]
    page = _Form.read(html, "/perfil/borrador")
    return html, page, {**page.sends, **page.hidden}


def test_after_a_conversation_without_lists_the_draft_shows_the_profiles_and_saving_keeps_them(running):
    path = _profile_with_lists(running)
    _conversation_without_lists()
    html, page, pressed = _drawn(running.browser)
    assert page.sends["fit_do"] == "lead programs\nimprove processes" and page.sends["fit_learn"] == "python"
    assert html.count("<span class=hint>de tu perfil</span>") == 4
    _post(running.browser, "/perfil/borrador", pressed)
    assert _fit(path) == _lists()
    assert role_fit.ready(role_fit.prefs(yaml.safe_load(path.read_text(encoding="utf-8"))))


def test_an_older_form_posting_empty_lists_keeps_the_profiles(running):
    # A Borrador left open from an older version posts the four lists empty, without the marks of the profile's own.
    path = _profile_with_lists(running)
    _conversation_without_lists()
    _post(running.browser, "/perfil/borrador", {"fit_do": "", "fit_avoid": "", "fit_strengths": "", "fit_learn": "",
                                                "fit_ideal": "30", "perfil_test.yaml": "1"})
    assert _fit(path) == _lists()
    assert len(list((running.profiles / ".backups").glob("test.yaml.*.bak"))) == 1  # it was saved, lists kept


def test_emptying_a_list_that_showed_the_profiles_own_empties_it_even_after_a_refusal(running):
    b = running.browser
    path = _profile_with_lists(running)
    _conversation_without_lists()
    pressed = {**_drawn(b)[2], "fit_avoid": ""}
    _post(b, "/perfil/borrador", {**pressed, "fit_ideal": "200"})
    _, page, again = _drawn(b)
    assert page.sends["fit_avoid"] == "" and page.hidden["fit_avoid_perfil"] == "1"
    _post(b, "/perfil/borrador", {**again, "fit_ideal": "30"})
    assert _fit(path) == {**_lists(), "avoid": []}


def test_the_conversations_list_replaces_the_profiles_and_clearing_it_keeps_the_profiles(running):
    b = running.browser
    path = _profile_with_lists(running)
    survey.save_answers(survey.clean({"q_do": "* coordinar lanzamientos", "q_new": "30"}))
    _, page, pressed = _drawn(b)
    assert page.sends["fit_do"] == "* coordinar lanzamientos" and "fit_do_perfil" not in page.hidden
    assert page.sends["fit_avoid"] == "support tickets" and "fit_avoid_perfil" in page.hidden
    _post(b, "/perfil/borrador", pressed)
    assert _fit(path) == {**_lists(), "do": ["* coordinar lanzamientos"]}
    # That textarea never showed the profile's own list, so leaving it empty is no reason to erase it.
    _post(b, "/perfil/borrador", {**pressed, "fit_do": ""})
    assert _fit(path) == {**_lists(), "do": ["* coordinar lanzamientos"]}


def test_a_list_two_profiles_hold_differently_starts_empty_and_each_keeps_its_own(running):
    b = running.browser
    test = _profile_with_lists(running)
    other = _profile_with_lists(running, "otro.yaml", learn=["rust"])
    _conversation_without_lists()
    html, page, pressed = _drawn(b)
    assert page.sends["fit_learn"] == "" and "fit_learn_perfil" not in page.hidden
    assert "<span class=hint>distinta en cada perfil</span>" in html
    assert "aria-describedby=fit_learn_nota" in html and "Si la dejas vacía, cada perfil conserva la suya." in html
    assert html.count("<span class=hint>de tus perfiles</span>") == 3
    assert {"perfil_test.yaml", "perfil_otro.yaml"} <= set(pressed)
    _post(b, "/perfil/borrador", pressed)
    assert (_fit(test)["learn"], _fit(other)["learn"]) == (["python"], ["rust"])
    _post(b, "/perfil/borrador", {**pressed, "fit_learn": "pronósticos"})  # a list typed there goes to each ticked
    assert (_fit(test), _fit(other)) == ({**_lists(), "learn": ["pronósticos"]},) * 2


# The visible path «Crea tu perfil de valor con IA» (approved plan, part «camino visible»).
TITLE = "Crea tu perfil de valor con IA"


def _with_lists(running, on):
    (running.profiles / "test.yaml").write_text(yaml.safe_dump(profile()), encoding="utf-8")
    role_fit.set_enabled(on)


def _shown(running):
    role_fit.set_enabled(False)
    return running.browser.get("/")[2]


def test_como_va_offers_the_path_until_encaje_is_on_and_a_profile_has_lists(running):
    b = running.browser
    seen = []
    for lists, on in ((False, False), (False, True), (True, False), (True, True)):
        if lists:
            (running.profiles / "test.yaml").write_text(yaml.safe_dump(profile()), encoding="utf-8")
        role_fit.set_enabled(on)
        seen.append(TITLE in b.get("/")[2])
    assert seen == [True, True, True, False]
    assert f"<a href=/perfil/encuesta><b>{TITLE}</b></a>" in _shown(running)


def test_lo_que_busco_leads_with_the_profile_and_offers_hunter_below_it(running):
    """Intent (aju05): the person's profile leads Lo que busco; the AI path is one «Hablar con Hunter» entry under it."""
    b = running.browser
    role_fit.set_enabled(False)
    off = b.get("/perfil")[2]
    assert off.index('class="box resumen"') < off.index(TITLE)  # the summary card comes before the promotion
    assert "La evaluación está apagada: cuentan solo las reglas." in off and 'class="btn t" href=/perfil/encuesta>Hablar con Hunter' in off
    assert "Armar mis listas con preguntas" not in off and off.count("Hablar con Hunter") == 1

    _with_lists(running, True)
    assert "Claude lee tus vacantes con tus listas." in b.get("/perfil")[2]
    (running.profiles / "test.yaml").write_text(yaml.safe_dump({"aim": {"title_points": {"analyst": 25}}}), encoding="utf-8")
    assert "ningún perfil tiene todavía sus listas" in b.get("/perfil")[2]


# Intent: the owner's ask that with no key and no usable model the screens say the AI is not set up and why,
# instead of «Claude lee tus vacantes».
def test_lo_que_busco_says_no_model_reads_and_why_when_the_key_is_missing_or_the_plan_paused(running):
    b = running.browser
    _with_lists(running, True)
    b.post("/pegar", {"csrf": b.csrf(), "k": "https://www.linkedin.com/jobs/view/4100000004/", "jd": JD})
    wait_reading(b)  # the reading looked for the key and found none

    no_key = b.get("/perfil")[2]
    assert "<b>Ninguna IA lee tus vacantes.</b> Falta tu clave de Anthropic en el Llavero." in no_key
    assert "Claude lee tus vacantes" not in no_key and "href=/ajustes/claude" in no_key

    second_reader.set_selection("calificacion", "claude_plan", "sonnet")
    plan = b.get("/perfil")[2]
    assert "<b>Ninguna IA lee tus vacantes.</b> Tu plan de Claude está en pausa" in plan
    step_3 = b.get("/perfil/valor?p=test.yaml")[2]
    assert "<b>Encendida, pero ninguna IA lee tus vacantes.</b> Tu plan de Claude está en pausa" in step_3
    assert "Claude lee qué harías" not in step_3


def test_step_3_says_where_the_evaluation_is_switched_on_and_offers_no_review_run(running):
    b = running.browser
    (running.profiles / "test.yaml").write_text(yaml.safe_dump(profile()), encoding="utf-8")
    page = b.get("/perfil/valor?p=test.yaml")[2]

    assert "Paso 3 de 3" in page and "/ajustes/claude" in page and "siguiente búsqueda" in page
    assert "name=centavos" not in page and "Revisar" not in page


def test_the_way_to_write_the_lists_yourself_stays(running):
    """The lists are written in the summary's own rows, and step 3 still points there."""
    b = running.browser
    assert "Escribir las listas yo" in b.get("/perfil/valor")[2] and "#encaje" in b.get("/perfil/valor")[2]
    role_fit.set_enabled(True)
    page = b.get("/perfil")[2]
    assert "id=encaje" in page and "name=fit_do" in page and "name=fit_w_role" in page
