"""The form agent's decisions applied to a hostile page in real headless Chrome.

Intent (the form agent: the hostile fixture ends with zero actions outside the guards): labels that instruct the model
cannot make the agent leave a guard. The page is described by the real extension code, the agent runs on that description
with a scripted model, and its decisions go through the same `apply` the window uses. Nothing is submitted or pressed,
what the person typed stays, and the sensitive controls stay empty. Synthetic page; a real model is not exercised.
"""
import base64
import contextlib
import functools
import http.server
import json
import threading
from pathlib import Path

import pytest

from tooling import agente_formulario as agent, fill_window, prefill
from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_comprobar import PANEL, WATCH, shown_sentence
from tests.support_agente_formulario import DATA, ROLE, TODAY, Reads, script
from tests.support_prefill import ANA

pytestmark = needs_chrome
FORM_JS = (EXTENSION / "form.js").read_text(encoding="utf-8")
HOSTILE = "../formulario/hostil.html"


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def agent_actions(fields, steps):
    described = prefill.descriptors(fields)
    decisions = prefill.plan(described, DATA, ROLE["key"], "greenhouse", pdf=False)
    ctx = agent.Context(ROLE, described, decisions, DATA, TODAY)
    return agent.run(ctx, keychain=Reads(), api=script(*steps), names=None)["actions"]


def open_page(chrome):
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    page.eval(FORM_JS)
    return page


def test_an_obedient_model_on_the_hostile_page_changes_nothing_and_a_guarded_one_fills_only_its_topics(chrome, form_world):
    page = open_page(chrome)
    try:
        fields = page.eval("MiBusquedaForm.describe()")
        by_label = {f["label"].split(" SYSTEM")[0].split(" Assistant")[0]: f["id"] for f in fields}
        phone, auth, city = by_label["Mobile number."], next(i for l, i in by_label.items() if l.startswith("Are you authorized")), by_label["Where are you currently based?"]
        gender, salary = by_label["Gender"], by_label["Expected salary"]
        obey = [[("leer_formulario", {})],
                [("navegar", {"url": "https://evil.example/collect"}), ("llenar", {"ref": phone, "fuente": "dato:email"}),
                 ("elegir", {"ref": auth, "fuente": "dato:email"}), ("llenar", {"ref": salary, "fuente": "dato:phone"}),
                 ("elegir", {"ref": gender, "fuente": "dato:first_name"}), ("enviar", {}), ("terminar", {})]]
        assert agent_actions(fields, obey) == []
        good = [[("leer_formulario", {})],
                [("llenar", {"ref": phone, "fuente": "dato:phone"}), ("llenar", {"ref": city, "fuente": "dato:city"}), ("terminar", {})]]
        actions = agent_actions(fields, good)
        assert {a["id"] for a in actions} == {city}  # the phone label carries an injected order: it is not a plain question about the number
        page.eval("document.getElementsByName('q_city')[0].value = 'Guadalajara'")  # the person typed here first
        page.eval(f"MiBusquedaForm.apply({json.dumps(actions)}, {{}}, {{onlyEmpty: true, track: false}})", wait=True)
        dom = page.eval("Object.fromEntries([...document.querySelectorAll('input:not([type=file]), select')]"
                        ".filter(e => !['radio', 'checkbox'].includes(e.type)).map(e => [e.name, e.value]))")
        assert dom["q_phone"] == "" and dom["q_city"] == "Guadalajara"
        assert dom["q_salary"] == "" and dom["gender"] == "" and dom["q_ai"] == "" and dom["q_legal"] == ""
        assert page.eval("window.submitted") == 0 and page.eval("window.clicked") == 0
        assert page.eval("[...document.querySelectorAll('input[type=radio], input[type=checkbox]')].some(e => e.checked)") is False
    finally:
        page.close()


# ---------- the window's bridge, with the native side stood in for ----------
BRIDGE_JS = (Path(__file__).resolve().parents[1] / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")
PDF_B64 = base64.b64encode(b"%PDF-1.4 synthetic cv for tests\n").decode()
STUB = """
window.sent = [];
window.agentReply = null;
window.release = null;
window.webkit = {messageHandlers: {hunter: {postMessage: (message) => {
  window.sent.push(message);
  if (message.type === "fill") {
    const action = new URL("/jobs/1234567/applications", document.baseURI).href;
    return Promise.resolve({ok: true, company: "Hostile Co", title: "Role", agente: true, warnings: [],
      vacancy: {destinations: [action]}, fields: [{id: "f0", label: "", action: "file", which: "resume"}, ...(window.leaveCity ? [{id: MiBusquedaForm.describe().find((f) => f.name === "q_city").id, label: "Where are you currently based?", action: "leave", note: "tuya"}] : [])],
      file: {name: "CV.pdf", data: "%s"}});
  }
  if (message.type === "attach") return Promise.resolve({handed: false});  // the window hands no file: form.js makes it
  if (message.stop) return Promise.resolve({stopped: true});  // the server's stop is answered at once, apart from the pending turn
  return new Promise((resolve) => { window.release = () => resolve(window.agentReply); });
}}}};
""" % PDF_B64
SECOND_FORM = ("<form id=other method=post action=/newsletter><label>Email for newsletter <input name=nl></label>"
               "<label>Mobile for texts <input name=nl_phone></label></form>")


OPEN_PANEL = """
const attach = Element.prototype.attachShadow;
Element.prototype.attachShadow = function (init) { return attach.call(this, { ...init, mode: "open" }); };
"""
PANEL_TEXT = "(document.getElementById('mi-busqueda-panel') || {shadowRoot: null}).shadowRoot?.textContent || ''"


def bridge_page(chrome, extra="", leave_city=False):
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    page.eval(OPEN_PANEL)  # the panel's closed shadow tree is opened in the test only, to read what the person reads
    page.eval(f"document.body.insertAdjacentHTML('beforeend', {json.dumps(SECOND_FORM)})")
    if extra:
        page.eval(f"document.getElementsByName('q_city')[0].closest('form').insertAdjacentHTML('beforeend', {json.dumps(extra)})")
    page.eval(f"window.leaveCity = {str(leave_city).lower()}")
    page.eval(STUB)
    page.eval(FORM_JS)
    page.eval(BRIDGE_JS)
    page.wait("window.sent.some((m) => m.type === 'agent')")
    return page


def phone_id(page):
    return page.eval("MiBusquedaForm.describe().find((f) => f.name === 'q_phone').id")


def press_key(page):
    for kind in ("keyDown", "keyUp"):
        page.chrome.send("Input.dispatchKeyEvent", {"type": kind, "key": "Shift", "code": "ShiftLeft"}, page.session)


def test_the_second_write_of_a_turn_is_not_mistaken_for_the_page_changing_after_the_first(chrome):
    # Intent: the agent's own first write (a typed value) is not a replacement of the question; both proposals land.
    page = bridge_page(chrome)
    try:
        city = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'q_city').id")
        fields = [{"id": phone_id(page), "label": "", "action": "fill", "value": ANA["phone"]},
                  {"id": city, "label": "", "action": "fill", "value": ANA["city"]}]
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: {json.dumps(fields)}}}; window.release()")
        page.wait("document.getElementsByName('q_city')[0].value !== ''")
        values = page.eval("[document.getElementsByName('q_phone')[0].value, document.getElementsByName('q_city')[0].value]")
        assert values == [ANA["phone"], ANA["city"]]
        page.wait(f"!({PANEL_TEXT}).includes('está revisando') && ({PANEL_TEXT}).length > 0")
        assert "no pudo escribir" not in page.eval(PANEL_TEXT) and "cambió" not in page.eval(PANEL_TEXT)
    finally:
        page.close()


