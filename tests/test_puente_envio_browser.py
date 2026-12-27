"""The form window's bridge (`tooling/puente_ventana.js`) and what it tells Hunter about sending, in real headless Chrome.

Intent (the approved plan for sending with permission): once the fill is done the bridge asks Hunter once, with the page's own reading and whether the
person touched the page; a refusal's one line reaches the panel; the person's own click on the send button, and never a
script's, is counted with how many filled fields they corrected, with or without a permit; and a page shown after a click
reports only when it says the application arrived. Without a live permit the page is not read for sending, and the
only values that leave are the form's own, in the reading a live permit asks for.
"""
import base64
import hashlib
import json

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_comprobar import panel_texts, send_by_hand

pytestmark = needs_chrome
FORM_JS = (EXTENSION / "form.js").read_text(encoding="utf-8")
BRIDGE_JS = (EXTENSION.parent / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")
DESTINATIONS = ["file:///jobs/1234567/applications"]
# Hunter's side of the window, replaced: it answers the fill with the CV and two answers and records every message.
NATIVE = """globalThis.posted = [];
globalThis.sendAnswer = {quiet: true};
globalThis.live = true;
globalThis.webkit = {messageHandlers: {hunter: {postMessage: async (m) => {
  posted.push(m);
  if (m.type === 'fill') {
    const id = (f) => m.fields.find(x => x.name === f || x.type === f).id;
    return {ok: true, company: 'SampleCorp', title: 'Synthetic', warnings: [], file: {name: 'CV.pdf', source: 'test', data: 'JVBERi0xLjQK'},
      vacancy: {destinations: %s},
      fields: [{id: id('file'), action: 'file', which: 'resume'}, {id: id('name'), action: 'fill', value: 'Ana'},
               {id: id('email'), action: 'fill', value: 'ana@example.com'}]};
  }
  if (m.type === 'enviar' && !m.reading) return live ? {need: 'reading'} : {quiet: true};
  return sendAnswer;
}}}};""" % json.dumps(DESTINATIONS)


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def window(chrome, answer="{quiet: true}", before=""):
    """The page with the bridge loaded the way the window loads it, and Hunter's recorder behind it."""
    page = chrome.open((FIXTURES / "comprobar-base.html").as_uri() + "?job=1234567")
    context = page.isolated()
    if before:
        page.eval(before)
    page.eval(NATIVE + f"\nglobalThis.sendAnswer = {answer};", context)
    page.eval(FORM_JS, context)
    page.eval(BRIDGE_JS, context)
    return page, context


def types(page, context):
    return [m["type"] for m in page.eval("posted", context)]


def wait_for(page, context, kind):
    page.wait(f"posted.some(m => m.type === '{kind}' && (m.type !== 'enviar' || m.reading))", timeout=15, context=context)
    return next(m for m in page.eval("posted", context) if m["type"] == kind and (kind != "enviar" or m.get("reading")))


def test_after_the_fill_the_bridge_asks_once_with_the_reading_and_no_value(chrome):
    page, context = window(chrome)
    try:
        asked = wait_for(page, context, "enviar")["reading"]
        assert {k: asked[k] for k in ("state", "reason", "touched", "forbids", "drift", "prefilled")} == {
            "state": "ready", "reason": "", "touched": False, "forbids": False, "drift": 0, "prefilled": 0}
        assert {"label": "Full name", "name": "name", "type": "text", "value": "Ana"} in asked["sent"]
        # the bytes Chrome really holds in the file field, read by the window: the digest of the 9 bytes the plan carried
        assert [x["value"] for x in asked["sent"] if x["type"] == "file"] == [f"CV.pdf|9|{hashlib.sha256(base64.b64decode('JVBERi0xLjQK')).hexdigest()}"]
        assert all(set(f) >= {"id", "label", "kind"} for f in asked["fields"])
        assert types(page, context).count("enviar") == 2 and page.eval("window.submitted") == 0  # the plain ask, then the reading
    finally:
        page.close()


def test_without_a_live_permit_the_page_is_never_read_for_sending(chrome):
    page = chrome.open((FIXTURES / "comprobar-base.html").as_uri() + "?job=1234567")
    context = page.isolated()
    try:
        page.eval(NATIVE + "\nglobalThis.live = false;", context)
        page.eval(FORM_JS, context)
        page.eval(BRIDGE_JS, context)
        page.wait("posted.some(m => m.type === 'enviar')", timeout=15, context=context)
        page.eval("new Promise((done) => setTimeout(done, 1500))", context, wait=True)
        assert [m for m in page.eval("posted", context) if m["type"] == "enviar"] == [{"type": "enviar"}]
    finally:
        page.close()


def test_a_value_the_page_already_held_or_changed_after_the_fill_is_reported_as_not_hunters(chrome):
    page, context = window(chrome, before="document.querySelector('input[name=portfolio]').value = 'https://company.example/preset'")
    try:
        assert wait_for(page, context, "enviar")["reading"]["prefilled"] == 1  # a preselected answer was not Hunter's to write
    finally:
        page.close()
    page, context = window(chrome)
    try:
        page.wait("posted.some(m => m.type === 'fill') && document.querySelector('input[name=name]').value === 'Ana'", context=context)
        page.eval("document.querySelector('input[name=name]').value = 'Someone else'")  # the page's own script, not a key press
        reading = wait_for(page, context, "enviar")["reading"]
        assert reading["drift"] == 1 and reading["touched"] is False
    finally:
        page.close()


def test_a_key_the_person_presses_marks_the_page_touched(chrome):
    page, context = window(chrome)
    try:
        page.chrome.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "a", "text": "a"}, page.session)
        assert wait_for(page, context, "enviar")["reading"]["touched"] is True
    finally:
        page.close()


