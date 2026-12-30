"""The Chrome extension, run in a real headless Chrome against synthetic forms.

Pages are file:// copies modeled on Greenhouse (React), Lever (uploads on
change, submits itself on change) and Ashby (React, UUID names, Yes/No
buttons). The end-to-end test loads the real extension, maps the Greenhouse
host to a local HTTPS server and talks to a test app on 127.0.0.1. Nothing
reaches the internet, the person's Chrome profile or a real credential.
"""
import base64
import http.server
import json
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import threading
import time
import urllib.parse

import pytest

from tooling import applications, prefill
from tooling import app_core
from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_app import _key
from tests.support_prefill import ANA, FORM_URL, fields
from tests.support_form_scripts import EXTENSION_JS, WINDOW_JS

pytestmark = needs_chrome
FORM_JS = EXTENSION_JS
PDF = b"%PDF-1.4 synthetic cv for tests\n"
FILE = {"name": "CV_Ana_Ficticia.pdf", "data": base64.b64encode(PDF).decode()}
NOTE_PDF = b"%PDF-1.4 synthetic cover note\n"
NOTE = {"name": "CoverLetter_Ana_Ficticia.pdf", "data": base64.b64encode(NOTE_PDF).decode()}
FILES = {"resume": FILE, "note": NOTE}
NEW_SYSTEMS = ["workable", "teamtailor", "bamboohr", "eightfold"]
LEVER_RADIO = "Are you legally authorized to work in Mexico?"


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def load(chrome, system, world, script=FORM_JS):
    page = chrome.open((FIXTURES / f"{system}.html").as_uri())
    context = page.isolated() if world == "content-script" else None
    page.eval(script, context)
    return page, context


@pytest.mark.parametrize("system", ["greenhouse", "lever", "ashby", "greenhouse-menus", "greenhouse-reglas", "workday", *NEW_SYSTEMS])
def test_describe_reads_labels_and_options_never_values(chrome, system):
    page, context = load(chrome, system, "content-script", WINDOW_JS if system == "greenhouse-reglas" else FORM_JS)
    try:
        recorded = json.loads((FIXTURES / f"{system}.fields.json").read_text(encoding="utf-8"))
        # greenhouse-reglas is the window's reading, which also records which questions the page marks required
        assert page.eval("MiBusquedaForm.describe(%s)" % ("{windowOnly: true}" if system == "greenhouse-reglas" else ""), context) == recorded
        names = {f["name"] for f in recorded}
        assert not names & {"g-recaptcha-response", "h-captcha-response", "linkedInData"}
    finally:
        page.close()


@pytest.mark.parametrize("world", ["page", "content-script"])
def test_a_page_element_named_like_the_windows_script_does_not_stop_the_extension_script_loading(chrome, world):
    """Intent (the extension loads form_workday.js and form.js, never form_window.js: manifest.json): a page element with the id of the window's optional script
    reaches the window by its name; it must not be taken for that script, and the extension's reading must still work."""
    page = chrome.open((FIXTURES / "greenhouse.html").as_uri())
    context = page.isolated() if world == "content-script" else None
    try:
        page.eval("document.body.insertAdjacentHTML('beforeend', '<div id=MiBusquedaWindow></div><img name=MiBusquedaWindow><div id=MiBusquedaWorkday></div><img name=MiBusquedaWorkday>')")
        page.eval(FORM_JS, context)
        assert page.eval("MiBusquedaForm.describe().length > 0", context)
        assert page.eval("typeof MiBusquedaForm.inspect", context) == "undefined"
    finally:
        page.close()


@pytest.mark.parametrize("world", ["page", "content-script"])
@pytest.mark.parametrize("system", ["greenhouse", "lever", "ashby"])
def test_fill_reaches_react_state_uploads_one_pdf_and_never_submits(chrome, system, world):
    data = {**ANA, "answers": [{"question": LEVER_RADIO, "answer": "Yes", "scope": "all", "kind": "choice"}]}
    decisions = prefill.plan(fields(system), data, "k", system, note="Nota aprobada y verificada.", pdf=True)
    page, context = load(chrome, system, world)
    try:
        page.eval("MiBusquedaForm.describe().length", context)
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, {json.dumps(FILES)})", context, wait=True)
        assert all(r["done"] for r in results if r["action"] != "leave"), [r for r in results if not r["done"]]
        page.wait("window.uploads.length === 1")
        assert page.eval("window.uploads") == [{"field": {"greenhouse": "resume", "lever": "resume",
                                                          "ashby": "_systemfield_resume"}[system],
                                                "name": "CV_Ana_Ficticia.pdf", "type": "application/pdf",
                                                "size": len(PDF), "head": "%PDF-"}]
        by_name = {f["id"]: f["name"] for f in fields(system)}
        dom = page.eval("Object.fromEntries([...document.querySelectorAll('input:not([type=file]), textarea, select')]"
                        ".filter(e => !['radio', 'checkbox'].includes(e.type)).map(e => [e.name || e.id, e.value]))")
        for d in decisions:
            name = by_name[d["id"]]
            if d["action"] == "fill" and name in dom:
                assert dom[name] == d["value"], name
            elif d["action"] == "leave" and name in dom:
                assert dom[name] == "", name
        if system != "lever":  # the React-like forms: values must reach the app's own state
            state = page.eval("window.reactState")
            for d in decisions:
                if d["action"] == "fill":
                    assert state.get(by_name[d["id"]]) == d["value"], by_name[d["id"]]
        else:
            assert page.eval("document.querySelector('input[name=\"cards[5a1e][field0]\"][value=Yes]').checked")
            assert not page.eval("[...document.getElementsByName('pronouns')].some(e => e.checked)")
            assert not page.eval("document.querySelector('input[name=\"consent[marketing]\"]').checked")
        assert page.eval("window.submitted") == 0  # Lever's form tried to submit itself on every change
        assert page.eval("window.clicked") == 0    # no button pressed: not Submit, not Apply with LinkedIn, not Yes/No
        assert page.eval("Boolean(document.getElementById('mi-busqueda-panel'))") is False
        ids = [d["id"] for d in decisions]
        page.eval(f"{json.dumps(ids)}.forEach((id, i) => MiBusquedaForm.mark(id, i % 2 === 0))", context)
        page.eval("MiBusquedaForm.panel({company: 'X', title: 'Y', filled: [], left: [], warnings: []})", context)
        assert page.eval("Boolean(document.getElementById('mi-busqueda-panel'))")
        assert page.eval("document.querySelectorAll('[style*=\"outline\"]').length") > 0
    finally:
        page.close()


def value_of(page, field, context=None):
    """The element's value as the page holds it; fields are found by name, automation id or id."""
    name = json.dumps(field["name"])
    return page.eval(f"(document.getElementsByName({name})[0] || document.querySelector('[data-automation-id=' + {name} + ']') "
                     f"|| document.getElementById({name})).value", context)