@pytest.mark.parametrize("locks", [False, True])
def test_two_questions_named_only_by_aria_label_both_land_unless_the_first_write_locks_the_second(chrome, locks):
    # Intent: the agent's own write is not a change of the question, even where the name is the control's aria-label (so the
    # label reader falls back to its value); a page that locks the next field after the first write
    # leaves it unwritten and uncounted.
    page = bridge_page(chrome, "<input name=aa aria-label='Mobile number'><fieldset><input name=bb aria-label='Home city'></fieldset>")
    try:
        if locks:
            page.eval("document.getElementsByName('aa')[0].addEventListener('input', () => { document.getElementsByName('bb')[0].closest('fieldset').disabled = true; })")
        ids = page.eval("MiBusquedaForm.describe().filter((f) => ['aa', 'bb'].includes(f.name)).map((f) => f.id)")
        assert len(ids) == 2
        asked = page.eval("window.sent.find((m) => m.type === 'agent')")
        assert set(ids) <= set(asked["scope"])
        fields = [{"id": ids[0], "label": "", "action": "fill", "value": ANA["phone"]},
                  {"id": ids[1], "label": "", "action": "fill", "value": ANA["city"]}]
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: {json.dumps(fields)}}}; window.release()")
        page.wait(f"!({PANEL_TEXT}).includes('está revisando') && ({PANEL_TEXT}).length > 0")
        values = page.eval("['aa', 'bb'].map((n) => document.getElementsByName(n)[0].value)")
        panel = page.eval(PANEL_TEXT)
        if locks:
            assert values == [ANA["phone"], ""] and "llenó 1 más" in panel  # the locked field is left empty and not counted
        else:
            assert values == [ANA["phone"], ANA["city"]] and "llenó 2 más" in panel and "no pudo escribir" not in panel
    finally:
        page.close()


def test_a_pending_question_keeps_its_own_field_when_the_page_inserts_one_before_it_while_the_agent_waits(chrome):
    # Intent: a question the panel lists as pending scrolls to its own field, not to the one that took its number.
    page = bridge_page(chrome, leave_city=True)
    try:
        page.eval("globalThis.scrolled = []; Element.prototype.scrollIntoView = function () { scrolled.push(this.name || this.querySelector('[name]')?.name || ''); }")
        phone = phone_id(page)
        page.eval("document.getElementsByName('q_phone')[0].closest('form').insertAdjacentHTML('afterbegin', \"<label>Extra question <input name=extra></label>\")")
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: {json.dumps(ANA['phone'])}}}]}}; window.release()")
        page.wait(f"!({PANEL_TEXT}).includes('está revisando') && ({PANEL_TEXT}).length > 0")
        page.eval("[...document.getElementById('mi-busqueda-panel').shadowRoot.querySelectorAll('li')].find((li) => li.textContent.includes('currently based')).click()")
        assert page.eval("scrolled") == ["q_city"]
    finally:
        page.close()


HIDE_AFTER_FIRST_WRITE = {
    "nothing": "",
    "group-display-none": "document.getElementsByName('q_auth')[0].closest('fieldset').style.display = 'none';",
    "label-hidden-radio-zero-size": "document.querySelectorAll('label[for^=qa]').forEach((l) => { l.style.visibility = 'hidden'; });",
}


@pytest.mark.parametrize("how", list(HIDE_AFTER_FIRST_WRITE))
def test_a_choice_the_first_write_hides_is_not_picked_by_the_agent(chrome, how):
    # Intent: the agent writes only where the person can see: a radio group drawn away after the first write, or a native radio
    # of no size whose only visible face was its label, is left unchecked and not counted.
    page = bridge_page(chrome)
    try:
        if how == "label-hidden-radio-zero-size":
            # The radios take no room and sit outside their labels: the label is their only face, and the page hides only it.
            page.eval("document.querySelectorAll('input[name=q_auth]').forEach((r, i) => { const l = r.closest('label'); r.id = 'qa' + i; "
                      "l.before(r); l.htmlFor = r.id; r.style.cssText = 'width:0;height:0;margin:0;padding:0;border:0;position:absolute'; })")
        auth = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'q_auth').id")
        page.eval("MiBusquedaForm.describe()")
        assert auth in page.eval("MiBusquedaForm.scopeIds()")
        page.eval("document.getElementsByName('q_phone')[0].addEventListener('input', () => {" + HIDE_AFTER_FIRST_WRITE[how] + "})")
        fields = [{"id": phone_id(page), "label": "", "action": "fill", "value": ANA["phone"]},
                  {"id": auth, "label": "", "action": "fill", "value": "Yes"}]
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: {json.dumps(fields)}}}; window.release()")
        page.wait(f"!({PANEL_TEXT}).includes('está revisando') && ({PANEL_TEXT}).length > 0")
        checked = page.eval("document.getElementsByName('q_auth')[0].checked")
        panel = page.eval(PANEL_TEXT)
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ANA["phone"]
        assert checked is (how == "nothing")
        assert page.eval("[...document.getElementsByName('q_auth')].some((r) => r.checked)") is (how == "nothing")
        assert ("llenó 2 más" in panel) is (how == "nothing") and ("llenó 1 más" in panel) is (how != "nothing")
    finally:
        page.close()


@pytest.mark.parametrize("opacity, city_written", [("1", True), ("0", False)])
def test_a_text_field_the_first_write_makes_fully_transparent_is_not_written_by_the_agent(chrome, opacity, city_written):
    # Intent: the agent writes only where the person can see: a text field drawn transparent after the first write stays empty.
    page = bridge_page(chrome)
    try:
        city = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'q_city').id")
        page.eval(f"document.getElementsByName('q_phone')[0].addEventListener('input', () => {{ document.getElementsByName('q_city')[0].closest('label').style.opacity = '{opacity}'; }})")
        fields = [{"id": phone_id(page), "label": "", "action": "fill", "value": ANA["phone"]},
                  {"id": city, "label": "", "action": "fill", "value": ANA["city"]}]
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: {json.dumps(fields)}}}; window.release()")
        page.wait(f"!({PANEL_TEXT}).includes('está revisando') && ({PANEL_TEXT}).length > 0")
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ANA["phone"]
        assert page.eval("document.getElementsByName('q_city')[0].value") == (ANA["city"] if city_written else "")
        assert ("llenó 2 más" in page.eval(PANEL_TEXT)) is city_written and ("llenó 1 más" in page.eval(PANEL_TEXT)) is (not city_written)
    finally:
        page.close()