@pytest.mark.parametrize("reply", ["null", "{ok: false, reason: 'Hunter no respondió.'}"])
def test_a_lost_reply_to_the_send_reading_does_not_invite_another_click(chrome, reply):
    page, context = window(chrome, reply)
    try:
        wait_for(page, context, "enviar")
        lines = panel_texts(page)
        assert any("No pude saber si el envío llegó. No lo repitas" in line for line in lines), lines
        assert not any("para tu clic" in line or "pulsa Enviar" in line or "No se envió nada" in line for line in lines), lines
        assert page.eval("window.submitted") == 0
    finally:
        page.close()


def test_a_refusal_reaches_the_panel_as_one_line_and_the_page_stays_ready_for_the_person(chrome):
    page, context = window(chrome, "{ok: false, refused: true, reason: 'Ya llegaste al tope de 3 envíos de hoy.'}")
    try:
        wait_for(page, context, "enviar")
        for _ in range(40):
            if any("Hunter no envió: Ya llegaste al tope de 3 envíos de hoy. Queda lista para tu clic." in t for t in panel_texts(page)):
                break
            page.eval("new Promise((done) => setTimeout(done, 100))", context, wait=True)
        assert any("Hunter no envió: Ya llegaste" in t for t in panel_texts(page))
        assert page.eval("window.submitted") == 0 and page.eval("window.clicked") == 0
    finally:
        page.close()


def test_only_the_persons_own_click_on_the_send_button_is_counted_with_the_fields_they_corrected_even_without_a_permit(chrome):
    page, context = window(chrome)
    try:
        page.eval("live = false", context)
        page.wait("posted.some(m => m.type === 'fill') && document.querySelector('input[name=name]').value === 'Ana'", context=context)
        page.wait("MiBusquedaForm.inspect().state === 'ready'", context=context)  # the fill's 1.5 s hold on a send is over
        page.eval("document.querySelector('input[name=name]').value = 'Ana B.'")
        page.eval("document.querySelector('button[type=submit]').click()")  # a script's click is not the person's
        page.eval("new Promise((done) => setTimeout(done, 300))", context, wait=True)
        assert "medida" not in types(page, context)
        send_by_hand(page)
        assert wait_for(page, context, "medida") == {"type": "medida", "changed": 1}
    finally:
        page.close()