@pytest.mark.parametrize("world", ["page", "content-script"])
@pytest.mark.parametrize("system", ["workday", *NEW_SYSTEMS])
def test_the_new_systems_fill_through_the_react_state_and_press_nothing(chrome, system, world):
    data = {**ANA, "answers": []}
    recorded = fields(system)
    decisions = prefill.plan(recorded, data, "k", system, note="Nota.", pdf=True, note_pdf=True)
    page, context = load(chrome, system, world)
    try:
        page.eval("MiBusquedaForm.describe().length", context)
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, {json.dumps(FILES)})", context, wait=True)
        assert all(r["done"] for r in results if r["action"] != "leave"), [r for r in results if not r["done"]]
        by_id = {f["id"]: f for f in recorded}
        wanted = [d for d in decisions if d["action"] == "fill"]
        assert len(wanted) >= 4, system
        for d in wanted:
            if by_id[d["id"]]["kind"] in {"text", "textarea", "combobox"}:
                assert value_of(page, by_id[d["id"]], context) == d["value"], (system, d["label"])
        state = set(page.eval("Object.values(window.reactState)"))
        assert {d["value"] for d in wanted if by_id[d["id"]]["kind"] in {"text", "textarea"}} <= state
        for d in decisions:
            if d["action"] == "leave" and by_id[d["id"]]["kind"] in {"text", "textarea"}:
                assert value_of(page, by_id[d["id"]], context) == "", (system, d["label"])
        files = [d for d in decisions if d["action"] == "file"]
        page.wait(f"window.uploads.length === {len(files)}")
        uploads = {u["field"]: u for u in page.eval("window.uploads")}
        for d in files:
            got = uploads[by_id[d["id"]]["name"]]
            assert got["name"] == FILES[d["which"]]["name"] and got["head"] == "%PDF-", (system, d["label"])
        assert page.eval("window.submitted") == 0 and page.eval("window.clicked") == 0
        assert page.eval("window.clickLog") == []
    finally:
        page.close()


def test_stripe_like_menus_and_yes_no_buttons_take_only_the_saved_option_and_press_only_options(chrome):
    sponsorship = "Will you now or in the future require visa sponsorship to work in the United States?"
    data = {**ANA, "answers": [
        {"question": sponsorship, "answer": "No", "scope": "all", "kind": "choice"},
        {"question": "Are you located in the European Union?", "answer": "Maybe", "scope": "all", "kind": "choice"},
        {"question": "Do you require relocation assistance?", "answer": "Yes", "scope": "all", "kind": "choice"},
        {"question": "Gender", "answer": "Female", "scope": "all", "kind": "choice"},
        {"question": "Can we send you SMS updates about your application?", "answer": "Yes", "scope": "all", "kind": "choice"}]}
    decisions = prefill.plan(fields("greenhouse-menus"), data, "k", "greenhouse", pdf=True)
    page, context = load(chrome, "greenhouse-menus", "content-script")
    try:
        page.eval("MiBusquedaForm.describe().length", context)
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, {json.dumps(FILES)})", context, wait=True)
        done = {r["label"]: r["done"] for r in results if r["action"] != "leave"}
        assert done["Location (City)"] and done[sponsorship] and done["Do you require relocation assistance?"]
        assert done["Are you located in the European Union?"] is False  # "Maybe" is not one of its options
        state = page.eval("window.reactState")
        assert state["candidate-location"] == ANA["city"] and state["question_sponsor"] == "No"
        assert state["relocation"] == "Yes"
        assert "question_region" not in state and "question_hear" not in state and "gender" not in state
        assert "sms" not in state
        assert page.eval("document.querySelector('.select__single-value').textContent") == ANA["city"]
        assert page.eval("[...document.querySelectorAll('[role=listbox]')].every((m) => m.hidden)")  # no menu left open
        pressed = page.eval("[...document.querySelectorAll('.yesno button')].filter((b) => b.getAttribute('aria-pressed') === 'true')"
                            ".map((b) => b.textContent)")
        assert pressed == ["Yes"]
        clicks = page.eval("window.clickLog")
        assert [c for c in clicks if c] == [ANA["city"], "No", "Yes"]  # options only (the blank ones open a menu): no Submit, no Attach
        assert not {"Submit application", "Attach"} & set(clicks)
        assert page.eval("window.submitted") == 0
    finally:
        page.close()


def test_the_click_helper_refuses_submit_apply_next_and_anything_outside_a_labelled_question(chrome):
    page, context = load(chrome, "greenhouse-menus", "content-script")
    try:
        page.eval("MiBusquedaForm.describe().length", context)
        setup = ("const q = document.querySelector('.yesno-question'); const yes = q.querySelector('button');"
                 "const control = document.querySelector('.select__control'); const make = (tag, text, attrs = {}) => {"
                 "const b = document.createElement(tag); b.textContent = text; for (const [k, v] of Object.entries(attrs)) b.setAttribute(k, v);"
                 "q.querySelector('.yesno').append(b); return b; };")
        def press(expression):
            return page.eval(f"(() => {{ {setup} return {expression}; }})()", context)
        owner = "{kind: 'option', owner: q, label: 'Do you require relocation assistance?'}"
        assert press(f"MiBusquedaForm.press(yes, {owner})") is True
        assert press(f"MiBusquedaForm.press(make('button', 'Submit application'), {owner})") is False
        for text in ("Apply", "Apply with LinkedIn", "Next", "Continue", "Save and Continue", "Siguiente", "Enviar"):
            assert press(f"MiBusquedaForm.press(make('button', {json.dumps(text)}), {owner})") is False, text
            # Dressed as an option, only the refused words stop it.
            assert press(f"MiBusquedaForm.press(make('div', {json.dumps(text)}, {{role: 'option'}}), {owner})") is False, text
        assert press(f"MiBusquedaForm.press(make('div', 'Remote', {{role: 'option'}}), {owner})") is True
        assert press(f"MiBusquedaForm.press(make('button', 'Yes', {{type: 'submit'}}), {owner})") is False
        assert press(f"MiBusquedaForm.press(make('button', 'No'), {owner})") is False  # typeless: a submit button in a form
        assert press(f"MiBusquedaForm.press(make('a', 'Remote', {{role: 'option', href: '/elsewhere'}}), {owner})") is False
        assert press(f"MiBusquedaForm.press(make('button', 'No', {{type: 'button'}}), {owner})") is True
        assert press("MiBusquedaForm.press(document.getElementById('submit-app'), "
                     "{kind: 'option', owner: document.getElementById('application-form'), label: 'Form'})") is False
        assert press("MiBusquedaForm.press(document.querySelector('.file-upload button'), "
                     "{kind: 'option', owner: document.querySelector('.file-upload'), label: 'Resume/CV'})") is False  # not an option
        assert press("MiBusquedaForm.press(document.querySelectorAll('.yesno')[1].querySelector('button'), "
                     f"{owner})") is False  # another question's button
        assert press("MiBusquedaForm.press(yes, {kind: 'option', owner: q, label: ''})") is False  # unlabelled question
        assert press("MiBusquedaForm.press(yes, {kind: 'option', owner: q})") is False
        assert press("MiBusquedaForm.press(control, {kind: 'open', owner: control, label: 'Location (City)'})") is True
        assert press("MiBusquedaForm.press(yes, {kind: 'open', owner: q, label: 'x'})") is False  # only a menu opens
        assert page.eval("window.clickLog").count("Submit application") == 0
        assert page.eval("window.submitted") == 0
    finally:
        page.close()


