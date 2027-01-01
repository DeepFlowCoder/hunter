"""`tooling/entrar_ventana.js` in real headless Chrome, over synthetic sign-in and create-account pages.

Intent (the approved plan for Mis portales): the window types a saved password only into the one visible password field of a sign-in
page and presses that form's Sign In once; a captcha, a code, a two-step page or a wrong password stops it with a word and nothing
is pressed again; a field only robots see is never filled; a create-account page gets a password that meets the page's stated
rules in both fields, and Create Account stays the person's.
"""
import json
import re
import time

import pytest

from tests.chrome_pipe import EXTENSION, needs_chrome
from tests.support_entrar import NO_STAR_KEY, SECRET, STAR_KEY, TWO_SYMBOLS, open_page, run, unanswered, values
from tests.support_comprobar import panel_texts
from tests.support_form_scripts import WINDOW_JS

pytestmark = needs_chrome
def test_it_types_into_the_visible_field_and_presses_sign_in_once_and_never_touches_what_only_robots_see(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    # What the form holds at the moment it is sent (the page removes it right after), as facts that carry no value.
    page.eval("window.seen = []; document.getElementById('f').addEventListener('submit', () => window.seen.push("
              "document.getElementById('email').value === 'ana@example.com', document.getElementById('pw').value === " + json.dumps(SECRET) + "), true)")
    holds = run(page, world, "leer")["tipo"] == "entrar"
    assert holds
    answer = run(page, world, "entrar", SECRET, "ana@example.com")
    entered = answer == {"resultado": "entro"}
    assert entered
    assert page.eval("window.pressed") == 1 and page.eval("window.created") == 0
    correct = page.eval("window.seen") == [True, True]
    assert correct
    clean = "resultado" in answer and SECRET not in json.dumps(answer)
    assert clean


@pytest.mark.parametrize("change", [
    "document.getElementById('go').setAttribute('formmethod', 'get')",  # the button overrides the form's POST
    "document.getElementById('go').setAttribute('formaction', 'https://elsewhere.example/x')",
    "f.setAttribute('method', ' post')",  # the browser reads that as GET
    "document.getElementById('go').setAttribute('formmethod', 'dialog')",
    "f.method = 'get'",  # a GET sends the password in the address
    "f.setAttribute('action', 'https://elsewhere.example/login')",  # another origin
    "document.head.insertAdjacentHTML('beforeend', '<base href=\"https://elsewhere.example/\">'); f.setAttribute('action', 'login')",  # a base tag moves a relative address
])
def test_a_form_that_sends_elsewhere_or_by_get_gets_nothing_typed(entrar_chrome, change):
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    page.eval(f"(() => {{ const f = document.getElementById('f'); {change}; }})()")
    holds = run(page, world, "leer")["tipo"] == "sin_boton"
    assert holds
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "sin_boton"
    assert holds
    holds = values(page)["pw"] == "" and (page.eval("window.pressed") or 0) == 0
    assert holds


def test_a_page_with_no_form_has_no_sign_in_and_a_page_that_changes_after_typing_is_pressed_never(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    page.eval("(() => { const f = document.getElementById('f'); f.replaceWith(...f.childNodes); })()")
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "sin_boton" and values(page)["pw"] == ""
    assert holds
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    page.eval("document.getElementById('pw').addEventListener('input', () => document.getElementById('go').remove())")
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "sin_pulsar"}
    assert holds
    assert (page.eval("window.pressed") or 0) == 0  # the password reached its field: the line says so
    holds = values(page)["pw"] == SECRET  # and that is what the outcome word stands for
    assert holds
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    page.eval("document.getElementById('email').addEventListener('input', () => document.getElementById('go').remove())")
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "tras_correo"}
    assert holds
    holds = values(page)["pw"] == "" and values(page)["email"] == "ana@example.com"  # the email is written, the password is not
    assert holds
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    page.eval("document.body.insertAdjacentHTML('beforeend', '<button type=submit form=f formmethod=get id=out>Sign In</button>')")
    holds = run(page, world, "leer")["tipo"] == "sin_boton"  # a second Sign In attached from outside the tag is not the one Sign In
    assert holds


def test_the_robot_only_fields_stay_empty_and_the_account_goes_only_into_an_empty_visible_field(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    unanswered(page, world)
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "sin_respuesta"
    assert holds
    found = values(page)
    typed = found["pw"] == SECRET and found["email"] == "ana@example.com"  # an empty visible email gets the saved account
    assert typed
    traps_empty = found["hp"] == "" and found["ghost"] == "" and found["hidden_pw"] == ""
    assert traps_empty
    assert page.eval("window.pressed") == 1


def test_a_page_that_already_shows_another_email_is_left_alone(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    page.eval("document.getElementById('email').value = 'otra@example.com'")
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "otra_cuenta"}
    assert holds
    holds = values(page)["pw"] == "" and values(page)["email"] == "otra@example.com" and (page.eval("window.pressed") or 0) == 0
    assert holds
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    page.eval("document.getElementById('email').value = 'Ana@Example.com'")  # the same account, written differently
    unanswered(page, world)
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "sin_respuesta" and page.eval("window.pressed") == 1
    assert holds


@pytest.mark.parametrize("hide", [
    "document.getElementById('pw').parentElement.style.opacity = 0",
    "document.getElementById('pw').setAttribute('aria-label', 'This field is for robots only')",
    "document.getElementById('pw').closest('form').inert = true",
])
def test_a_password_field_only_robots_or_nobody_can_use_is_never_typed_into(entrar_chrome, hide):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval(hide)
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] in ("sin_campo", "dos_pasos")
    assert holds
    holds = all(not v for v in values(page).values()) and (page.eval("window.pressed") or 0) == 0
    assert holds


def test_only_a_sign_in_button_of_the_passwords_own_form_that_sends_to_this_page_is_pressed(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('go').remove(); document.body.insertAdjacentHTML('beforeend', "
              "'<form id=other><button type=submit id=elsewhere>Sign In</button></form>')")
    holds = run(page, world, "leer")["tipo"] == "sin_boton"  # the only Sign In belongs to another form
    assert holds
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.body.insertAdjacentHTML('beforeend', '<form id=other2></form>'); "
              "document.getElementById('go').setAttribute('form', 'other2')")  # inside the form, but owned by another
    holds = run(page, world, "leer")["tipo"] == "sin_boton"
    assert holds
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('go').remove(); document.body.insertAdjacentHTML('beforeend', "
              "'<form id=other><button type=submit id=elsewhere>Sign In</button></form>')")
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "sin_boton" and values(page)["pw"] == ""
    assert holds
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('f').action = 'https://evil.example/collect'")
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "sin_boton"
    assert holds
    holds = values(page)["pw"] == "" and (page.eval("window.pressed") or 0) == 0
    assert holds


