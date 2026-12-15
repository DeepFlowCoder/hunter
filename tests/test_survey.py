"""Encuesta y borrador de Lo que busco (Hunter en la Mac, nada sale).

Intent sources: the approved plan (seven questions kept in the private folder; Borrador with the
four lists and each filter change accepted separately; Guardar en mis perfiles with one box per profile and
a backup) and the Vision's rule that personal data stays on the Mac.
"""
import html.parser

import yaml
import pytest

from tooling import role_fit, survey
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_fit_review import _review, _setup
from tests.test_role_fit import profile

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


@pytest.mark.parametrize("form,field", [({"q_salary": "mucho"}, "q_salary"), ({"q_do": "x", "q_new": "100"}, "q_new"),
                                        ({"q_do": "x", "q_new": "la mitad"}, "q_new")])
def test_clean_names_the_field_an_invalid_answer_belongs_to(form, field):
    # The screen marks that field and puts the reason beside it.
    with pytest.raises(survey.AnswerError) as refused:
        survey.clean(form)
    assert refused.value.field == field


def test_proposals_list_only_filters_that_would_change():
    prof = {"geography": {"tier1": ["CDMX", "remote mexico"]}, "comp": {"hard_floor": 60000},
            "seniority": {"points": {"senior": 10, "lead": 10}}}
    assert survey.proposals(survey.clean(FORM), prof) == {"salary": (60000, 480000)}


def _post(b, path, form):
    return b.post(path, {"csrf": b.csrf("/perfil"), **form})


def test_survey_then_draft_saves_only_picked_profiles_and_changes(running):
    b, calls = running.browser, len(running.calls)
    other = running.profiles / "otro.yaml"
    other.write_text(yaml.safe_dump({"aim": {"title_points": {"analyst": 25}}}), encoding="utf-8")
    before_other = other.read_bytes()

    assert "Paso 1 de 3" in b.get("/perfil/encuesta")[2]
    assert _post(b, "/perfil/encuesta", FORM)[:2][0] == 303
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
    _post(b, "/perfil/encuesta", FORM)
    status, hdrs, _ = _post(b, "/perfil/borrador", {"fit_do": "x", "fit_ideal": "200", "perfil_test.yaml": "1"})
    assert (status, hdrs["Location"]) == (303, "/perfil/borrador")
    assert (running.profiles / "test.yaml").read_bytes() == before
    assert not (running.profiles / ".backups").exists()


def test_saving_with_no_profile_checked_is_refused(running):
    b = running.browser
    _post(b, "/perfil/encuesta", FORM)
    before = (running.profiles / "test.yaml").read_bytes()
    sent = {"fit_do": "Diseñar tableros para dirección", "fit_avoid": "", "fit_strengths": "", "fit_learn": "",
            "fit_ideal": "40"}
    _post(b, "/perfil/borrador", sent)
    assert (running.profiles / "test.yaml").read_bytes() == before
    page = _Form.read(b.get("/perfil/borrador")[2], "/perfil/borrador")
    assert page.sends == sent
    assert "Marca al menos un perfil donde guardar. No se guardó nada; lo que escribiste sigue aquí." in page.text


class _Form(html.parser.HTMLParser):
    """A screen as the person meets it: what the form posting to `action` would send if pressed now (`sends`),
    each of its fields' attributes, the order of fields and notes, and the words of each note with an id."""

    def __init__(self, action):
        super().__init__()
        self.action, self.inside = action, False
        self.sends, self.attrs, self.notes, self.order, self.text = {}, {}, {}, [], ""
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
        elif tag in ("input", "textarea", "select") and name and self.inside and a.get("type") != "hidden":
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


def test_a_refused_survey_comes_back_with_every_answer_and_the_reason_beside_its_field(running):
    # Intent: a person sent the survey with «¿Cuánto de la vacante debe ser nuevo para ti?» outside 5-95; it was
    # refused and everything they had written was gone, so it felt lost.
    b = running.browser
    sent = {**FORM, "q_new": "100", "q_currency": "USD"}
    status, hdrs, _ = _post(b, "/perfil/encuesta", sent)
    assert (status, hdrs["Location"]) == (303, "/perfil/encuesta")
    assert survey.load() == {}
    page = _Form.read(b.get("/perfil/encuesta")[2], "/perfil/encuesta")
    assert page.sends == sent
    assert [name for name, a in page.attrs.items() if a.get("aria-invalid") == "true"] == ["q_new"]
    note = page.attrs["q_new"]["aria-describedby"]
    assert page.order[page.order.index("q_new") + 1] == note
    assert page.notes[note] == "Escribe un porcentaje entre 5 y 95."
    assert ("Corrige la pregunta «¿Cuánto de la vacante debe ser nuevo para ti?», marcada abajo. "
            "No se guardó nada; lo que escribiste sigue aquí.") in page.text

    status, hdrs, _ = _post(b, "/perfil/encuesta", {**page.sends, "q_new": "40"})
    assert (status, hdrs["Location"]) == (303, "/perfil/borrador")
    assert survey.load() == {**survey.clean(FORM), "currency": "USD"}


