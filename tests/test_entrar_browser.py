"""`tooling/entrar_ventana.js` in real headless Chrome, over synthetic sign-in and create-account pages.

Intent (the approved plan for Mis portales): the window types a saved password only into the one visible password field of a sign-in
page and presses that form's Sign In once; a captcha, a code, a two-step page or a wrong password stops it with a word and nothing
is pressed again; a field only robots see is never filled; a create-account page gets a password that meets the page's stated
rules in both fields, and Create Account stays the person's.
"""
import json
import re

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome

pytestmark = needs_chrome
SCRIPT = (EXTENSION.parent / "tooling" / "entrar_ventana.js").read_text(encoding="utf-8")
FUNCTION = "Object.getPrototypeOf(async function () {}).constructor"
SECRET = "Correct-Horse-9!"


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def run(page, world, mode, key=None, account=None):
    """What the window does: the script's text as the body of an async function, called with its three arguments."""
    call = f"new ({FUNCTION})('modo', 'clave', 'cuenta', {json.dumps(SCRIPT)})({json.dumps(mode)}, {json.dumps(key)}, {json.dumps(account)})"
    return page.eval(call, world, wait=True)


def open_page(chrome, name, query=""):
    page = chrome.open((FIXTURES / name).as_uri() + query)
    return page, page.isolated()


def values(page):
    return page.eval("Object.fromEntries([...document.querySelectorAll('input')].map(i => [i.id || i.name, i.value]))")


def test_it_types_into_the_visible_field_and_presses_sign_in_once_and_never_touches_what_only_robots_see(chrome):
    page, world = open_page(chrome, "entrar-base.html")
    assert run(page, world, "leer")["tipo"] == "entrar"
    answer = run(page, world, "entrar", SECRET, "ana@example.com")
    assert answer == {"resultado": "entro"}
    assert page.eval("window.pressed") == 1 and page.eval("window.created") == 0
    assert "resultado" in answer and SECRET not in json.dumps(answer)


def test_the_robot_only_fields_stay_empty_and_the_account_goes_only_into_an_empty_visible_field(chrome):
    page, world = open_page(chrome, "entrar-base.html", "?modo=nada")
    page.eval("document.getElementById('email').value = 'ya@example.com'")
    assert run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "sin_respuesta"
    found = values(page)
    assert found["pw"] == SECRET and found["email"] == "ya@example.com"  # the person's own text is kept
    assert found["hp"] == "" and found["ghost"] == "" and found["hidden_pw"] == ""
    assert page.eval("window.pressed") == 1


def test_the_second_call_of_a_load_presses_nothing(chrome):
    page, world = open_page(chrome, "entrar-base.html", "?modo=mal")
    assert run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "error"}
    assert run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "sin_respuesta"}
    assert page.eval("window.pressed") == 1


def test_a_code_after_sign_in_is_reported_and_the_page_is_left_alone(chrome):
    page, world = open_page(chrome, "entrar-base.html", "?modo=codigo")
    assert run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "codigo"}
    assert page.eval("window.pressed") == 1


@pytest.mark.parametrize("name, kind", [("entrar-captcha.html", "captcha"), ("entrar-codigo.html", "codigo"),
                                        ("entrar-dos-pasos.html", "dos_pasos")])
def test_a_page_that_is_not_a_plain_password_sign_in_is_never_typed_into(chrome, name, kind):
    page, world = open_page(chrome, name)
    assert run(page, world, "leer")["tipo"] == kind
    assert run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == kind
    assert all(not v for v in values(page).values())
    assert (page.eval("window.pressed") or 0) == 0


def test_a_create_account_page_gets_a_password_that_meets_its_stated_rules_in_both_fields_and_nothing_is_pressed(chrome):
    page, world = open_page(chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'")
    seen = run(page, world, "leer")
    assert seen["tipo"] == "crear" and seen["correo"] == "ana@example.com"
    assert seen["reglas"]["min"] == 12 and seen["reglas"]["symbol"] is True
    proposal = run(page, world, "proponer")
    key = proposal["clave"]
    assert len(key) >= 12 and re.search(r"[A-Z]", key) and re.search(r"[a-z]", key) and re.search(r"\d", key) and re.search(r"[!@#$%^&*_-]", key)
    assert all(not v for v in values(page).values() if v != "ana@example.com")  # proposing types nothing
    assert run(page, world, "poner", key) == {"resultado": "creada"}
    found = values(page)
    assert found["pw"] == key and found["pw2"] == key and found["hp_field"] == ""
    assert page.eval("window.created") == 0


def test_a_short_maximum_and_a_page_that_is_not_a_create_page_give_no_password(chrome):
    page, world = open_page(chrome, "entrar-crear.html")
    page.eval("document.getElementById('pw').maxLength = 6")
    assert run(page, world, "proponer") == {"resultado": "no_creada"}
    page, world = open_page(chrome, "entrar-base.html")
    assert run(page, world, "proponer") == {"resultado": "no_creada"}
    assert run(page, world, "poner", SECRET) == {"resultado": "no_creada"}
    assert values(page)["pw"] == ""
