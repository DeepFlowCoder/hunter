"""Mis respuestas fijas and «Comprobar ahora» on a Workday application step that has no form, run by the shipped scripts in headless
Chrome against the real door (the macOS window's native handler is a stand-in, as in support_respuestas_ventana).

Intent: a step after sign-in is the role's own only by the address the door named for it, in the top frame and with no password
field: there a rule chooses the one option of a Workday list whose whole text says the saved answer, and «Comprobar ahora» reads the
step itself, never handing out a button. Hunter presses no step button and sends nothing. The tenant's host resolves to a local
server of the fixtures, which serves the step at the posting's own path; nothing reaches the internet.
"""
import http.server
import json
import sqlite3
import threading

import pytest

from tests.chrome_pipe import FIXTURES, Chrome, needs_chrome
from tests.support_comprobar import nodes, press, shown_sentence
from tests.support_formulario_ui import credential, win
from tests.support_respuestas_ventana import BASE, BRIDGE_JS, FORM_JS, LOADS, OPEN_PANEL, left_rows, rows
from tooling import respuestas_fijas

pytestmark = needs_chrome

HOST = "example.wd1.myworkdayjobs.com"
POSTING_PATH = "/en-US/Careers/job/Mexico-City/Engineer_JR0001"
STEP_PATH = POSTING_PATH + "/apply/applyManually"
POSTING, STEP = f"https://{HOST}{POSTING_PATH}", f"https://{HOST}{STEP_PATH}"
STUB = """globalThis.webkit = {messageHandlers: {hunter: {postMessage: (m) => new Promise((resolve) => {
  if (m.type === "attach") return resolve({handed: false});
  if (m.type !== "fill") return resolve({quiet: true});  // the sending questions are not the fill this test answers
  (window.asked = window.asked || []).push({fields: m.fields, resolve}); })}}};"""
REVIEW = """document.getElementById('step').innerHTML = '<h2>Review</h2><p>Gender: I don\\'t wish to answer</p>'
  + '<button type="button" id="back">Back</button><button type="button" id="submit">Submit</button>'"""


@pytest.fixture(scope="module")
def tenant(tmp_path_factory):
    """A Chrome whose Workday tenant host is a local server: the step page at the posting's own /apply/applyManually path."""
    class Step(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, path):
            name = "harness.js" if path.endswith("/harness.js") else "workday-paso.html"
            return str(FIXTURES / name)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Step)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = Chrome(tmp_path_factory.mktemp("chrome-paso"), extra=(f"--host-resolver-rules=MAP {HOST} 127.0.0.1",))
    yield browser, server.server_address[1]
    browser.close()
    server.shutdown()


def open_step(tenant, running, role, saved=None, at_answer="", named=True, main=True, quiet=False):
    """Saves the rules, opens the step and answers the bridge's fill through the real door, which is asked for the https step.
    The page is served over a local port, so the answer's page becomes the tab's own address once the path is checked to be the
    one the door named; with `named` False it stays the https address, which this tab is not."""
    b = running.browser
    assert b.post(BASE, {"csrf": b.csrf(), **(saved or {"demo_gender": "prefer_not"})})[0] == 303
    sqlite3.connect(running.db).execute("UPDATE opportunities SET url=? WHERE key=?", (POSTING, role)).connection.commit()
    browser, port = tenant
    page = browser.open(f"http://{HOST}:{port}{STEP_PATH}")
    context = page.isolated()
    page.eval(OPEN_PANEL, context)
    page.eval(FORM_JS, context)
    page.eval(STUB, context)
    page.eval(BRIDGE_JS, context)
    page.wait("window.asked && window.asked.length", context=context)
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    status, answer = win(running.app, "/llenar/ventana/llenar", {"key": role, "load": f"paso{next(LOADS)}", "url": STEP, "main": main,
                                                                 "fields": page.eval("window.asked[0].fields", context)}, cred=credential(running))
    assert status == 200
    if main:
        assert answer["vacancy"] == {"page": STEP}
        if named:
            answer["vacancy"]["page"] = page.eval("location.origin + location.pathname")
            assert answer["vacancy"]["page"].endswith(STEP_PATH)
    page.eval(f"{at_answer}; window.asked[0].resolve({json.dumps({'ok': True, **answer})})", context)
    if not quiet:  # a sign-in signal that shows while the answer is awaited ends the turn with no panel at all
        page.wait("window.panels && window.panels.length", context=context)
    page.eval("new Promise((done) => setTimeout(done, 1700))", wait=True)  # the fill holds the page 1.5 s, and «Comprobar» waits it out
    return page, context, answer


def shown(page, id_):
    return page.eval(f"document.getElementById({json.dumps(id_)}).textContent")


def clicks(page):
    return [c for c in page.eval("window.clickLog") if c]


def test_a_rule_chooses_the_one_workday_option_that_says_the_saved_answer_and_presses_nothing_else(tenant, running, role):
    page, context, answer = open_step(tenant, running, role)
    try:
        gender = next(d for d in answer["fields"] if d["label"] == "Gender")
        assert (gender["origin"], gender["choices"]) == ("regla", list(respuestas_fijas.DECLINE))
        assert shown(page, "gender") == "I don't wish to answer"  # the one option among Male, Female and that one
        assert page.eval("document.getElementById('gender').getAttribute('data-mi-busqueda-regla')") == "verde"
        assert rows(page, context) == ["Gender"] and "Country" in left_rows(page, context)
        assert (shown(page, "country"), shown(page, "language")) == ("Select One", "English")
        assert clicks(page) == ["Select One", "I don't wish to answer"]  # its list's opener and option: never Back or Save and Continue
    finally:
        page.close()


