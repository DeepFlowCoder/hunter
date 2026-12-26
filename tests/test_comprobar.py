"""«Comprobar ahora» of the form window's panel, run in real headless Chrome against synthetic forms.

Intent: after the prefill, Hunter checks the form only when the person asks, and the person presses Siguiente and Enviar
themselves. So a reading never presses, writes or sends anything, and it never says «lista» unless the application is
identified, every required control is answered, nothing is rejected and exactly one real send control is visible. The panel
is a closed shadow root, so the journeys reach it as a person does: through the browser's DOM tree and real mouse events.
"""
import json

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_prefill import ANA, fields
from tooling import prefill

pytestmark = needs_chrome
FORM_JS = (EXTENSION / "form.js").read_text(encoding="utf-8")
LEVER_RADIO = "Are you legally authorized to work in Mexico?"
PANEL = "MiBusquedaForm.panel({company: 'X', title: 'Y', filled: [], left: %s, warnings: [], check: MiBusquedaForm.inspect})"


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def read(chrome, system, before=""):
    page = chrome.open((FIXTURES / f"{system}.html").as_uri())
    context = page.isolated()
    page.eval(FORM_JS, context)
    if before:
        page.eval(before)
    return page, page.eval("MiBusquedaForm.inspect()", context), context


def nodes(page):
    """Every element of the page, closed shadow roots included, as the browser's DOM tree lists them."""
    root = page.chrome.send("DOM.getDocument", {"depth": -1, "pierce": True}, page.session)["root"]
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack += node.get("children", []) + node.get("shadowRoots", [])


def panel_node(page, tag, text):
    for node in nodes(page):
        if node.get("nodeName") == tag and "".join(c.get("nodeValue", "") for c in node.get("children", [])) == text:
            return node["backendNodeId"]
    raise AssertionError(f"the panel shows no {tag} reading {text!r}")


def press(page, backend):
    """A trusted left click at the centre of the node, the way a person presses it."""
    box = page.chrome.send("DOM.getBoxModel", {"backendNodeId": backend}, page.session)["model"]["content"]
    x, y = (box[0] + box[4]) / 2, (box[1] + box[5]) / 2
    for kind in ("mousePressed", "mouseReleased"):
        page.chrome.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1}, page.session)


def shown_sentence(page):
    """What the panel shows under «Comprobar ahora» after pressing it."""
    button = panel_node(page, "BUTTON", "Comprobar ahora")
    press(page, button)
    remote = page.chrome.send("DOM.resolveNode", {"backendNodeId": button}, page.session)["object"]["objectId"]
    return page.chrome.send("Runtime.callFunctionOn", {
        "objectId": remote, "returnByValue": True,
        "functionDeclaration": "function () { return this.nextElementSibling.textContent; }"}, page.session)["result"]["value"]


def panel_sentence(page, context, before=""):
    page.eval(PANEL % "[]", context)
    if before:
        page.eval(before)
    return shown_sentence(page)


def test_an_untouched_lever_form_lists_what_is_required_and_reads_no_value(chrome):
    page, got, _ = read(chrome, "lever")
    try:
        assert got["state"] == "missing"
        labels = " | ".join(got["missing"])
        for asked in ("Resume/CV", "Full name", "Email", LEVER_RADIO):
            assert asked in labels, asked
        assert "Phone" not in labels  # not marked required
        assert page.eval("window.clicked") == 0 and page.eval("window.submitted") == 0
    finally:
        page.close()