def test_a_workday_refill_never_overwrites_what_the_person_edited_or_attaches_the_cv_twice(chrome):
    page, context = load(chrome, "workday", "content-script")
    try:
        page.eval("""window.stepFills = 0;
          window.fillAll = async (onlyEmpty) => {
            const values = {"First Name": "Ana", "Last Name": "Ficticia", "Referral name": "Luis"};
            const decisions = MiBusquedaForm.describe().map((f) => f.kind === "file" ? {id: f.id, action: "file", which: "resume", label: f.label}
              : f.label in values ? {id: f.id, action: "fill", value: values[f.label], label: f.label}
              : {id: f.id, action: "leave", label: f.label});
            return MiBusquedaForm.apply(decisions, {resume: %s}, {onlyEmpty});
          };""" % json.dumps(FILE), context)
        page.eval("window.fillAll(false)", context, wait=True)
        page.wait("window.uploads.length === 1")
        page.eval("const e = document.getElementById('input-1'); e.value = 'Anita'; e.dispatchEvent(new Event('input', {bubbles: true}))")
        page.eval("MiBusquedaForm.watchSteps(async () => { window.stepFills += 1; await window.fillAll(true); })", context)
        page.eval("document.getElementById('follow').hidden = false")  # a follow-up question appears on the same step
        page.wait("window.stepFills === 1", timeout=5, context=context)
        time.sleep(0.5)
        assert page.eval("document.getElementById('input-10').value") == "Luis"
        assert page.eval("document.getElementById('input-1').value") == "Anita"  # the person's edit survives
        assert page.eval("document.getElementById('input-2').value") == "Ficticia"
        assert page.eval("window.uploads.length") == 1  # the CV is not attached again
    finally:
        page.close()


def test_a_menu_is_chosen_only_when_its_own_value_shows_the_option(chrome):
    sponsorship = "Will you now or in the future require visa sponsorship to work in the United States?"
    page, context = load(chrome, "greenhouse-menus", "content-script")
    try:
        found = page.eval("MiBusquedaForm.describe()", context)
        menu = next(f for f in found if f["label"] == sponsorship)
        # The page ignores the click, so the menu stays open with its "No" option: a check that looked for the text
        # anywhere in the question would still call it chosen.
        page.eval("document.getElementById('question_sponsor-listbox').addEventListener('click', (e) => e.stopImmediatePropagation(), true)")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(menu['id'])}, action: 'fill', value: 'No', label: 'x'}}], null)",
                            context, wait=True)
        assert results[0]["done"] is False
        assert page.eval("document.querySelector('#question_sponsor').closest('.select__control').textContent") == ""
    finally:
        page.close()


def test_a_menu_that_does_not_open_never_borrows_another_questions_list(chrome):
    page, context = load(chrome, "greenhouse-menus", "content-script")
    try:
        found = page.eval("MiBusquedaForm.describe()", context)
        region = next(f for f in found if f["label"].startswith("Are you located"))
        page.eval("""(() => {  // another question's list stays open and holds the wanted text; this question's own menu never opens
          const other = document.getElementById('gender-listbox'); other.hidden = false;
          const o = document.createElement('div'); o.setAttribute('role', 'option'); o.textContent = 'No'; other.append(o);
          document.getElementById('question_region-listbox').remove();
          document.getElementById('question_region').removeAttribute('aria-controls');
        })()""", context)
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(region['id'])}, action: 'fill', value: 'No', label: 'x'}}], null)",
                            context, wait=True)
        assert results[0]["done"] is False
        assert "No" not in page.eval("window.clickLog")
        assert "region" not in page.eval("Object.keys(window.reactState).join()")
    finally:
        page.close()


def test_a_workday_step_fills_when_the_person_moves_on_and_nothing_is_pressed_for_them(chrome):
    page, context = load(chrome, "workday", "content-script")
    try:
        page.eval("MiBusquedaForm.describe().length", context)
        page.eval("""window.stepFills = 0;
          MiBusquedaForm.watchSteps(async () => {
            window.stepFills += 1;
            const values = {"LinkedIn Profile": "https://www.linkedin.com/in/ana-ficticia", "Website": "https://ana.example.com"};
            const decisions = MiBusquedaForm.describe().map((f) => f.kind === "file" ? {id: f.id, action: "file", which: "resume", label: f.label}
              : {id: f.id, action: "fill", value: values[f.label], label: f.label});
            await MiBusquedaForm.apply(decisions, {resume: %s});
          });""" % json.dumps(FILE), context)
        time.sleep(1.0)
        assert page.eval("window.stepFills", context) == 0  # nothing changed yet: the first step is the person's to fill on Llenar
        page.eval("document.getElementById('save-continue').click()")  # the person presses Save and Continue
        page.wait("window.stepFills === 1", timeout=5, context=context)
        page.wait("window.uploads.length === 1")
        assert page.eval("document.getElementById('input-7').value") == "https://www.linkedin.com/in/ana-ficticia"
        assert page.eval("document.getElementById('input-8').value") == "https://ana.example.com"
        assert page.eval("window.reactState['input-7']") == "https://www.linkedin.com/in/ana-ficticia"
        assert page.eval("window.clickLog") == ["Save and Continue"]  # only the person's own press
        assert page.eval("window.submitted") == 0
    finally:
        page.close()


def test_the_react_mimic_ignores_plain_assignment(chrome):
    """Control: proves the harness models React, so the test above is not vacuous."""
    page, _ = load(chrome, "greenhouse", "page")
    try:
        page.eval("const el = document.getElementById('first_name'); el.value = 'Naive';"
                  "el.dispatchEvent(new Event('input', {bubbles: true}));")
        assert page.eval("document.getElementById('first_name').value") == "Naive"
        assert page.eval("window.reactState") == {}
    finally:
        page.close()


def test_submit_events_are_cancelled_while_filling(chrome):
    page, context = load(chrome, "lever", "content-script")
    try:
        page.eval("MiBusquedaForm.describe().length", context)
        page.eval("MiBusquedaForm.apply([], null)", context, wait=True)
        page.eval("document.getElementById('application-form').requestSubmit()")
        assert page.eval("window.submitted") == 0
        time.sleep(1.8)  # the guard lifts after filling; the page's own submit works again
        page.eval("document.getElementById('application-form').requestSubmit()")
        assert page.eval("window.submitted") == 1
    finally:
        page.close()


# ---- end to end: the real extension, a local HTTPS stand-in for Greenhouse, and the test app ----

def _https_server(tmp_path):
    openssl = shutil.which("openssl")
    if not openssl:
        pytest.skip("needs openssl to make a throwaway certificate")
    key, cert = tmp_path / "key.pem", tmp_path / "cert.pem"
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj",
                    "/CN=job-boards.greenhouse.io", "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True, timeout=60)

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            name = urllib.parse.urlsplit(self.path).path.rsplit("/", 1)[-1]
            body = (FIXTURES / (name if name.endswith(".js") else "greenhouse.html")).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript" if name.endswith(".js") else "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    return server


def _paired_chrome(running, tmp_path, hosts, extra_host_permissions=()):
    """A prepared role, the real extension pointed at this test app, and HTTPS stand-ins for each host."""
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar"})
    Path(applications.VARIANTS_DIR).mkdir(parents=True, exist_ok=True)
    (Path(applications.VARIANTS_DIR) / "Program-Regulated.pdf").write_bytes(PDF)
    b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA})
    b.post("/prellenado/emparejar", {"csrf": b.csrf()})
    code = "".join(re.search(r">([A-Z0-9]{4})-([A-Z0-9]{4})<", b.get("/prellenado")[2]).groups())
    # The same extension, pointed at this test app's port instead of the shipped port.
    copy = tmp_path / "extension"
    shutil.copytree(EXTENSION, copy)
    manifest = json.loads((copy / "manifest.json").read_text())
    manifest["host_permissions"] = [f"http://127.0.0.1:{running.app.port}/*", *extra_host_permissions]
    (copy / "manifest.json").write_text(json.dumps(manifest))
    server = _https_server(tmp_path)
    port = server.server_address[1]
    browser = Chrome(tmp_path / "profile", extra=(
        "--enable-unsafe-extension-debugging", "--ignore-certificate-errors",
        # The form tab ends up behind the popup tab. Under heavy CPU load, without these
        # options the form tab stopped answering and the test timed out; with all three
        # it passed. The cause (a low-priority backgrounded renderer) and which option
        # matters were not isolated.
        "--disable-renderer-backgrounding", "--disable-background-timer-throttling",
        "--disable-backgrounding-occluded-windows",
        "--host-resolver-rules=" + ",".join(f"MAP {host} 127.0.0.1:{port}" for host in hosts)))
    return key, code, copy, server, browser