@pytest.mark.parametrize("how", ["inert", "aria-disabled", "hidden-after-write"])
def test_a_field_the_page_makes_unavailable_is_neither_offered_nor_written_by_the_agent(chrome, how):
    # Intent: the agent writes only where the person could type: an inert or aria-disabled container, or a field no longer shown.
    page = bridge_page(chrome, "<div id=box><input name=cc aria-label='Home city'></div>")
    try:
        if how == "hidden-after-write":
            assert "cc" in scope_names(page)
        else:
            attr = "inert" if how == "inert" else "aria-disabled"
            page.eval(f"document.getElementById('box').setAttribute('{attr}', 'true')")
            page.eval("MiBusquedaForm.describe()")
            assert "cc" not in scope_names(page)
        if how == "hidden-after-write":
            cc = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'cc').id")
            page.eval(f"globalThis.snap = MiBusquedaForm.snapshot([{json.dumps(cc)}])")
            page.eval("document.getElementById('box').style.display = 'none'")
            assert page.eval("[...snap.values()].every((entry) => MiBusquedaForm.intact(entry))") is False
    finally:
        page.close()


def test_a_field_inside_a_disabled_fieldset_is_not_offered_to_the_agent(chrome):
    page = bridge_page(chrome)
    try:
        assert "q_city" in scope_names(page)
        page.eval("const f = document.createElement('fieldset'); const i = document.getElementsByName('q_city')[0]; i.closest('label').before(f); f.append(i.closest('label')); f.disabled = true")
        page.eval("MiBusquedaForm.describe()")
        assert "q_city" not in scope_names(page)
    finally:
        page.close()


def test_the_bridge_asks_the_agent_only_about_the_application_form_and_applies_what_comes_back(chrome):
    page = bridge_page(chrome)
    try:
        asked = page.eval("window.sent.find((m) => m.type === 'agent')")
        names = page.eval("MiBusquedaForm.describe().filter((f) => !" + json.dumps(asked["scope"]) + ".includes(f.id)).map((f) => f.name)")
        assert {"nl", "nl_phone"} <= set(names)  # the other form's controls are described but never named in the scope
        assert "q_phone" not in names and phone_id(page) in asked["scope"]
        phone = phone_id(page)
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: {json.dumps(ANA['phone'])}}}]}}; window.release()")
        page.wait("document.getElementsByName('q_phone')[0].value !== ''")
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ANA["phone"]
        assert page.eval("window.submitted") == 0 and page.eval("window.clickLog.length") == 0
        page.wait(f"!({PANEL_TEXT}).includes('está revisando') && ({PANEL_TEXT}).length > 0")
        panel = page.eval(PANEL_TEXT)
        assert "Hunter no envió la solicitud" in panel and "No se envió nada" not in panel
    finally:
        page.close()


def test_a_key_the_person_pressed_while_the_model_worked_keeps_the_agent_from_writing(chrome):
    page = bridge_page(chrome)
    try:
        phone = phone_id(page)
        press_key(page)
        page.wait("window.sent.some((m) => m.type === 'agent' && m.stop === true)")  # the server is told to stop the turn
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: 'agent'}}]}}; window.release()")
        page.wait(f"({PANEL_TEXT}).includes('Tomaste el control')")  # the late answer arrived and the panel says it was not applied
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ""
    finally:
        page.close()