def test_a_code_or_an_error_already_on_the_page_stops_it_even_beside_a_password(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('f').insertAdjacentHTML('beforeend', '<input name=otp autocomplete=one-time-code aria-label=\"Verification code\">')")
    holds = run(page, world, "leer")["tipo"] == "codigo"
    assert holds
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "codigo"} and values(page)["pw"] == ""
    assert holds
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.body.insertAdjacentHTML('beforeend', '<div role=alert>The email or password is incorrect.</div>')")
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "error"}
    assert holds
    assert (page.eval("window.pressed") or 0) == 0


def test_the_second_call_of_a_load_presses_nothing(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=mal")
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "error"}
    assert holds
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "sin_respuesta"}
    assert holds
    assert page.eval("window.pressed") == 1


def test_a_code_after_sign_in_is_reported_and_the_page_is_left_alone(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=codigo")
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "codigo"}
    assert holds
    assert page.eval("window.pressed") == 1


@pytest.mark.parametrize("name, kind", [("entrar-captcha.html", "captcha"), ("entrar-codigo.html", "codigo"),
                                        ("entrar-dos-pasos.html", "dos_pasos")])
def test_a_page_that_is_not_a_plain_password_sign_in_is_never_typed_into(entrar_chrome, name, kind):
    page, world = open_page(entrar_chrome, name)
    holds = run(page, world, "leer")["tipo"] == kind
    assert holds
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == kind
    assert holds
    holds = all(not v for v in values(page).values())
    assert holds
    assert (page.eval("window.pressed") or 0) == 0