def test_a_page_shown_after_a_click_reports_only_when_it_says_the_application_arrived(chrome):
    page, context = window(chrome)
    try:
        page.eval("document.body.append('Thank you for applying')")
        page.eval("window.dispatchEvent(new Event('load'))", context)
        assert wait_for(page, context, "resultado") == {"type": "resultado", "confirmed": True}
    finally:
        page.close()
    page, context = window(chrome)
    try:
        page.eval("document.body.append('Welcome back')")
        page.eval("window.dispatchEvent(new Event('load'))", context)
        page.eval("new Promise((done) => setTimeout(done, 2500))", context, wait=True)
        assert "resultado" not in types(page, context)
    finally:
        page.close()


@pytest.mark.parametrize("text, forbids", [
    ("No automated applications.", True),
    ("Please do not use bots to apply to this role.", True),
    ("We do not accept automated submissions.", True),
    ("No se permiten envíos automatizados.", True),
    ("We love applications from everyone and automation of our own hiring tools.", False),
])
def test_a_page_that_says_it_takes_no_automated_applications_is_left_to_the_person(chrome, text, forbids):
    """Intent: a site's explicit refusal of automated applications keeps the click with the person (the approved plan)."""
    page, context = window(chrome)
    page.eval(f"document.body.append({json.dumps(text)})")
    assert page.eval("MiBusquedaForm.forbids()", context) is forbids


def test_a_value_the_page_writes_into_another_field_after_the_fill_is_not_hunters(chrome):
    """Intent: «verificables first»: only answers Hunter wrote count as verified; the page's late values are reported."""
    page, context = window(chrome)
    try:
        page.wait("posted.some(m => m.type === 'fill') && document.querySelector('input[name=name]').value === 'Ana'", context=context)
        page.eval("document.querySelector('input[name=portfolio]').value = 'https://late.example/x'")
        reading = wait_for(page, context, "enviar")["reading"]
        assert reading["prefilled"] == 1 and reading["drift"] == 0
    finally:
        page.close()


def test_a_custom_control_in_the_application_form_makes_it_not_verifiable(chrome):
    """Intent: «verificables first»: a control Hunter cannot read as one value (a pre-marked custom choice) is never vouched for."""
    page, context = window(chrome, before="const f = document.querySelector('button[type=submit]').form; "
                           "const d = document.createElement('div'); d.setAttribute('role', 'radio'); d.setAttribute('aria-checked', 'true'); f.append(d);")
    try:
        reading = wait_for(page, context, "enviar")["reading"]
        assert reading["prefilled"] == 1 and reading["drift"] == 0
    finally:
        page.close()


def test_a_trusted_edit_of_a_filled_field_counts_even_when_the_old_value_is_typed_back(chrome):
    """Intent: the unlock measure never counts a send in which the person corrected a field, even one put back as it was."""
    page, context = window(chrome)
    try:
        page.eval("live = false", context)
        page.wait("posted.some(m => m.type === 'fill') && document.querySelector('input[name=name]').value === 'Ana'", context=context)
        page.wait("MiBusquedaForm.inspect().state === 'ready'", context=context)
        page.eval("const f = document.querySelector('input[name=name]'); f.focus();")
        page.chrome.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "x", "text": "x"}, page.session)
        page.chrome.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": "Backspace", "code": "Backspace", "windowsVirtualKeyCode": 8}, page.session)
        page.chrome.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Backspace", "code": "Backspace", "windowsVirtualKeyCode": 8}, page.session)
        assert page.eval("document.querySelector('input[name=name]').value") == "Ana"
        assert page.eval("MiBusquedaForm.verify().changed", context) == 1
    finally:
        page.close()


def ready_window(chrome):
    page, context = window(chrome)
    page.eval("live = false", context)
    page.wait("posted.some(m => m.type === 'fill') && document.querySelector('input[name=name]').value === 'Ana'", context=context)
    page.wait("MiBusquedaForm.inspect().state === 'ready'", context=context)
    return page, context