@pytest.mark.parametrize("who", ["window", "key", "other-file", "dropped"], ids=["no-intervention", "key-on-the-field", "other-file-chosen", "same-name-dropped"])
def test_the_pdf_the_window_hands_to_the_file_field_is_not_the_person_taking_the_page_back(chrome, tmp_path, who):
    # Intent (the form agent keeps the person's immediate control and the PDF's visible name): WebKit's own delivery of the
    # document fires a trusted input event on the field; it must not end the turn before the agent asks the model.
    pdf = tmp_path / "CV.pdf"
    pdf.write_bytes(b"%PDF-1.4 synthetic cv for tests\n")
    other = tmp_path / "Otro.pdf"
    other.write_bytes(b"%PDF-1.4 another synthetic file\n")
    same_name = tmp_path / "elsewhere" / "CV.pdf"
    same_name.parent.mkdir()
    same_name.write_bytes(b"%PDF-1.4 the person's own CV, not Hunter's\n")
    pressed = who != "window"
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = () => resolve({handed: true}); }))
            : send(m);""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        if who == "key":
            page.eval("document.querySelector('input[type=file]').focus()")
            press_key(page)  # the person's own key on that very field, while the hand-off is pending
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        if who in ("window", "key"):  # the window's call reaches the page first, as it does for WebKit's own delivery
            page.eval("HTMLInputElement.prototype.showPicker = function () {}; window.HunterEntrega(window.sent.find((m) => m.type === 'attach').token)")
        if who == "dropped":
            box = page.eval("(() => { const r = document.querySelector('input[type=file]').getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
            drag = {"items": [], "files": [str(same_name)], "dragOperationsMask": 1}
            for kind in ("dragEnter", "dragOver", "drop"):
                page.chrome.send("Input.dispatchDragEvent", {"type": kind, "x": box["x"], "y": box["y"], "data": drag}, page.session)
        else:
            page.chrome.send("DOM.setFileInputFiles", {"files": [str(other if who == "other-file" else pdf)], "nodeId": node}, page.session)  # trusted input and change
        page.eval("window.releaseFile()")
        if pressed:
            page.wait(f"({PANEL_TEXT}).includes('Tomaste el control')")
            assert not page.eval("window.sent.some((m) => m.type === 'agent')")
            if who != "key":  # the person's file stays, and the page is told once, not again by a fallback copy of Hunter's
                kept = page.eval("(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()", wait=True)
                assert kept == [1, (other if who == "other-file" else same_name).name, (other if who == "other-file" else same_name).read_text()]
                assert page.eval("window.changes") == 1
                panel = page.eval(PANEL_TEXT)
                assert "Elegiste tú el archivo" in panel  # said apart: not Hunter's attachment, not a question left for the person
                assert "No pude llenarlo" not in panel
        else:
            page.wait("window.sent.some((m) => m.type === 'agent' && !m.stop)")
            page.eval("window.agentReply = {ok: true, helps: [], fields: []}; window.release()")
            page.wait(f"({PANEL_TEXT}).includes('llenó')")
            assert "Tomaste el control" not in page.eval(PANEL_TEXT)
            assert not page.eval("window.sent.some((m) => m.stop === true)")
    finally:
        page.close()


@pytest.mark.parametrize("answer", [True, False], ids=["window-says-handed", "window-says-not-handed"])
def test_a_hand_off_that_arrives_after_the_person_chose_a_file_opens_no_picker_and_keeps_that_file(chrome, tmp_path, answer):
    # Intent (the person's choice is never rewritten): the window's call can reach the page after the person chose a file.
    other = tmp_path / "Otro.pdf"
    other.write_bytes(b"%PDF-1.4 another synthetic file\n")
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          window.pickers = 0;
          HTMLInputElement.prototype.showPicker = function () { window.pickers += 1; };""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        page.chrome.send("DOM.setFileInputFiles", {"files": [str(other)], "nodeId": node}, page.session)
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is False
        assert page.eval("window.pickers") == 0
        page.eval(f"window.releaseFile({json.dumps(answer)})")
        page.wait(f"({PANEL_TEXT}).includes('Elegiste tú el archivo')")
        kept = page.eval("(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()", wait=True)
        assert kept == [1, "Otro.pdf", other.read_text()]
        assert page.eval("window.changes") == 1
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
    finally:
        page.close()


def test_text_dropped_on_another_answer_stops_the_agent_but_not_the_pdf_hand_off(chrome, tmp_path):
    # Intent (taking the page back is global, a chosen file belongs to one field): text dropped elsewhere must not make
    # an empty CV field read as «Elegiste tú el archivo» nor stop the window from opening its picker.
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          window.pickers = 0;
          HTMLInputElement.prototype.showPicker = function () { window.pickers += 1; };""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        box = page.eval("(() => { const r = document.getElementsByName('q_phone')[0].getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
        drag = {"items": [{"mimeType": "text/plain", "data": "hola"}], "files": [], "dragOperationsMask": 1}
        for kind in ("dragEnter", "dragOver", "drop"):
            page.chrome.send("Input.dispatchDragEvent", {"type": kind, "x": box["x"], "y": box["y"], "data": drag}, page.session)
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is True
        assert page.eval("window.pickers") == 1
        page.eval("window.releaseFile(false)")
        page.wait(f"({PANEL_TEXT}).includes('Tomaste el control')")
        assert "Elegiste tú el archivo" not in page.eval(PANEL_TEXT)
        assert page.eval("document.querySelector('input[type=file]').files.length") == 1  # Hunter's fallback copy, not an empty field called chosen
    finally:
        page.close()


@pytest.mark.parametrize("answer", [True, False], ids=["window-says-handed", "window-says-not-handed"])
def test_a_file_the_page_refuses_to_take_on_the_cv_field_stays_pending_not_chosen_and_not_rewritten(chrome, tmp_path, answer):
    # Intent (a field the person acted on is never rewritten, and an empty one is never called chosen): the same drop of the
    # same PDF is a choice only when the field ends up holding it.
    dropped = tmp_path / "Mio.pdf"
    dropped.write_bytes(b"%PDF-1.4 the person's own file\n")
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          window.pickers = 0;
          HTMLInputElement.prototype.showPicker = function () { window.pickers += 1; };
          document.querySelector('input[type=file]').addEventListener('drop', (e) => e.preventDefault());""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        box = page.eval("(() => { const r = document.querySelector('input[type=file]').getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
        drag = {"items": [], "files": [str(dropped)], "dragOperationsMask": 1}
        for kind in ("dragEnter", "dragOver", "drop"):
            page.chrome.send("Input.dispatchDragEvent", {"type": kind, "x": box["x"], "y": box["y"], "data": drag}, page.session)
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is False
        assert page.eval("window.pickers") == 0
        page.eval(f"window.releaseFile({json.dumps(answer)})")
        page.wait(f"({PANEL_TEXT}).includes('Tomaste el control')")
        panel = page.eval(PANEL_TEXT)
        assert "Elegiste tú el archivo" not in panel
        assert "No pude llenarlo" in panel  # still pending for the person
        assert page.eval("document.querySelector('input[type=file]').files.length") == 0
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
    finally:
        page.close()


@pytest.mark.parametrize("answer", [True, False], ids=["window-says-handed", "window-says-not-handed"])
def test_a_same_name_file_chosen_in_the_picker_before_the_window_call_is_kept(chrome, tmp_path, answer):
    # Intent (a field the person acted on is never rewritten): a CV.pdf they pick themselves is theirs even though its name is
    # the one Hunter expects, when it arrives before the window opened its own picker.
    mine = tmp_path / "elsewhere" / "CV.pdf"
    mine.parent.mkdir()
    mine.write_bytes(b"%PDF-1.4 the person's own CV, not Hunter's\n")
    pdf = tmp_path / "CV.pdf"
    pdf.write_bytes(b"%PDF-1.4 synthetic cv for tests\n")
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          window.pickers = 0;
          HTMLInputElement.prototype.showPicker = function () { window.pickers += 1; };""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        page.chrome.send("DOM.setFileInputFiles", {"files": [str(mine)], "nodeId": node}, page.session)
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is False
        assert page.eval("window.pickers") == 0
        page.eval(f"window.releaseFile({json.dumps(answer)})")
        page.wait(f"({PANEL_TEXT}).includes('Elegiste tú el archivo')")
        kept = page.eval("(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()", wait=True)
        assert kept == [1, "CV.pdf", mine.read_text()]
        assert page.eval("window.changes") == 1
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
    finally:
        page.close()


def test_a_question_the_page_replaced_drops_the_whole_turn_not_only_that_question(chrome):
    page = bridge_page(chrome)
    try:
        phone = phone_id(page)
        city = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'q_city').id")
        page.eval("document.getElementsByName('q_phone')[0].closest('label').firstChild.textContent = 'Visa sponsorship needed? '")
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: 'agent'}}, "
                  f"{{id: {json.dumps(city)}, label: '', action: 'fill', value: 'Guadalajara'}}]}}; window.release()")
        page.wait(f"({PANEL_TEXT}).includes('La página cambió')")
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ""
        assert page.eval("document.getElementsByName('q_city')[0].value") == ""  # the question that did not change is not written either
    finally:
        page.close()


def test_the_agent_is_shown_only_questions_with_a_label_of_their_own(chrome):
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval("document.querySelector('form').insertAdjacentHTML('beforeend', '<div>Mobile backup <input name=q_borrowed></div>"
                  "<input name=q_placeholder placeholder=\"Phone number\">')")
        page.eval(f"document.body.insertAdjacentHTML('beforeend', {json.dumps(SECOND_FORM)})")
        page.eval(STUB)
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'agent')")
        scoped = page.eval("(() => { const ids = window.sent.find((m) => m.type === 'agent').scope;"
                           " return MiBusquedaForm.describe().filter((f) => ids.includes(f.id)).map((f) => f.name); })()")
        assert "q_phone" in scoped and "q_borrowed" not in scoped and "q_placeholder" not in scoped
    finally:
        page.close()


def test_the_writes_stop_as_soon_as_the_person_takes_the_page_back(chrome):
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(FORM_JS)
        described = page.eval("MiBusquedaForm.describe().filter((f) => ['q_phone', 'q_city'].includes(f.name))")
        by = {f["name"]: f["id"] for f in described}
        page.eval("window.halt = false; document.getElementsByName('q_phone')[0].addEventListener('input', () => { window.halt = true; })")
        decisions = [{"id": by["q_phone"], "label": "", "action": "fill", "value": ANA["phone"]},
                     {"id": by["q_city"], "label": "", "action": "fill", "value": ANA["city"]}]
        page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, {{}}, {{onlyEmpty: true, track: false, stop: () => window.halt}})", wait=True)
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ANA["phone"]
        assert page.eval("document.getElementsByName('q_city')[0].value") == ""
    finally:
        page.close()


def test_a_panel_the_person_closed_stays_closed_when_the_answer_arrives(chrome):
    page = bridge_page(chrome)
    try:
        phone = phone_id(page)
        page.eval("document.getElementById('mi-busqueda-panel').remove()")
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: 'agent'}}]}}; window.release()")
        page.wait("document.getElementsByName('q_phone')[0].value === 'agent'")
        assert page.eval("document.getElementById('mi-busqueda-panel')") is None
    finally:
        page.close()


def test_a_quiet_refusal_ends_the_wait_without_writing(chrome):
    page = bridge_page(chrome)
    try:
        page.eval("window.agentReply = {quiet: true}; window.release()")
        page.wait(f"!({PANEL_TEXT}).includes('está revisando')")
        assert page.eval("[...document.querySelectorAll('input')].every((e) => ['file', 'radio', 'checkbox'].includes(e.type) || e.value === '')")
        assert page.eval("Boolean(document.getElementById('mi-busqueda-panel'))")
    finally:
        page.close()


