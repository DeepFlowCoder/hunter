"""Encuesta y borrador de Lo que busco (Hunter en la Mac, nada sale).

Intent sources: the approved plan (seven questions kept in the private folder; Borrador with the
four lists and each filter change accepted separately; Guardar en mis perfiles with one box per profile and
a backup) and the Vision's rule that personal data stays on the Mac.
"""
import yaml
import pytest

from tooling import survey
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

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

    assert _post(b, "/perfil/encuesta", FORM)[:2][0] == 303
    assert survey.load()["salary"] == 480000
    page = b.get("/perfil/borrador")[2]
    assert "análisis de datos para decisiones" in page and "60,000 → " in page and "480,000" in page

    status, hdrs, _ = _post(b, "/perfil/borrador", {
        "fit_do": "* análisis de datos para decisiones\nmejora de procesos", "fit_avoid": "ventas en frío",
        "fit_strengths": "* SQL\nPython", "fit_learn": "aprendizaje automático aplicado", "fit_ideal": "40",
        "perfil_test.yaml": "1", "cambio_salary": "1"})
    assert status == 303 and hdrs["Location"] == "/perfil?p=test.yaml"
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
