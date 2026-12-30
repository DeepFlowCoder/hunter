"""The form window's bridge (`tooling/puente_ventana.js`) and what it tells Hunter about sending, in real headless Chrome.

Intent (the approved plan for sending with permission): once the fill is done the bridge asks Hunter once, with the page's own reading and whether the
person touched the page; a refusal's one line reaches the panel; the person's own click on the send button, and never a
script's, is noted as an uncertain send with how many filled fields they corrected, with or without a permit, and the
window says the result is unknown; no content of that click is kept (WebKit never exposes the request body, so what left
cannot be certified); a page shown after a click never credits it. Without a live permit the page is not read for sending.
"""
import base64
import hashlib
import json

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_comprobar import panel_texts, send_by_hand

pytestmark = needs_chrome
FORM_JS = "\n".join((EXTENSION / name).read_text(encoding="utf-8") for name in ("form_window.js", "form_workday.js", "form.js"))  # the window injects both, in this order
BRIDGE_JS = (EXTENSION.parent / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")
DESTINATIONS = ["file:///jobs/1234567/applications"]
# Hunter's side of the window, replaced: it answers the fill with the CV and two answers and records every message.
NATIVE = """globalThis.posted = [];
globalThis.sendAnswer = {quiet: true};
globalThis.live = true;
globalThis.webkit = {messageHandlers: {hunter: {postMessage: async (m) => {
  posted.push(m);
  if (m.type === 'fill') {
    if (globalThis.fillFail) return {ok: false, error: 'Hunter no respondió.'};
    if (globalThis.fillQuiet) return {quiet: true};
    const id = (f) => m.fields.find(x => x.name === f || x.type === f).id;
    return {ok: true, company: 'SampleCorp', title: 'Synthetic', warnings: [], file: {name: 'CV.pdf', source: 'test', data: 'JVBERi0xLjQK'},
      vacancy: {destinations: %s},
      fields: [{id: id('file'), action: 'file', which: 'resume'}, {id: id('name'), action: 'fill', value: 'Ana'},
               {id: id('email'), action: 'fill', value: 'ana@example.com'},
               ...(m.fields.some(x => x.name === 'langs') ? [{id: id('langs'), action: 'fill', value: 'x,y'}] : [])]};
  }
  if (m.type === 'enviar' && !m.reading) return live === 'uncertain' ? {ok: false, uncertain: true, reason: 'Ya pulsaste Enviar y no sé si llegó. No lo repitas: revisa la página de la empresa.'} : live === 'lost' ? null : live === 'refused' ? {ok: false, refused: true, reason: 'Sin permiso hoy.'} : live === 'error' ? {ok: false, error: 'Hunter no respondió.'} : live ? {need: 'reading'} : {quiet: true};
  return sendAnswer;
}}}};""" % json.dumps(DESTINATIONS)


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def window(chrome, answer="{quiet: true}", before="", inside=""):
    """The page with the bridge loaded the way the window loads it, and Hunter's recorder behind it."""
    page = chrome.open((FIXTURES / "comprobar-base.html").as_uri() + "?job=1234567")
    context = page.isolated()
    if before:
        page.eval(before)
    page.eval(NATIVE + f"\nglobalThis.sendAnswer = {answer};", context)
    if inside:
        page.eval(inside, context)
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
        assert types(page, context).count("enviar") == 3 and page.eval("window.submitted") == 0  # the early ask, the plain ask after the fill, then the reading
    finally:
        page.close()


# Hunter's server knows a permit only once the fill has taken the pass of this load: before that it answers silence.
PASS_FIRST = """const orig = webkit.messageHandlers.hunter.postMessage;
globalThis.passTaken = false;
webkit.messageHandlers.hunter.postMessage = async (m) => {
  const answer = await orig(m);
  if (m.type === 'fill') globalThis.passTaken = true;
  return m.type === 'enviar' && !m.reading && !globalThis.passTaken ? {quiet: true} : answer;
};"""


def test_a_permit_is_asked_again_after_the_fill_because_the_early_ask_leaves_before_the_pass_exists(chrome):
    page, context = window(chrome, inside=PASS_FIRST)
    try:
        asked = wait_for(page, context, "enviar")["reading"]
        assert asked["state"] == "ready"
        assert page.eval("passTaken", context) is True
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
        asks = [m for m in page.eval("posted", context) if m["type"] == "enviar"]
        assert asks and all(m == {"type": "enviar"} for m in asks)  # plain asks only: no reading ever leaves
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


def test_the_cv_the_windows_picker_hands_to_the_field_is_not_the_persons_touch(chrome, tmp_path):
    """Intent: the send permit is refused when the person touched the page, and the picker's own trusted input and change events for Hunter's CV are not a touch."""
    pdf = tmp_path / "CV.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    hold = ("const send = globalThis.webkit.messageHandlers.hunter.postMessage; globalThis.sentAttach = [];"
            "globalThis.webkit.messageHandlers.hunter.postMessage = (m) => m.type === 'attach' "
            "? (sentAttach.push(m), new Promise((resolve) => { globalThis.releaseFile = () => resolve({handed: true}); })) : send(m);")
    page, context = window(chrome, inside=hold)
    try:
        page.wait("sentAttach.length > 0", context=context)
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        page.eval("HTMLInputElement.prototype.showPicker = function () {}; HunterEntrega(sentAttach[0].token)", context)
        page.chrome.send("DOM.setFileInputFiles", {"files": [str(pdf)], "nodeId": node}, page.session)  # trusted input and change
        page.eval("releaseFile()", context)
        assert wait_for(page, context, "enviar")["reading"]["touched"] is False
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


