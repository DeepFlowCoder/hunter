"""The sign-in script in real headless Chrome when a component's words cannot be read, a code field cannot be typed into or a name is no instruction.

Intent (the approved plan for Mis portales): a sign-in whose fields' words Hunter cannot verify is left whole to the person, a visible
code field is always a challenge, and only a field's whole name is no instruction for the new password.
"""

import pytest

from tests.chrome_pipe import needs_chrome
from tests.support_entrar import SECRET, open_page, run, values

pytestmark = needs_chrome


def test_a_sign_in_field_named_for_robots_by_words_a_component_shows_is_never_filled(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")  # the label is linked from inside a component: its words cannot be verified, so nothing is typed or pressed
    page.eval("const h = document.createElement('div'); h.id = 'rb'; h.attachShadow({mode: 'open'}).innerHTML = 'This field is for robots only'; "
              "document.body.append(h); document.getElementById('pw').setAttribute('aria-labelledby', 'rb')")
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] in ("sin_campo", "dos_pasos")
    assert holds
    holds = all(not v for v in values(page).values()) and (page.eval("window.pressed") or 0) == 0
    assert holds


def test_a_visible_code_field_whose_label_a_component_shows_is_still_a_challenge_and_stops_the_sign_in(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("const h = document.createElement('div'); h.id = 'lb'; h.attachShadow({mode: 'open'}).innerHTML = 'Code'; document.body.append(h); "
              "document.getElementById('f').insertAdjacentHTML('beforeend', '<input id=otp name=otp autocomplete=one-time-code aria-labelledby=lb>')")
    holds = run(page, world, "leer")["tipo"] == "codigo"
    assert holds
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "codigo"}
    assert holds
    holds = all(not v for v in values(page).values()) and (page.eval("window.pressed") or 0) == 0
    assert holds


@pytest.mark.parametrize("how", ["slotted", "reference", "host"])
def test_a_sign_in_field_whose_notice_a_component_may_show_or_a_reference_cannot_resolve_leaves_the_whole_sign_in_manual(entrar_chrome, how):
    page, world = open_page(entrar_chrome, "entrar-base.html")  # the form, its fields and its button stay together; only the words of one field cannot be read
    if how == "reference":
        page.eval("document.getElementById('pw').setAttribute('aria-describedby', 'missing')")
    elif how == "slotted":
        page.eval("const h = document.createElement('div'); h.attachShadow({mode: 'open'}).innerHTML = '<slot></slot><p>This field is for robots only</p>'; "
                  "document.getElementById('f').append(h); h.append(document.getElementById('pw'))")
    else:
        page.eval("const h = document.createElement('div'); h.attachShadow({mode: 'open'}).innerHTML = '<slot></slot>'; "
                  "document.getElementById('f').append(h); h.append(document.getElementById('email'))")
    got = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"]
    holds = got == "cuenta_incierta" if how == "host" else got in ("sin_campo", "dos_pasos")  # an unreadable email of the sign-in itself gets its line
    assert holds
    holds = all(not v for v in values(page).values()) and (page.eval("window.pressed") or 0) == 0
    assert holds


@pytest.mark.parametrize("attribute", ["disabled", "readonly", "tabindex=-1"])
def test_a_visible_code_field_is_a_challenge_even_when_it_cannot_be_typed_into(entrar_chrome, attribute):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('f').insertAdjacentHTML('beforeend', '<input name=otp autocomplete=one-time-code aria-label=Code " + attribute + ">')")
    holds = run(page, world, "leer")["tipo"] == "codigo"
    assert holds
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "codigo"} and (page.eval("window.pressed") or 0) == 0
    assert holds


@pytest.mark.parametrize("sentence,offered", [("New password: add a tilde (~).", False), ("New password: repeat a digit", False), ("New password: repeat digits", False), ("New password: enter *", False), ("Contraseña nueva, escribe *", False), ("Contraseña nueva; escribe *", False), ("Password must contain a digit; add a tilde (~)", False), ("Password must contain a digit", True), ("Password must be uppercase", False), ("Password must be a number", False), ("Password must be one digit", False), ("Password must be: one digit", False), ("Password must be at most 40 characters", True), ("Password must be a maximum of 13 characters", True), ("Password must be \u0001len", False), ("Password must be \u0001len at most 40 characters", False), ("Password must be uppercase with at least one digit", False), ("Password must be uppercase and contain a digit", False), ("Password must contain a digit and be uppercase", False), ("Contraseña en mayúsculas", False), ("* Password", True), ("Confirm password: *", True), ("Confirm password", True), ("New password", True)])
def test_a_password_instruction_outside_a_list_is_never_left_unchecked_and_a_plain_field_name_is_no_instruction(entrar_chrome, sentence, offered):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval(f"document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('afterbegin', '<p>{sentence}</p>')")
    got = run(page, world, "proponer")
    holds = (got["resultado"] == "propuesta") == offered
    assert holds