@pytest.mark.parametrize("mutation, key", [
    ("document.querySelector('input[name=name]').name = 'nombre'", "changed"),  # the answer would travel under another name
    ("document.querySelector('input[name=name]').closest('label').firstChild.textContent = 'Surname '", "changed"),  # another question
    ("const c = document.createElement('input'); c.type = 'checkbox'; c.required = true; c.checked = true; "
     "document.querySelector('input[name=email]').form.append(c)", "unexplained"),  # a required answer that is never sent
])
def test_an_answer_that_no_longer_goes_where_the_fill_put_it_is_not_vouched_for(chrome, mutation, key):
    """Intent: «verificables first»: each answer stays bound to the question, the name and the required answer Hunter decided."""
    page, context = ready_window(chrome)
    try:
        assert page.eval("MiBusquedaForm.verify()", context) == {"unexplained": 0, "changed": 0, "decided": 3}
        page.eval(mutation)
        assert page.eval(f"MiBusquedaForm.verify().{key}", context) == 1
    finally:
        page.close()


def test_a_menu_whose_chosen_option_would_not_be_sent_gives_no_entry(chrome):
    """Intent: the receipt lists exactly what the form would send: an option inside a disabled group is not sent."""
    page, context = ready_window(chrome)
    try:
        page.eval("const f = document.querySelector('input[name=email]').form; const s = document.createElement('select'); s.name = 'extra'; "
                  "s.innerHTML = '<optgroup disabled label=g><option value=a selected>A</option></optgroup>'; f.append(s)")
        names = [e["name"] for e in page.eval("MiBusquedaForm.snapshot().map(e => ({name: e.name}))", context)]
        assert "extra" not in names and "name" in names
    finally:
        page.close()


def test_a_file_swapped_for_another_is_neither_read_nor_vouched_for(chrome):
    """Intent: the only file Hunter reads is the CV it attached; a substitute changes the form and is never digested."""
    page, context = ready_window(chrome)
    try:
        page.eval("const i = document.querySelector('input[type=file]'); const t = new DataTransfer(); "
                  "t.items.add(new File(['other'], 'CV.pdf', {type: 'application/pdf'})); i.files = t.files")
        page.eval("MiBusquedaForm.hashFiles()", context, wait=True)
        assert page.eval("MiBusquedaForm.snapshot().find(e => e.type === 'file').value.endsWith('|?')", context)
        assert page.eval("MiBusquedaForm.verify().changed", context) == 1
    finally:
        page.close()


@pytest.mark.parametrize("markup, count", [
    ("<button type=submit name=decision value=yes>Apply</button>", 1),  # a named send button transmits its value
    ("<input type=hidden name='job_application[answers][0][value]' value=Yes>", 1),  # a hidden answer
    ("<input type=hidden name=authenticity_token value=abc>", 0),  # a known technical field is not an answer
    ("<input type=hidden name=shift value=night>", 1),  # any other hidden field may carry an answer
    ("<input type=image name=go value=1 src=data:image/gif;base64,R0lGODlhAQABAAAAACw=>", 1),  # an image button is a submitter too
])
def test_an_answer_the_receipt_cannot_record_leaves_the_click_to_the_person(chrome, markup, count):
    """Intent: the person's choice «dejarme ese clic» when a portal sends a response Hunter cannot record."""
    page, context = ready_window(chrome)
    try:
        page.eval(f"document.querySelector('input[name=email]').form.insertAdjacentHTML('beforeend', {json.dumps(markup)})")
        assert page.eval("MiBusquedaForm.verify().unexplained", context) == count
    finally:
        page.close()


def test_a_hidden_field_that_belongs_to_the_form_through_its_form_attribute_leaves_the_click_to_the_person(chrome):
    """Intent: the person's choice «dejarme ese clic» when a portal sends a response Hunter cannot record; the owner's own list decides."""
    page, context = ready_window(chrome)
    try:
        page.eval("const f = document.querySelector('input[name=email]').form; f.id = 'application'; "
                  "document.body.insertAdjacentHTML('beforeend', '<input type=hidden name=shift value=night form=application>')")
        assert page.eval("MiBusquedaForm.verify().unexplained", context) == 1
    finally:
        page.close()