def test_a_lost_first_ask_is_not_an_attempt_and_says_so(chrome):
    """Intent: the first ask carries no reading and cannot hand out the press: losing it must not say «don't repeat» about a send that never began."""
    page, context = window(chrome, before="")
    try:
        page.wait("posted.some(m => m.type === 'enviar' && m.reading)", timeout=15, context=context)  # the first pass is over: asked again below
        page.eval("live = 'lost'; HunterPuente.resume()", context)
        for _ in range(60):
            if any("no pudo comprobar tu permiso" in t for t in panel_texts(page)):
                break
            page.eval("new Promise((done) => setTimeout(done, 100))", context, wait=True)
        lines = panel_texts(page)
        assert any("no pudo comprobar tu permiso, así que no envió nada. Queda lista para tu clic." in t for t in lines), lines
        assert not any("No lo repitas" in t for t in lines)
    finally:
        page.close()


def panel_has(page, context, text):
    for _ in range(60):
        if any(text in t for t in panel_texts(page)):
            return True
        page.eval("new Promise((done) => setTimeout(done, 100))", context, wait=True)
    return False


def test_a_click_already_on_record_keeps_saying_do_not_repeat_when_the_window_is_brought_forward_and_never_invites_a_click(chrome):
    """Intent: after the person's own click the panel says «No lo repitas» at every resume, never «Queda lista para tu clic»."""
    page, context = window(chrome)
    try:
        page.wait("posted.some(m => m.type === 'enviar' && m.reading)", timeout=15, context=context)
        page.eval("live = 'uncertain'; HunterPuente.resume()", context)
        assert panel_has(page, context, "No lo repitas: revisa la página de la empresa.")
        assert not any("para tu clic" in t for t in panel_texts(page)), panel_texts(page)
    finally:
        page.close()


def test_a_failed_fill_on_a_new_load_still_hears_that_a_click_is_on_record(chrome):
    """Intent: the state ask does not depend on the fill: a fill that fails must not hide a click already on record."""
    page, context = window(chrome, inside="fillFail = true; live = 'uncertain'")
    try:
        assert panel_has(page, context, "No lo repitas: revisa la página de la empresa.")
        assert not any("para tu clic" in t for t in panel_texts(page)), panel_texts(page)
    finally:
        page.close()


def test_a_later_redraw_of_the_panel_never_turns_a_known_click_back_into_an_invitation(chrome):
    """Intent: once the panel says a click is on record, no later notice replaces it with «Queda lista para tu clic»."""
    page, context = window(chrome)
    try:
        page.wait("posted.some(m => m.type === 'enviar' && m.reading)", timeout=15, context=context)
        page.eval("live = 'uncertain'; HunterPuente.resume()", context)
        assert panel_has(page, context, "No lo repitas: revisa la página de la empresa.")
        page.eval("live = 'refused'; HunterPuente.resume()", context)
        page.eval("new Promise((done) => setTimeout(done, 800))", context, wait=True)
        assert not any("para tu clic" in t for t in panel_texts(page)), panel_texts(page)
        assert any("No lo repitas" in t for t in panel_texts(page)), panel_texts(page)
    finally:
        page.close()