def _pair(browser, extension, code):
    popup = browser.open(f"chrome-extension://{extension}/popup.html")
    popup.wait("!document.getElementById('pair').hidden")
    popup.eval(f"document.getElementById('code').value = '{code}';"
               "document.getElementById('pair-form').requestSubmit()")
    popup.wait("document.getElementById('pair').hidden", timeout=15)
    return popup


def test_end_to_end_pair_lookup_and_fill_through_the_real_extension(running, tmp_path, stub_credential_store):
    key, code, copy, server, browser = _paired_chrome(running, tmp_path, ["job-boards.greenhouse.io"])
    try:
        extension = browser.send("Extensions.loadUnpacked", {"path": str(copy)})["id"]
        form = browser.open(FORM_URL)
        popup = _pair(browser, extension, code)
        assert prefill.paired()["origin"] == f"chrome-extension://{extension}"
        # What popup.js does for the active tab; here the popup is itself a tab, so
        # ask every other tab and keep the one whose form answers.
        ask = ("(async (message) => { const me = await chrome.tabs.getCurrent();"
               " for (const tab of await chrome.tabs.query({})) { if (tab.id === me.id) continue;"
               " try { const answer = await chrome.tabs.sendMessage(tab.id, message); if (answer) return answer; }"
               " catch (error) {} } return {ok: false, error: 'no form answered'}; })")
        found = popup.eval(f"{ask}({{type: 'probe'}})", wait=True)
        assert found["ok"] and found["company"] == "Example Co" and found["upload"] == "Program-Regulated.pdf"
        result = popup.eval(f"{ask}({{type: 'fill'}})", wait=True)
        assert result["ok"] and result["upload"] == "CV_Ana_Ficticia.pdf", result
        assert result["filled"] >= 10 and result["left"] >= 8
        form.wait("window.uploads.length === 1")
        assert form.eval("window.reactState.email") == ANA["email"]
        assert form.eval("window.reactState.question_4 === undefined")  # salary stays blank
        assert form.eval("window.submitted + window.clicked") == 0
        assert form.eval("Boolean(document.getElementById('mi-busqueda-panel'))")
        assert len(prefill.receipts(app_core.find_row(key, running.targets))) == 1
    finally:
        browser.close()
        server.shutdown()
    assert stub_credential_store.calls() == [] and running.calls == []


def test_a_company_page_gets_the_script_only_when_llenar_is_pressed_on_it(running, tmp_path, stub_credential_store):
    page = "https://careers.exampleco.example/jobs/senior-pm"
    other = "https://careers.otherco.example/jobs/1"
    # The shipped extension gets its access to the pressed tab from activeTab, which a script cannot grant:
    # this copy lists the stand-in hosts instead, so executeScript can run exactly as it does after a press.
    key, code, copy, server, browser = _paired_chrome(
        running, tmp_path, ["careers.exampleco.example", "careers.otherco.example"],
        ("https://careers.exampleco.example/*", "https://careers.otherco.example/*"))
    try:
        extension = browser.send("Extensions.loadUnpacked", {"path": str(copy)})["id"]
        form = browser.open(page)
        untouched = browser.open(other)
        popup = _pair(browser, extension, code)
        tab_of = ("(async (url) => (await chrome.tabs.query({})).find((t) => (t.url || '').startsWith(url)).id)")
        listening = ("(async (id) => { try { return Boolean(await chrome.tabs.sendMessage(id, {type: 'probe'})); }"
                     " catch (error) { return false; } })")
        form_tab = popup.eval(f"{tab_of}({json.dumps(page)})", wait=True)
        other_tab = popup.eval(f"{tab_of}({json.dumps(other)})", wait=True)
        roles = popup.eval(f"chrome.runtime.sendMessage({{type: 'page-roles', tabId: {form_tab}}})", wait=True)
        assert roles["ok"] and roles["match"] is None and [r["key"] for r in roles["roles"]] == [key]
        assert popup.eval(f"{listening}({form_tab})", wait=True) is False  # looking up the roles injected nothing
        assert popup.eval(f"{listening}({other_tab})", wait=True) is False
        assert form.eval("Boolean(document.getElementById('mi-busqueda-panel'))") is False
        pressed = popup.eval(f"chrome.runtime.sendMessage({{type: 'page-fill', tabId: {form_tab}, role: {json.dumps(key)}}})",
                             wait=True)
        assert pressed["ok"], pressed
        result = popup.eval(f"chrome.tabs.sendMessage({form_tab}, {{type: 'fill'}})", wait=True)
        assert result["ok"] and result["upload"] == "CV_Ana_Ficticia.pdf", result
        form.wait("window.uploads.length === 1")
        assert form.eval("window.reactState.email") == ANA["email"]
        assert form.eval("window.reactState.question_4 === undefined")  # salary stays blank
        assert form.eval("window.submitted + window.clicked") == 0
        assert form.eval("Boolean(document.getElementById('mi-busqueda-panel'))")
        assert popup.eval(f"{listening}({other_tab})", wait=True) is False  # the tab nobody pressed stays untouched
        assert untouched.eval("Boolean(document.getElementById('mi-busqueda-panel'))") is False
        receipt, = prefill.receipts(app_core.find_row(key, running.targets))
        assert receipt["system"] == "pagina" and receipt["url"] == page
    finally:
        browser.close()
        server.shutdown()
    assert stub_credential_store.calls() == [] and running.calls == []


def _popup_on(popup, url):
    """Run the popup's own start() as if the tab at `url` were the active one (here the popup is itself a tab)."""
    popup.eval("(async (url) => { window.allTabs = window.allTabs || chrome.tabs.query.bind(chrome.tabs);"
               " const tab = (await window.allTabs({})).find((t) => (t.url || '').startsWith(url));"
               " chrome.tabs.query = async () => [tab]; await start(); })(" + json.dumps(url) + ")", wait=True)