def test_a_maximum_stated_with_an_article_bounds_the_proposal_and_rejects_a_longer_candidate(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('f').insertAdjacentHTML('afterbegin', '<p>Password must be a maximum of 13 characters</p>')")
    got = run(page, world, "proponer")
    holds = got["resultado"] == "propuesta" and len(got["clave"]) <= 13
    assert holds
    holds = run(page, world, "comprobar", got["clave"], "ana@example.com") == {"resultado": "ok"}
    assert holds
    longer = got["clave"] + "Aa1" * 5  # the same rules met, only longer than 13
    holds = len(longer) > 13 and run(page, world, "comprobar", longer, "ana@example.com") == {"resultado": "no_creada"}
    assert holds


def test_an_unreadable_password_field_beside_a_readable_one_of_the_same_form_is_never_replaced_by_the_readable_one(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("const h = document.createElement('div'); h.attachShadow({mode: 'open'}).innerHTML = '<slot></slot>'; "
              "document.getElementById('f').append(h); h.insertAdjacentHTML('beforeend', '<input id=pw2 type=password name=pw2>')")
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] in ("sin_campo", "dos_pasos")
    assert holds
    holds = all(not v for v in values(page).values()) and (page.eval("window.pressed") or 0) == 0 and page.eval("document.getElementById('pw2').value") == ""
    assert holds


@pytest.mark.parametrize("kind, purpose", [("password", "one-time-code"), ("text", "one-time-code"), ("password", "section-login one-time-code")])
def test_a_field_that_declares_a_one_time_code_is_a_challenge_even_when_it_masks_its_content_and_is_never_taken_for_the_password(entrar_chrome, kind, purpose):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('f').insertAdjacentHTML('beforeend', '<input id=otp name=otp type=" + kind + " autocomplete=\"" + purpose + "\">')")
    holds = run(page, world, "leer")["tipo"] == "codigo"
    assert holds
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "codigo"} and (page.eval("window.pressed") or 0) == 0
    assert holds
    holds = all(not v for v in values(page).values())
    assert holds


def test_a_masked_one_time_code_field_alone_is_no_password_field_of_the_page(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('pw').remove(); document.getElementById('f').insertAdjacentHTML('beforeend', '<input id=otp type=password autocomplete=one-time-code>')")
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "codigo"} and page.eval("document.getElementById('otp').value") == ""
    assert holds


def test_a_credentials_rejection_already_shown_stops_the_sign_in_as_an_error_even_beside_a_field_that_cannot_be_read(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('f').insertAdjacentHTML('beforeend', '<div role=alert>Invalid password</div>'); "
              "document.getElementById('email').setAttribute('aria-describedby', 'missing')")
    holds = run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "error"}
    assert holds
    holds = all(not v for v in values(page).values()) and (page.eval("window.pressed") or 0) == 0
    assert holds


@pytest.mark.parametrize("declared", ["off new-password", "new-password section-a", "new-password webauthn section-a"])
def test_a_declaration_out_of_order_or_mixed_authorizes_no_new_password_pair(entrar_chrome, declared):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').textContent = 'Continuar'; "
              f"for (const id of ['pw', 'pw2']) {{ document.getElementById(id).setAttribute('autocomplete', '{declared}'); }}")
    refused = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert refused


def test_two_fields_that_declare_an_invalid_autocomplete_are_no_new_password_pair_without_a_create_account_button(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').textContent = 'Continuar'; "
              "for (const id of ['pw', 'pw2']) { const el = document.getElementById(id); if (el) el.setAttribute('autocomplete', 'off new-password'); }")
    refused = run(page, world, "proponer") == {"resultado": "no_creada"}
    assert refused
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.getElementById('go').textContent = 'Continuar'; "
              "for (const id of ['pw', 'pw2']) { const el = document.getElementById(id); if (el) el.setAttribute('autocomplete', 'section-a new-password'); }")
    offered = run(page, world, "proponer").get("resultado") == "propuesta"
    assert offered


