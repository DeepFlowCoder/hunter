"""«Comprobar ahora» of the form window's panel, run in real headless Chrome against synthetic forms.

Intent: after the prefill, Hunter checks the form only when the person asks, and the person presses Siguiente and Enviar
themselves. So a reading never presses, writes or sends anything, and it never says «lista» unless the application is
identified, every required control is answered, nothing is rejected and exactly one real send control is visible. The panel
is a closed shadow root, so the journeys reach it as a person does: through the browser's DOM tree and real mouse events.
"""
import json

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_prefill import ANA, FORM_URL, fields
from tooling import prefill

pytestmark = needs_chrome
FORM_JS = (EXTENSION / "form.js").read_text(encoding="utf-8")
BRIDGE_JS = (EXTENSION.parent / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")
LEVER_RADIO = "Are you legally authorized to work in Mexico?"
PANEL = "MiBusquedaForm.panel({company: 'X', title: 'Y', filled: [], left: %s, warnings: [], check: globalThis.check || MiBusquedaForm.inspect})"


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


CV = {"resume": {"name": "CV.pdf", "data": "JVBERi0xLjQK"}}
# What the window's answer carries for the chosen role: the application addresses a form route is compared with (the
# fixtures stand on file addresses; the real answer is built by prefill.vacancy and read in the tests below).
DESTINATIONS = ["file:///jobs/1234567/applications", "file:///lever/1234567/apply"]
TRACK = "track: true, vacancy: " + json.dumps({"destinations": DESTINATIONS})


def vacancy(system):
    """A fixture opened at an address that names the job, as a vacancy's own application page does."""
    return (FIXTURES / f"{system}.html").as_uri() + "?job=1234567"


def touch(page, context, nth=0, fill=""):
    """What the fill does: with a field name it writes that answer into the nth such field of the page; without, it attaches
    the CV to the nth file field, which is what identifies the application. Reads made by this normal prefill are forgotten."""
    pick = f"f.name === {json.dumps(fill)}" if fill else "f.type === 'file'"
    got = page.eval(f"MiBusquedaForm.describe().filter(f => {pick}).map(f => f.id)[{nth}]", context)
    action = {"id": got, "action": "fill" if fill else "file", "value": "Ana", "which": "resume"}
    page.eval(f"MiBusquedaForm.apply([{json.dumps(action)}], {json.dumps(CV)}, {{{TRACK}}})", context, wait=True)
    settle(page, context)


def settle(page, context):
    """Marks where the prefill's own reads end, as apply returns, then waits out the 1.5 s the fill blocks a send without
    asking the check: whatever the page or the panel reads from here on shows in `since`."""
    page.eval("globalThis.mark = reads.length", context)
    page.eval("new Promise((done) => setTimeout(done, 1700))", context, wait=True)


def since(page, context):
    """What the page's controls, forms and notices were read for after the prefill ended."""
    return page.eval("reads.slice(mark)", context)


def prefill_for_real(page, context, *, pdf=True, note_pdf=False):
    """The app's own plan over what the page describes, applied as the window applies it."""
    decisions = prefill.plan(prefill.descriptors(page.eval("MiBusquedaForm.describe()", context)), ANA, "k", "teamtailor",
                             note="Nota.", pdf=pdf, note_pdf=note_pdf)
    files = {"resume": CV["resume"], "note": CV["resume"]}
    page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, {json.dumps(files)}, {{{TRACK}}})", context, wait=True)
    settle(page, context)


def read(chrome, system, before="", named=True):
    page = chrome.open(vacancy(system))
    context = page.isolated()
    page.eval(WATCH, context)  # before the code under test, so its own captured accessors are the counted ones
    page.eval(FORM_JS, context)
    touch(page, context)
    if named:  # the person's own typing, which the check must read as answered
        page.eval("(() => { const n = document.querySelector('input[name=name]'); if (n) n.value = 'Ana'; })()")
    if before:
        page.eval(before)
    return page, page.eval("MiBusquedaForm.inspect()", context), context


WATCH = """(() => {
  globalThis.reads = [];
  globalThis.mark = 0;
  const watched = [[HTMLInputElement, ['value', 'validity', 'checked', 'files']], [HTMLTextAreaElement, ['value', 'validity']],
                   [HTMLSelectElement, ['value', 'validity']], [HTMLFormElement, ['elements']], [Node, ['textContent']]];
  for (const [type, props] of watched) for (const prop of props) {
    const real = Object.getOwnPropertyDescriptor(type.prototype, prop);
    Object.defineProperty(type.prototype, prop, {configurable: true, get() {
      reads.push(this instanceof HTMLFormElement ? 'form:' + this.id : this instanceof Element && prop === 'textContent'
        ? 'text:' + (this.id || this.nodeName) : this.name || this.id); return real.get.call(this); }});
  }
  globalThis.calls = 0;
  globalThis.check = () => { calls += 1; return MiBusquedaForm.inspect(); };
})()"""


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


def send_by_hand(page):
    """The person's send: a trusted mouse press on the page's own submit button (the harness counts window.submitted)."""
    for node in nodes(page):
        if node.get("nodeName") == "BUTTON" and node.get("attributes", [])[:2] == ["type", "submit"]:
            return press(page, node["backendNodeId"])
    raise AssertionError("the page shows no submit button")


def shown_sentence(page):
    """What the panel shows under «Comprobar ahora» after pressing it."""
    button = panel_node(page, "BUTTON", "Comprobar ahora")
    press(page, button)
    remote = page.chrome.send("DOM.resolveNode", {"backendNodeId": button}, page.session)["object"]["objectId"]
    return page.chrome.send("Runtime.callFunctionOn", {
        "objectId": remote, "returnByValue": True,
        "functionDeclaration": "function () { return this.nextElementSibling.textContent; }"}, page.session)["result"]["value"]