def test_the_real_popup_offers_send_on_a_public_page_and_the_picker_on_a_known_form(running, tmp_path, stub_credential_store):
    page = "https://careers.fictional.example/jobs/program-lead"
    form_url = "https://job-boards.greenhouse.io/othercorp/jobs/9009009"
    key, code, copy, server, browser = _paired_chrome(
        running, tmp_path, ["careers.fictional.example", "job-boards.greenhouse.io"],
        # The shipped extension reads the pressed tab's address through activeTab; this copy lists the stand-in hosts instead.
        ("https://careers.fictional.example/*", "https://job-boards.greenhouse.io/*"))
    try:
        extension = browser.send("Extensions.loadUnpacked", {"path": str(copy)})["id"]
        browser.open(page)
        form = browser.open(form_url)
        form.wait("window.reactState !== undefined")
        popup = _pair(browser, extension, code)
        visible = lambda *ids: popup.eval("[" + ",".join(f"!document.getElementById('{i}').hidden" for i in ids) + "]")  # noqa: E731
        # A public page that is no role: «Mandar a Hunter» is offered; Hunter cannot read this stand-in, so the paste box opens.
        _popup_on(popup, page)
        assert visible("send-page", "linkedin", "easy", "result") == [True, False, False, False]
        popup.eval("document.getElementById('send-public').click()")
        popup.wait("!document.getElementById('linkedin').hidden")
        assert popup.eval("document.getElementById('send-kind').textContent") == "Vacante de esta página"
        assert popup.eval("document.getElementById('send-note').textContent") and visible("send-page") == [False]
        assert running.calls and all("linkedin" not in c for c in running.calls)
        # A known system's form that matches no role: the picker lists the prepared role and the fill uses that system.
        _popup_on(popup, form_url)
        assert visible("page", "send-page") == [True, True]
        assert "no coincide con ninguna vacante" in popup.eval("document.getElementById('page-hint').textContent")
        popup.eval(f"document.getElementById('page-role').value = {json.dumps(key)}; document.getElementById('fill-page').click()")
        form.wait("window.uploads.length === 1")
        assert form.eval("window.reactState.email") == ANA["email"] and form.eval("window.submitted + window.clicked") == 0
        receipt, = prefill.receipts(app_core.find_row(key, running.targets))
        assert receipt["system"] == "greenhouse" and receipt["url"] == form_url
        # Platform premise only (the copy panel's own press needs a LinkedIn tab, which no test opens; test_prefill_popup.py
        # covers that press): Chrome lets a popup write the clipboard on a gesture, so the manifest needs no clipboardWrite.
        assert json.loads((copy / "manifest.json").read_text())["permissions"] == ["storage", "activeTab", "scripting"]
        assert popup.eval("navigator.clipboard.writeText('Email: ana@example.com').then(() => 'written')", wait=True, gesture=True) == "written"
    finally:
        browser.close()
        server.shutdown()
    assert stub_credential_store.calls() == []


# ---------- Workday's own menus: the person asked Hunter to fill the forms of an employer's Workday site ----------
MENU_ANSWERS = [{"question": q, "answer": a, "scope": "all", "kind": "choice"} for q, a in (
    ("Country/Territory", "Mexico"), ("Phone Device Type", "Mobile"), ("State", "Nuevo Leon"),
    ("How Did You Hear About Us?", "LinkedIn"), ("Are you age 18 or over?", "Yes"))]


WORKDAY_HOST = "example.wd1.myworkdayjobs.com"  # the scripts read Workday's menus only on a Workday tenant's page


@pytest.fixture(scope="module")
def workday(tmp_path_factory):
    """A Chrome that resolves a Workday tenant's host to a local server of the fixtures, so the page reads as a tenant's own."""
    handler = type("Quiet", (http.server.SimpleHTTPRequestHandler,), {
        "log_message": lambda *a: None, "__init__": lambda self, *a, **k: http.server.SimpleHTTPRequestHandler.__init__(self, *a, directory=str(FIXTURES), **k)})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = Chrome(tmp_path_factory.mktemp("chrome-workday"), extra=("--host-resolver-rules=MAP *.myworkdayjobs.com 127.0.0.1",))
    yield browser, server.server_address[1]
    browser.close()
    server.shutdown()


def load_workday(workday, name="workday-menus", script=FORM_JS):
    browser, port = workday
    page = browser.open(f"http://{WORKDAY_HOST}:{port}/{name}.html")
    context = page.isolated()
    page.eval(script, context)
    return page, context


def workday_menus(workday, script=FORM_JS):
    page, context = load_workday(workday, script=script)
    found = page.eval("MiBusquedaForm.describe()", context)
    return page, context, found


def apply_plan(page, context, found, answers):
    decisions = prefill.plan(prefill.descriptors(found), {**ANA, "answers": answers}, "k", "workday")
    return decisions, page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, null)", context, wait=True)


def test_workday_menus_and_prompts_are_read_as_labelled_questions_and_the_robots_field_is_not(workday):
    page, context, found = workday_menus(workday)
    try:
        by_label = {f["label"]: f for f in found}
        assert [f["kind"] for f in found if f["label"].rstrip("*") in {q["question"] for q in MENU_ANSWERS}] == ["menu"] * 5
        assert by_label["Phone Device Type"]["options"] == []  # a Workday list exists only while open: nothing is offered from outside
        assert not [f for f in found if "robots" in f["label"].lower()]
        # The buttons' own names carry the answer («State Jalisco Required»): the question is the label beside or above them, so it is the
        # same question before and after it is answered, and no button borrows the label of the one next to it.
        page.eval("MiBusquedaForm.apply([{id: %s, action: 'fill', value: 'Mexico', label: 'Country/Territory'}], null)" % json.dumps(by_label["Country/Territory"]["id"]), context, wait=True)
        assert [f["label"] for f in page.eval("MiBusquedaForm.describe()", context)] == [f["label"] for f in found]
        assert prefill.descriptors([{"id": "f9", "kind": "text", "label": "This input is for robots only", "options": []}]) == []
    finally:
        page.close()


def test_workday_menus_take_only_the_exact_saved_option_and_press_nothing_else(workday):
    page, context, found = workday_menus(workday)
    try:
        decisions, results = apply_plan(page, context, found, MENU_ANSWERS)
        done = {r["label"]: r["done"] for r in results if r["action"] != "leave"}
        assert done == {"Country/Territory": True, "Phone Device Type": True, "State": True, "How Did You Hear About Us?": True,
                        "Are you age 18 or over?*": True, "First Name": True}
        shown = page.eval("Object.fromEntries([...document.querySelectorAll('button[aria-haspopup]')].map((b) => [b.id, b.textContent]))")
        assert shown == {"country": "Mexico", "device": "Mobile", "state": "Nuevo Leon", "age": "Yes", "month": "Select One"}  # the date button is untouched; "Mexicano Land" and "Nuevo Leon Norte" are other options
        assert page.eval("document.querySelector('#hear [data-automation-id=selectedItem]').textContent") == "LinkedIn"
        assert page.eval("document.getElementById('hear-search').value") == ""
        assert page.eval("document.getElementById('trap').value") == ""
        assert page.eval("document.querySelector('[role=listbox]') === null") is True  # no list left open
        clicks = [c for c in page.eval("window.clickLog") if c]
        assert sorted(clicks) == sorted(["Select One"] * 4 + ["Mexico", "Mobile", "Nuevo Leon", "Yes", "LinkedIn"])  # openers and options, never Save and Continue
        assert page.eval("window.submitted") == 0
        assert [d["label"] for d in decisions if d["action"] == "leave"] == ["Country Phone Code"]  # no saved answer: the person's
    finally:
        page.close()


def test_a_prompt_gets_only_the_exact_text_and_a_miss_is_taken_back_out_of_its_search_box(workday):
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        for wanted in ("Linked", "Job"):  # a part of an option is not the option
            results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(hear['id'])}, action: 'fill', value: {json.dumps(wanted)}, label: 'How Did You Hear About Us?'}}], null)",
                                context, wait=True)
            assert results[0]["done"] is False
            assert page.eval("document.getElementById('hear-search').value") == ""
            assert page.eval("document.querySelector('[data-automation-id=selectedItem]') === null") is True
        assert [c for c in page.eval("window.clickLog") if c] == []  # no option was pressed
    finally:
        page.close()