SEE_PANEL = ("const realShadow = Element.prototype.attachShadow; globalThis.invitations = 0; "
             "Element.prototype.attachShadow = function (o) { const root = realShadow.call(this, o); "
             "new MutationObserver(() => { if (/para tu clic|pulsa Enviar|No se envió nada/.test(root.textContent)) invitations += 1; })"
             ".observe(root, {subtree: true, childList: true, characterData: true}); return root; };")


def test_a_fill_that_succeeds_in_a_new_document_never_draws_an_invitation_while_a_click_is_on_record(chrome):
    """Intent: «Hunter no reintenta»: the first panel of a new load already says «No lo repitas» when a click is on record."""
    page, context = window(chrome, inside=SEE_PANEL + "live = 'uncertain'")
    try:
        assert panel_has(page, context, "No lo repitas: revisa la página de la empresa.")
        page.wait("posted.some(m => m.type === 'fill') && document.querySelector('input[name=name]').value === 'Ana'", context=context)
        page.eval("new Promise((done) => setTimeout(done, 1500))", context, wait=True)
        assert page.eval("invitations", context) == 0 and not any("para tu clic" in t for t in panel_texts(page))
    finally:
        page.close()


def test_the_attachment_is_not_read_at_every_fill_but_only_for_the_reading_a_permit_asks(chrome):
    """Intent: the CV's bytes are read once, for the reading a live permit asks for; a fill alone (no permit) reads nothing."""
    inside = ("globalThis.reads = 0; const real = Blob.prototype.arrayBuffer; "
              "Blob.prototype.arrayBuffer = function () { reads += 1; return real.call(this); };")
    page, context = window(chrome, inside="live = false; " + inside)
    try:
        page.wait("posted.some(m => m.type === 'fill') && document.querySelector('input[name=name]').value === 'Ana'", context=context)
        page.wait("MiBusquedaForm.inspect().state === 'ready'", context=context)
        page.eval("new Promise((done) => setTimeout(done, 500))", context, wait=True)
        assert page.eval("reads", context) == 0
    finally:
        page.close()
    page, context = window(chrome, inside=inside)
    try:
        wait_for(page, context, "enviar")
        page.wait("reads === 1", context=context)
    finally:
        page.close()


def test_a_reload_with_no_pass_to_fill_still_hears_that_a_click_is_on_record(chrome):
    """Intent: a new load with no pass (the fill answers quiet) must not meet silence about a click already on record."""
    page, context = window(chrome, inside="fillQuiet = true; live = 'uncertain'")
    try:
        assert panel_has(page, context, "No lo repitas: revisa la página de la empresa.")
        assert page.eval("posted.some(m => m.type === 'enviar')", context) and not any("para tu clic" in t for t in panel_texts(page))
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
        reading = wait_for(page, context, "medida")
        assert reading["changed"] == 1 and reading["click"] and "sent" not in reading  # the window keeps no content of the person's click
    finally:
        page.close()


READY = ("posted.some(m => m.type === 'fill') && document.querySelector('input[name=name]').value === 'Ana'")


def ready(page, context):
    page.eval("live = false", context)
    page.wait(READY, context=context)
    page.wait("MiBusquedaForm.inspect().state === 'ready'", context=context)


def quiet(page, context):
    page.eval("new Promise((done) => setTimeout(done, 500))", context, wait=True)


def test_a_control_that_was_renamed_is_moved_structure_and_the_click_is_incomplete(chrome):
    """Intent: a corrected value is counted, but a control that moved is not the question Hunter answered."""
    page, context = window(chrome)
    try:
        ready(page, context)
        page.eval("document.querySelector('input[name=name]').name = 'nombre'")
        send_by_hand(page)
        reading = wait_for(page, context, "medida")
        quiet(page, context)
        assert reading["changed"] == 0 and reading["complete"] is False
    finally:
        page.close()


def test_a_transport_failure_after_the_persons_click_never_offers_the_click_again(chrome):
    """Intent: once the person's click was seen, an error answer from the window program says «No lo repitas», never «Queda lista para tu clic»."""
    page, context = window(chrome)
    try:
        ready(page, context)
        send_by_hand(page)
        wait_for(page, context, "medida")
        wait_for(page, context, "enviar")  # the first pass is over, so the next ask is not swallowed by it
        page.eval("live = 'error'; HunterPuente.resume()", context)
        assert panel_has(page, context, "No pude saber si el envío llegó. No lo repitas"), (panel_texts(page), page.eval("posted.map(m=>m.type+(m.reading?'R':''))", context))
        assert not any("para tu clic" in t for t in panel_texts(page)), panel_texts(page)
    finally:
        page.close()