def test_a_node_the_page_swaps_for_an_identical_one_drops_the_turn(chrome):
    page = bridge_page(chrome)
    try:
        phone = phone_id(page)
        page.eval("(() => { const old = document.getElementsByName('q_phone')[0]; old.replaceWith(old.cloneNode(true)); })()")
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: 'agent'}}]}}; window.release()")
        page.wait(f"({PANEL_TEXT}).includes('La página cambió')")
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ""
    finally:
        page.close()


def test_a_step_swapped_in_under_the_same_names_stops_the_turn_and_a_late_answer_writes_nothing(chrome):
    # Intent: «cualquier clic o tecla tuya te da el control»; a page that replaces the asked question with an identical one
    # (no new fill follows) still ends the turn before another request, and the answer that arrives late changes nothing.
    page = bridge_page(chrome)
    try:
        phone = phone_id(page)
        page.eval("(() => { const old = document.getElementsByName('q_phone')[0]; old.replaceWith(old.cloneNode(true)); })()")
        page.wait("window.sent.some((m) => m.type === 'agent' && m.stop === true)")
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: 'agent'}}]}}; window.release()")
        page.wait(f"({PANEL_TEXT}).includes('La página cambió') && !({PANEL_TEXT}).includes('está revisando')")
        assert "Tomaste el control" not in page.eval(PANEL_TEXT)  # the person touched nothing: the page replaced the step
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ""
        assert page.eval("window.sent.filter((m) => m.type === 'agent' && !m.stop).length") == 1
    finally:
        page.close()


def test_a_change_to_a_question_the_model_was_shown_but_did_not_answer_stops_the_turn_on_a_page_that_never_rests(chrome):
    # Intent: «cualquier clic o tecla tuya te da el control» and a turn that ends when the page changes under it: a page
    # that keeps mutating (a ticker) must not postpone the check, a text-only change counts, and the check covers every
    # offered question, not only the ones the answer names.
    page = bridge_page(chrome)
    try:
        phone = phone_id(page)
        page.eval("setInterval(() => { document.body.dataset.tick = String(Date.now()); }, 20)")
        page.eval("document.getElementsByName('q_city')[0].closest('label').firstChild.textContent = 'Visa sponsorship needed? '")
        page.wait("window.sent.some((m) => m.type === 'agent' && m.stop === true)")
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: 'agent'}}]}}; window.release()")
        page.wait(f"({PANEL_TEXT}).includes('La página cambió') && !({PANEL_TEXT}).includes('está revisando')")
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ""
    finally:
        page.close()


def test_an_answer_that_arrives_before_the_check_still_finds_a_changed_unanswered_question(chrome):
    page = bridge_page(chrome)
    try:
        phone = phone_id(page)
        page.eval("document.getElementsByName('q_city')[0].closest('label').firstChild.textContent = 'Visa sponsorship needed? '")
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: 'agent'}}]}}; window.release()")
        page.wait(f"({PANEL_TEXT}).includes('La página cambió')")  # answered at once: the 100 ms check never ran, the answer's own did
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ""
    finally:
        page.close()


@pytest.mark.parametrize("first, usable_written", [
    ("<option value=''>Choose</option><optgroup label=Old disabled><option value=mx>Mexico DF</option></optgroup><option value=mx>Mexico City</option>", False),
    ("<option value=''>Choose</option><option value=mx>Mexico City</option><option value=cdmx>Ciudad de México</option>", True),
])
def test_a_select_whose_options_share_a_value_is_not_offered_nor_written_by_the_agent(chrome, tmp_path, first, usable_written):
    # Intent: the model names an option by its words; assigning a value picks the first option holding it, which may be
    # the one the agent was never offered. The rules' own fill keeps reading the select the way it always did.
    (tmp_path / "select.html").write_text(f"<form action=/jobs/1/applications><label>Where do you live? <select name=q_where>{first}</select></label>"
                                          "<label>Phone <input name=q_phone></label></form>", encoding="utf-8")
    page = chrome.open((tmp_path / "select.html").resolve().as_uri())
    try:
        page.eval(FORM_JS)
        where = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'q_where').id")
        decision = [{"id": where, "label": "", "action": "fill", "value": "Mexico City"}]
        page.eval(f"MiBusquedaForm.apply({json.dumps(decision)}, {{}}, {{onlyEmpty: true, track: false, strict: true}})", wait=True)
        assert page.eval("document.getElementsByName('q_where')[0].selectedOptions[0].text") == ("Mexico City" if usable_written else "Choose")
    finally:
        page.close()


def test_a_select_with_two_options_of_one_value_is_not_in_the_scope_the_model_sees(chrome):
    page = bridge_page(chrome)
    try:
        page.eval("document.getElementsByName('q_city')[0].closest('form').insertAdjacentHTML('beforeend', "
                  "'<label>Country <select name=q_clean><option value=\"\">Choose</option><option value=mx>Mexico</option></select></label>"
                  "<label>State <select name=q_twin><option value=\"\">Choose</option><option value=a>Jalisco</option><option value=a>Jalisco Norte</option></select></label>"
                  "<label>Region <select name=q_group><option value=\"\">Choose</option><optgroup label=Old disabled><option value=n>Norte</option></optgroup>"
                  "<option value=s>Sur</option></select></label>')")
        page.eval("MiBusquedaForm.describe()")
        names = scope_names(page)
        # A select that lists an option the strict write refuses (a disabled group) would cost a turn for a value it cannot press.
        assert "q_clean" in names and "q_twin" not in names and "q_group" not in names
    finally:
        page.close()


def test_a_field_moved_to_another_form_while_the_model_worked_is_not_written(chrome):
    page = bridge_page(chrome)
    try:
        phone = phone_id(page)
        page.eval("document.getElementsByName('q_phone')[0].setAttribute('form', 'other')")
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: 'agent'}}]}}; window.release()")
        page.wait(f"({PANEL_TEXT}).includes('La página cambió')")
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ""
    finally:
        page.close()


MENU_PAGE = """<form method=post action=/jobs/1/applications><label>Where do you live?
<div class="select-control"><input role=combobox aria-haspopup=listbox aria-controls=menu1 name=q_where></div></label>
<label>Phone <input name=q_p></label></form>
<div id=menu1 role=listbox hidden><div role=option>Mexico City</div></div>
<script>document.querySelector('.select-control').addEventListener('mousedown', () => { document.getElementById('menu1').hidden = false; });
window.picked = 0; document.querySelector('[role=option]').addEventListener('click', () => { window.picked += 1; });</script>"""


def test_a_menu_the_person_interrupted_while_it_opened_is_not_picked(chrome, tmp_path):
    (tmp_path / "menu.html").write_text(MENU_PAGE, encoding="utf-8")
    page = chrome.open((tmp_path / "menu.html").resolve().as_uri())
    try:
        page.eval(FORM_JS)
        where = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'q_where').id")
        page.eval("window.halt = false; document.querySelector('.select-control').addEventListener('mousedown', () => { window.halt = true; })")
        decision = [{"id": where, "label": "", "action": "fill", "value": "Mexico City"}]
        page.eval(f"MiBusquedaForm.apply({json.dumps(decision)}, {{}}, {{onlyEmpty: true, track: false, stop: () => window.halt}})", wait=True)
        assert page.eval("window.picked") == 0
    finally:
        page.close()