def test_after_the_fill_the_panel_is_silent_until_pressed_then_says_ready_and_the_first_human_submit_goes_once(chrome):
    page = chrome.open((FIXTURES / "lever.html").as_uri())
    context = page.isolated()
    page.eval(FORM_JS, context)
    try:
        data = {**ANA, "answers": [{"question": LEVER_RADIO, "answer": "Yes", "scope": "all", "kind": "choice"}]}
        decisions = prefill.plan(fields("lever"), data, "k", "lever", note="Nota.", pdf=True)
        files = {"resume": {"name": "CV.pdf", "data": "JVBERi0xLjQK"}, "note": {"name": "N.pdf", "data": "JVBERi0xLjQK"}}
        page.eval("MiBusquedaForm.describe().length", context)
        page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, {json.dumps(files)})", context, wait=True)
        page.eval(PANEL % "[]", context)
        assert page.eval("MiBusquedaForm.inspect().state", context) == "filling"  # the fill blocks a submit for 1.5 s
        page.wait("MiBusquedaForm.inspect().state !== 'filling'", timeout=5, context=context)
        values = "JSON.stringify([...document.querySelectorAll('input, textarea, select')].map(n => n.type + n.value + n.checked))"
        before, uploads, clicks = page.eval(values), page.eval("window.uploads.length"), page.eval("window.clickLog.length")
        out = panel_node(page, "BUTTON", "Comprobar ahora")
        remote = page.chrome.send("DOM.resolveNode", {"backendNodeId": out}, page.session)["object"]["objectId"]
        silent = page.chrome.send("Runtime.callFunctionOn", {"objectId": remote, "returnByValue": True,
            "functionDeclaration": "function () { return this.nextElementSibling.textContent; }"}, page.session)
        assert silent["result"]["value"] == ""  # nothing is said before the person asks
        sentence = shown_sentence(page)
        assert sentence.startswith("Última comprobación: Lista para tu clic") and sentence.endswith("vuelve a comprobar.")
        assert page.eval(values) == before and page.eval("window.uploads.length") == uploads
        assert page.eval("window.clickLog.length") == clicks + 1  # only the person's own press of «Comprobar ahora»
        assert page.eval("window.submitted") == 0
        page.eval("document.querySelector('button[type=submit]').scrollIntoView()")
        rect = page.eval("(() => { const r = document.querySelector('button[type=submit]').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        for kind in ("mousePressed", "mouseReleased"):
            page.chrome.send("Input.dispatchMouseEvent", {"type": kind, "x": rect[0], "y": rect[1], "button": "left", "clickCount": 1}, page.session)
        page.wait("window.submitted === 1")
        assert page.eval("window.submitted") == 1
    finally:
        page.close()


def test_a_step_with_only_a_next_button_is_an_intermediate_step_the_person_advances(chrome):
    page, got, context = read(chrome, "comprobar-paso")
    try:
        assert got["state"] == "step" and got["missing"] == ["Full name"]
        assert "Pulsa Siguiente tú" in panel_sentence(page, context)
        assert page.eval("window.clicked") == 0
    finally:
        page.close()


def test_an_intermediate_step_with_a_rejected_value_says_so_before_suggesting_to_advance(chrome):
    page, got, context = read(chrome, "comprobar-paso",
                              "document.querySelector('form').insertAdjacentHTML('afterbegin', "
                              "'<label>Email <input type=email name=email value=nada></label>')")
    try:
        assert got["state"] == "step" and got["flagged"] == ["Email"]
        sentence = panel_sentence(page, context)
        assert "revisa: Email" in sentence and "falta: Full name" in sentence
    finally:
        page.close()


def test_a_hidden_captcha_does_not_stop_the_check(chrome):
    page, got, _ = read(chrome, "comprobar-captcha-oculto")
    try:
        assert got["state"] == "ready"
    finally:
        page.close()


@pytest.mark.parametrize("system,reason", [("comprobar-dos-envios", "buttons"), ("comprobar-dos-formularios", "forms"),
                                           ("comprobar-captcha", "captcha"), ("comprobar-contrasena", "password"),
                                           ("comprobar-envio-raro", "buttons"), ("comprobar-reinicio", "no-send"),
                                           ("comprobar-personalizado", "custom")])
def test_an_unclear_or_blocked_page_asks_for_help_and_is_never_ready(chrome, system, reason):
    page, got, _ = read(chrome, system, "document.querySelector('input[name=name]').value = 'Ana'")
    try:
        assert (got["state"], got["reason"]) == ("help", reason)
    finally:
        page.close()


@pytest.mark.parametrize("markup", [
    "<div class='cf-turnstile'>widget</div>",
    "<iframe title='Captcha challenge' src='about:blank' width=200 height=80></iframe>"])
def test_a_visible_challenge_inside_the_application_asks_for_help(chrome, markup):
    page, got, _ = read(chrome, "comprobar-base", "document.querySelector('input[name=name]').value = 'Ana';"
                        "document.querySelector('input[name=email]').value = 'a@example.test';"
                        f"document.querySelector('form').insertAdjacentHTML('beforeend', {json.dumps(markup)})")
    try:
        assert (got["state"], got["reason"]) == ("help", "captcha")
    finally:
        page.close()


def test_the_application_is_the_form_that_sends_and_a_contact_form_is_never_read(chrome):
    page, got, _ = read(chrome, "comprobar-contacto", "document.querySelector('#application input').value = 'Ana'")
    try:
        assert got["state"] == "ready"  # the contact form's required message stays unread
    finally:
        page.close()


def test_controls_belong_to_their_form_owner_and_a_disabled_fieldset_asks_nothing(chrome):
    page, got, _ = read(chrome, "comprobar-externo", "document.querySelector('input[name=name]').value = 'Ana'")
    try:
        assert got["state"] == "missing" and got["missing"] == ["Email"]
    finally:
        page.close()


def test_a_required_question_made_of_buttons_is_missing_until_pressed(chrome):
    page, got, _ = read(chrome, "comprobar-personalizado", "document.querySelectorAll('[role=group]')[1].remove();"
                        "document.querySelector('input[name=name]').value = 'Ana'")
    try:
        assert got["state"] == "missing" and got["missing"] == ["Are you authorized to work here?"]
        page.eval("document.querySelector('[aria-pressed]').setAttribute('aria-pressed', 'true')")
        assert page.eval("MiBusquedaForm.inspect().state", page.isolated()) in ("ready", "filling")
    finally:
        page.close()


def test_a_value_the_browser_rejects_is_flagged_not_ready(chrome):
    page, got, _ = read(chrome, "comprobar-correo", "document.querySelector('input[name=name]').value = 'Ana'")
    try:
        assert got["state"] == "check" and got["flagged"] == ["Email"]
    finally:
        page.close()


def test_an_optional_empty_field_the_page_rejects_is_flagged_not_ready(chrome):
    page, got, _ = read(chrome, "comprobar-base", "document.querySelector('input[name=name]').value = 'Ana';"
                        "document.querySelector('input[name=email]').value = 'a@example.test';"
                        "document.querySelector('input[name=portfolio]').setCustomValidity('Use a link')")
    try:
        assert got["state"] == "check" and got["flagged"] == ["Portfolio"]
    finally:
        page.close()


def test_an_optional_checkbox_group_the_page_rejects_is_flagged_not_ready(chrome):
    page, got, _ = read(chrome, "comprobar-base", "document.querySelector('input[name=name]').value = 'Ana';"
                        "document.querySelector('input[name=email]').value = 'a@example.test';"
                        "document.querySelector('form').insertAdjacentHTML('afterbegin', '<fieldset><legend>Interests</legend>"
                        "<label><input type=checkbox name=i value=a>Data</label><label><input type=checkbox name=i value=b>Web</label></fieldset>');"
                        "document.querySelector('input[name=i]').setCustomValidity('Pick one')")
    try:
        assert got["state"] == "check" and got["flagged"] == ["Interests"]
    finally:
        page.close()


def test_a_page_notice_is_flagged_by_its_field_and_never_copied_to_the_panel(chrome):
    typed = "ana.secreta@example.test"
    page, got, context = read(chrome, "comprobar-base", f"document.querySelector('input[name=name]').value = 'Ana';"
                              f"document.querySelector('input[name=email]').value = '{typed}';"
                              f"document.querySelector('input[name=email]').setAttribute('aria-invalid', 'true');"
                              f"document.querySelector('form').insertAdjacentHTML('beforeend', '<div role=alert>{typed} ya existe</div>')")
    try:
        assert got["state"] == "check" and got["flagged"] == ["Email", "un aviso de la página"]
        assert typed not in json.dumps(got)
        assert typed not in panel_sentence(page, context)
    finally:
        page.close()


def test_the_check_changes_no_id_the_panel_links_to(chrome):
    page = chrome.open((FIXTURES / "lever.html").as_uri())
    context = page.isolated()
    page.eval(FORM_JS, context)
    try:
        listed = page.eval("MiBusquedaForm.describe().filter(f => f.name === 'email').map(f => f.id)[0]", context)
        page.eval("Element.prototype.scrollIntoView = function () { window.reached = this.name; };", context)
        page.eval(PANEL % json.dumps([{"id": listed, "label": "Email", "note": "tuyo"}]), context)
        shown_sentence(page)
        press(page, panel_node(page, "B", "Email"))
        assert page.eval("window.reached", context) == "email"  # the link made before the check still reaches its field
    finally:
        page.close()