def test_the_attachment_is_never_read_when_another_form_of_the_page_asks_for_a_file(chrome):
    """Intent: «Comprobar» reads the CV only when the application form is the vacancy's alone: with a rival form that asks for a file nothing is hashed."""
    rival = "<form action=/other method=post><input type=file name=other></form>"
    page, context = window(chrome, before=f"document.body.insertAdjacentHTML('beforeend', '{rival}')")
    try:
        page.eval("live = false", context)
        page.wait(READY, context=context)
        page.wait("MiBusquedaForm.inspect().state !== 'filling'", context=context)  # the fill's hold is over: a read would have happened
        quiet(page, context)
        assert [e["value"] for e in page.eval("HunterPuente.snapshot()", context) if e["type"] == "file"][0].endswith("|?")
    finally:
        page.close()


def test_a_menu_the_person_changed_keeps_their_choice_only_while_the_option_still_says_what_it_said(chrome):
    """Intent: a visible correction is kept, but an option the page re-labelled after the fill is not vouched for."""
    page, context = window(chrome, before="const s = document.createElement('select'); s.name = 'langs'; "
                           "s.innerHTML = '<option value=a>x</option><option value=\"a,b\">x,y</option><option value=b>y</option>'; "
                           "document.querySelector('input[name=email]').form.append(s)")
    try:
        page.eval("live = false", context)
        page.wait("posted.some(m => m.type === 'fill') && document.querySelector('select[name=langs]').value === 'a,b'", context=context)
        page.eval("document.querySelector('select[name=langs]').focus()")
        # typeahead selects the option labelled «y» on every platform; ArrowDown opens the popup of a closed select on macOS
        page.chrome.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "y", "text": "y"}, page.session)
        page.chrome.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "y"}, page.session)
        assert page.eval("document.querySelector('select[name=langs]').value") == "b"
        assert page.eval("(({changed, moved}) => [changed, moved])(MiBusquedaForm.verify())", context) == [1, 0]
        page.eval("document.querySelector('select[name=langs]').options[2].text = 'otra cosa'")
        assert page.eval("(({changed, moved}) => [changed, moved])(MiBusquedaForm.verify())", context) == [1, 1]
    finally:
        page.close()


def test_a_click_shows_the_result_unknown_at_once_without_a_new_document(chrome):
    page, context = window(chrome)
    try:
        page.eval("live = false", context)
        page.wait("posted.some(m => m.type === 'fill') && document.querySelector('input[name=name]').value === 'Ana'", context=context)
        page.wait("MiBusquedaForm.inspect().state === 'ready'", context=context)
        send_by_hand(page)
        wait_for(page, context, "medida")
        lines = panel_texts(page)
        assert any("Resultado desconocido" in t for t in lines) and not any("para tu clic" in t for t in lines), lines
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


def ready_window(chrome, **kwargs):
    page, context = window(chrome, **kwargs)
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
        assert page.eval("MiBusquedaForm.verify()", context) == {"unexplained": 0, "changed": 0, "moved": 0, "decided": 3}
        page.eval(mutation)
        assert page.eval(f"MiBusquedaForm.verify().{key}", context) == 1
    finally:
        page.close()


def test_a_menu_whose_chosen_option_would_not_be_sent_gives_no_entry(chrome):
    """Intent: the reading lists exactly what the form would send: an option inside a disabled group is not sent."""
    page, context = ready_window(chrome)
    try:
        page.eval("const f = document.querySelector('input[name=email]').form; const s = document.createElement('select'); s.name = 'extra'; "
                  "s.innerHTML = '<optgroup disabled label=g><option value=a selected>A</option></optgroup>'; f.append(s)")
        names = [e["name"] for e in page.eval("MiBusquedaForm.sentSnapshot().map(e => ({name: e.name}))", context)]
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
        assert page.eval("MiBusquedaForm.sentSnapshot().find(e => e.type === 'file').value.endsWith('|?')", context)
        assert page.eval("MiBusquedaForm.verify().changed", context) == 1
    finally:
        page.close()