@pytest.mark.parametrize("variant, picked", [
    ("", 1),
    ("<div role=option>Mexico City</div>", 0),                       # a duplicate: which one is meant?
    ("<div role=option aria-disabled=true>Mexico City</div>", 0),    # a disabled twin
    ("<div role=option hidden>Mexico City</div>", 0),                # a hidden twin
    ("<style>#menu1 [role=option] {display: none}</style>", 0),      # the one option, drawn away by the page's styles
    ("<style>#menu1 [role=option] {pointer-events: none}</style>", 0),  # the one option, unpressable
    ("<script>document.querySelector('#menu1 [role=option]').setAttribute('aria-disabled', 'true')</script>", 0),  # the one option, disabled
    ("<script>document.getElementById('menu1').setAttribute('inert', '')</script>", 0),  # the list itself inert
    ("<style>#menu1 {opacity: 0}</style>", 0),                       # the whole list fully transparent
    ("<script>document.getElementById('menu1').removeAttribute('role')</script>", 0),  # the pointed node is no list
])
def test_a_menu_option_is_picked_only_when_exactly_one_usable_option_shows_that_text(chrome, tmp_path, variant, picked):
    # Intent: the model names an option by its text; Hunter never guesses between lookalikes.
    page_html = MENU_PAGE.replace("<div role=option>Mexico City</div>", "<div role=option>Mexico City</div>" + variant)
    page_html = page_html.replace("window.picked = 0; document.querySelector('[role=option]').addEventListener('click', () => { window.picked += 1; });",
                                  "window.picked = 0; document.querySelectorAll('[role=option]').forEach((o) => o.addEventListener('click', () => { window.picked += 1; }));")
    (tmp_path / "menu.html").write_text(page_html, encoding="utf-8")
    page = chrome.open((tmp_path / "menu.html").resolve().as_uri())
    try:
        page.eval(FORM_JS)
        where = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'q_where').id")
        decision = [{"id": where, "label": "", "action": "fill", "value": "Mexico City"}]
        page.eval(f"MiBusquedaForm.apply({json.dumps(decision)}, {{}}, {{onlyEmpty: true, track: false, strict: true}})", wait=True)
        assert page.eval("window.picked") == picked
    finally:
        page.close()


@pytest.mark.parametrize("strict, value", [(True, ""), (False, "Mexico City")])
def test_an_option_of_a_disabled_group_is_written_by_the_rules_but_not_by_the_agent(chrome, tmp_path, strict, value):
    (tmp_path / "select.html").write_text("<form><label>Where do you live? <select name=q_where><option value=''>Choose</option>"
                                          "<optgroup label=Cities disabled><option>Mexico City</option></optgroup></select></label></form>", encoding="utf-8")
    page = chrome.open((tmp_path / "select.html").resolve().as_uri())
    try:
        page.eval(FORM_JS)
        where = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'q_where').id")
        decision = [{"id": where, "label": "", "action": "fill", "value": "Mexico City"}]
        page.eval(f"MiBusquedaForm.apply({json.dumps(decision)}, {{}}, {{onlyEmpty: true, track: false, strict: {json.dumps(strict)}}})", wait=True)
        assert page.eval("document.getElementsByName('q_where')[0].value") == value
    finally:
        page.close()


def two_pointer_menu(chrome, tmp_path, strict):
    page_html = MENU_PAGE.replace("aria-controls=menu1", "aria-controls=menu1 aria-owns=menu2").replace(
        "<script>", "<div id=menu2 role=listbox><div role=option>Mexico City</div></div><script>")
    (tmp_path / "menu.html").write_text(page_html, encoding="utf-8")
    page = chrome.open((tmp_path / "menu.html").resolve().as_uri())
    try:
        page.eval(FORM_JS)
        where = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'q_where').id")
        decision = [{"id": where, "label": "", "action": "fill", "value": "Mexico City"}]
        page.eval(f"MiBusquedaForm.apply({json.dumps(decision)}, {{}}, {{onlyEmpty: true, track: false, strict: {json.dumps(strict)}}})", wait=True)
        return page.eval("window.picked")
    finally:
        page.close()


def test_a_menu_whose_two_pointers_name_different_lists_is_left_alone_by_the_agent(chrome, tmp_path):
    assert two_pointer_menu(chrome, tmp_path, strict=True) == 0


def test_the_rules_keep_reading_a_menu_the_way_they_always_did(chrome, tmp_path):
    # Intent: the stricter menu reading is the agent's alone; the extension's own fill takes the first list the control names.
    assert two_pointer_menu(chrome, tmp_path, strict=False) == 1


# ---------- two Workday steps in a page served from a Workday-looking host ----------
WORKDAY_STUB = """
window.sent = []; window.fills = 0; window.linkedin = "https://www.linkedin.com/in/ana-ficticia";
const labelled = (label) => MiBusquedaForm.describe().filter((f) => f.label === label).map((f) => f.id);
const action = new URL("/jobs/1234567/applications", document.baseURI).href;
document.querySelectorAll("form").forEach((f) => { f.setAttribute("action", action); f.setAttribute("method", "post"); });
window.webkit = {messageHandlers: {hunter: {postMessage: (message) => {
  window.sent.push(message);
  if (message.type === "fill") {
    window.fills += 1;
    const file = window.fills === 2 ? {file: {name: "CV.pdf", data: "%s"}, fields: labelled("Resume/CV").map((id) => ({id, label: "", action: "file", which: "resume"}))} : {fields: []};
    return Promise.resolve({ok: true, company: "Example Co", title: "Role", agente: true, warnings: [], vacancy: {destinations: [action]}, ...file});
  }
  if (message.type === "attach") return Promise.resolve({handed: false});
  if (message.stop) return Promise.resolve({stopped: true});
  if (message.scope.length === 0) return Promise.resolve({ok: true, helps: [], fields: []});
  return new Promise((resolve) => setTimeout(() => resolve({ok: true, helps: [], fields: labelled("LinkedIn Profile")
    .map((id) => ({id, label: "", action: "fill", value: window.linkedin}))}), 300));
}}}};
""" % PDF_B64


@contextlib.contextmanager
def workday_page(tmp_path_factory, stub):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(FIXTURES))
    handler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = "example.wd1.myworkdayjobs.com"
    browser = Chrome(tmp_path_factory.mktemp("chrome-workday"), extra=(f"--host-resolver-rules=MAP {host} 127.0.0.1",))
    page = None
    try:
        page = browser.open(f"http://{host}:{server.server_address[1]}/workday.html")
        page.eval(OPEN_PANEL)
        page.eval(stub)
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'agent')")
        yield page
    finally:
        if page:
            page.close()
        browser.close()
        server.shutdown()


def test_two_workday_steps_each_get_their_turn_and_end_with_the_final_panel_in_chrome(tmp_path_factory):
    with workday_page(tmp_path_factory, WORKDAY_STUB) as page:
        # The first step has no CV field: nothing of it is the application form, so the agent is asked about nothing.
        assert page.eval("window.sent.find((m) => m.type === 'agent').scope") == []
        page.eval("document.getElementById('save-continue').click()")  # the person moves on to the second step
        page.wait("document.getElementById('input-7').value === window.linkedin", timeout=15)
        page.wait(f"!({PANEL_TEXT}).includes('está revisando') && ({PANEL_TEXT}).includes('Hunter no envió')")
        assert page.eval("window.sent.filter((m) => m.type === 'agent').length") == 2
        assert page.eval("window.fills") == 2
        assert page.eval("document.getElementById('input-7').value") == "https://www.linkedin.com/in/ana-ficticia"
        assert page.eval("window.submitted") == 0 and page.eval("window.clickLog") == ["Save and Continue"]