@pytest.mark.parametrize("at_answer, named, why", [
    ("", False, "an address the door did not name for this tab"),
    ("const f = document.createElement('form'); const q = document.getElementById('gender').parentElement; q.before(f); f.append(q)", True,
     "a native form around the question"),
    ("document.getElementById('gender').dataset.options = 'Male|Prefer not to say|I don\\'t wish to answer'", True, "two options that say it"),
])
def test_without_every_sign_of_the_step_the_rule_writes_nothing(tenant, running, role, at_answer, named, why):
    page, context, _ = open_step(tenant, running, role, at_answer=at_answer, named=named)
    try:
        assert shown(page, "gender") == "Select One", why
        assert rows(page, context) == [] and "Gender" in left_rows(page, context), why
        assert "I don't wish to answer" not in clicks(page) and "Save and Continue" not in clicks(page), why
    finally:
        page.close()


def test_a_password_field_that_shows_while_the_answer_is_awaited_writes_nothing_and_draws_no_panel(tenant, running, role):
    page, context, _ = open_step(tenant, running, role, quiet=True,
                                 at_answer="document.getElementById('step').insertAdjacentHTML('beforeend', '<input type=password id=pw>')")
    try:
        assert shown(page, "gender") == "Select One"
        assert page.eval("window.panels.length", context) == 0
        assert "I don't wish to answer" not in clicks(page) and "Save and Continue" not in clicks(page)
    finally:
        page.close()


def node_id(page, attribute, value):
    for node in nodes(page):
        attrs = node.get("attributes", [])
        if dict(zip(attrs[::2], attrs[1::2])).get(attribute) == value:
            return node["backendNodeId"]
    raise AssertionError(f"no node with {attribute}={value}")


def option_id(page, text):
    for node in nodes(page):
        if node.get("nodeName") == "LI" and "".join(c.get("nodeValue", "") for c in node.get("children", [])) == text:
            return node["backendNodeId"]
    raise AssertionError(f"no option {text}")


def test_an_answer_the_person_or_the_page_changes_leaves_the_rule_and_its_mark(tenant, running, role):
    page, context, _ = open_step(tenant, running, role)
    try:
        assert rows(page, context) == ["Gender"]
        press(page, node_id(page, "id", "gender"))  # the person opens the list with their own click and picks another option
        page.wait("document.querySelector('[role=listbox]')")
        press(page, option_id(page, "Female"))
        page.wait("document.getElementById('gender').textContent === 'Female'")
        page.wait("!document.getElementById('gender').hasAttribute('data-mi-busqueda-regla')")
        assert rows(page, context) == []
        notes = page.eval("[...window.panels.at(-1).querySelectorAll('li')].map((li) => li.textContent)", context)
        assert "Gender · Lo cambiaste tú: ya no es tu regla." in notes
    finally:
        page.close()
    page, context, _ = open_step(tenant, running, role)
    try:
        page.eval("document.getElementById('gender').textContent = 'Male'")  # the page rewrites the answer by script
        page.wait("!document.getElementById('gender').hasAttribute('data-mi-busqueda-regla')")
        notes = page.eval("[...window.panels.at(-1).querySelectorAll('li')].map((li) => li.textContent)", context)
        assert "Gender · La página cambió esta respuesta: revísala tú." in notes
    finally:
        page.close()


def test_comprobar_reads_the_step_by_its_labels_and_never_hands_out_a_button(tenant, running, role):
    page, context, _ = open_step(tenant, running, role)
    try:
        page.eval("document.getElementById('gender').setAttribute('aria-invalid', 'true')")
        sentence = shown_sentence(page)
        assert sentence == ("Última comprobación: Es un paso intermedio y falta: Country; revisa: Gender. Pulsa Siguiente tú cuando esté "
                            "listo. Si cambias algo, vuelve a comprobar.")  # the list's name holds its answer: only its question is read
        page.eval(REVIEW)
        assert shown_sentence(page) == ("Última comprobación: Lista para tu clic: todo lo obligatorio está contestado y veo un solo botón "
                                        "que envía. Pulsa Enviar tú. Si cambias algo, vuelve a comprobar.")
        assert page.eval("MiBusquedaForm.finalButton()", context) is None  # sending stays with a form Hunter identified
        assert page.eval("MiBusquedaForm.inspect()", context)["reason"] == "forms"  # and so does the reading the send permit gets
        page.eval("document.getElementById('step').insertAdjacentHTML('beforeend', '<input type=password id=pw>')")
        assert shown_sentence(page) == "Última comprobación: Necesito tu ayuda. Hay una contraseña: ponla tú. Si cambias algo, vuelve a comprobar."
        assert "Submit" not in clicks(page) and "Save and Continue" not in clicks(page)
    finally:
        page.close()


@pytest.mark.parametrize("named, main", [(False, True), (True, False)])
def test_comprobar_reads_nothing_of_a_step_the_door_did_not_name_for_this_tab(tenant, running, role, named, main):
    page, context, answer = open_step(tenant, running, role, named=named, main=main)
    try:
        assert ("vacancy" in answer) is main
        assert shown_sentence(page) == ("Última comprobación: Necesito tu ayuda. No distingo cuál es el formulario de la solicitud: "
                                        "revísala tú. Si cambias algo, vuelve a comprobar.")
    finally:
        page.close()