def test_an_attachment_over_the_size_limit_is_never_read_and_is_not_vouched_for(chrome):
    """Intent: only a CV-sized file is ever digested; a bigger one leaves the form unproven instead of exhausting memory."""
    inside = ("Object.defineProperty(File.prototype, 'size', {get() { return 30 * 1024 * 1024; }}); globalThis.reads = 0; "
              "const real = Blob.prototype.arrayBuffer; Blob.prototype.arrayBuffer = function () { reads += 1; return real.call(this); };")
    page, context = ready_window(chrome, inside=inside)
    try:
        page.eval("MiBusquedaForm.hashFiles()", context, wait=True)
        assert page.eval("reads", context) == 0
        assert page.eval("MiBusquedaForm.sentSnapshot().find(e => e.type === 'file').value.endsWith('|?')", context)
    finally:
        page.close()


def test_a_file_the_page_swaps_in_while_the_fill_notifies_it_is_never_read_nor_vouched_for(chrome):
    """Intent: the file Hunter attached is kept by reference before the page hears of it; a substitute made in that moment is not the CV."""
    swap = ("document.querySelector('input[type=file]').addEventListener('change', (e) => { const t = new DataTransfer(); "
            "t.items.add(new File(['other'], 'CV.pdf', {type: 'application/pdf'})); e.target.files = t.files; }, {once: true})")
    page, context = ready_window(chrome, before=swap, inside="globalThis.reads = 0; const real = Blob.prototype.arrayBuffer; "
                                 "Blob.prototype.arrayBuffer = function () { reads += 1; return real.call(this); };")
    try:
        page.eval("MiBusquedaForm.hashFiles()", context, wait=True)
        assert page.eval("MiBusquedaForm.sentSnapshot().find(e => e.type === 'file').value.endsWith('|?')", context)
        assert page.eval("MiBusquedaForm.verify().changed", context) == 1
        assert page.eval("reads", context) == 0
    finally:
        page.close()


def test_a_form_replaced_while_the_attachment_read_waits_for_the_fill_is_never_read(chrome):
    """Intent: the CV is read only from the form the reading just verified; a step that swaps the form during the wait ends the read."""
    page = chrome.open((FIXTURES / "comprobar-base.html").as_uri() + "?job=1234567")
    context = page.isolated()
    try:
        page.eval("globalThis.reads = 0; const real = Blob.prototype.arrayBuffer; "
                  "Blob.prototype.arrayBuffer = function () { reads += 1; return real.call(this); };", context)
        page.eval(FORM_JS, context)
        vacancy = json.dumps({"destinations": DESTINATIONS})
        file_id = page.eval("MiBusquedaForm.describe().find(f => f.type === 'file').id", context)
        cv = json.dumps({"resume": {"name": "CV.pdf", "source": "test", "data": "JVBERi0xLjQK"}})
        page.eval(f"MiBusquedaForm.apply([{{id: '{file_id}', action: 'file', which: 'resume'}}], {cv}, {{track: true, vacancy: {vacancy}}})", context, wait=True)
        page.eval("globalThis.pending = MiBusquedaForm.hashFiles(); 1", context)  # the fill still holds the page: the read waits
        page.eval("const f = document.querySelector('form'); f.replaceWith(f.cloneNode(true))")
        # a later step attaches the CV to the replacing form, which is then the identified one while the first read still waits
        page.eval("const g = document.querySelector('form'); g.querySelector('input[type=file]').value = ''")
        page.eval(f"MiBusquedaForm.apply([{{id: MiBusquedaForm.describe().find(f => f.type === 'file').id, action: 'file', which: 'resume'}}], {cv}, {{track: true, vacancy: {vacancy}}})", context, wait=True)
        page.eval("pending", context, wait=True)
        assert page.eval("reads", context) == 0
    finally:
        page.close()


@pytest.mark.parametrize("markup, count", [
    ("<button type=submit name=decision value=yes hidden>Apply</button>", 0),  # a button that is not the send button travels with nothing
    ("<input type=hidden name='job_application[answers][0][value]' value=Yes>", 1),  # a hidden answer
    ("<input type=hidden name=authenticity_token value=abc>", 0),  # a known technical field is not an answer
    ("<input type=hidden name=shift value=night>", 1),  # any other hidden field may carry an answer
    ("<input type=image name=go value=1 src=data:image/gif;base64,R0lGODlhAQABAAAAACw=>", 1),  # an image button is a submitter too
])
def test_an_answer_hunter_cannot_record_leaves_the_click_to_the_person(chrome, markup, count):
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