def test_a_refused_draft_comes_back_with_its_lists_ideal_and_ticks(running):
    # Intent: as above, on step 2's «Cuánto debe ser nuevo (%)», where the four lists are typed by hand.
    b = running.browser
    _post(b, "/perfil/encuesta", FORM)
    before = (running.profiles / "test.yaml").read_bytes()
    drawn = _Form.read(b.get("/perfil/borrador")[2], "/perfil/borrador").sends
    assert {"cambio_places", "cambio_salary", "cambio_level", "perfil_test.yaml"} <= set(drawn)  # ticked at first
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


def test_lo_que_busco_opens_with_the_box_and_its_state(running):
    b = running.browser
    off = b.get("/perfil")[2]
    assert off.index(TITLE) < off.index("class=btnrow")  # the box comes before the row of profiles
    assert "Hoy cuentan solo las reglas." in off and 'class="btn t" href=/perfil/encuesta' in off
    assert "Armar mis listas con preguntas" not in off
    assert off[off.index("<main"):off.index("</main>")].count("class=p>") == 1

    _with_lists(running, True)
    assert "Encaje encendido con 0 lecturas." in b.get("/perfil")[2]
    (running.profiles / "test.yaml").write_text(yaml.safe_dump({"aim": {"title_points": {"analyst": 25}}}), encoding="utf-8")
    assert "ningún perfil tiene todavía sus listas" in b.get("/perfil")[2]


def test_step_3_reuses_the_switch_and_the_review_screen_and_returns_to_itself(running, stub_credential_store, monkeypatch):
    b, calls = _setup(running, stub_credential_store, monkeypatch, enable=False)
    off = b.get("/perfil/valor?p=test.yaml")[2]
    assert "Paso 3 de 3" in off and "name=centavos" in off and "name=paso value=\"3\"" in off

    status, hdrs, _ = b.post("/perfil/encaje", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "estado": "on",
                                                "centavos": "35", "paso": "3"})
    assert (status, hdrs["Location"]) == (303, "/perfil/valor?p=test.yaml") and role_fit.enabled()
    on = b.get("/perfil/valor?p=test.yaml")[2]
    assert "Revisar 6 vacantes (≈US$" in on and "Apagar el encaje" in on

    review = _review_from_step_3(b)
    assert "Revisar antes de enviar" in review and 'name=paso value="3"' in review
    assert 'href="/perfil/valor?p=test.yaml">Cancelar' in review
    status, hdrs, _ = b.post("/perfil/encaje/leer", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "paso": "3",
                                                    "revision": review.split('name=revision value="')[1].split('"')[0]})
    assert (status, hdrs["Location"]) == (303, "/perfil/valor?p=test.yaml")  # no confirmation, no reading
    assert calls == []
    assert 'href="/perfil?p=test.yaml">Cancelar' in _review(b)  # Lo que busco keeps its own way back
    assert 'name=paso' not in _review(b)
    stop = {"csrf": b.csrf("/perfil"), "p": "test.yaml"}
    assert b.post("/perfil/encaje/detener", stop)[1]["Location"] == "/perfil?p=test.yaml"
    assert b.post("/perfil/encaje/detener", {**stop, "paso": "3"})[1]["Location"] == "/perfil/valor?p=test.yaml"


def _review_from_step_3(b):
    return b.post("/perfil/encaje/revisar", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "paso": "3"})[2]


def test_lo_que_busco_scans_the_roles_once_per_view(running, monkeypatch):
    from tooling import fit_review
    _with_lists(running, True)
    real, scans = fit_review.scan, []
    monkeypatch.setattr(fit_review, "scan", lambda *a, **k: scans.append(1) or real(*a, **k))
    assert running.browser.get("/perfil")[0] == 200
    assert len(scans) == 1


def test_the_way_to_write_the_lists_yourself_stays(running):
    b = running.browser
    for page in (b.get("/perfil")[2], b.get("/perfil/valor")[2]):
        assert "Escribir las listas yo" in page and "#encaje" in page
    role_fit.set_enabled(True)
    assert "id=encaje" in b.get("/perfil")[2] and "name=fit_do" in b.get("/perfil")[2]