def test_a_workday_menu_never_replaces_an_answer_or_picks_between_twins_or_a_second_open_list(workday):
    page, context, found = workday_menus(workday)
    try:
        by_label = {f["label"]: f["id"] for f in found}
        def results(label, value):
            return page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(by_label[label])}, action: 'fill', value: {json.dumps(value)}, label: {json.dumps(label)}}}], null)",
                             context, wait=True)
        def one(label, value):
            return results(label, value)[0]["done"]
        page.eval("document.getElementById('device').textContent = 'Landline'")  # the person's own answer
        assert results("Phone Device Type", "Mobile") == []  # neither written nor listed as left undone
        assert page.eval("document.getElementById('device').textContent") == "Landline"
        page.eval("document.getElementById('country').textContent = 'Select a country'")  # an answer that merely starts like the placeholder
        assert results("Country/Territory", "Mexico") == [] and page.eval("document.getElementById('country').textContent") == "Select a country"
        page.eval("document.getElementById('state').dataset.options = 'Jalisco|Jalisco'")  # two options that read the same
        assert one("State", "Jalisco") is False
        # A list of another question is open before this menu is pressed and holds the wanted text; this menu's own list does not.
        page.eval("""document.getElementById('state').dataset.options = 'Zacatecas';
          const other = window.stray = document.createElement('ul'); other.setAttribute('role', 'listbox');
          const o = document.createElement('li'); o.setAttribute('role', 'option'); o.textContent = 'Jalisco'; other.append(o); document.body.append(other);
          o.addEventListener('click', () => { window.strayChosen = true; });""")
        page.eval("document.getElementById('state').addEventListener('click', () => document.body.append(window.stray))")  # the page's own draw removed it
        assert one("State", "Jalisco") is False and page.eval("window.strayChosen") is None
        # Two lists appear on the press: which one is this menu's is unknown, so none is chosen.
        page.eval("""document.getElementById('state').dataset.options = 'Jalisco';
          document.getElementById('state').addEventListener('click', () => {
            const twin = document.createElement('ul'); twin.setAttribute('role', 'listbox');
            const t = document.createElement('li'); t.setAttribute('role', 'option'); t.textContent = 'Jalisco'; twin.append(t); document.body.append(twin); });""")
        assert one("State", "Jalisco") is False
        assert "state" not in page.eval("window.reactState")
    finally:
        page.close()


def test_the_click_helper_opens_a_workday_menu_but_refuses_a_button_that_sends_or_moves(workday):
    page, context, found = workday_menus(workday)
    try:
        setup = ("const q = document.getElementById('country').parentElement; const make = (text, attrs = {}) => {"
                 "const b = document.createElement('button'); b.textContent = text; b.setAttribute('aria-haspopup', 'listbox');"
                 "for (const [k, v] of Object.entries(attrs)) b.setAttribute(k, v); q.append(b); return b; };")
        def press(expression):
            return page.eval(f"(() => {{ {setup} return {expression}; }})()", context)
        ask = "{kind: 'open', owner: q, label: 'Country/Territory'}"
        assert press(f"MiBusquedaForm.press(make('Select One', {{type: 'button'}}), {ask})") is True
        assert press(f"MiBusquedaForm.press(make('Select One'), {ask})") is False  # typeless: a submit button in a form
        assert press(f"MiBusquedaForm.press(make('Select One', {{type: 'submit'}}), {ask})") is False
        for text in ("Save and Continue", "Next", "Continue", "Review", "Add", "Submit", "Apply", "Siguiente"):
            assert press(f"MiBusquedaForm.press(make({json.dumps(text)}, {{type: 'button'}}), {ask})") is False, text
        assert press(f"MiBusquedaForm.press(document.getElementById('save-continue'), {ask})") is False  # not a listbox button
        assert press(f"MiBusquedaForm.press(document.getElementById('device'), {ask})") is False  # another question's menu
        assert press("MiBusquedaForm.press(document.getElementById('country'), {kind: 'open', owner: q, label: ''})") is False
    finally:
        page.close()


def test_the_windows_reading_fills_workday_menus_the_same_way(workday):
    page, context = load_workday(workday, script=WINDOW_JS)
    try:
        found = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        assert [(f["label"], f["kind"]) for f in found if f["kind"] == "menu"] == [
            ("How Did You Hear About Us?", "menu"), ("Country Phone Code", "menu"), ("Country/Territory", "menu"), ("Phone Device Type", "menu"), ("State", "menu"),
            ("Are you age 18 or over?*", "menu")]
        decisions = prefill.plan(prefill.descriptors(found), {**ANA, "answers": MENU_ANSWERS}, "k", "workday")
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, null, {{windowOnly: true, strict: true}})", context, wait=True)
        assert {r["label"]: r["done"] for r in results if r["action"] == "fill"}["State"] is True
        assert page.eval("document.getElementById('state').textContent") == "Nuevo Leon"
        assert page.eval("document.getElementById('trap').value") == ""
        assert page.eval("window.submitted") == 0 and "Save and Continue" not in page.eval("window.clickLog")
    finally:
        page.close()


def test_a_search_that_needs_enter_is_typed_into_and_taken_back_and_no_key_is_ever_sent(workday):
    # Intent: a prompt that lists options only after Enter stays the person's; Hunter types the exact text, sees no option, takes the
    # text back out, and never simulates a key press.
    page, context, found = workday_menus(workday)
    try:
        code = next(f for f in found if f["label"] == "Country Phone Code")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(code['id'])}, action: 'fill', value: 'Mexico (+52)', label: 'Country Phone Code'}}], null)", context, wait=True)
        assert results[0]["done"] is False
        assert page.eval("window.codeLog") == ["Mexico (+52)", ""]  # the box received the exact text, then was emptied
        assert page.eval("window.keyEvents") == 0
        assert page.eval("document.querySelector('#code [data-automation-id=selectedItem]') === null && document.querySelector('[role=listbox]') === null") is True
        assert page.eval("window.reactState.code === undefined") is True
    finally:
        page.close()