def test_the_account_is_the_field_whose_purpose_is_the_email_and_never_one_whose_section_is_named_email(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('email').insertAdjacentHTML('beforebegin', '<input id=nombre name=nombre autocomplete=\"section-email name\">')")
    page.eval("window.seenMail = []; document.getElementById('f').addEventListener('submit', () => window.seenMail.push("
              "document.getElementById('email').value === 'ana@example.com', document.getElementById('nombre').value === ''), true)")
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "entro"
    assert holds
    typed = page.eval("window.seenMail") == [True, True]
    assert typed


def test_a_declared_email_wins_over_an_earlier_field_whose_name_only_hints_at_a_user_and_two_hints_are_left_manual(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('email').insertAdjacentHTML('beforebegin', '<input id=nombre name=user_name>'); "
              "document.getElementById('email').setAttribute('autocomplete', 'email')")
    page.eval("window.seenMail = []; document.getElementById('f').addEventListener('submit', () => window.seenMail.push("
              "document.getElementById('email').value === 'ana@example.com', document.getElementById('nombre').value === ''), true)")
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "entro"
    assert holds
    typed = page.eval("window.seenMail") == [True, True]
    assert typed
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('email').insertAdjacentHTML('beforebegin', '<input id=nombre name=user_name>'); "
              "document.getElementById('email').removeAttribute('autocomplete')")
    manual = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] != "entro" and (page.eval("window.pressed") or 0) == 0
    assert manual