def panel_texts(page):
    return ["".join(c.get("nodeValue", "") for c in node.get("children", [])) for node in nodes(page) if node.get("nodeName") == "P"]


def panel_texts_after(page, context, pressed):
    page.eval(PANEL % "[]", context)
    if pressed:
        shown_sentence(page)
    return panel_texts(page)


def panel_sentence(page, context, before=""):
    page.eval(PANEL % "[]", context)
    if before:
        page.eval(before)
    return shown_sentence(page)


def test_an_untouched_lever_form_lists_what_is_required(chrome):
    page, got, _ = read(chrome, "lever", named=False)
    try:
        assert got["state"] == "missing"
        labels = " | ".join(got["missing"])
        for asked in ("Full name", "Email", LEVER_RADIO):
            assert asked in labels, asked
        assert "Phone" not in labels  # not marked required
        assert page.eval("window.clicked") == 0 and page.eval("window.submitted") == 0
    finally:
        page.close()


def test_after_the_fill_the_panel_is_silent_until_pressed_then_says_ready_and_the_first_human_submit_goes_once(chrome):
    page = chrome.open(vacancy("lever"))
    context = page.isolated()
    page.eval(WATCH, context)
    page.eval(FORM_JS, context)
    try:
        data = {**ANA, "answers": [{"question": LEVER_RADIO, "answer": "Yes", "scope": "all", "kind": "choice"}]}
        decisions = prefill.plan(fields("lever"), data, "k", "lever", note="Nota.", pdf=True)
        files = {"resume": {"name": "CV.pdf", "data": "JVBERi0xLjQK"}, "note": {"name": "N.pdf", "data": "JVBERi0xLjQK"}}
        page.eval("MiBusquedaForm.describe().length", context)
        page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, {json.dumps(files)}, {{{TRACK}}})", context, wait=True)
        settle(page, context)  # the prefill read what it fills; the check is judged from here, with nothing cleared
        page.eval(PANEL % "[]", context)
        values = "JSON.stringify([...document.querySelectorAll('input, textarea, select')].map(n => n.type + n.value + n.checked))"
        before, uploads, clicks = page.eval(values), page.eval("window.uploads.length"), page.eval("window.clickLog.length")
        out = panel_node(page, "BUTTON", "Comprobar ahora")
        remote = page.chrome.send("DOM.resolveNode", {"backendNodeId": out}, page.session)["object"]["objectId"]
        assert page.eval("calls", context) == 0 and since(page, context) == []  # nothing is read before the press
        silent = page.chrome.send("Runtime.callFunctionOn", {"objectId": remote, "returnByValue": True,
            "functionDeclaration": "function () { return this.nextElementSibling.textContent; }"}, page.session)
        assert silent["result"]["value"] == ""  # nothing is said before the person asks
        sentence = shown_sentence(page)
        assert sentence.startswith("Última comprobación: Lista para tu clic") and sentence.endswith("vuelve a comprobar.")
        assert page.eval("calls", context) == 1  # one reading, made by the press
        got = since(page, context)
        assert "form:" in " ".join(got) and "email" in got  # the counter does see reads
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
    page, got, context = read(chrome, "comprobar-paso", named=False)
    try:
        assert got["state"] == "step" and got["missing"] == ["Full name"]
        assert "Pulsa Siguiente tú" in panel_sentence(page, context)
        assert page.eval("window.clicked") == 0
    finally:
        page.close()