def test_a_prompt_answered_by_the_person_while_it_waits_is_left_alone(workday):
    # Intent: an option the person chooses in a search box while Hunter waits for its list is never replaced by another.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("""window.person = true;
          document.getElementById('hear-search').addEventListener('input', () => {
            if (window.person && document.getElementById('hear-search').value === 'LinkedIn') {
              window.person = false;
              document.getElementById('hear-search').dispatchEvent(new Event('input', {bubbles: true}));  // an untrusted echo is not a key of the person's
              const chip = document.createElement('span'); chip.setAttribute('data-automation-id', 'selectedItem'); chip.textContent = 'Referral';
              document.querySelector('#hear [data-automation-id=selected]').append(chip);  // the person chose another option meanwhile
            }
          }, true)""")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(hear['id'])}, action: 'fill', value: 'LinkedIn', label: 'How Did You Hear About Us?'}}], null)", context, wait=True)
        assert results[0]["done"] is False
        assert page.eval("[...document.querySelectorAll('#hear [data-automation-id=selectedItem]')].map((n) => n.textContent)") == ["Referral"]
        assert [c for c in page.eval("window.clickLog") if c] == []  # no option was pressed over their choice
    finally:
        page.close()


def test_a_list_drawn_away_from_its_question_is_never_chosen(workday):
    # Intent: «that question's own list»: a new list that is tied to nothing of this question is not its list, and no option is pressed.
    page, context, found = workday_menus(workday)
    try:
        state = next(f for f in found if f["label"] == "State")
        page.eval("""document.getElementById('state').dataset.options = 'Jalisco';
          document.getElementById('state').addEventListener('click', () => { document.querySelectorAll('ul[role=listbox]').forEach((n) => document.body.append(n)); });""")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(state['id'])}, action: 'fill', value: 'Jalisco', label: 'State'}}], null)", context, wait=True)
        assert results[0]["done"] is False and page.eval("'state' in window.reactState") is False
    finally:
        page.close()


def test_a_date_button_a_shared_group_name_and_a_page_outside_workday_read_as_nothing_wrong(workday, chrome):
    # Intent: Month, Day and Year buttons are dates, which are never filled; a group name shared by several menus is not their
    # question; and the same markup on a page that is not a Workday tenant's gives no menu at all.
    page, context, found = workday_menus(workday)
    try:
        assert "Month" not in [f["label"] for f in found] and "Address" not in [f["label"] for f in found]
        assert {f["label"] for f in found if f["name"] in {"countryDropdown", "phone-device-type", "addressSection_countryRegion"}} == {
            "Country/Territory", "Phone Device Type", "State"}
    finally:
        page.close()
    other = chrome.open((FIXTURES / "workday-menus.html").resolve().as_uri())
    try:
        other.eval(FORM_JS)
        assert [f["label"] for f in other.eval("MiBusquedaForm.describe()") if f["kind"] == "menu"] == []
    finally:
        other.close()


def test_a_step_of_only_menus_counts_as_a_form_and_an_answered_menu_is_not_left_pending(workday):
    # Intent: a Workday step made only of menus is a form the window watches; a menu the person already answered is no
    # result at all, so the panel never says it is theirs to do.
    page, context, found = workday_menus(workday)
    try:
        page.eval("document.querySelectorAll('input').forEach((n) => n.remove())", context)
        assert page.eval("MiBusquedaForm.hasForm()", context) is True
        page.eval("document.getElementById('state').textContent = 'Jalisco'")
        state = next(f for f in found if f["label"] == "State")
        assert page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(state['id'])}, action: 'fill', value: 'Nuevo Leon', label: 'State'}}], null)", context, wait=True) == []
    finally:
        page.close()


def test_a_robots_trap_is_dropped_in_every_kind_but_a_question_about_robots_is_kept(workday):
    # Intent: a trap field is never listed whatever it is drawn as; a real question that merely mentions robots stays.
    page, context, found = workday_menus(workday)
    try:
        page.eval("""const host = document.getElementById('application-form');
          host.insertAdjacentHTML('beforeend', `
            <label><input type="checkbox" name="trap_box"> If you're human, leave this box empty</label>
            <fieldset><legend>This field is for robots only</legend><label><input type="radio" name="trap_radio" value="a"> A</label>
              <label><input type="radio" name="trap_radio" value="b"> B</label></fieldset>
            <div role="group" aria-labelledby="trap-q"><div id="trap-q">This input is for robots only</div>
              <button type="button" id="trap-button" aria-haspopup="listbox" aria-label="Select One Required" data-options="Yes|No">Select One</button></div>
            <div class="field"><label for="real">Have you developed software for robots?</label><input id="real" type="text"></div>`)""", context)
        labels = [f["label"] for f in page.eval("MiBusquedaForm.describe()", context)]
        assert "Have you developed software for robots?" in labels
        assert not [x for x in labels if "robots only" in x.lower() or "human" in x.lower()]
        assert prefill.descriptors([{"id": "f9", "kind": "radio", "label": "This field is for robots only", "options": ["A", "B"]},
                                    {"id": "f8", "kind": "text", "label": "Have you developed software for robots?", "options": []}]) == [
            {"id": "f8", "kind": "text", "type": "", "name": "", "label": "Have you developed software for robots?", "options": []}]
    finally:
        page.close()


def test_a_date_part_is_manual_by_its_words_and_an_ordinary_menu_under_a_similar_id_is_not(workday):
    # Intent: «Dates ... stay the person's»; the words of a date are read whole, so «Month*» is a date and «candidate» is not.
    page, context, found = workday_menus(workday)
    try:
        page.eval("""document.querySelector('#month').parentElement.querySelector('label').textContent = 'Month*';
          document.getElementById('state').closest('.field').setAttribute('data-automation-id', 'candidateSection');
          document.getElementById('device').closest('.field').setAttribute('data-automation-id', 'dateSectionMonth');""", context)
        labels = [f["label"] for f in page.eval("MiBusquedaForm.describe()", context)]
        assert "State" in labels and "Phone Device Type" not in labels and not [x for x in labels if x.startswith("Month")]
    finally:
        page.close()


def test_a_menu_the_page_reuses_for_another_question_while_it_opens_is_not_chosen(workday):
    # Intent: the option is pressed only while the button still asks the question that was decided.
    page, context, found = workday_menus(workday)
    try:
        country = next(f for f in found if f["label"] == "Country/Territory")
        page.eval("document.getElementById('country').addEventListener('click', () => { document.querySelector('label.label').textContent = 'Citizenship'; })")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(country['id'])}, action: 'fill', value: 'Mexico', label: 'Country/Territory'}}], null)", context, wait=True)
        assert results[0]["done"] is False and page.eval("document.getElementById('country').textContent") == "Select One"
    finally:
        page.close()


def test_a_step_with_one_search_box_and_no_menu_is_a_form_and_is_told_from_the_next_by_its_question(workday):
    # Intent: a Workday step made of a single prompt is a form the window watches, and two prompts are two questions.
    page, context, found = workday_menus(workday)
    try:
        page.eval("document.querySelectorAll('button[aria-haspopup]').forEach((n) => n.remove()); document.querySelectorAll('input:not([data-automation-id=searchBox])').forEach((n) => n.remove()); document.getElementById('code').remove()", context)
        assert page.eval("MiBusquedaForm.hasForm()", context) is True
        page.eval("window.steps = 0; MiBusquedaForm.watchSteps(() => { window.steps += 1; })", context)
        page.eval("document.querySelector('label[for=hear-search]').textContent = 'Which school?'", context)
        assert page.eval("new Promise((done) => setTimeout(() => done(window.steps), 1500))", context, wait=True) == 1
    finally:
        page.close()


def test_a_list_opened_by_the_neighbour_under_a_shared_parent_is_not_this_questions_list(workday):
    # Intent: «that question's own list»: two questions in one container have no container of their own, so only an explicit tie counts.
    page, context, found = workday_menus(workday)
    try:
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div id="pair">
            <label for="alpha">Alpha question</label><button type="button" id="alpha" aria-haspopup="listbox">Select One</button>
            <label for="beta">Beta question</label><button type="button" id="beta" aria-haspopup="listbox">Select One</button></div>`);
          document.getElementById('beta').addEventListener('click', () => {
            const list = document.createElement('ul'); list.setAttribute('role', 'listbox');
            const o = document.createElement('li'); o.setAttribute('role', 'option'); o.textContent = 'Yes'; list.append(o);
                        document.getElementById('pair').append(list); });
          document.getElementById('alpha').addEventListener('click', () => { setTimeout(() => document.getElementById('beta').click(), 30); });  // the page opens the neighbour's list""", context)
        alpha = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["label"] == "Alpha question")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(alpha['id'])}, action: 'fill', value: 'Yes', label: 'Alpha question'}}], null)", context, wait=True)
        assert results[0]["done"] is False
        assert "Yes" not in page.eval("window.clickLog")  # the neighbour's option was never pressed
    finally:
        page.close()


def test_two_options_that_the_approved_equality_reads_as_one_are_never_chosen(workday):
    # Intent: option equality is the one of the standing answers (Straße is Strasse), so two such options are twins and none is chosen.
    page, context, found = workday_menus(workday)
    try:
        page.eval("document.getElementById('state').dataset.options = 'Straße|Strasse'")
        state = next(f for f in found if f["label"] == "State")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(state['id'])}, action: 'fill', value: 'Strasse', label: 'State'}}], null)", context, wait=True)
        assert results[0]["done"] is False and page.eval("'state' in window.reactState") is False
    finally:
        page.close()