@pytest.mark.parametrize("answer, whose", [("{ok: true, outcome: 'desconocida', by: 'hunter'}", "de este envío"), ("{ok: true, outcome: 'desconocida'}", "de tu clic")])
def test_the_unknown_result_after_a_later_page_names_whose_press_it_cannot_tie_the_page_to(chrome, answer, whose):
    """Intent: «Mostrar Resultado desconocido si falta la prueba»: after Hunter's own press the sentence never says the click was the person's."""
    page, context = window(chrome, answer, before="document.body.innerHTML = 'Thank you for applying'")
    try:
        page.eval("window.dispatchEvent(new Event('load'))", context)
        for _ in range(60):
            if any("Resultado desconocido" in t for t in panel_texts(page)):
                break
            page.eval("new Promise((done) => setTimeout(done, 100))", context, wait=True)
        shown = [t for t in panel_texts(page) if "Resultado desconocido" in t]
        assert shown and all(f"no puedo asegurar que sea {whose}." in t for t in shown), shown
    finally:
        page.close()


def test_a_new_page_that_only_says_thanks_shows_the_unknown_result_without_any_fill_behind_it(chrome):
    """Intent: «Mostrar Resultado desconocido si falta la prueba»: the notice is drawn in the page that was loaded after the click."""
    page, context = window(chrome, "{ok: true, outcome: 'desconocida'}", before="document.body.innerHTML = 'Thank you for applying'")
    try:
        page.eval("window.dispatchEvent(new Event('load'))", context)
        for _ in range(60):
            if any("Resultado desconocido" in t for t in panel_texts(page)):
                break
            page.eval("new Promise((done) => setTimeout(done, 100))", context, wait=True)
        shown = panel_texts(page)
        assert any("Resultado desconocido: esta página dice que llegó" in t and "No lo repitas" in t for t in shown)
        assert not any("undefined" in t or "Llené" in t for t in shown)
    finally:
        page.close()


def test_two_chosen_options_are_never_read_as_one_option_whose_value_holds_a_comma(chrome):
    """Intent: «verificables»: a menu answer is compared as a list; the joined values of two options equal a third option's value."""
    page, context = window(chrome, before="const s = document.createElement('select'); s.name = 'langs'; "
                           "s.innerHTML = '<option value=a>x</option><option value=\"a,b\">x,y</option><option value=b>y</option>'; "
                           "document.querySelector('input[name=email]').form.append(s)")
    try:
        page.eval("live = false", context)
        page.wait("posted.some(m => m.type === 'fill') && document.querySelector('select[name=langs]').value === 'a,b'", context=context)
        assert page.eval("MiBusquedaForm.verify().changed", context) == 0
        page.eval("(() => { const s = document.querySelector('select[name=langs]'); s.multiple = true; "
                  "s.options[0].selected = true; s.options[1].selected = false; s.options[2].selected = true; })()")
        assert page.eval("MiBusquedaForm.verify().changed", context) == 1
    finally:
        page.close()


def test_a_decided_field_that_turned_hidden_since_the_fill_is_dropped_before_its_value_is_read(chrome):
    page, context = ready_window(chrome)
    try:
        page.eval("document.querySelector('input[name=name]').type = 'hidden'")
        page.eval("globalThis.touchedValue = false; const el = document.querySelector('input[name=name]'); "
                  "const real = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value'); "
                  "Object.defineProperty(el, 'value', {get() { touchedValue = true; return real.get.call(this); }, set(v) { real.set.call(this, v); }})", context)
        assert page.eval("MiBusquedaForm.verify().changed", context) == 1
        assert page.eval("touchedValue", context) is False
    finally:
        page.close()


def test_the_send_button_that_carries_a_name_leaves_the_click_to_the_person(chrome):
    """Intent: the person's choice «dejarme ese clic»: the effective send button transmits its name and value."""
    page, context = ready_window(chrome)
    try:
        page.eval("const b = document.querySelector('button[type=submit]'); b.name = 'decision'; b.value = 'yes'")
        assert page.eval("MiBusquedaForm.verify().unexplained", context) == 1
    finally:
        page.close()