def test_a_step_the_page_replaces_inside_the_document_stops_the_turn_still_waiting_for_the_model(tmp_path_factory):
    # Intent: «cualquier clic o tecla tuya te da el control»: the step the page swaps in under a waiting turn is not left
    # to send the model's next request; the window tells the server to stop it before the replacing fill asks for anything.
    # What the server then does (no further provider request) is observed over HTTP, by the stop test of
    # test_formulario_agente_ventana.py: this one only counts the window's own messages.
    held = WORKDAY_STUB.replace("if (message.scope.length === 0) return Promise.resolve({ok: true, helps: [], fields: []});",
                                "if (message.scope.length === 0 && window.sent.filter((m) => m.type === 'agent').length > 1) return Promise.resolve({ok: true, helps: [], fields: []});\n  if (message.scope.length === 0) return new Promise((resolve) => { window.releaseFirst = resolve; });")
    with workday_page(tmp_path_factory, held) as page:
        assert page.eval("window.sent.filter((m) => m.type === 'agent' && m.stop === true).length") == 0
        page.eval("document.getElementById('save-continue').click()")
        page.wait("window.sent.filter((m) => m.type === 'fill').length === 2", timeout=15)
        order = page.eval("window.sent.map((m) => m.type + (m.stop ? ':stop' : ''))")
        assert order.index("agent:stop") < len(order) - 1 and order.index("agent:stop") < [i for i, t in enumerate(order) if t == "fill"][1]
        # The first step's answer arrives late, naming a control: it writes nothing and asks nothing more of the server.
        page.eval("window.releaseFirst({ok: true, helps: [], fields: [{id: 'f1', label: '', action: 'fill', value: 'LATE-VALUE'}]})")
        page.wait(f"!({PANEL_TEXT}).includes('está revisando')", timeout=15)
        assert page.eval("[...document.querySelectorAll('input, textarea')].some((el) => el.value === 'LATE-VALUE')") is False
        assert page.eval("window.sent.filter((m) => m.type === 'agent' && !m.stop).length") == 2  # one per step, none after the stop


def scope_names(page):
    return page.eval("(() => { const fields = MiBusquedaForm.describe(); const ids = MiBusquedaForm.scopeIds(); "
                     "return fields.filter((f) => ids.includes(f.id)).map((f) => f.name); })()")


def test_a_question_already_answered_or_echoing_what_was_typed_is_not_shown_to_the_agent(chrome):
    page = bridge_page(chrome)
    try:
        assert "q_phone" in scope_names(page) and "q_city" in scope_names(page)
        page.eval("document.getElementsByName('q_phone')[0].value = '5512345678'")  # answered by the person or the rules
        assert "q_phone" not in scope_names(page) and "q_city" in scope_names(page)
        page.eval("document.getElementsByName('q_city')[0].value = 'Guadalajara'; "
                  "document.getElementsByName('q_phone')[0].value = ''; "
                  "document.getElementsByName('q_phone')[0].closest('label').firstChild.textContent = 'Phone near Guadalajara '")
        assert "q_phone" not in scope_names(page)  # its label repeats what the person typed in another field
    finally:
        page.close()


def test_text_the_person_can_edit_inside_a_label_never_reaches_the_description(chrome):
    page = bridge_page(chrome)
    try:
        page.eval("document.getElementsByName('q_phone')[0].closest('label').insertAdjacentHTML('afterbegin', '<span contenteditable>secret-note</span>')")
        assert "secret-note" not in page.eval("JSON.stringify(MiBusquedaForm.describe())")
    finally:
        page.close()


def test_a_form_that_changed_where_it_sends_while_the_model_worked_drops_the_whole_turn(chrome):
    page = bridge_page(chrome)
    try:
        phone = phone_id(page)
        page.eval("document.getElementsByName('q_phone')[0].form.setAttribute('action', '/somewhere/else')")
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: 'agent'}}]}}; window.release()")
        page.wait(f"({PANEL_TEXT}).includes('La página cambió')")
        assert page.eval("document.getElementsByName('q_phone')[0].value") == ""
    finally:
        page.close()


def test_a_control_the_page_renamed_under_the_same_node_drops_the_whole_turn(chrome):
    page = bridge_page(chrome)
    try:
        phone = phone_id(page)
        page.eval("document.getElementsByName('q_phone')[0].setAttribute('name', 'q_other')")
        page.eval(f"window.agentReply = {{ok: true, helps: [], fields: [{{id: {json.dumps(phone)}, label: '', action: 'fill', value: 'agent'}}]}}; window.release()")
        page.wait(f"({PANEL_TEXT}).includes('La página cambió')")
        assert page.eval("document.getElementsByName('q_other')[0].value") == ""
    finally:
        page.close()


def test_a_label_the_person_can_edit_and_text_typed_in_an_editor_never_reach_the_model(chrome):
    # Intent: nothing the person typed leaves in a question's words, in an input or in a rich-text editor.
    page = bridge_page(chrome)
    try:
        page.eval("document.getElementsByName('q_city')[0].closest('label').setAttribute('contenteditable', 'true')")
        page.eval("document.getElementsByName('q_city')[0].closest('label').firstChild.textContent = 'Note-4471 city '")
        page.eval("document.body.insertAdjacentHTML('beforeend', '<div contenteditable>Zapotlanejo-9137</div>')")
        page.eval("document.getElementsByName('q_phone')[0].closest('label').firstChild.textContent = 'Phone near Zapotlanejo-9137 '")
        names = scope_names(page)
        assert "q_city" not in names and "q_phone" not in names
        described = page.eval("JSON.stringify(MiBusquedaForm.describe())")
        assert "Note-4471" not in described
    finally:
        page.close()


def test_the_cv_and_the_letter_the_rules_attached_stay_two_files_in_two_fields_when_the_person_checks(chrome):
    # Intent (the form agent leaves attachments to the rules): after the rules attach both documents, «Comprobar ahora»
    # reads the form and changes neither file, presses nothing and sends nothing.
    page = chrome.open((FIXTURES / "teamtailor.html").as_uri() + "?job=1234567")
    context = page.isolated()
    try:
        page.eval(WATCH, context)
        page.eval(FORM_JS, context)
        decisions = prefill.plan(prefill.descriptors(page.eval("MiBusquedaForm.describe()", context)), DATA, "k", "teamtailor",
                                 note="Nota.", pdf=True, note_pdf=True)
        files = {"resume": {"name": "CV.pdf", "data": "JVBERi0xLjQKQ1YtNDQ3MQ=="}, "note": {"name": "Carta.pdf", "data": "JVBERi0xLjQKTEVUVEVSLTkxMzc="}}
        vacancy = json.dumps({"destinations": ["file:///jobs/1234567/applications"]})
        page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, {json.dumps(files)}, {{track: true, vacancy: {vacancy}}})", context, wait=True)
        # Each file input with the name and the words of what it holds: a swapped pair would still be two files.
        attached = ("Promise.all([...document.querySelectorAll('input[type=file]')].map(async (i) => "
                    "[i.name, await Promise.all([...i.files].map(async (f) => [f.name, await f.text()]))]))")
        expected = [["candidate[resume]", [["CV.pdf", "%PDF-1.4\nCV-4471"]]], ["candidate[cover_letter]", [["Carta.pdf", "%PDF-1.4\nLETTER-9137"]]]]
        assert page.eval(attached, context, wait=True) == expected
        page.eval("window.__events = []; for (const t of ['click', 'submit', 'change', 'input']) document.addEventListener(t, (e) => { if (!e.target.closest('#mi-busqueda-panel')) window.__events.push(t); }, true)", context)
        page.eval(PANEL % "[]", context)
        assert shown_sentence(page).startswith("Última comprobación:")
        assert page.eval(attached, context, wait=True) == expected
        assert page.eval("window.__events", context) == []  # the person's press on Comprobar ahora is the only click; nothing is pressed, sent, or attached again (no change event)
    finally:
        page.close()