def test_an_intermediate_step_with_a_rejected_value_says_so_before_suggesting_to_advance(chrome):
    page, got, context = read(chrome, "comprobar-paso", named=False, before="document.querySelector('form').insertAdjacentHTML('afterbegin', "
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


@pytest.mark.parametrize("system,reason", [("comprobar-dos-envios", "buttons"), ("comprobar-captcha", "captcha"), ("comprobar-contrasena", "password"),
                                           ("comprobar-envio-raro", "buttons"), ("comprobar-reinicio", "no-send"),
                                           ("comprobar-personalizado", "custom")])
def test_an_unclear_or_blocked_page_asks_for_help_and_is_never_ready(chrome, system, reason):
    page, got, _ = read(chrome, system)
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


def test_two_forms_written_to_are_two_candidates_and_nothing_is_called_ready(chrome):
    page, context = opened(chrome, "comprobar-dos-formularios")
    try:
        touch(page, context, 0)
        touch(page, context, 1)
        got = page.eval("MiBusquedaForm.inspect()", context)
        assert (got["state"], got["reason"]) == ("help", "forms")
    finally:
        page.close()


def test_the_application_is_the_form_that_sends_and_a_contact_form_is_never_read(chrome):
    page, got, _ = read(chrome, "comprobar-contacto", "document.querySelector('#application input[name=name]').value = 'Ana'")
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
    page, got, context = read(chrome, "comprobar-personalizado", "document.querySelectorAll('[role=group]')[1].remove()")
    try:
        assert got["state"] == "missing" and got["missing"] == ["Are you authorized to work here?"]
        page.eval("document.querySelector('[aria-pressed]').setAttribute('aria-pressed', 'true')")
        assert page.eval("MiBusquedaForm.inspect().state", context) == "ready"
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


def test_the_check_that_read_the_application_changes_no_id_the_panel_links_to(chrome):
    page, context = opened(chrome, "comprobar-base")
    try:
        touch(page, context)
        page.eval("document.querySelector('input[name=name]').value = 'Ana'; document.querySelector('input[name=email]').value = ''")
        listed = page.eval("MiBusquedaForm.describe().filter(f => f.name === 'email').map(f => f.id)[0]", context)
        page.eval("Element.prototype.scrollIntoView = function () { window.reached = this.name; };", context)
        page.eval(PANEL % json.dumps([{"id": listed, "label": "Email", "note": "tuyo"}]), context)
        page.eval("document.querySelector('input[name=email]').closest('label').insertAdjacentHTML('beforebegin', '<label>Extra <input name=extra></label>')")
        assert shown_sentence(page).startswith("Última comprobación: Falta contestar: Email")  # the check read the page, new field included
        assert page.eval("window.reached", context) is None  # nothing has been followed yet
        press(page, panel_node(page, "B", "Email"))
        assert page.eval("window.reached", context) == "email"  # the original node, though a renumbering would point at the new field
    finally:
        page.close()


BASE_DONE = ("document.querySelector('input[name=name]').value = 'Ana';"
             "document.querySelector('input[name=email]').value = 'a@example.test';")


def inject(markup, where="form"):
    return BASE_DONE + f"document.querySelector({json.dumps(where)}).insertAdjacentHTML('beforeend', {json.dumps(markup)})"


@pytest.mark.parametrize("markup,state,reason", [
    ("<input type=image alt=Go src='data:image/gif;base64,R0lGODlhAQABAAAAACw=' width=20 height=20>", "help", "buttons"),
    ("<input type=password name=pw form=nowhere>", "ignored", ""),
    ("<div inert><button type=submit>Enviar</button></div>", "ready", ""),
    ("<input type=text name=hidden required style='display:none'>", "check", ""),
    ("<input type=text name=honeypot required>", "check", ""),
    ("<div style='opacity:0'><button type=submit>Enviar</button></div>", "ready", ""),
    ("<div role=group aria-label='Pick a branch' aria-invalid=true><span>Madrid</span></div>", "check", ""),
    ("<div><label>Country *</label><button type=button aria-haspopup=listbox>Choose</button></div>", "help", "custom"),
    ("<button type=reset>Continuar</button>", "ready", ""),
    ("<input type=reset value=Siguiente>", "ready", ""),
    ("<button type=submit>Continuar</button>", "help", "buttons"),
    ("<fieldset><legend>País</legend><button type=button aria-haspopup=listbox aria-label='País *'>Elige</button></fieldset>", "help", "custom"),
])
def test_the_forms_own_controls_decide_the_result(chrome, markup, state, reason):
    page, context = opened(chrome, "comprobar-base")
    page.eval("document.querySelector('form').id = 'app'")
    try:
        touch(page, context)
        page.eval(inject(markup))
        got = page.eval("MiBusquedaForm.inspect()", context)
        if state == "ignored":  # a password owned by no form is not part of this application
            state = "ready"
        assert got["state"] == state and got["reason"] == reason
        if "Pick a branch" in markup:
            assert got["flagged"] == ["Pick a branch"]
        elif state == "check":
            assert got["flagged"] == ["un campo que no veo"]
    finally:
        page.close()


def test_a_password_that_belongs_to_the_form_from_outside_asks_for_help(chrome):
    page, context = opened(chrome, "comprobar-base")
    page.eval("document.querySelector('form').id = 'app'")
    try:
        touch(page, context)
        page.eval(BASE_DONE + "document.body.insertAdjacentHTML('beforeend', '<input type=password form=app>')")
        got = page.eval("MiBusquedaForm.inspect()", context)
        assert (got["state"], got["reason"]) == ("help", "password")
    finally:
        page.close()


def test_the_only_send_button_inside_a_disabled_section_is_never_ready(chrome):
    page, got, _ = read(chrome, "comprobar-base", BASE_DONE + "document.querySelector('button[type=submit]').parentElement.setAttribute('aria-disabled', 'true')")
    try:
        assert (got["state"], got["reason"]) == ("help", "no-send")
    finally:
        page.close()


def test_a_form_whose_action_names_no_job_of_the_pages_address_is_never_read(chrome):
    """Only a form whose own action is the application route of the chosen vacancy is the application: the contact form that
    took the CV, a form that sends to another job, to a number that only starts or ends like its id, to another site, to a
    contact path under the vacancy's own route or nowhere is not, and its answers and file are not read to find out."""
    for action in ("#", "/contact", "/jobs/7654321/applications", "/jobs/123456/applications", "/jobs/12345678/applications",
                   "/jobs/1234567/contact", "https://other.example.test/jobs/1234567/applications"):
        page, context = opened(chrome, "comprobar-base")
        try:
            page.eval(f"document.querySelector('form').setAttribute('action', {json.dumps(action)})")
            touch(page, context)
            got = page.eval("MiBusquedaForm.inspect()", context)
            assert (got["state"], got["reason"]) == ("help", "forms"), action
            assert since(page, context) == [], action
        finally:
            page.close()


def checked_with(chrome, answer, action, extra=""):
    """What the check says for a form whose action is `action`, after a fill that carried `answer` as the window's vacancy."""
    page, context = opened(chrome, "comprobar-base")
    try:
        page.eval(f"document.querySelector('form').setAttribute('action', {json.dumps(action)})")
        file_id = page.eval("MiBusquedaForm.describe().filter(f => f.type === 'file').map(f => f.id)[0]", context)
        page.eval("MiBusquedaForm.apply(%s, %s, {track: true, vacancy: %s})" % (
            json.dumps([{"id": file_id, "action": "file", "which": "resume"}]), json.dumps(CV), json.dumps(answer)), context, wait=True)
        settle(page, context)
        page.eval(BASE_DONE + extra)
        return page.eval("MiBusquedaForm.inspect().state", context)
    finally:
        page.close()


def test_a_form_is_read_only_when_it_sends_to_the_address_the_app_builds_for_the_chosen_vacancy(chrome):
    """The answer is the real one of prefill.vacancy for a fictitious Greenhouse role: its own address is the application,
    while another path of the same site, a longer id, another board or another scheme is not."""
    row = {"url": FORM_URL, "key": "k"}
    answer = prefill.vacancy(row, FORM_URL)
    assert answer == {"destinations": [FORM_URL]}
    for action, state in ((FORM_URL, "ready"), (FORM_URL + "/contact", "help"), (FORM_URL + "9", "help"),
                          (FORM_URL.replace("exampleco", "otherco"), "help"), (FORM_URL.replace("https", "http"), "help")):
        assert checked_with(chrome, answer, action) == state, action


POST = "document.querySelector('form').setAttribute('method', 'post');"
HIDDEN = "document.querySelector('form').insertAdjacentHTML('beforeend', \"<input type=hidden name=for value=exampleco><input type=hidden name=token value=4001001>\");"


def test_an_embedded_form_is_read_only_when_the_request_it_sends_names_its_own_board_and_job(chrome):
    """A POST keeps the query of its action; a GET replaces it with the form's fields, so the vacancy then has to be in
    hidden fields. Another operation, a second identifier or another letter case is not the same destination."""
    embedded = "https://boards.greenhouse.io/embed/job_app?for=exampleco&token=4001001"
    answer = prefill.vacancy({"url": embedded, "key": "k"}, embedded)
    assert answer == {"destinations": [embedded]}
    contact = "https://boards.greenhouse.io/embed/contact?for=exampleco&token=4001001"
    for action, extra, state in (
            (embedded, POST, "ready"), (embedded, HIDDEN, "ready"),
            (embedded, "", "help"),  # GET: the browser drops the query and the form has no such fields
            (contact, POST, "help"), (embedded.replace("4001001", "4001002"), POST, "help"),
            (embedded + "&action=preview", POST, "help"), (embedded + "&token=4001002", POST, "help"),
            (embedded.replace("job_app", "Job_App"), POST, "help"),
            (embedded, HIDDEN + "document.querySelector('form').insertAdjacentHTML('beforeend', '<input type=hidden name=token value=9>');", "help")):
        assert checked_with(chrome, answer, action, extra) == state, (action, extra)


def test_the_app_names_no_destination_for_a_page_of_another_role_or_a_page_of_no_known_system():
    row = {"url": FORM_URL, "key": "k"}
    assert prefill.vacancy(row, "https://job-boards.greenhouse.io/exampleco/jobs/4009999") is None
    assert prefill.vacancy(row, "https://careers.fictional.example/jobs/4001001") is None


def test_a_form_the_window_answered_no_destination_for_is_never_read(chrome):
    assert checked_with(chrome, {}, "/jobs/1234567/applications") == "help"


@pytest.mark.parametrize("attribute,state", [
    ("formaction=/contact", "help"),
    ("formaction=https://other.example.test/jobs/1234567/applications", "help"),
    ("formaction=/jobs/1234567/applications", "ready"),
    ("formmethod=get", "help"),
    ("formnovalidate", "help"),
    ("formtarget=_blank", "help"),
])
def test_a_send_button_that_sends_elsewhere_than_its_form_is_never_ready(chrome, attribute, state):
    page, got, context = read(chrome, "comprobar-base", BASE_DONE + "document.querySelector('button[type=submit]')"
                              f".setAttribute({json.dumps(attribute.split('=')[0])}, {json.dumps(attribute.partition('=')[2])})")
    try:
        assert got["state"] == state, attribute
        if state == "help":
            assert got["reason"] == "buttons"
    finally:
        page.close()


def test_a_button_of_a_dialog_form_that_only_closes_it_is_never_announced_as_the_send(chrome):
    page, got, _ = read(chrome, "comprobar-base", BASE_DONE + "document.querySelector('form').setAttribute('method', 'dialog')")
    try:
        assert (got["state"], got["reason"]) == ("help", "buttons")
    finally:
        page.close()


@pytest.mark.parametrize("style", [
    "pointer-events:none",
    "display:block;width:0;height:0;padding:0;border:0;overflow:hidden",
])
def test_a_send_button_the_mouse_cannot_press_is_never_ready(chrome, style):
    page, got, _ = read(chrome, "comprobar-base", BASE_DONE + f"document.querySelector('button[type=submit]').style.cssText = {json.dumps(style)}")
    try:
        assert (got["state"], got["reason"]) == ("help", "no-send")
    finally:
        page.close()


def test_a_send_button_whose_child_receives_the_mouse_is_still_pressable(chrome):
    page, got, _ = read(chrome, "comprobar-base", BASE_DONE + "const b = document.querySelector('button[type=submit]');"
                        "b.style.pointerEvents = 'none'; b.innerHTML = '<span style=\"pointer-events:auto\">Submit application</span>'")
    try:
        assert got["state"] == "ready"
    finally:
        page.close()


def test_a_send_button_whose_only_pressable_child_is_hidden_or_has_no_surface_is_never_ready(chrome):
    for child in ('<span style="pointer-events:auto;visibility:hidden">Submit application</span>',
                  '<span style="pointer-events:auto;display:block;width:0;height:0;overflow:hidden">Submit application</span>'):
        page, got, _ = read(chrome, "comprobar-base", BASE_DONE + "const b = document.querySelector('button[type=submit]');"
                            f"b.style.pointerEvents = 'none'; b.innerHTML = {json.dumps(child)}")
        try:
            assert (got["state"], got["reason"]) == ("help", "no-send"), child
        finally:
            page.close()


def test_a_page_that_changes_its_address_without_a_new_document_is_no_longer_the_identified_application(chrome):
    page, got, context = read(chrome, "comprobar-base", BASE_DONE)
    try:
        assert got["state"] == "ready"
        page.eval("history.pushState({}, '', '?job=1234567&step=contact')")
        assert page.eval("MiBusquedaForm.inspect()", context)["reason"] == "forms"
    finally:
        page.close()


def through_the_bridge(chrome, answer, extra=""):
    """The window's own bridge, against a stand-in for the Mac program that replies with `answer` (what the real route
    returned for the chosen role): what the check says once the bridge filled the page, and what it read to say it."""
    page, context = opened(chrome, "comprobar-base")
    try:
        page.eval("document.querySelector('form').setAttribute('action', %s)" % json.dumps(FORM_URL))
        page.eval("""globalThis.webkit = {messageHandlers: {hunter: {postMessage: async (m) => ({
          ok: true, company: 'X', title: 'Y', warnings: [], file: %s, vacancy: %s,
          fields: [{id: m.fields.find((f) => f.type === 'file').id, action: 'file', which: 'resume'}]})}}}""" % (
            json.dumps(CV["resume"]), json.dumps(answer) if answer else "undefined"), context)
        page.eval(BRIDGE_JS, context)
        settle(page, context)
        page.eval(BASE_DONE + extra)
        page.eval("globalThis.mark = reads.length", context)
        got = page.eval("MiBusquedaForm.inspect()", context)
        return got, since(page, context)
    finally:
        page.close()


def test_the_bridge_hands_the_servers_vacancy_to_the_check_and_without_it_nothing_is_read(chrome):
    row = {"url": FORM_URL, "key": "k"}
    ready, _ = through_the_bridge(chrome, prefill.vacancy(row, FORM_URL))
    assert ready["state"] == "ready"
    missing, _ = through_the_bridge(chrome, prefill.vacancy(row, FORM_URL), "document.querySelector('input[name=name]').value = '';")
    assert missing["state"] == "missing"  # the reading follows what the person edits after the bridge's fill
    for answer in (prefill.vacancy(row, "https://job-boards.greenhouse.io/exampleco/jobs/4009999"),
                   prefill.vacancy(row, FORM_URL + "/contact"), None):
        got, reads = through_the_bridge(chrome, answer)
        assert (got["state"], got["reason"]) == ("help", "forms")
        assert reads == []  # no field, notice or file of the page was read


def test_two_forms_that_ask_for_a_file_leave_the_file_unread_when_only_one_took_the_cv(chrome):
    page, context = opened(chrome, "comprobar-dos-formularios")
    try:
        touch(page, context, 0)
        got = page.eval("MiBusquedaForm.inspect()", context)
        assert (got["state"], got["reason"]) == ("help", "forms")
        assert since(page, context) == []  # not even the attached file's list was read to find that out
    finally:
        page.close()


def test_a_required_group_answered_only_by_a_button_of_another_form_asks_for_help(chrome):
    page, context = opened(chrome, "comprobar-base")
    try:
        touch(page, context)
        page.eval(BASE_DONE + "document.body.insertAdjacentHTML('beforeend', '<form id=other></form>');"
                  "document.querySelector('form').insertAdjacentHTML('beforeend', \"<div role=group aria-required=true "
                  "aria-label='Pick'><button type=button form=other aria-pressed=true>Yes</button></div>\")")
        got = page.eval("MiBusquedaForm.inspect()", context)
        assert (got["state"], got["reason"]) == ("help", "custom")
    finally:
        page.close()


def test_a_multiple_menu_is_answered_only_by_a_chosen_enabled_option_with_a_value(chrome):
    """The order of the options never decides: a disabled chosen option before an empty enabled one answers nothing, and an
    empty chosen option before an enabled one with a value answers."""
    cases = (
        ("<option value=mx disabled selected>MX</option><option value=''  selected>-</option>", "missing"),
        ("<option value='' selected>-</option><option value=cdmx selected>CDMX</option>", "ready"),
    )
    for options, state in cases:
        page, got, _ = read(chrome, "comprobar-base", inject(f"<label>Ciudad * <select name=city multiple>{options}</select></label>"))
        try:
            assert got["state"] == state, options
        finally:
            page.close()


def test_the_only_send_button_being_inert_is_never_ready(chrome):
    page, got, _ = read(chrome, "comprobar-base", BASE_DONE + "document.querySelector('form').inert = true")
    try:
        assert (got["state"], got["reason"]) == ("help", "no-send")
    finally:
        page.close()


def test_a_page_rejection_on_a_grouped_checkbox_is_flagged_by_its_label(chrome):
    page, got, _ = read(chrome, "comprobar-base", inject(
        "<fieldset><legend>Interests</legend><label><input type=checkbox name=i aria-invalid=true>Data</label>"
        "<label><input type=checkbox name=i>Web</label></fieldset>"))
    try:
        assert got["state"] == "check" and got["flagged"] == ["Interests"]
    finally:
        page.close()


@pytest.mark.parametrize("buttons,state,missing", [
    ("<button type=button aria-pressed=false>Yes</button><button type=button aria-pressed=false>No</button>", "missing", ["Authorized? *"]),
    ("<button type=button aria-pressed=true>Yes</button><button type=button aria-pressed=false>No</button>", "ready", []),
    ("<button type=button>Yes</button><button type=button>No</button>", "help", []),
])
def test_a_yes_no_question_marked_with_an_asterisk_counts_only_by_its_own_state(chrome, buttons, state, missing):
    page, got, _ = read(chrome, "comprobar-base", inject(f"<div><label>Authorized? *</label>{buttons}</div>"))
    try:
        assert got["state"] == state and got["missing"] == missing
    finally:
        page.close()


def test_an_error_inside_a_label_never_brings_the_typed_value_back_through_the_label(chrome):
    typed = "ana secreta@x.test"
    page, got, context = read(chrome, "comprobar-base", BASE_DONE + (
        f"const email = document.querySelector('input[name=email]'); email.value = '{typed}';"
        f"email.closest('label').insertAdjacentHTML('afterbegin', '<span class=error>{typed} no es válido</span>')"))
    try:
        assert got["state"] == "check" and got["flagged"] == ["Email", "un aviso de la página"]
        assert "secreta" not in json.dumps(got) and "secreta" not in panel_sentence(page, context)
    finally:
        page.close()


def test_a_reading_that_cannot_be_made_replaces_the_old_ready_with_help(chrome):
    page, got, context = read(chrome, "comprobar-base", BASE_DONE)
    try:
        assert got["state"] == "ready"
        page.eval("globalThis.check = () => { if (globalThis.broken) throw new Error('page'); return MiBusquedaForm.inspect(); }", context)
        assert panel_sentence(page, context).startswith("Última comprobación: Lista para tu clic")
        page.eval("globalThis.broken = true", context)
        press(page, panel_node(page, "BUTTON", "Comprobar ahora"))
        assert "Lista" not in " ".join(panel_texts(page)) and any("No pude comprobar" in t for t in panel_texts(page))
    finally:
        page.close()


def test_a_step_shows_one_next_action_and_the_panel_keeps_the_human_control_notice(chrome):
    page, got, context = read(chrome, "comprobar-paso", named=False)
    try:
        assert any("pulsa Enviar tú" in t for t in panel_texts_after(page, context, False))
        texts = panel_texts_after(page, context, True)
        assert any("Pulsa Siguiente tú" in t for t in texts) and not any("Enviar" in t for t in texts)
        assert any("Hunter no envió la solicitud al comprobarla" in t for t in texts)
    finally:
        page.close()


def opened(chrome, system):
    page = chrome.open(vacancy(system))
    context = page.isolated()
    page.eval(WATCH, context)
    page.eval(FORM_JS, context)
    return page, context


def test_when_nothing_took_the_cv_nothing_is_read_and_the_answer_is_help(chrome):
    page, context = opened(chrome, "comprobar-contacto")
    try:
        page.eval(PANEL % "[]", context)
        assert "No distingo cuál es el formulario" in shown_sentence(page)
        assert page.eval("calls", context) == 1 and since(page, context) == []  # no control, form or notice was read
    finally:
        page.close()


def test_a_contact_form_that_only_took_a_name_is_never_the_application_and_is_not_read(chrome):
    page, context = opened(chrome, "comprobar-contacto")
    try:
        touch(page, context, 0, fill="name")  # the normal prefill recognises a name there
        page.eval(PANEL % "[]", context)
        assert "No distingo cuál es el formulario" in shown_sentence(page)
        assert page.eval("calls", context) == 1 and since(page, context) == []
    finally:
        page.close()


def test_with_the_cv_in_the_application_the_contact_form_and_its_notice_are_never_read(chrome):
    page, context = opened(chrome, "comprobar-contacto")
    try:
        touch(page, context)
        page.eval("document.querySelector('#application input[name=name]').value = 'Ana'")
        page.eval(PANEL % "[]", context)
        assert shown_sentence(page).startswith("Última comprobación: Lista para tu clic")
        got = since(page, context)
        assert "name" in got and "form:application" in got  # the application is read: the observer works
        assert not any(r in got for r in ("message", "email", "form:contact", "text:contact-alert"))
        page.eval("document.querySelector('#application').replaceWith(document.querySelector('#application').cloneNode(true))")
        assert "No distingo cuál es el formulario" in shown_sentence(page)  # a replacement is nobody's until Hunter fills it
    finally:
        page.close()


def test_pressing_again_after_the_page_changed_reads_the_page_as_it_is_now(chrome):
    page, got, context = read(chrome, "comprobar-base", BASE_DONE)
    try:
        assert got["state"] == "ready"
        page.eval(PANEL % "[]", context)
        assert "Lista para tu clic" in shown_sentence(page)
        page.eval("document.querySelector('input[name=email]').value = ''")
        assert "Falta contestar: Email" in shown_sentence(page)
    finally:
        page.close()


def test_a_contact_form_that_took_the_one_cv_beside_an_unfilled_application_is_never_called_ready(chrome):
    """The plan gives the single CV to the first field it recognises by its label; when the application asks for no
    file, the contact form takes it, and a CV given by label is no sign of the vacancy's own form."""
    page, context = opened(chrome, "comprobar-contacto-primero")
    try:
        prefill_for_real(page, context)
        assert page.eval("document.querySelector('#contact input[type=file]').files.length") == 1
        assert page.eval("document.querySelectorAll('#application input[type=file]').length") == 0
        page.eval("document.querySelector('#contact textarea').value = 'Hola'; document.querySelector('#contact input[name=name]').value = 'Ana'")
        got = page.eval("MiBusquedaForm.inspect()", context)
        assert (got["state"], got["reason"]) == ("help", "forms")
        assert since(page, context) == []  # and no answer or file of the contact form was read to find that out
    finally:
        page.close()


def test_a_cover_letter_alone_never_identifies_the_application(chrome):
    page, context = opened(chrome, "comprobar-carta")
    try:
        prefill_for_real(page, context, pdf=False, note_pdf=True)
        assert page.eval("document.querySelector('input[type=file]').files.length") == 1  # the letter was attached
        page.eval("document.querySelector('input[name=name]').value = 'Ana'")
        got = page.eval("MiBusquedaForm.inspect()", context)
        assert (got["state"], got["reason"]) == ("help", "forms")
        assert since(page, context) == []  # and nothing of the page was read to find that out
    finally:
        page.close()


def test_a_form_the_site_empties_after_the_cv_is_nobodys_until_hunter_fills_it_again(chrome):
    page, context = opened(chrome, "comprobar-base")
    try:
        prefill_for_real(page, context)
        page.eval(BASE_DONE)
        assert page.eval("MiBusquedaForm.inspect().state", context) == "ready"
        page.eval("document.querySelector('input[type=file]').value = ''")
        assert page.eval("MiBusquedaForm.inspect().reason", context) == "forms"
    finally:
        page.close()


def test_two_forms_that_took_a_cv_stay_ambiguous_even_if_a_later_fill_reaches_only_one(chrome):
    page, context = opened(chrome, "comprobar-dos-formularios")
    try:
        touch(page, context, 0)
        touch(page, context, 1)
        page.eval("document.querySelectorAll('form')[1].querySelector('input[type=file]').remove()")  # no rival file field left
        touch(page, context, 0)
        assert page.eval("MiBusquedaForm.inspect().reason", context) == "forms"
    finally:
        page.close()


def test_a_fill_outside_the_windows_main_document_remembers_no_form(chrome):
    page, context = opened(chrome, "comprobar-base")
    try:
        got = page.eval("MiBusquedaForm.describe().filter(f => f.type === 'file').map(f => f.id)[0]", context)
        action = {"id": got, "action": "file", "which": "resume"}
        # Not tracked, as in a frame or Chrome: even with a valid destination and a form that sends to it, nothing is remembered.
        page.eval("MiBusquedaForm.apply([%s], %s, {vacancy: {destinations: %s}})" % (
            json.dumps(action), json.dumps(CV), json.dumps(DESTINATIONS)), context, wait=True)
        settle(page, context)
        page.eval(BASE_DONE)
        assert page.eval("MiBusquedaForm.inspect().reason", context) == "forms"
        touch(page, context)  # the same fill in the main document is remembered, so the refusal above is the missing track
        assert page.eval("MiBusquedaForm.inspect().state", context) == "ready"
    finally:
        page.close()


def test_a_send_button_that_the_browser_refuses_by_its_own_validity_is_never_ready(chrome):
    page, got, _ = read(chrome, "comprobar-base", BASE_DONE + "document.querySelector('button[type=submit]').setCustomValidity('no')")
    try:
        assert got["state"] == "check" and got["flagged"] == ["un botón de la página"]
    finally:
        page.close()


def test_a_shown_live_notice_without_a_role_is_a_rejection_the_check_cannot_classify(chrome):
    typed = "ana.secreta@example.test"
    page, got, context = read(chrome, "comprobar-base", inject(f"<div aria-live=assertive>{typed} ya está registrado</div>"))
    try:
        assert got["state"] == "check" and got["flagged"] == ["un aviso de la página"]
        assert typed not in json.dumps(got) and typed not in panel_sentence(page, context)
    finally:
        page.close()


def test_an_image_send_control_is_named_by_what_is_shown_not_by_its_value(chrome):
    page, got, _ = read(chrome, "comprobar-base", BASE_DONE + "document.querySelector('button[type=submit]').remove();"
                        "document.querySelector('form').insertAdjacentHTML('beforeend', \"<input type=image value=Submit alt='Save draft' "
                        "src='data:image/gif;base64,R0lGODlhAQABAAAAACw=' width=20 height=20>\")")
    try:
        assert (got["state"], got["reason"]) == ("help", "no-send")
    finally:
        page.close()


def test_a_next_role_button_owned_by_another_form_is_not_this_forms_step(chrome):
    page, got, _ = read(chrome, "comprobar-base", BASE_DONE + "document.querySelector('button[type=submit]').remove();"
                        "const other = document.createElement('form'); other.id = 'other'; document.body.append(other);"
                        "const next = document.createElement('button'); next.setAttribute('role', 'button'); next.type = 'button';"
                        "next.setAttribute('form', 'other'); next.textContent = 'Next'; document.querySelector('form').append(next)")
    try:
        assert (got["state"], got["reason"]) == ("help", "no-send")
    finally:
        page.close()


def test_a_label_never_follows_aria_labelledby_to_another_forms_notice(chrome):
    page, got, context = read(chrome, "comprobar-contacto", "document.querySelector('#contact-alert').hidden = false;"
                              "document.querySelector('#application input[name=name]').setAttribute('aria-labelledby', 'contact-alert');"
                              "document.querySelector('#application input[name=name]').labels[0].firstChild.remove()", named=False)
    try:
        assert got["missing"] == ["una pregunta"]
        assert "text:contact-alert" not in since(page, context)
    finally:
        page.close()


@pytest.mark.parametrize("notice", [
    "<div role=alert>{typed} ya está registrado <button type=button>Cerrar</button></div>",
    "<label>Contacto <span role=alert>{typed} ya está registrado</span></label>",
])
def test_a_rejection_notice_with_a_control_or_a_shared_label_still_blocks_ready_and_is_never_copied(chrome, notice):
    typed = "ana.secreta@example.test"
    page, got, context = read(chrome, "comprobar-base", inject(notice.format(typed=typed)))
    try:
        assert got["state"] == "check" and "un aviso de la página" in got["flagged"]
        assert "secreta" not in json.dumps(got) and "secreta" not in panel_sentence(page, context)
    finally:
        page.close()


def test_a_label_found_beside_a_field_never_carries_an_error_inside_it(chrome):
    typed = "ana.secreta@example.test"
    page, got, context = read(chrome, "comprobar-base", BASE_DONE + (
        "document.querySelector('form').insertAdjacentHTML('beforeend', "
        f"'<div><div class=label>Tu otro correo <span class=error>{typed} ya existe</span></div><input type=text name=other required></div>')"))
    try:
        assert got["state"] == "missing" and got["missing"] == ["Tu otro correo"]
        assert "secreta" not in json.dumps(got) and "secreta" not in panel_sentence(page, context)
    finally:
        page.close()


def test_a_fields_own_asterisk_still_makes_it_required_when_a_legend_gives_the_label(chrome):
    page, got, _ = read(chrome, "comprobar-base", inject(
        "<fieldset><legend>Experiencia</legend><input type=text name=extra aria-label='Portfolio *'></fieldset>"))
    try:
        assert got["state"] == "missing" and got["missing"] == ["Experiencia"]
    finally:
        page.close()


def test_a_required_answer_group_is_not_answered_by_a_checked_option_nobody_can_choose(chrome):
    page, got, _ = read(chrome, "comprobar-base", inject(
        "<div role=radiogroup aria-required=true aria-label='Elige'><input type=radio name=pick checked disabled>"
        "<input type=radio name=pick></div>"))
    try:
        assert got["state"] == "missing" and got["missing"] == ["Elige"]
    finally:
        page.close()


def test_a_reset_button_called_next_is_never_offered_as_the_step(chrome):
    page, got, _ = read(chrome, "comprobar-base", BASE_DONE + "document.querySelector('button[type=submit]').remove();"
                        "document.querySelector('form').insertAdjacentHTML('beforeend', '<button type=reset>Siguiente</button>')")
    try:
        assert (got["state"], got["reason"]) == ("help", "no-send")
    finally:
        page.close()


def test_pressing_the_check_during_the_fills_send_guard_reads_nothing_and_asks_to_wait(chrome):
    page, context = opened(chrome, "comprobar-base")
    try:
        touch_action = page.eval("MiBusquedaForm.describe().filter(f => f.type === 'file').map(f => f.id)[0]", context)
        action = {"id": touch_action, "action": "file", "which": "resume"}
        page.eval(f"MiBusquedaForm.apply([{json.dumps(action)}], {json.dumps(CV)}, {{{TRACK}}})", context, wait=True)
        page.eval("globalThis.mark = reads.length", context)  # apply has returned; its guard still holds the send for 1.5 s
        page.eval(PANEL % "[]", context)
        assert "aún está llenando" in shown_sentence(page)
        assert page.eval("calls", context) == 1 and since(page, context) == []  # the press asked once and nothing was read
    finally:
        page.close()


def test_a_cv_field_the_page_moves_to_another_form_no_longer_identifies_the_form_it_was_filled_in(chrome):
    page, context = opened(chrome, "comprobar-base")
    try:
        prefill_for_real(page, context)
        page.eval(BASE_DONE)
        assert page.eval("MiBusquedaForm.inspect().state", context) == "ready"
        page.eval("document.body.insertAdjacentHTML('beforeend', '<form id=elsewhere action=/jobs/1234567/applications><input name=other value=x><button>Send</button></form>');"
                  "document.querySelector('input[type=file]').setAttribute('form', 'elsewhere')")
        page.eval("globalThis.mark = reads.length", context)
        assert page.eval("MiBusquedaForm.inspect().reason", context) == "forms"
        assert since(page, context) == []  # neither form's answers nor files were read to find that out
    finally:
        page.close()


@pytest.mark.parametrize("markup,missing", [
    ("<fieldset><legend>Condiciones</legend><label><input type=checkbox name=terms value=a>Acepto los términos *</label>"
     "<label><input type=checkbox name=terms value=b>Otra</label></fieldset>", "Condiciones"),
    ("<fieldset><legend>Condiciones</legend><label><input type=checkbox name=terms value=a>Acepto los términos *</label>"
     "<label><input type=checkbox name=terms value=b checked>Otra</label></fieldset>", "Condiciones"),
    ("<label>Ciudad * <select name=city multiple><option value='' selected>-</option><option value=mx disabled selected>MX</option>"
     "<option value=cdmx>CDMX</option></select></label>", "Ciudad *"),
    ("<div role=radiogroup aria-required=true aria-label=Elige><div aria-disabled=true><div role=radio aria-checked=true>A</div></div>"
     "<div role=radio aria-checked=false>B</div></div>", "Elige"),
    ("<label>Ciudad * <select name=city><option value=''>-</option><option value=mx disabled selected>MX</option></select></label>", "Ciudad *"),
    ("<label role=alert for=other>ana.secreta@example.test ya existe</label><input id=other name=other required>", "una pregunta"),
])
def test_a_required_question_without_a_usable_answer_is_missing_by_a_safe_label(chrome, markup, missing):
    page, got, context = read(chrome, "comprobar-base", inject(markup))
    try:
        assert got["state"] == "missing" and got["missing"] == [missing]
        assert "secreta" not in json.dumps(got) and "secreta" not in panel_sentence(page, context)
    finally:
        page.close()


def test_a_competing_next_step_submit_is_said_in_words_that_do_not_make_next_a_send(chrome):
    page, got, context = read(chrome, "comprobar-base", inject("<button type=submit>Continuar</button>"))
    try:
        sentence = panel_sentence(page, context)
        assert got["reason"] == "buttons" and "No distingo cuál es el botón que envía la solicitud" in sentence
        assert "más de un botón que envía" not in sentence
    finally:
        page.close()


def test_a_cv_field_the_page_moves_while_it_is_attached_identifies_nothing_and_never_keeps_the_send_blocked(chrome):
    page, context = opened(chrome, "comprobar-base")
    try:
        page.eval("document.body.insertAdjacentHTML('beforeend', '<form id=elsewhere action=/jobs/1234567/applications><input name=other value=x><button>Send</button></form>');"
                  "document.querySelector('input[type=file]').addEventListener('change', (e) => e.target.setAttribute('form', 'elsewhere'))")
        touch(page, context)
        got = page.eval("MiBusquedaForm.inspect()", context)
        assert (got["state"], got["reason"]) == ("help", "forms")  # not "filling": the guard was released
        assert since(page, context) == []
        page.eval(BASE_DONE)
        send_by_hand(page)
        assert page.eval("window.submitted") == 1
    finally:
        page.close()


def test_a_cv_field_the_page_removes_while_it_is_attached_does_not_break_the_fill(chrome):
    page, context = opened(chrome, "comprobar-base")
    try:
        page.eval("document.querySelector('input[type=file]').addEventListener('change', (e) => e.target.remove())")
        touch(page, context)
        got = page.eval("MiBusquedaForm.inspect()", context)
        assert (got["state"], got["reason"]) == ("help", "forms")
        page.eval(BASE_DONE)
        send_by_hand(page)
        assert page.eval("window.submitted") == 1  # the send is the person's once the guard's time has passed
    finally:
        page.close()