def test_a_create_account_page_gets_a_password_that_meets_its_stated_rules_in_both_fields_and_nothing_is_pressed(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'")
    seen = run(page, world, "leer")
    assert seen["tipo"] == "crear" and seen["correo"] == "ana@example.com"
    assert seen["reglas"]["min"] == 12 and seen["reglas"]["symbol"] is True
    proposal = run(page, world, "proponer")
    key = proposal["clave"]
    strong = len(key) >= 12 and bool(re.search(r"[A-Z]", key) and re.search(r"[a-z]", key) and re.search(r"\d", key) and re.search(r"[!@#$%^&*_-]", key))
    assert strong
    holds = all(not v for v in values(page).values() if v != "ana@example.com")  # proposing types nothing
    assert holds
    holds = run(page, world, "comprobar", key, "ana@example.com") == {"resultado": "ok"}
    assert holds
    holds = run(page, world, "poner", key, "otra@example.com") == {"resultado": "no_creada"}  # the email is not the one offered
    assert holds
    holds = run(page, world, "comprobar", "short", "ana@example.com") == {"resultado": "no_creada"}  # a value the page's rules refuse
    assert holds
    holds = all(not v for v in values(page).values() if v != "ana@example.com")
    assert holds
    holds = run(page, world, "poner", key, "ana@example.com") == {"resultado": "creada"}
    assert holds
    found = values(page)
    both = found["pw"] == key and found["pw2"] == key and found["hp_field"] == ""
    assert both
    assert page.eval("window.created") == 0


def test_a_short_maximum_and_a_page_that_is_not_a_create_page_give_no_password(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('pw').maxLength = 6")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds
    page, world = open_page(entrar_chrome, "entrar-base.html")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds
    holds = run(page, world, "poner", SECRET) == {"resultado": "no_creada"}
    assert holds
    holds = values(page)["pw"] == ""
    assert holds


def test_two_password_fields_are_a_create_account_only_in_one_form_with_an_email_and_no_password_change(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'")
    holds = run(page, world, "leer")["tipo"] == "crear"
    assert holds
    page.eval("document.getElementById('pw2').setAttribute('form', 'nowhere'); "
              "document.body.insertAdjacentHTML('beforeend', '<form id=x></form>'); document.getElementById('x').append(document.getElementById('pw2'))")
    holds = run(page, world, "leer")["tipo"] == "ninguno"  # the two fields belong to different forms
    assert holds
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.body.insertAdjacentHTML('beforeend', '<p>Enter your current password and change password</p>')")
    holds = run(page, world, "leer")["tipo"] == "ninguno"
    assert holds


def test_a_rule_the_script_cannot_check_is_never_offered_a_password_and_a_page_that_changes_after_the_offer_is_not_written(entrar_chrome):
    for words in ["The password must not contain your email.", "It must be exactly 8 characters.", "Password length: 10–12 characters.", "Use at least 2 numbers.", "No consecutive repeated characters."]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval(f"document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', '<p>{words}</p>')")
        holds = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert holds, words
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'")
    key = run(page, world, "proponer")["clave"]
    page.eval("document.getElementById('pw').maxLength = 12; document.getElementById('f').insertAdjacentHTML('beforeend', '<p>Use at most 10 characters.</p>')")
    holds = run(page, world, "poner", key, "ana@example.com") == {"resultado": "no_creada"}  # the page now says something else
    assert holds
    holds = values(page)["pw"] == ""
    assert holds
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'")
    key = run(page, world, "proponer")["clave"]
    page.eval("document.getElementById('pw').addEventListener('input', () => { document.getElementById('pw2').style.display = 'none'; })")
    # The first field's events hid the second: the first holds the password, and that is said instead of «nothing written».
    holds = run(page, world, "poner", key, "ana@example.com") == {"resultado": "parcial"}
    assert holds
    holds = values(page)["pw"] == key and values(page)["pw2"] == ""
    assert holds
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'")
    key = run(page, world, "proponer")["clave"]
    page.eval("""document.getElementById('pw').addEventListener('input', () => { const f = document.getElementById('f'), c = document.getElementById('pw2').cloneNode(true);
      document.getElementById('pw2').replaceWith(c); });""")
    holds = run(page, world, "poner", key, "ana@example.com") == {"resultado": "incierta"}  # another control took the place of the second: nothing can be certified
    assert holds
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'")
    key = run(page, world, "proponer")["clave"]
    page.eval("document.getElementById('f').insertAdjacentHTML('beforeend', '<p>The password must not contain your email.</p>')")
    holds = run(page, world, "comprobar", key, "ana@example.com") == {"resultado": "no_creada"}  # a condition it cannot check appeared
    assert holds


def test_a_password_rule_the_script_cannot_read_or_meet_gives_no_password(entrar_chrome):
    for change in ["document.getElementById('pw').pattern = '(['", "document.getElementById('pw').minLength = 90",
                   "document.getElementById('pw').pattern = '[a-z]{3}'"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.getElementById('email').value = 'ana@example.com'")
        page.eval(change)
        holds = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert holds, change
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('pw2').maxLength = 13")
    holds = len(run(page, world, "proponer")["clave"]) <= 13  # the second field's own limit counts too
    assert holds


BRIDGE = (EXTENSION.parent / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")
NATIVE = "window.asked = []; window.webkit = {messageHandlers: {hunter: {postMessage: (m) => { if (m.type === 'entrar') window.asked.push(m.paso); return Promise.resolve({ok: false, quiet: true}); }}}};"


def looks(page):
    page.eval(NATIVE)
    page.eval(WINDOW_JS)
    page.eval(BRIDGE)
    page.wait("window.asked.length >= 1")
    return page


def test_the_window_bridge_asks_for_a_sign_in_a_code_a_captcha_and_a_create_account_typed_email_but_not_for_a_plain_page(entrar_chrome):
    page, _ = open_page(entrar_chrome, "entrar-base.html")
    assert looks(page).eval("window.asked") == ["pedir"]
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    assert looks(page).eval("window.asked") == ["pedir"]  # an email-only first step of a sign-in is looked at, so the stop can happen
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    page.eval("document.querySelector('h1').remove()")
    page.eval(NATIVE)
    page.eval(WINDOW_JS)
    page.eval(BRIDGE)
    page.eval("new Promise((done) => setTimeout(done, 700))", wait=True)
    assert page.eval("window.asked") == []  # an email field on a page that does not say sign in is not one
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    # A «Sign in» link far from a short form (a menu of a long page) does not make the form a sign-in's first step.
    page.eval("document.querySelector('h1').remove(); document.body.insertAdjacentHTML('afterbegin', '<nav>Sign in</nav><p>' + 'Apply to this role. '.repeat(60) + '</p>')")
    page.eval(NATIVE)
    page.eval(WINDOW_JS)
    page.eval(BRIDGE)
    page.eval("new Promise((done) => setTimeout(done, 700))", wait=True)
    assert page.eval("window.asked") == []
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")  # the same first step whose email says nothing by its name or purpose: the type alone makes it the account
    page.eval("const m = document.getElementById('email'); m.removeAttribute('autocomplete'); m.id = 'f1'; m.name = 'f1'")
    assert looks(page).eval("window.asked") == ["pedir"]
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")  # an application form with a neutral email and only a secondary «Sign in» link is no sign-in
    page.eval("document.querySelector('h1').remove(); const m = document.getElementById('email'); m.removeAttribute('autocomplete'); m.id = 'f1'; m.name = 'f1'; "
              "document.getElementById('f').insertAdjacentHTML('afterbegin', '<a href=#>Already applied? Sign in</a>')")
    page.eval(NATIVE)
    page.eval(WINDOW_JS)
    page.eval(BRIDGE)
    page.eval("new Promise((done) => setTimeout(done, 700))", wait=True)
    assert page.eval("window.asked") == []
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")  # the same link in a form whose email declares itself: one criterion for every candidate
    page.eval("document.querySelector('h1').remove(); document.getElementById('f').insertAdjacentHTML('afterbegin', '<a href=#>Already applied? Sign in</a>')")
    page.eval(NATIVE)
    page.eval(WINDOW_JS)
    page.eval(BRIDGE)
    page.eval("new Promise((done) => setTimeout(done, 700))", wait=True)
    assert page.eval("window.asked") == []
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")  # a submit input that says Sign In by its value alone is the form's own action
    page.eval("document.querySelector('h1').remove(); document.getElementById('go').outerHTML = '<input type=submit value=\"Sign In\">'")
    assert looks(page).eval("window.asked") == ["pedir"]
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")  # a visible «Sign in» title inside the form, whose submit says Continue, is the form's own heading
    page.eval("document.querySelector('h1').remove(); const f = document.getElementById('f'); f.insertAdjacentHTML('afterbegin', '<h2>Sign in</h2>'); document.getElementById('go').textContent = 'Continue'")
    assert looks(page).eval("window.asked") == ["pedir"]
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")  # the sign-in words of the script, whole: «Acceder» counts, «Signing bonus» does not
    page.eval("document.querySelector('h1').remove(); document.getElementById('f').insertAdjacentHTML('afterbegin', '<h2>Acceder</h2>'); document.getElementById('go').textContent = 'Continue'")
    assert looks(page).eval("window.asked") == ["pedir"]
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    page.eval("document.querySelector('h1').remove(); document.getElementById('f').insertAdjacentHTML('afterbegin', '<h2>Signing bonus</h2>'); document.getElementById('go').textContent = 'Continue'")
    page.eval(NATIVE)
    page.eval(WINDOW_JS)
    page.eval(BRIDGE)
    page.eval("new Promise((done) => setTimeout(done, 700))", wait=True)
    assert page.eval("window.asked") == []
    for hide in ("document.querySelector('h1').style.visibility = 'hidden'", "document.getElementById('go').style.visibility = 'hidden'"):
        page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")  # a hidden heading or a hidden submit that keeps its width says nothing
        page.eval("document.getElementById('go').textContent = 'Sign in'" if "'go'" in hide else "void 0")
        page.eval(hide + "; " + ("document.querySelector('h1').remove()" if "'go'" in hide else "document.getElementById('go').textContent = 'Next'"))
        page.eval(NATIVE)
        page.eval(WINDOW_JS)
        page.eval(BRIDGE)
        page.eval("new Promise((done) => setTimeout(done, 700))", wait=True)
        assert page.eval("window.asked") == []
    page, _ = open_page(entrar_chrome, "entrar-codigo.html")
    assert looks(page).eval("window.asked") == ["pedir"]  # a code prompt without a password still gets one look
    page, _ = open_page(entrar_chrome, "entrar-crear.html")
    looks(page)
    page.eval("const e = document.getElementById('email'); e.value = 'ana@example.com'; e.dispatchEvent(new Event('change', {bubbles: true}))")
    page.wait("window.asked.length === 2")  # the typed email is a new shape of the page: the window looks again


def test_a_sign_up_form_with_any_control_that_sends_elsewhere_is_left_to_the_person(entrar_chrome):
    for extra in ['<button type=submit formaction="https://evil.example/x">Continuar</button>',
                  '<button type=submit formmethod=get>Continuar</button>']:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval(f"document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', '{extra}')")
        holds = run(page, world, "leer") == {"tipo": "ninguno"}
        assert holds, extra
        holds = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert holds


def test_an_image_button_that_sends_elsewhere_leaves_the_sign_up_to_the_person(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', '<input type=image src=data: formaction=\"https://evil.example/x\">')")
    holds = run(page, world, "leer") == {"tipo": "ninguno"}
    assert holds


def test_a_second_field_that_is_replaced_by_its_own_events_is_not_declared_created(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'")
    key = run(page, world, "proponer")["clave"]
    page.eval("""document.getElementById('pw2').addEventListener('input', () => { const c = document.getElementById('pw').cloneNode(true);
      document.getElementById('pw').replaceWith(c); });""")
    holds = run(page, world, "poner", key, "ana@example.com") == {"resultado": "incierta"}
    assert holds


def test_a_password_only_page_is_the_later_step_of_a_staged_sign_in_and_stays_manual(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.querySelectorAll('input:not([type=password])').forEach((el) => el.remove())")
    holds = run(page, world, "leer") == {"tipo": "dos_pasos"}
    assert holds
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "dos_pasos"}
    assert holds
    holds = values(page)["pw"] == ""
    assert holds


def test_a_count_of_ten_digits_is_a_condition_it_cannot_check(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', '<p>Use at least 10 digits.</p>')")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds


def test_a_page_that_states_a_condition_the_script_cannot_check_gives_no_password(entrar_chrome):
    for sentence in ["Password must include a tilde (~).", "Your password should contain a vowel.", "La contraseña debe incluir un emoji."]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', " + json.dumps(f"<p>{sentence}</p>") + ")")
        holds = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert holds, sentence
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # the page's own stated rules (length, a letter, a number, a symbol) are all checked
    page.eval("document.getElementById('email').value = 'ana@example.com'")
    holds = run(page, world, "proponer")["resultado"] == "propuesta"
    assert holds


def test_a_sign_sentence_or_a_figure_nobody_checks_gives_no_password_and_a_postal_code_is_no_sign_in_code(entrar_chrome):
    for sentence in ["Password must include +.", "Password must contain 24 digits.", "Password must be 8-64 long."]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', " + json.dumps(f"<p>{sentence}</p>") + ")")
        holds = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert holds, sentence
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('f').insertAdjacentHTML('beforeend', '<input name=\"codigo_postal\" type=text>')")
    holds = run(page, world, "leer") == {"tipo": "entrar"}  # «código postal» is not a code prompt
    assert holds


TYPES = "window.types = []; window.asked = []; window.webkit = {messageHandlers: {hunter: {postMessage: (m) => { window.types.push(m.type); if (m.type === 'entrar') window.asked.push(m.paso); return Promise.resolve({ok: false, quiet: true}); }}}};"


def bridge_on(page):
    page.eval(TYPES)
    page.eval(WINDOW_JS)
    page.eval(BRIDGE)
    page.eval("new Promise((done) => setTimeout(done, 900))", wait=True)
    return page.eval("window.types")


def test_an_application_form_with_a_postal_code_and_a_far_sign_in_link_is_filled_and_a_visible_captcha_stops_the_ordinary_fill(entrar_chrome):
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    page.eval("document.querySelector('h1').remove(); document.body.insertAdjacentHTML('afterbegin', '<nav><a href=#>Sign in</a></nav>'); "
              "document.getElementById('f').insertAdjacentHTML('afterbegin', '<label>Full name <input name=full_name type=text></label><input name=codigo_postal type=text>')")
    types = bridge_on(page)
    assert "enviar" in types and "entrar" not in types, types  # the ordinary fill starts; no sign-in look is asked
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    page.eval("document.querySelector('h1').remove(); document.getElementById('f').insertAdjacentHTML('afterbegin', "
              "'<label>Full name <input name=full_name type=text></label><div class=g-recaptcha style=\"width:304px;height:78px\">captcha</div>')")
    types = bridge_on(page)
    assert "enviar" not in types and "entrar" in types, types  # a visible challenge: looked at, never filled


@pytest.mark.parametrize("edit,signs_in", [
    ("go.innerHTML = '<span style=display:none>Sign In </span>Submit'", False),
    ("go.setAttribute('value', 'Sign In'); go.textContent = 'Submit'", False),
    ("document.body.insertAdjacentHTML('beforeend', '<span id=nm>Submit</span>'); go.setAttribute('aria-labelledby', 'nm'); go.textContent = 'Sign In'", True),
    ("go.setAttribute('aria-label', 'Submit'); go.textContent = 'Sign In'", True),
    ("go.outerHTML = '<input id=go type=submit>'", False),
    ("go.textContent = 'Sign In'", True),
])
def test_a_submit_showing_sign_in_words_stops_the_ordinary_fill_whatever_its_accessible_name_and_one_showing_none_lets_it_start(entrar_chrome, edit, signs_in):
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    page.eval("document.querySelector('h1').remove(); document.getElementById('f').insertAdjacentHTML('afterbegin', '<label>Full name <input name=full_name type=text></label>'); "
              "const go = document.getElementById('go'); " + edit)
    types = bridge_on(page)
    holds = ("entrar" in types and "enviar" not in types) if signs_in else ("enviar" in types and "entrar" not in types)  # fill or look, never both
    assert holds, types


def test_two_stated_minimums_or_a_bare_sign_give_no_password(entrar_chrome):
    for sentence in ["Password must include ?", "At least 8 characters. At least 12 characters."]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', " + json.dumps(f"<p>{sentence}</p>") + ")")
        holds = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert holds, sentence


def moved_form_page(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'")
    key = run(page, world, "proponer")["clave"]
    page.eval("""document.getElementById('pw').addEventListener('input', () => { const g = document.createElement('form'); g.id = 'g'; g.method = 'post';
      document.body.append(g); const m = document.createElement('input'); m.type = 'email'; m.autocomplete = 'username'; m.value = 'ana@example.com';
      const b = document.createElement('button'); b.textContent = 'Create Account'; g.append(m, document.getElementById('pw'), document.getElementById('pw2'), b); }, { once: true });""")
    # Every press or send from either form is counted; a send is cancelled so a press cannot navigate away from the count.
    page.eval("window.pressedAny = 0; document.addEventListener('click', (e) => { if (e.target.closest('button, input[type=submit]')) window.pressedAny += 1; }, true); "
              "document.addEventListener('submit', (e) => { e.preventDefault(); window.pressedAny += 1; }, true);")
    return page, world, key


def test_both_fields_moved_together_into_another_form_are_never_certified_as_one_field(entrar_chrome):
    page, world, key = moved_form_page(entrar_chrome)
    holds = run(page, world, "poner", key, "ana@example.com") == {"resultado": "incierta"}
    assert holds
    # Observed, not inferred from the word: the second field was never written and no control of either form was pressed or sent.
    untouched = page.eval("document.getElementById('pw2').value") == "" and page.eval("window.created") == 0 and page.eval("window.pressedAny") == 0
    assert untouched


def test_a_visible_funcaptcha_frame_is_a_challenge_for_the_bridge_and_a_challenge_that_appears_while_the_fill_waits_writes_nothing(entrar_chrome):
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    page.eval("document.querySelector('h1').remove(); document.getElementById('f').insertAdjacentHTML('afterbegin', "
              "'<label>Full name <input name=full_name type=text></label><iframe src=\"about:blank#funcaptcha\" style=\"width:304px;height:78px\"></iframe>')")
    types = bridge_on(page)
    assert "enviar" not in types and "entrar" in types, types
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    page.eval("document.querySelector('h1').remove(); document.getElementById('f').insertAdjacentHTML('afterbegin', "
              "'<label>Full name <input name=full_name type=text></label>')")
    page.eval("""window.types = []; window.webkit = {messageHandlers: {hunter: {postMessage: (m) => { window.types.push(m.type);
      if (m.type !== 'fill') return Promise.resolve({ok: false, quiet: true});
      return new Promise((done) => setTimeout(() => done({ok: true, fields: m.fields.map((d) => ({...d, action: 'fill', value: 'ZZZ'})), vacancy: 'v'}), 600)); }}}};""")
    page.eval(WINDOW_JS)
    page.eval(BRIDGE)
    page.eval("new Promise((done) => setTimeout(done, 200))", wait=True)
    page.eval("document.getElementById('f').insertAdjacentHTML('afterbegin', '<div class=g-recaptcha style=\"width:304px;height:78px\">captcha</div>')")
    page.eval("new Promise((done) => setTimeout(done, 1500))", wait=True)
    assert "fill" in page.eval("window.types") and page.eval("document.querySelector('[name=full_name]').value") == ""


@pytest.mark.parametrize("challenge, expected", [(False, 1), (True, 0)])
def test_a_resume_delivery_already_waiting_is_never_made_by_the_page_itself_once_a_challenge_shows(entrar_chrome, challenge, expected):
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    page.eval("document.querySelector('h1').remove(); document.getElementById('f').insertAdjacentHTML('afterbegin', "
              "'<label>Full name <input name=full_name type=text></label><label>Resume <input type=file name=resume id=cv></label>')")
    page.eval("""window.types = []; window.webkit = {messageHandlers: {hunter: {postMessage: (m) => { window.types.push(m.type);
      if (m.type === 'attach') return new Promise((done) => setTimeout(() => done({handed: false}), 600));
      if (m.type !== 'fill') return Promise.resolve({ok: false, quiet: true});
      const cv = m.fields.find((d) => d.kind === 'file');
      return Promise.resolve({ok: true, vacancy: 'v', file: {name: 'cv.pdf', data: btoa('%PDF-1.4')}, fields: [{...cv, action: 'file', which: 'resume'}]}); }}}};""")
    page.eval(WINDOW_JS)
    page.eval(BRIDGE)
    page.eval("new Promise((done) => setTimeout(done, 300))", wait=True)
    if challenge:  # the delivery is already waiting on the window when the challenge shows
        page.eval("document.getElementById('f').insertAdjacentHTML('afterbegin', '<div class=g-recaptcha style=\"width:304px;height:78px\">captcha</div>')")
    page.eval("new Promise((done) => setTimeout(done, 1500))", wait=True)
    assert "attach" in page.eval("window.types") and page.eval("document.getElementById('cv').files.length") == expected


RESUME_PAGE = ("document.querySelector('h1').remove(); document.getElementById('f').insertAdjacentHTML('afterbegin', "
               "'<label>Full name <input name=full_name type=text></label><label>Resume <input type=file name=resume id=cv></label>')")
RESUME_NATIVE = """window.types = []; window.stops = 0; window.tokens = []; window.picked = 0; HTMLInputElement.prototype.showPicker = function () { window.picked += 1; };
  window.webkit = {messageHandlers: {hunter: {postMessage: (m) => { window.types.push(m.type); if (m.stop) window.stops += 1;
  if (m.type === 'attach') { window.tokens.push(m.token); return new Promise((done) => { window.releaseAttach = () => done({handed: false}); }); }
  if (m.type !== 'fill') return Promise.resolve({ok: false, quiet: true});
  const cv = m.fields.find((d) => d.kind === 'file');
  return Promise.resolve({ok: true, vacancy: 'v', agente: true, file: {name: 'cv.pdf', data: btoa('%PDF-1.4')}, fields: [{...cv, action: 'file', which: 'resume'}]}); }}}};"""
CHALLENGE = "document.getElementById('f').insertAdjacentHTML('afterbegin', '<div class=g-recaptcha style=\"width:304px;height:78px\">captcha</div>')"
# The hand-off is really asked for (its token exists) and kept pending, so what follows is judged on that request.
ASKED = "new Promise((done) => { const t = setInterval(() => { if (window.tokens.length) { clearInterval(t); done(); } }, 20); })"


def resume_page(entrar_chrome):
    page, _ = open_page(entrar_chrome, "entrar-dos-pasos.html")
    page.eval(RESUME_PAGE)
    page.eval(RESUME_NATIVE)
    page.eval(WINDOW_JS)
    page.eval(BRIDGE)
    page.eval(ASKED, wait=True)
    assert page.eval("window.tokens.length") == 1
    return page


@pytest.mark.parametrize("challenge", [False, True])
def test_a_challenge_after_the_cv_was_requested_keeps_the_window_from_opening_the_picker(entrar_chrome, challenge):
    page = resume_page(entrar_chrome)
    token = page.eval("window.tokens[0]")
    if challenge:
        page.eval(CHALLENGE)
    # The window's own call arrives only now: with a challenge on screen it opens nothing, without one it opens the picker.
    assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is (not challenge)
    assert page.eval("window.picked") == (0 if challenge else 1)
    page.eval("window.releaseAttach()")  # the hand-off ends only now, expressly


@pytest.mark.parametrize("challenge", [False, True])
def test_a_challenge_notice_already_on_the_panel_survives_a_fill_that_stops_at_the_challenge(entrar_chrome, challenge):
    page = resume_page(entrar_chrome)
    page.eval("HunterPuente.result('Aviso que debe quedarse en el panel.')")
    if challenge:
        page.eval(CHALLENGE)
    page.eval("window.releaseAttach()")  # the pending hand-off ends now, so the fill goes on (or stops) from here
    # The fill is over when the agent is really asked (ordinary page) or when the panel shows this route's summary: nothing filled and
    # the one pending CV left to the person (a challenge). Bounded by 200 attempts of 25 ms plus the browser's own time per attempt.
    def over():
        if not challenge:
            return "agent" in page.eval("window.types")
        return any("Llené 0" in text and "Te tocan 1" in text for text in panel_texts(page))
    for _ in range(200):
        if over():
            break
        time.sleep(0.025)
    finished = over()
    assert finished
    asked = "agent" in page.eval("window.types")  # with the agent enabled, an ordinary fill goes on to ask it
    assert asked is (not challenge)
    assert ("Aviso que debe quedarse en el panel." in panel_texts(page)) or not challenge


COUNT = ("window.pressedAny = 0; document.addEventListener('click', (e) => { if (e.target.closest('button, input[type=submit]')) window.pressedAny += 1; }, true); "
         "document.addEventListener('submit', (e) => { e.preventDefault(); window.pressedAny += 1; }, true);")
# The same mail field, password field and button, moved together into a new form: the forms differ, the controls are the same references.
MOVE = ("(() => { const g = document.createElement('form'); g.id = 'g'; g.method = 'post'; document.body.append(g); "
        "g.append(document.getElementById('email'), document.getElementById('pw'), document.getElementById('go')); })()")


@pytest.mark.parametrize("on, expected, password_typed", [("email", "tras_correo", False), ("pw", "sin_pulsar", True)])
def test_a_page_that_moves_the_same_controls_into_another_form_is_never_pressed(entrar_chrome, on, expected, password_typed):
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    page.eval(COUNT)
    page.eval(f"document.getElementById('{on}').addEventListener('input', () => {MOVE}, {{ once: true }})")
    answer = run(page, world, "entrar", SECRET, "ana@example.com")
    as_expected = answer["resultado"] == expected
    assert as_expected
    untouched = page.eval("window.pressedAny") == 0 and (page.eval("window.pressed") or 0) == 0
    assert untouched
    has_password = values(page)["pw"] != ""
    assert has_password is password_typed  # before the email's reaction nothing of the password was written; after it, only typed


def test_a_page_that_adds_a_second_password_field_after_the_email_is_never_pressed(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    page.eval(COUNT)
    page.eval("document.getElementById('email').addEventListener('input', () => document.getElementById('f').insertAdjacentHTML('beforeend', '<input type=password name=extra>'), { once: true })")
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "tras_correo"
    assert holds
    untouched = page.eval("window.pressedAny") == 0 and (page.eval("window.pressed") or 0) == 0
    assert untouched
    typed = page.eval("[document.getElementById('pw'), document.querySelector('[name=extra]')].map((el) => el && el.value)")
    empty = typed == ["", ""]  # the password reached neither of the two fields
    assert empty


def test_a_page_that_changes_the_password_after_it_was_typed_is_never_pressed(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html", "?modo=nada")
    page.eval(COUNT)
    page.eval("document.getElementById('pw').addEventListener('input', () => { document.getElementById('pw').value = ''; })")
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "sin_pulsar"}
    assert holds
    untouched = page.eval("window.pressedAny") == 0 and (page.eval("window.pressed") or 0) == 0
    assert untouched


def test_a_requirement_written_in_a_label_a_legend_or_a_copy_is_never_skipped(entrar_chrome):
    for html in ["<label>Password must include a tilde (~)</label>",
                 "<p>Password requirements:</p><p>One uppercase letter</p><legend>A tilde (~)</legend>",
                 "<p>Password requirements:</p><p>One uppercase letter</p><p>A tilde (~)</p><label for=pw>A tilde (~)</label>",
                 "<p>Password requirements:</p><p>One uppercase letter</p><label for=pw>A tilde (~)</label>",
                 "<p>Password requirements:</p><p>One uppercase letter</p><a href=#x>A tilde (~)</a>"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.querySelector('#f p')?.remove(); document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', " + json.dumps(html) + ")")
        holds = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert holds, html


def test_a_button_that_explains_a_rule_or_hides_a_copy_of_it_never_accounts_for_a_condition(entrar_chrome):
    for html in ["<p>Password requirements:</p><p>One uppercase letter</p><button type=button>A tilde (~)</button>",
                 "<p>Password requirements:</p><p>One uppercase letter</p><p>A tilde (~)</p><button type=button hidden>A tilde (~)</button>"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.querySelector('#f p')?.remove(); document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', " + json.dumps(html) + ")")
        refused = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert refused, html


def test_a_length_given_outside_any_list_or_outside_the_form_is_never_skipped(entrar_chrome):
    for html, outside in [("<p>Use 24 or more characters</p>", ""),
                          ("", "<p id=tip>Use 24 or more characters</p>"),
                          ("", "<p id=tip>A tilde (~)</p>"),
                          ("<p id=tip>A tilde (~)</p>", "")]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.querySelector('#f p')?.remove(); document.getElementById('email').value = 'ana@example.com'; "
                  "document.getElementById('pw').setAttribute('aria-describedby', 'tip'); document.getElementById('f').insertAdjacentHTML('beforeend', " + json.dumps(html) + "); "
                  "document.body.insertAdjacentHTML('beforeend', " + json.dumps(outside) + ")")
        refused = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert refused, (html, outside)


def test_two_fields_pointing_to_the_same_outside_paragraph_count_its_one_minimum_once(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.querySelector('#f p')?.remove(); document.getElementById('email').value = 'ana@example.com'; "
              "for (const id of ['pw', 'pw2']) document.getElementById(id).setAttribute('aria-describedby', 'tip'); "
              "document.body.insertAdjacentHTML('beforeend', '<p id=tip>At least 24 characters</p>')")
    offered = run(page, world, "proponer")
    long_enough = offered.get("resultado") == "propuesta" and len(offered.get("clave", "")) >= 24
    assert long_enough
    untouched = (page.eval("window.created") or 0) == 0
    assert untouched


def test_a_requirements_block_is_read_whole_and_a_zero_maxlength_gives_no_password(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', '<p>Password requirements:<br>A tilde (~)</p>')")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}  # the line after the heading has no cue word of its own
    assert holds
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.querySelector('#f p').remove(); document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', "
              "'<p>Password requirements:<br>At least 12 characters<br>One uppercase letter<br>One number<br>One special character</p>')")
    holds = run(page, world, "proponer")["resultado"] == "propuesta"  # a block fully explained is still offered
    assert holds
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # a paragraph break between the heading and its first condition keeps the block open
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', "
              "'<p>Password requirements:</p><p>A tilde (~)</p>')")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # a second paragraph break inside the list keeps reading it
    page.eval("document.querySelector('#f p').remove(); document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', "
              "'<p>Password requirements:</p><p>One uppercase letter</p><p>A tilde (~)</p>')")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # a form read only up to the limit is never taken as fully read
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', "
              "'<p>' + 'word '.repeat(1300) + '</p>')")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('pw').setAttribute('maxlength', '0')")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds


def test_a_list_of_allowed_characters_that_is_not_symbols_and_a_stated_maximum_of_zero_give_no_password(entrar_chrome):
    for sentence in ["Allowed characters: 0123456789", "Allowed characters: 0123456789!", "Allowed characters: !@#", "Caracteres permitidos: !@#", "Disallowed special characters: !@#", "Not allowed special characters: !@#", "Símbolos no permitidos: !@#", "Prohibited special characters: !@#", "Allowed special characters: !@# (at most one)", "Password: digits are forbidden", "Allowed special characters: !@#<br>(at most one)", "Allowed special characters: !@#</p><p>(at most one)", "Allowed special characters: !@#</p><p>At most 20 characters and at most one special character", "At most one special character", "Caracteres permitidos: abc!", "Password must have at most 0 characters.", "Máximo de 0 caracteres"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', " + json.dumps(f"<p>{sentence}</p>") + ")")
        holds = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert holds, sentence
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # an affirmative list labelled as symbols is still read and offered
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', '<p>Allowed special characters: !@#</p>')")
    offered = run(page, world, "proponer")
    only_listed = offered.get("resultado") == "propuesta" and all(c.isalnum() or c in "!@#" for c in offered.get("clave", "")) and any(c in "!@#" for c in offered.get("clave", ""))
    assert only_listed  # the same list under a label that says «special» limits only the symbols, and the offer keeps to them


def test_a_terms_checkbox_does_not_stop_a_verifiable_proposal_and_a_modified_symbol_list_is_never_checked_by_guess(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', '<label><input type=checkbox id=tc> I accept the terms and conditions</label>')")
    offered = run(page, world, "proponer")
    offered_still = offered.get("resultado") == "propuesta"
    assert offered_still
    untouched = page.eval("document.getElementById('tc').checked") is False
    assert untouched  # the terms stay the person's
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # the same list with a modifier nobody checks: a revalidation with two symbols is refused too
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('beforeend', '<p>Allowed special characters: !@# (at most one)</p>')")
    two = TWO_SYMBOLS
    refused = run(page, world, "comprobar", two, "ana@example.com") == {"resultado": "no_creada"}
    assert refused


def test_text_about_something_else_never_counts_as_a_password_rule_and_the_fields_own_description_always_does(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
              "'<label>Accepted cover letter formats: PDF <input type=file id=cv></label><p>Allowed special characters: !@#</p>')")
    offered = run(page, world, "proponer")
    clave = offered.get("clave", "")
    fine = offered.get("resultado") == "propuesta" and all(c.isalnum() or c in "!@#" for c in clave) and any(c in "!@#" for c in clave)
    assert fine  # an attachment's label is not a second list of allowed symbols, and a password was really offered, with a listed symbol
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # the list the password field points to as its description is read, whatever its label
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('pw').setAttribute('aria-describedby', 'tip'); "
              "document.getElementById('f').insertAdjacentHTML('beforeend', '<p id=tip>Allowed: !@#</p>')")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds

    page, world = open_page(entrar_chrome, "entrar-crear.html")  # the same list as the label of the password field itself is its own instruction
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('pw').id = 'pwx'; "
              "document.getElementById('go').insertAdjacentHTML('beforebegin', '<label for=pwx style=display:block>Allowed: !@#</label>')")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds


def test_a_file_label_is_no_password_rule_and_a_second_complete_rule_after_the_symbol_list_is_understood_in_either_order(entrar_chrome):
    for tail in ["<p>Allowed special characters: !@#</p><p>At most 13 characters</p>", "<p>At most 13 characters</p><p>Allowed special characters: !@#</p>"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
                  + json.dumps("<label>Cover letter, PDF only, at most 2 characters of name <input type=file></label>" + tail) + ")")
        offered = run(page, world, "proponer")
        clave = offered.get("clave", "")
        fine = offered.get("resultado") == "propuesta" and 12 <= len(clave) <= 13 and any(c in "!@#" for c in clave) and all(c.isalnum() or c in "!@#" for c in clave)
        assert fine, tail


def test_labels_of_the_password_fields_are_their_rules_wherever_they_sit(entrar_chrome):
    for where, html in [("outside", "document.body.insertAdjacentHTML('beforeend', '<label for=pwx>Allowed: !@#</label>')"),
                        ("inside", "document.getElementById('go').insertAdjacentHTML('beforebegin', '<label for=pwx style=display:block>A tilde (~)</label>')")]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('pw').id = 'pwx'; " + html)
        holds = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert holds, where
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # a label that only names the field is no condition
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('pw').id = 'pwx'; "
              "document.getElementById('go').insertAdjacentHTML('beforebegin', '<label for=pwx style=display:block>Confirm password *</label>')")
    offered = run(page, world, "proponer").get("resultado") == "propuesta"
    assert offered



def test_the_same_words_as_another_controls_label_and_as_the_passwords_own_rule_both_count_and_a_symbol_list_reads_alike_as_label_or_description(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # the attachment's label repeats the rule's words: only the attachment's occurrence is left out
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
              "'<label style=display:block>At most 13 characters <input type=file></label><p>At most 13 characters</p>')")
    clave = run(page, world, "proponer").get("clave", "")
    bound = 12 <= len(clave) <= 13
    assert bound
    for how in ["label", "description"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        if how == "label":
            html = "document.getElementById('pw').id = 'pwx'; document.getElementById('go').insertAdjacentHTML('beforebegin', '<label for=pwx style=display:block>Allowed special characters: !@#</label>')"
        else:
            html = "document.getElementById('pw').setAttribute('aria-describedby', 'tip'); document.getElementById('f').insertAdjacentHTML('beforeend', '<p id=tip>Allowed special characters: !@#</p>')"
        page.eval("document.getElementById('email').value = 'ana@example.com'; " + html)
        offered = run(page, world, "proponer")
        clave = offered.get("clave", "")
        fine = offered.get("resultado") == "propuesta" and any(c in "!@#" for c in clave) and all(c.isalnum() or c in "!@#" for c in clave)
        assert fine, how


def test_a_description_shared_by_two_other_controls_and_a_hidden_label_take_nothing_from_the_password_rule_and_a_lone_asterisk_symbol_reads_alike_as_label_or_description(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # one shared description «At most 13 characters» of two other fields, the same words also the password's rule
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
              "'<p id=sh style=display:block>At most 13 characters</p><input id=o1 aria-describedby=sh><input id=o2 aria-describedby=sh><p>At most 13 characters</p>')")
    clave = run(page, world, "proponer").get("clave", "")
    bound = 12 <= len(clave) <= 13
    assert bound
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # a hidden label of another control never contributed a line
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
              "'<label id=hl style=display:none>At most 13 characters</label><input aria-labelledby=hl id=o3 type=text><p>At most 13 characters</p>'); "
              "document.getElementById('o3').labels; document.getElementById('f').insertAdjacentHTML('beforeend', '<label for=o3 style=display:none>At most 13 characters</label>')")
    clave = run(page, world, "proponer").get("clave", "")
    bound = 12 <= len(clave) <= 13
    assert bound
    for how in ["label", "description"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        if how == "label":
            html = "document.getElementById('pw').id = 'pwx'; document.getElementById('go').insertAdjacentHTML('beforebegin', '<label for=pwx style=display:block>Allowed special characters: *</label>')"
        else:
            html = "document.getElementById('pw').setAttribute('aria-describedby', 'tip'); document.getElementById('f').insertAdjacentHTML('beforeend', '<p id=tip>Allowed special characters: *</p>')"
        page.eval("document.getElementById('email').value = 'ana@example.com'; " + html)
        clave = run(page, world, "proponer").get("clave", "")
        fine = "*" in clave and all(c.isalnum() or c == "*" for c in clave)
        assert fine, how


def test_words_seen_once_are_taken_away_once_a_password_named_by_a_label_elsewhere_reads_it_and_a_field_name_is_no_rule_wherever_its_marker_sits(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # an attachment's label holds the span it also points to as its description; the password's own rule says the same
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
              "'<label style=display:block>CV <span id=sp>At most 13 characters</span> <input type=file aria-describedby=sp></label><p>At most 13 characters</p>')")
    clave = run(page, world, "proponer").get("clave", "")
    bound = 12 <= len(clave) <= 13
    assert bound
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # a visible rule outside the form that the password names as its label
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.body.insertAdjacentHTML('beforeend', '<p id=rl>A tilde (~)</p>'); "
              "document.getElementById('pw').setAttribute('aria-labelledby', 'rl')")
    holds = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert holds
    for name in ["* Password", "Password *", "Password*", "Confirm password: *"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('pw').id = 'pwx'; "
                  "document.getElementById('go').insertAdjacentHTML('beforebegin', " + json.dumps(f"<label for=pwx style=display:block>{name}</label>") + ")")
        offered = run(page, world, "proponer").get("resultado") == "propuesta"
        assert offered, name


def test_a_field_named_for_robots_by_a_linked_label_or_note_is_never_filled_and_a_rule_inside_another_controls_label_is_still_read_and_a_symbol_in_an_instruction_is_kept(entrar_chrome):
    for link in ["aria-labelledby", "aria-describedby"]:
        for field in ["pw", "email"]:
            page, world = open_page(entrar_chrome, "entrar-base.html")
            page.eval("document.body.insertAdjacentHTML('beforeend', '<span id=rb>This field is for robots only</span>'); "
                      f"document.getElementById('{field}').setAttribute('{link}', 'rb')")
            held = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] in ("sin_campo", "dos_pasos")
            held = held and all(not v for v in values(page).values()) and (page.eval("window.pressed") or 0) == 0
            assert held, (link, field)
    for inner in ["<span id=sp style=display:block>At most 13 characters</span>", "<span id=sp>At most 13 characters</span>"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")  # the password's own note sits inside an attachment's label: the block cannot be attributed
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
                  + json.dumps(f"<label style=display:block>CV {inner} <input type=file></label>") + "); "
                  "document.getElementById('pw').setAttribute('aria-describedby', 'sp')")
        refused = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert refused
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # the password's own paragraph holds a fragment that an attachment also uses as its label: the paragraph is the password's
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
              "'<p id=np>Password must have <span id=sp>At most 13 characters</span></p><input type=file aria-labelledby=sp>'); "
              "document.getElementById('pw').setAttribute('aria-describedby', 'np')")
    clave = run(page, world, "proponer").get("clave", "")
    bound = 12 <= len(clave) <= 13
    assert bound
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # a visible child of a hidden element still shows its rule, with an attachment label to leave out
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
              "'<div style=visibility:hidden><p style=visibility:visible>At most 13 characters</p></div><label style=display:block>CV <input type=file></label>')")
    clave = run(page, world, "proponer").get("clave", "")
    bound = 12 <= len(clave) <= 13
    assert bound
    for attachment, margin in [(a, m) for a in ["", "<label style=display:block>CV <input type=file></label>"] for m in ["", "margin:0"]]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")  # the button's caption is told apart by its own element, margins or not: same answer with and without an unrelated label
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').style.display = 'inline-block'; "
                  "document.getElementById('go').insertAdjacentHTML('beforebegin', "
                  + json.dumps(f"<p style={margin or 'x:y'}>Password requirements:</p><p style={margin or 'x:y'}>One uppercase letter</p>" + attachment) + ")")
        offered = run(page, world, "proponer").get("resultado") == "propuesta"
        assert offered, attachment
    for attachment in ["", "<label style=display:block>CV <input type=file></label>"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")  # the lines of one pre-line block stay lines: the heading opens its list, so «A tilde (~)» is read and refused
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
                  + json.dumps("<div style='white-space:pre-line'>Password requirements:\nOne uppercase letter.\nA tilde (~).</div>" + attachment) + ")")
        refused = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert refused, attachment
    for inside in ["h.attachShadow({mode: 'open'}).innerHTML = '<p>At most 13 characters</p>'", "h.attachShadow({mode: 'open'}).innerHTML = '<slot></slot>'; h.innerHTML = 'At most 13 characters'"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")  # what a component shows from inside is not read: the page is not fully understood and gets no password
        page.eval("document.getElementById('email').value = 'ana@example.com'; const h = document.createElement('div'); "
                  + inside + "; document.getElementById('go').before(h)")
        refused = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert refused, inside
    for attachment in ["", "<label style=display:block>CV <input type=file></label>"]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")  # a help button inside an instruction is part of it, not a separate action: «a tilde (~)» is still a condition
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
                  + json.dumps("<p>Password must include <button type=button style=display:inline>a tilde (~)</button></p>" + attachment) + ")")
        refused = run(page, world, "proponer") == {"resultado": "no_creada"}
        assert refused, attachment
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # the same heading written again for another control removes that control's own, never the password's
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
              "'<p>Password requirements:</p><p>A tilde (~)</p><label style=display:block>Password requirements: <input type=file></label>')")
    page.eval("window.seen = 0; new MutationObserver((list) => { window.seen += list.length; }).observe(document, {subtree: true, attributes: true, childList: true, characterData: true})")
    refused = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert refused
    page.eval("0", wait=True)  # let the observer's queued records arrive before counting them
    untouched = page.eval("window.seen", wait=True) == 0  # reading the form writes nothing the page or Hunter's own observers could see
    assert untouched
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # an instruction keeps its verbs: «Repeat a digit» is not «a digit»
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('pw').id = 'pwx'; "
              "document.getElementById('go').insertAdjacentHTML('beforebegin', '<label for=pwx style=display:block>Repeat a digit</label>')")
    refused = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert refused
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # a label that only names an attachment, through aria-labelledby, is not the password's
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').insertAdjacentHTML('beforebegin', "
              "'<div id=cvl style=display:block>At most 13 characters</div><input type=file aria-labelledby=cvl>')")
    clave = run(page, world, "proponer").get("clave", "")
    longer = len(clave) > 13
    assert longer
    for label, key, expected in [("Password: Allowed special characters: *", STAR_KEY, "ok"), ("Password: Allowed special characters: *", NO_STAR_KEY, "no_creada"),
                                 ("One uppercase letter and one *", NO_STAR_KEY, "no_creada")]:
        page, world = open_page(entrar_chrome, "entrar-crear.html")  # an instruction is read as written, its asterisk included; a fixed candidate is judged by it
        page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('pw').id = 'pwx'; "
                  "document.getElementById('go').insertAdjacentHTML('beforebegin', " + json.dumps(f"<label for=pwx style=display:block>{label}</label>") + ")")
        verdict = run(page, world, "comprobar", key, "ana@example.com").get("resultado") == expected
        assert verdict, label
    page, world = open_page(entrar_chrome, "entrar-crear.html")  # the same list, with the field name before it, is offered a candidate that uses its symbol
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('pw').id = 'pwx'; "
              "document.getElementById('go').insertAdjacentHTML('beforebegin', '<label for=pwx style=display:block>Password: Allowed special characters: *</label>')")
    offered = run(page, world, "proponer")
    starred = offered.get("resultado") == "propuesta" and "*" in offered.get("clave", "")
    assert starred