def test_a_visible_account_that_cannot_be_edited_is_still_the_account_and_no_other_field_replaces_it(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("const m = document.getElementById('email'); m.readOnly = true; m.value = 'otra@example.com'; "
              "m.insertAdjacentHTML('beforebegin', '<input id=nombre name=user_name>')")
    got = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"]
    manual = got != "entro" and (page.eval("window.pressed") or 0) == 0
    assert manual
    untouched = page.eval("document.getElementById('pw').value") == "" and page.eval("document.getElementById('nombre').value") == "" \
        and page.eval("document.getElementById('email').value") == "otra@example.com"
    assert untouched


def test_an_autocomplete_preference_is_no_purpose_so_the_account_is_still_found_by_its_name(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('email').setAttribute('autocomplete', 'off')")
    holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] == "entro"
    assert holds


def test_a_visible_email_field_without_purpose_or_hint_is_an_account_candidate_so_a_hinted_field_beside_it_does_not_replace_it(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("const m = document.getElementById('email'); m.removeAttribute('autocomplete'); m.name = 'f1'; m.id = 'f1'; m.value = 'otra@example.com'; m.readOnly = true; "
              "m.insertAdjacentHTML('beforebegin', '<input id=nombre name=user_name>')")
    got = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"]
    manual = got != "entro" and (page.eval("window.pressed") or 0) == 0
    assert manual
    untouched = page.eval("document.getElementById('pw').value") == "" and page.eval("document.getElementById('nombre').value") == "" \
        and page.eval("document.getElementById('f1').value") == "otra@example.com"
    assert untouched


def test_an_account_that_is_present_but_not_writable_is_no_second_step_and_a_page_with_no_account_field_is(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("const m = document.getElementById('email'); m.readOnly = true; m.value = 'otra@example.com'")
    got = run(page, world, "leer")["tipo"]
    held = got == "cuenta_incierta" and run(page, world, "entrar", SECRET, "ana@example.com") == {"resultado": "cuenta_incierta"}
    assert held
    untouched = page.eval("document.getElementById('email').value") == "otra@example.com" and page.eval("document.getElementById('pw').value") == "" \
        and (page.eval("window.pressed") or 0) == 0
    assert untouched
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('email').remove()")
    held = run(page, world, "leer")["tipo"] == "dos_pasos"
    assert held
    page, world = open_page(entrar_chrome, "entrar-base.html")  # a first step showing only a fixed email is the two-step sign-in, with its notice
    page.eval("const m = document.getElementById('email'); m.readOnly = true; m.value = 'otra@example.com'; document.getElementById('pw').remove()")
    held = run(page, world, "leer")["tipo"] == "dos_pasos"
    assert held


def test_a_reference_to_a_missing_label_on_another_field_breaks_nothing_and_on_the_account_keeps_the_doubt(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.getElementById('f').insertAdjacentHTML('beforeend', '<input id=notas name=notas aria-labelledby=falta>')")
    got = run(page, world, "entrar", SECRET, "ana@example.com")
    holds = got.get("resultado") == "entro" and (page.eval("window.pressed") or 0) == 1
    assert holds  # a field that is no candidate does not stop the sign-in
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("const m = document.getElementById('email'); m.removeAttribute('autocomplete'); m.id = 'f1'; m.name = 'f1'; m.setAttribute('aria-labelledby', 'falta')")
    got = run(page, world, "entrar", SECRET, "ana@example.com")
    held = "resultado" in got and got["resultado"] != "entro" and (page.eval("window.pressed") or 0) == 0
    assert held  # a candidate account whose words cannot be verified stays the person's
    assert all(not v for v in values(page).values())


def test_an_email_field_whose_words_cannot_be_read_leaves_the_whole_sign_in_manual_even_beside_a_declared_account(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("const m = document.getElementById('email'); m.insertAdjacentHTML('beforebegin', '<input id=f1 name=f1 type=email aria-labelledby=falta>')")
    got = run(page, world, "entrar", SECRET, "ana@example.com")
    held = got.get("resultado") != "entro" and (page.eval("window.pressed") or 0) == 0
    assert held
    assert all(not v for v in values(page).values())


def test_an_unreadable_email_of_another_form_never_silences_a_sign_in_that_is_fine(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.body.insertAdjacentHTML('beforeend', '<form id=news><input id=nm type=email name=nm aria-labelledby=gone></form>')")
    got = run(page, world, "leer")["tipo"]
    holds = got == "entrar"
    assert holds


def test_a_disabled_password_and_an_unreadable_email_of_another_form_never_silence_the_usable_sign_in(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.body.insertAdjacentHTML('beforeend', '<form id=g><input type=email name=nm aria-labelledby=gone><input type=password disabled name=dp></form>')")
    got = run(page, world, "leer")["tipo"]
    holds = got == "entrar"
    assert holds


@pytest.mark.parametrize("edit,creates", [
    ("void 0", True),
    ("go.outerHTML = '<input id=go type=image aria-label=\"Create Account\" src=data:,>'", False),
    ("go.outerHTML = '<input id=go type=submit aria-label=\"Create Account\">'", False),
    ("go.style.opacity = '0'", False),
    ("go.outerHTML = '<fieldset disabled><button id=go type=submit>Create Account</button></fieldset>'", False),
])
def test_an_account_the_page_identifies_only_by_its_button_needs_a_button_whose_label_is_unambiguous_visible_and_enabled(entrar_chrome, edit, creates):
    page, world = open_page(entrar_chrome, "entrar-crear.html")
    page.eval("document.getElementById('email').value = 'ana@example.com'; document.querySelectorAll('[autocomplete=new-password]').forEach((i) => i.removeAttribute('autocomplete')); "
              "const go = document.getElementById('go'); " + edit)
    holds = (run(page, world, "proponer")["resultado"] == "propuesta") == creates
    assert holds


def test_a_password_the_page_flags_as_a_decoy_never_gives_its_form_an_account_in_doubt(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("document.body.insertAdjacentHTML('beforeend', '<form id=g><input type=email name=nm aria-labelledby=gone><input type=password name=honeypot_pw></form>')")
    got = run(page, world, "leer")["tipo"]
    holds = got == "entrar"
    assert holds


@pytest.mark.parametrize("edit,expected", [
    ("go.setAttribute('value', 'Sign In'); go.textContent = 'Submit'", "sin_boton"),
    ("go.innerHTML = 'Sign <span style=display:none>In</span>'", "sin_boton"),
    ("go.setAttribute('aria-label', 'Submit')", "sin_boton"),
    ("document.body.insertAdjacentHTML('beforeend', '<span id=nm>Submit</span>'); go.setAttribute('aria-labelledby', 'nm')", "sin_boton"),
    ("go.outerHTML = '<input id=go type=submit aria-label=\"Sign In\">'", "sin_boton"),
    ("go.style.opacity = '0'", "sin_boton"),
    ("go.type = 'reset'", "sin_boton"),
    ("go.outerHTML = '<fieldset disabled><button id=go type=submit>Sign In</button></fieldset>'", "sin_boton"),
    ("go.setAttribute('value', 'Submit')", "entrar"),
])
def test_a_button_is_judged_by_the_words_it_shows_never_by_its_submit_value(entrar_chrome, edit, expected):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("const go = document.getElementById('go'); " + edit)
    got = run(page, world, "leer")["tipo"]
    holds = got == expected
    assert holds
    if expected == "sin_boton":  # whatever the action's words, a contradiction leaves the fields intact and presses nothing
        holds = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"] != "entro"
        assert holds
        holds = all(not v for v in values(page).values()) and (page.eval("window.pressed") or 0) == 0
        assert holds


def test_a_password_disabled_by_its_fieldset_is_no_field_to_type_into(entrar_chrome):
    page, world = open_page(entrar_chrome, "entrar-base.html")
    page.eval("const pw = document.getElementById('pw'); const fs = document.createElement('fieldset'); fs.disabled = true; pw.replaceWith(fs); fs.append(pw)")
    holds = run(page, world, "leer")["tipo"] == "ninguno"  # neither a first step (no pause, no «two steps» line) nor a sign-in
    assert holds
    got = run(page, world, "entrar", SECRET, "ana@example.com")["resultado"]
    holds = got == "sin_campo"
    assert holds
    holds = all(not v for v in values(page).values()) and (page.eval("window.pressed") or 0) == 0
    assert holds
