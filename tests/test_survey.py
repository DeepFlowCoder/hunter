"""Encuesta y borrador de Lo que busco (Hunter en la Mac, nada sale).

Intent sources: the approved plan (seven questions kept in the private folder; Borrador with the
four lists and each filter change accepted separately; Guardar en mis perfiles with one box per profile and
a backup) and the Vision's rule that personal data stays on the Mac.
"""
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


@pytest.mark.parametrize("form,message", [({}, "al menos una pregunta"),
                                           ({"q_salary": "mucho"}, "Sueldo mínimo"),
                                           ({"q_do": "x", "q_new": "100"}, "entre 5 y 95")])
def test_clean_refuses_an_empty_or_invalid_survey(form, message):
    with pytest.raises(ValueError, match=message):
        survey.clean(form)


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
    _post(b, "/perfil/borrador", {"fit_do": "x", "fit_ideal": "40"})
    assert (running.profiles / "test.yaml").read_bytes() == before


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