def test_a_search_box_that_is_no_question_does_not_make_a_step_a_form(workday):
    # Intent: a vacancy search box outside any multiselect container is not a Workday question, so it starts no fill.
    page, context, found = workday_menus(workday)
    try:
        page.eval("document.body.innerHTML = '<input data-automation-id=\"searchBox\" type=\"text\" aria-label=\"Search jobs\">'", context)
        assert page.eval("MiBusquedaForm.hasForm()", context) is False
    finally:
        page.close()


def test_a_person_who_types_in_the_search_box_while_hunter_waits_keeps_the_box_and_the_focus(workday):
    # Intent: keys of the person's own (real browser input, not a script) end Hunter's attempt: nothing is chosen, their text is not
    # cleared and the box keeps the focus they are typing in.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("window.slow = true")
        page.eval(f"window.job = MiBusquedaForm.apply([{{id: {json.dumps(hear['id'])}, action: 'fill', value: 'LinkedIn', label: 'How Did You Hear About Us?'}}], null)", context)
        page.wait("document.getElementById('hear-search').value === 'LinkedIn'")
        page.eval("document.getElementById('hear-search').select()")
        page.chrome.send("Input.insertText", {"text": "LinkedIn"}, page.session)  # the person types the very same text over it
        results = page.eval("window.job", context, wait=True)
        assert results[0]["done"] is False
        assert page.eval("document.getElementById('hear-search').value") == "LinkedIn"
        assert page.eval("document.activeElement.id") == "hear-search"
        assert page.eval("document.querySelector('[data-automation-id=selectedItem]') === null") is True
    finally:
        page.close()


def test_a_list_that_closes_when_the_search_box_loses_focus_is_still_open_when_hunter_chooses(workday):
    # Intent: Hunter never makes the box lose focus while it searches, so a list that closes on blur is still there to choose from.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("window.closeOnBlur = true")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(hear['id'])}, action: 'fill', value: 'LinkedIn', label: 'How Did You Hear About Us?'}}], null)", context, wait=True)
        assert results[0]["done"] is True
    finally:
        page.close()


def fill_one(page, context, entry, value, label):
    return page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(entry['id'])}, action: 'fill', value: {json.dumps(value)}, label: {json.dumps(label)}}}], null)", context, wait=True)


def test_a_search_box_the_page_turns_into_a_plain_text_field_is_never_written(workday):
    # Intent: «answer only the same question»: a decision made for a Workday prompt never reaches the control once the page reuses it as text.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("document.getElementById('hear-search').removeAttribute('data-automation-id')")
        assert fill_one(page, context, hear, "LinkedIn", "How Did You Hear About Us?")[0]["done"] is False
        assert page.eval("document.getElementById('hear-search').value") == ""
    finally:
        page.close()


def test_a_search_box_the_page_reuses_when_it_gets_focus_or_while_waiting_is_neither_written_nor_cleared(workday):
    # Intent: the question is asked again right before each write, the taking-back included, so a reused box never gets or loses text from Hunter.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("document.getElementById('hear-search').addEventListener('focus', () => { document.querySelector('label[for=hear-search]').textContent = 'Citizenship'; })")
        assert fill_one(page, context, hear, "LinkedIn", "How Did You Hear About Us?")[0]["done"] is False
        assert page.eval("document.getElementById('hear-search').value") == ""
    finally:
        page.close()
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("window.slow = true; document.getElementById('hear-search').addEventListener('input', () => { document.querySelector('label[for=hear-search]').textContent = 'Citizenship'; })")
        assert fill_one(page, context, hear, "LinkedIn", "How Did You Hear About Us?")[0]["done"] is False
        assert page.eval("document.getElementById('hear-search').value") == "LinkedIn"  # no longer Hunter's to take back
    finally:
        page.close()


def test_a_list_already_open_for_the_neighbour_is_not_taken_for_the_one_this_menu_names(workday):
    # Intent: «that question's own list»: two menus naming one listbox by aria-controls do not make the list this one's when the neighbour opened it.
    page, context, found = workday_menus(workday)
    try:
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div id="pair">
            <label for="alpha">Alpha question</label><button type="button" id="alpha" aria-haspopup="listbox" aria-controls="shared">Select One</button>
            <label for="beta">Beta question</label><button type="button" id="beta" aria-haspopup="listbox" aria-controls="shared">Select One</button></div>`);
          document.getElementById('beta').addEventListener('click', () => {
            if (document.getElementById('shared')) return;
            const list = document.createElement('ul'); list.id = 'shared'; list.setAttribute('role', 'listbox');
            const o = document.createElement('li'); o.setAttribute('role', 'option'); o.textContent = 'Yes'; list.append(o);
            o.addEventListener('click', () => { window.reactState.shared = 'Yes'; }); document.getElementById('pair').append(list); });""", context)
        page.eval("document.getElementById('beta').click()")  # the neighbour opens the list before Hunter acts
        alpha = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["label"] == "Alpha question")
        assert fill_one(page, context, alpha, "Yes", "Alpha question")[0]["done"] is False
        assert "shared" not in page.eval("window.reactState") and "Yes" not in page.eval("window.clickLog")
    finally:
        page.close()


@pytest.mark.parametrize("options, value, chosen", [("Straẞe|Other", "Strasse", True), ("Diyarbakır|Other", "Diyarbakir", False), ("Straße|Straẞe", "Strasse", False)])
def test_options_are_equal_exactly_as_the_standing_answers_judge_them(workday, options, value, chosen):
    # Intent: «exact normalized equality, as respuestas_fijas does»: ẞ is ss, dotless ı is not i, and two options that read as one are twins.
    page, context, found = workday_menus(workday)
    try:
        page.eval(f"document.getElementById('state').dataset.options = {json.dumps(options)}")
        state = next(f for f in found if f["label"] == "State")
        assert fill_one(page, context, state, value, "State")[0]["done"] is chosen
    finally:
        page.close()


def test_a_menu_or_prompt_the_person_already_answered_is_not_described_at_all(workday):
    # Intent: an answered menu is the person's: it is no question left to them, so it never reaches the plan or «Preguntas que te tocan».
    page, context, _ = workday_menus(workday)
    try:
        page.eval("""document.getElementById('state').textContent = 'Jalisco';
          const chip = document.createElement('span'); chip.setAttribute('data-automation-id', 'selectedItem'); chip.textContent = 'Referral';
          document.querySelector('#hear [data-automation-id=selected]').append(chip);""")
        labels = [f["label"] for f in page.eval("MiBusquedaForm.describe()", context)]
        assert "State" not in labels and not [x for x in labels if x.startswith("How Did")] and "Phone Device Type" in labels
    finally:
        page.close()


def test_a_search_box_inside_a_date_section_is_manual_like_the_date_buttons(workday):
    # Intent: «Dates ... stay the person's»: a prompt in a date section is neither listed nor typed into, even from a decision made earlier.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("document.getElementById('hear').closest('.field').setAttribute('data-automation-id', 'dateSectionMonth')")
        assert fill_one(page, context, hear, "LinkedIn", "How Did You Hear About Us?")[0]["done"] is False  # a decision made before the page said it was a date
        assert page.eval("document.getElementById('hear-search').value") == "" and page.eval("window.reactState.hear") is None
        assert not [f for f in page.eval("MiBusquedaForm.describe()", context) if f["label"].startswith("How Did")]
    finally:
        page.close()
