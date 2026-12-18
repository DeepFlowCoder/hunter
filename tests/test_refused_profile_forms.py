"""Lo que busco's two forms, and Bienvenida's last step, after a refused save.

Intent: a save refused for one field (a salary written with its currency, a «Punto ideal de novedad» outside
5 to 95, a weight in words) came back drawn from the saved profile, so everything just typed was gone. It now
comes back as it was sent, with the reason beside the field at fault, as the survey does.
"""
import os

import pytest
import yaml

from tooling import role_fit
from tests.test_app import _wizard_form, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_survey import _Form

LISTS = {"fit_do": "* Analizar datos de operación\nMejorar procesos de logística", "fit_avoid": "Ventas en frío",
         "fit_strengths": "* SQL\nPython", "fit_learn": "Pronósticos con aprendizaje automático", "fit_w_role": "5",
         "fit_w_strengths": "4", "fit_w_learning": "3", "fit_ideal": "40", "fit_todos": "1"}


def _saved(running):
    return {p.name: p.read_bytes() for p in running.profiles.glob("*.yaml")}


def _marked(page):
    return [name for name, a in page.attrs.items() if a.get("aria-invalid") == "true"]


def _note(page, field):
    """The words tied to `field`, which must come right after it."""
    note = page.attrs[field]["aria-describedby"]
    assert page.order[page.order.index(field) + 1] == note
    return page.notes[note]


@pytest.mark.parametrize("field,value,reason,name,inside_afinar", [
    ("band_min", "480,000 MXN", "Escribe solo el número, sin letras ni signos.", "Rango que buscas: desde", False),
    ("titles", "gerente de operaciones", "Línea 1: escribe «frase: puntos», por ejemplo «program manager: 25».",
     "Puestos que buscas", False),
    ("consider", "90", "No puede ser mayor que el umbral de Postular.", "Califica Considerar desde", True),
])
def test_a_refused_profile_comes_back_as_sent_with_the_reason_beside_its_field(running, field, value, reason, name,
                                                                               inside_afinar):
    b = running.browser
    before = _saved(running)
    drawn = _Form.read(b.get("/perfil?p=test.yaml")[2], "/perfil").sends
    sent = {**drawn, "titles": "gerente de operaciones: 25\nanalista de datos: 20", "band_max": "900000",
            "disqualifiers": "ventas en frío\nguardias nocturnas", "apply": "75", field: value}

    status, hdrs, _ = b.post("/perfil", {"csrf": b.csrf("/perfil"), "p": "test.yaml", **sent})

    assert (status, hdrs["Location"]) == (303, "/perfil?p=test.yaml")
    assert _saved(running) == before
    html = b.get(hdrs["Location"])[2]
    page = _Form.read(html, "/perfil")
    assert page.sends == sent
    assert _marked(page) == [field] and _note(page, field) == reason
    assert f"Corrige «{name}», marcado abajo. No se guardó nada; lo que escribiste sigue aquí." in page.text
    assert ("<details open><summary>Afinar la calificación" in html) is inside_afinar
    assert "aria-invalid" not in b.get(hdrs["Location"])[2]  # shown once: the next visit is the saved profile

    fixed = {**sent, field: {"band_min": "480000", "titles": "gerente de operaciones: 25", "consider": "60"}[field]}
    b.post("/perfil", {"csrf": b.csrf("/perfil"), "p": "test.yaml", **fixed})
    saved = yaml.safe_load((running.profiles / "test.yaml").read_text(encoding="utf-8"))
    assert saved["disqualifiers"] == ["ventas en frío", "guardias nocturnas"] and saved["comp"]["band_max"] == 900000


@pytest.mark.parametrize("change,field,reason,top", [
    ({"fit_ideal": "120"}, "fit_ideal", "Escribe un número entre 5 y 95.",
     "Corrige «Punto ideal de novedad (%)», marcado abajo."),
    ({"fit_w_role": "mucho"}, "fit_w_role", "Escribe un número entre 0 y 100.", "Corrige «Peso del rol», marcado abajo."),
    ({"fit_w_role": "0", "fit_w_strengths": "0", "fit_w_learning": "0"}, None, None,
     "Los pesos del encaje no pueden ser todos cero."),
])
def test_refused_lists_come_back_with_their_weights_ideal_and_tick(running, change, field, reason, top):
    b = running.browser
    role_fit.set_enabled(True)  # the lists form shows only while the fit is on
    before = _saved(running)
    profile_form = _Form.read(b.get("/perfil?p=test.yaml")[2], "/perfil").sends
    sent = {**LISTS, **change}

    status, hdrs, _ = b.post("/perfil/encaje/listas", {"csrf": b.csrf("/perfil"), "p": "test.yaml", **sent})

    assert (status, hdrs["Location"]) == (303, "/perfil?p=test.yaml")
    assert _saved(running) == before
    html = b.get(hdrs["Location"])[2]
    lists = _Form.read(html, "/perfil/encaje/listas")
    assert lists.sends == sent
    assert _marked(lists) == ([field] if field else [])
    if field:
        assert _note(lists, field) == reason
    assert f"{top} No se guardó nada; lo que escribiste sigue aquí." in lists.text
    assert _Form.read(html, "/perfil").sends == profile_form  # the form that was not sent shows what is saved

    b.post("/perfil/encaje/listas", {"csrf": b.csrf("/perfil"), "p": "test.yaml", **LISTS})
    saved = yaml.safe_load((running.profiles / "test.yaml").read_text(encoding="utf-8"))["fit"]
    assert saved["do"] == ["* Analizar datos de operación", "Mejorar procesos de logística"]
    assert (saved["weights"], saved["ideal_new"]) == ({"role": 5, "strengths": 4, "learning": 3}, 40)


def test_a_refused_bienvenida_marks_the_field_and_keeps_what_was_typed(running):
    # The wizard's last step shares the profile form's checks, so it names the field the same way.
    b = running.browser
    sent = _wizard_form(b, pais="MX", ciudades="Monterrey", band_min="480,000 MXN",
                        titles="gerente de operaciones: 25\nanalista de datos: 20")

    status, _, html = b.post("/bienvenida", sent)

    assert status == 200 and not os.path.exists(os.path.join(running.profiles, "datos.yaml"))
    page = _Form.read(html, "/bienvenida")
    assert {k: page.sends[k] for k in ("name", "titles", "skills", "band_min")} == {
        k: sent[k] for k in ("name", "titles", "skills", "band_min")}
    assert _marked(page) == ["band_min"] and _note(page, "band_min") == "Escribe solo el número, sin letras ni signos."
    assert ("Corrige «Rango que buscas: desde», marcado abajo. No se guardó nada; lo que escribiste sigue aquí."
            in page.text)