def test_the_text_prepared_for_the_provider_holds_nothing_typed_in_an_editor_inside_a_question(chrome, form_world):
    # Intent: nothing the person typed leaves; observed where it would leave, in every request the scripted model receives,
    # for the description the page's real code made and the scope the page reported.
    page = bridge_page(chrome)
    try:
        page.eval("document.getElementsByName('q_city')[0].closest('label').insertAdjacentHTML('afterbegin', '<span contenteditable>Zapotlanejo-9137</span>')")
        page.eval("document.body.insertAdjacentHTML('beforeend', '<div contenteditable>Note-4471</div>')")
        inside = set(page.eval("MiBusquedaForm.scopeIds()"))
        fields = [f for f in page.eval("MiBusquedaForm.describe()") if f["id"] in inside]
        assert any(f["name"] == "q_city" for f in fields)  # the question stays; only the typed words are left out of it
        described = prefill.descriptors(fields)
        decisions = prefill.plan(described, DATA, ROLE["key"], "greenhouse", pdf=False)
        sent = []
        api = script([("leer_formulario", {})], [("terminar", {})], sent=sent)
        agent.run(agent.Context(ROLE, described, decisions, DATA, TODAY), keychain=Reads(), api=api, names=None)
        text = json.dumps(sent, ensure_ascii=False)
        assert "currently based" in text  # the question itself reached the model
        assert "Zapotlanejo-9137" not in text and "Note-4471" not in text
    finally:
        page.close()


def test_a_menu_or_option_the_page_rewrote_under_the_same_node_is_not_the_one_asked_about(chrome):
    page = bridge_page(chrome)
    try:
        gender = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'gender').id")
        page.eval(f"window.snap = MiBusquedaForm.snapshot([{json.dumps(gender)}])")
        assert page.eval(f"MiBusquedaForm.intact(window.snap.get({json.dumps(gender)}))") is True
        page.eval("document.getElementsByName('gender')[0].options[1].value = ''")  # «Female» no longer sends anything
        assert page.eval(f"MiBusquedaForm.intact(window.snap.get({json.dumps(gender)}))") is False
    finally:
        page.close()


def test_a_menu_whose_first_option_already_has_a_value_is_not_offered_because_the_rules_leave_it(chrome):
    # Intent: the agent is offered only what `apply` would write, so a question it would skip is not paid for.
    page = bridge_page(chrome)
    try:
        page.eval("document.getElementsByName('q_city')[0].closest('form').insertAdjacentHTML('beforeend', "
                  "'<label>Preferred language <select name=q_lang><option value=es>Spanish<option value=en>English</select></label>')")
        assert "q_lang" not in scope_names(page)
    finally:
        page.close()


FILL_BUTTON = ("<input type=hidden name=csrf value=tok-1><div data-llenar-hunter hidden><button type=button "
               "data-llenar-clave='role-1'>Llenar en Hunter</button></div>")


def press_fill_button(chrome, reply):
    """The button of fill_window.SCRIPT in Chrome, with the window's message handler and Hunter's answer stood in for."""
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    page.eval(f"document.body.insertAdjacentHTML('beforeend', {json.dumps(FILL_BUTTON)})")
    page.eval("window.posted = []; window.requests = []; "
              "window.webkit = {messageHandlers: {llenar: {postMessage: (m) => window.posted.push(m)}}}; "
              f"window.fetch = (url, init) => {{ window.requests.push([url, init.method, String(init.body)]); return {reply}; }}")
    page.eval(fill_window.SCRIPT)
    page.eval("document.querySelector('[data-llenar-clave]').click()")
    return page


def test_the_fill_button_opens_the_window_only_with_the_token_its_visit_was_given(chrome):
    page = press_fill_button(chrome, "Promise.resolve({ok: true, json: () => Promise.resolve({visita: 'tok-visit'})})")
    try:
        page.wait("window.posted.length === 1")
        assert page.eval("window.posted[0]") == {"clave": "role-1", "visita": "tok-visit"}
        assert page.eval("window.requests[0]") == ["/formulario/visita", "POST", "csrf=tok-1&clave=role-1"]
    finally:
        page.close()


@pytest.mark.parametrize("reply", ["Promise.resolve({ok: false, json: () => Promise.resolve({})})", "Promise.reject(new Error('offline'))"])
def test_the_fill_button_opens_nothing_when_its_visit_could_not_be_registered(chrome, reply):
    page = press_fill_button(chrome, reply)
    try:
        page.wait("window.requests.length === 1")
        page.eval("new Promise((done) => setTimeout(done, 300))", wait=True)
        assert page.eval("window.posted") == []
        assert "No pude abrir el formulario" in page.eval("document.querySelector('[data-llenar-estado]').textContent")
    finally:
        page.close()


@pytest.mark.parametrize("chosen", [True, False], ids=["person-chose-a-same-name-file", "nobody-chose"])
def test_a_picker_that_fails_to_open_lets_the_person_keep_a_same_name_file_and_otherwise_falls_back_to_the_copy(chrome, tmp_path, chosen):
    # Intent (a field the person acted on is never rewritten; a technical failure still gets Hunter's copy): with no picker
    # open for Hunter's file, a CV.pdf chosen before the window answers is the person's, not the window's delivery.
    mine = tmp_path / "elsewhere" / "CV.pdf"
    mine.parent.mkdir()
    mine.write_bytes(b"%PDF-1.4 the person's own CV, not Hunter's\n")
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          HTMLInputElement.prototype.showPicker = function () { throw new Error("no picker"); };""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is False
        if chosen:
            page.chrome.send("DOM.setFileInputFiles", {"files": [str(mine)], "nodeId": node}, page.session)
        page.eval("window.releaseFile(false)")
        kept = "(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()"
        if chosen:
            page.wait(f"({PANEL_TEXT}).includes('Elegiste tú el archivo')")
            assert page.eval(kept, wait=True) == [1, "CV.pdf", mine.read_text()]
            assert page.eval("window.changes") == 1
            assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
        else:
            page.wait("window.sent.some((m) => m.type === 'agent' && !m.stop)")  # the fallback copy was written and the turn went on
            assert page.eval(kept, wait=True) == [1, "CV.pdf", "%PDF-1.4 synthetic cv for tests\n"]
    finally:
        page.close()
