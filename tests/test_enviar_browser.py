"""`tooling/enviar_ventana.js` in real headless Chrome, over synthetic forms.

Intent (the approved plan for sending with permission): the one function that presses a final button presses it only when form.js's own reading
says the form is ready, only once per page whatever calls it again, and reports how the attempt ended; a form that is not
ready, or that shows two send buttons or a captcha, is left for the person with nothing pressed and nothing sent.
"""
import http.server
import json
import threading
import time

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome

pytestmark = needs_chrome
FORM_JS = (EXTENSION / "form.js").read_text(encoding="utf-8")
SEND_JS = (EXTENSION.parent / "tooling" / "enviar_ventana.js").read_text(encoding="utf-8")
DESTINATIONS = ["file:///jobs/1234567/applications"]
TRACK = "track: true, vacancy: " + json.dumps({"destinations": DESTINATIONS})
CV = {"resume": {"name": "CV.pdf", "data": "JVBERi0xLjQK"}}
# The window's message handler, replaced by a recorder: what the page reports to Hunter is what it posts here.
NATIVE = """globalThis.posted = [];
globalThis.onClic = null;
globalThis.clicAnswer = {ok: true, reason: ''};
globalThis.webkit = {messageHandlers: {hunter: {postMessage: async (m) => {
  posted.push(m);
  if (m.type === 'clic') { if (onClic) onClic(); return clicAnswer; }
  if (m.type === 'resultado') return {ok: true, outcome: m.outcome === 'sin_clic' ? 'cancelada' : m.outcome};
}}}};"""
# A page that answers a send the way a confirmation page does.
CONFIRMS = "document.querySelector('form').addEventListener('submit', () => document.body.append('Thank you for applying'));"


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def outcomes(page, context):
    return [m for m in page.eval("posted", context) if m["type"] == "resultado"]


def filled(chrome, fixture="comprobar-base.html", answer=True, confirms=True):
    """The page after Hunter's fill: the CV attached (which identifies the application), the person's own typing in the
    required fields, the 1.5 s the fill blocks a send over, and the sending script loaded as the window loads it."""
    page = chrome.open((FIXTURES / fixture).as_uri() + "?job=1234567")
    context = page.isolated()
    page.eval(FORM_JS, context)
    got = page.eval("MiBusquedaForm.describe().filter(f => f.type === 'file').map(f => f.id)[0]", context)
    action = {"id": got, "action": "file", "which": "resume"}
    page.eval(f"MiBusquedaForm.apply([{json.dumps(action)}], {json.dumps(CV)}, {{{TRACK}}})", context, wait=True)
    if answer:  # Hunter's own fill of the two answers, so the form shows only what the fill decided
        fills = [{"id": found, "action": "fill", "value": v} for n, v in (("name", "Ana"), ("email", "ana@example.com"))
                 if (found := page.eval(f"(MiBusquedaForm.describe().find(f => f.name === '{n}') || {{}}).id", context))]
        page.eval(f"MiBusquedaForm.apply({json.dumps(fills)}, {{}}, {{{TRACK}}})", context, wait=True)
    if confirms:
        page.eval(CONFIRMS)
    page.eval("new Promise((done) => setTimeout(done, 1700))", context, wait=True)
    page.eval(NATIVE, context)
    page.eval(SEND_JS, context)
    return page, context


def test_a_form_that_reads_ready_gets_exactly_one_press_and_a_thank_you_on_the_same_page_proves_nothing(chrome):
    """Intent: «Mostrar Resultado desconocido si falta la prueba»: nothing ties a page's own thank-you to this press."""
    page, context = filled(chrome)
    try:
        page.eval("HunterEnviar.press('attempt-1')", context, wait=True)
        assert page.eval("window.submitted") == 1
        assert outcomes(page, context) == [{"type": "resultado", "attempt": "attempt-1", "outcome": "desconocida"}]
    finally:
        page.close()


def test_a_second_call_or_a_second_load_of_the_script_presses_nothing_more(chrome):
    page, context = filled(chrome)
    try:
        page.eval("HunterEnviar.press('attempt-1')", context, wait=True)
        page.eval("HunterEnviar.press('attempt-2')", context, wait=True)
        page.eval(SEND_JS, context)  # the window runs the text again on a later ask
        page.eval("HunterEnviar.press('attempt-3')", context, wait=True)
        assert page.eval("window.submitted") == 1 and page.eval("window.clicked") == 1
        assert [m["attempt"] for m in outcomes(page, context)] == ["attempt-1"]  # one last word asked, one outcome
    finally:
        page.close()


@pytest.mark.parametrize("fixture, answer", [
    ("comprobar-base.html", False),       # a required field is still empty
    ("comprobar-dos-envios.html", True),  # two buttons could send: which one is final is not for code to guess
    ("comprobar-captcha.html", True),     # a captcha is the person's
    ("comprobar-contrasena.html", True),  # so is a password
])
def test_a_form_that_does_not_read_ready_is_left_unpressed_and_the_attempt_ends_rejected(chrome, fixture, answer):
    page, context = filled(chrome, fixture, answer)
    try:
        page.eval("HunterEnviar.press('attempt-1')", context, wait=True)
        assert page.eval("window.submitted") == 0 and page.eval("window.clicked") == 0
        assert outcomes(page, context) == [{"type": "resultado", "attempt": "attempt-1", "outcome": "cancelada"}]
    finally:
        page.close()


def test_a_page_that_stays_and_empties_a_field_after_the_press_is_still_unknown_not_rejected(chrome):
    page, context = filled(chrome, confirms=False)
    try:
        page.eval("document.querySelector('form').addEventListener('submit', () => { document.querySelector('input[name=name]').value = ''; });")
        page.eval("HunterEnviar.press('attempt-1')", context, wait=True)
        assert page.eval("window.submitted") == 1  # it was pressed: not a cancellation, and an emptied field is not a refusal by the company
        assert outcomes(page, context) == [{"type": "resultado", "attempt": "attempt-1", "outcome": "desconocida"}]
    finally:
        page.close()


def test_the_press_stops_when_hunter_refuses_the_last_word_and_asks_it_with_the_form_as_it_is(chrome):
    page, context = filled(chrome)
    try:
        page.eval("clicAnswer = {ok: false, refused: true, reason: 'El envío se canceló antes del clic.'}", context)
        page.eval("globalThis.HunterPuente = Object.freeze({touched: () => false, result: (t) => { window.shown = t; },"
                  " snapshot: () => MiBusquedaForm.snapshot().map(({label, name, type, value}) => ({label, name, type, value}))})", context)
        page.eval("HunterEnviar.press('attempt-1')", context, wait=True)
        assert page.eval("window.clicked") == 0 and page.eval("window.submitted") == 0
        assert page.eval("window.shown", context) == "Hunter no envió: El envío se canceló antes del clic. Queda lista para tu clic."  # the reason on record, not «desconocida»
        asked, = [m for m in page.eval("posted", context) if m["type"] == "clic"]
        assert asked["attempt"] == "attempt-1" and {"label": "Email", "name": "email", "type": "email", "value": "ana@example.com"} in asked["sent"]
        assert outcomes(page, context) == [{"type": "resultado", "attempt": "attempt-1", "outcome": "cancelada"}]
    finally:
        page.close()


@pytest.mark.parametrize("reply", ["{ok: false}", "{ok: false, reason: 'Hunter no respondió.'}"])
def test_only_a_proven_refusal_of_the_last_word_can_cancel_an_attempt(chrome, reply):
    """Intent: only a stated refusal proves nothing was authorised; a quiet answer may have armed the press."""
    page, context = filled(chrome)
    try:
        page.eval("globalThis.HunterPuente = Object.freeze({touched: () => false, snapshot: () => [], result: (t) => { window.shown = t; }})", context)
        page.eval(f"clicAnswer = {reply}", context)
        page.eval("HunterEnviar.press('attempt-1')", context, wait=True)
        assert page.eval("window.clicked") == 0
        assert outcomes(page, context) == [{"type": "resultado", "attempt": "attempt-1", "outcome": "desconocida"}]
        assert page.eval("window.shown", context).startswith("No pude saber si el envío llegó")
    finally:
        page.close()


def test_a_page_the_person_touched_or_that_changed_while_the_last_word_was_pending_is_not_pressed(chrome):
    page, context = filled(chrome)
    try:
        page.eval("onClic = () => { document.querySelector('input[name=email]').value = 'other@example.com'; }", context)
        page.eval("HunterEnviar.press('attempt-1')", context, wait=True)
        assert page.eval("window.clicked") == 0 and page.eval("window.submitted") == 0
        assert outcomes(page, context) == [{"type": "resultado", "attempt": "attempt-1", "outcome": "sin_clic"}]
    finally:
        page.close()
    page, context = filled(chrome)
    try:
        page.eval("globalThis.HunterPuente = Object.freeze({touched: () => true, snapshot: () => [], result: () => null})", context)
        page.eval("HunterEnviar.press('attempt-2')", context, wait=True)
        assert page.eval("window.clicked") == 0 and page.eval("posted", context) == [{"type": "resultado", "attempt": "attempt-2", "outcome": "cancelada"}]
    finally:
        page.close()


def test_a_consent_question_that_appears_while_the_last_word_is_pending_is_not_pressed(chrome):
    """Intent: «verificables»: the questions the server judged are the ones on screen at the click; an unticked optional consent is a new one."""
    page, context = filled(chrome)
    try:
        page.eval("onClic = () => { const l = document.createElement('label'); l.append('I consent to the processing of my data '); "
                  "const c = document.createElement('input'); c.type = 'checkbox'; c.name = 'consent'; l.append(c); document.querySelector('form').append(l); }", context)
        page.eval("HunterEnviar.press('attempt-1')", context, wait=True)
        assert page.eval("window.clicked") == 0 and page.eval("window.submitted") == 0
        assert outcomes(page, context) == [{"type": "resultado", "attempt": "attempt-1", "outcome": "sin_clic"}]
    finally:
        page.close()


def test_a_confirmation_the_page_already_showed_before_the_click_is_not_the_answer_to_it(chrome):
    page, context = filled(chrome, confirms=False)
    try:
        page.eval("document.body.append('Thank you for applying')")
        page.eval("HunterEnviar.press('attempt-1')", context, wait=True)
        assert page.eval("window.submitted") == 1
        assert outcomes(page, context) == [{"type": "resultado", "attempt": "attempt-1", "outcome": "desconocida"}]
    finally:
        page.close()


class Company(http.server.BaseHTTPRequestHandler):
    """The employer's side, on loopback: the application form, a receiver that keeps every POST and a confirmation page."""
    posts = []
    types = []
    logs = []
    FORM = b"""<!doctype html><html><body><form method=post enctype=multipart/form-data action=/jobs/1234567/applications>
    <input type=file name="candidate[resume]"><label>Full name <input type=text name=name required></label>
    <label>Email <input type=email name=email required></label><button type=submit>Submit application</button></form></body></html>"""

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(self.FORM)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/log":  # what the window's bridge told Hunter, kept outside the page that navigates away
            Company.logs.append(json.loads(body))
            self.send_response(204)
            self.end_headers()
            return
        Company.posts.append(body)
        Company.types.append(self.headers.get("Content-Type"))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"<html><body>Thank you for applying</body></html>")

    def log_message(self, *args):
        pass


def test_one_press_sends_exactly_one_post_with_the_form_that_was_written_down_to_a_local_receiver(chrome):
    Company.posts = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Company)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/apply"
        page = chrome.open(url)
        context = page.isolated()
        try:
            page.eval(FORM_JS, context)
            file_id = page.eval("MiBusquedaForm.describe().filter(f => f.type === 'file').map(f => f.id)[0]", context)
            destinations = json.dumps({"destinations": [f"http://127.0.0.1:{server.server_port}/jobs/1234567/applications"]})
            action = json.dumps({"id": file_id, "action": "file", "which": "resume"})
            page.eval(f"MiBusquedaForm.apply([{action}], {json.dumps(CV)}, {{track: true, vacancy: {destinations}}})", context, wait=True)
            fills = [{"id": page.eval(f"MiBusquedaForm.describe().find(f => f.name === '{n}').id", context), "action": "fill", "value": v}
                     for n, v in (("name", "Ana"), ("email", "ana@example.com"))]
            page.eval(f"MiBusquedaForm.apply({json.dumps(fills)}, {{}}, {{track: true, vacancy: {destinations}}})", context, wait=True)
            page.eval("new Promise((done) => setTimeout(done, 1700))", context, wait=True)
            page.eval(NATIVE, context)
            page.eval(SEND_JS, context)
            page.eval("HunterEnviar.press('attempt-1'); HunterEnviar.press('attempt-2'); 1", context)
            page.wait("location.pathname === '/jobs/1234567/applications'", timeout=15)
        finally:
            page.close()
        assert len(Company.posts) == 1
        body = Company.posts[0]
        assert b'name="name"' in body and b"Ana" in body and b"ana@example.com" in body and b"%PDF-1.4" in body
    finally:
        server.shutdown()


def test_the_persons_own_click_keeps_a_receipt_equal_to_what_the_local_receiver_got_and_a_cancelled_submit_keeps_none(chrome, running, role, monkeypatch, tmp_path):
    """Intent: «After every send, by the person or by Hunter, the tool keeps the exact receipt»: every field and the CV bytes, compared with the POST."""
    import base64
    import email
    import email.policy
    import hashlib

    from tests.support_comprobar import send_by_hand
    from tests.support_formulario_ui import credential, win
    from tests.support_prefill import FORM_URL
    from tooling import envio_auto

    monkeypatch.setattr(envio_auto, "DIR", tmp_path / "envio")
    bridge = (EXTENSION.parent / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")
    native = ("globalThis.webkit = {messageHandlers: {hunter: {postMessage: async (m) => {"
              " navigator.sendBeacon('/log', JSON.stringify(m)); }}}};")
    page_scripts = {
        "sent": "",
        "cancelled": "document.querySelector('form').addEventListener('submit', (e) => e.preventDefault())",
        # building the data to validate it, then cancelling: nothing was sent
        "built": "document.querySelector('form').addEventListener('click', () => new FormData(document.querySelector('form'))); document.querySelector('form').addEventListener('submit', (e) => e.preventDefault())",
        # the page rewrites an answer while the request is composed: what travels is not what Hunter checked
        "rewritten": "document.querySelector('form').addEventListener('formdata', (e) => e.formData.set('name', 'Beto'))",
        # a file of the same name and size but other bytes travels instead of the one Hunter attached
        "swapped": "document.querySelector('form').addEventListener('formdata', (e) => { const n = 'candidate[resume]'; const old = e.formData.get(n); e.formData.set(n, new File(['x'.repeat(old.size)], old.name)); })",
        # the first click is cancelled by the page, the second one goes through: the receipt is the second click's
        "twice": "window.cancelNext = true; document.querySelector('form').addEventListener('submit', (e) => { if (window.cancelNext) { window.cancelNext = false; e.preventDefault(); } })",
    }
    for mode, script in page_scripts.items():
        cancelled = mode in ("cancelled", "built")
        Company.posts, Company.types, Company.logs = [], [], []
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Company)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            page = chrome.open(f"http://127.0.0.1:{server.server_port}/apply")
            context = page.isolated()
            try:
                destinations = json.dumps({"destinations": [f"http://127.0.0.1:{server.server_port}/jobs/1234567/applications"]})
                page.eval(FORM_JS, context)
                file_id = page.eval("MiBusquedaForm.describe().filter(f => f.type === 'file').map(f => f.id)[0]", context)
                action = json.dumps({"id": file_id, "action": "file", "which": "resume"})
                page.eval(f"MiBusquedaForm.apply([{action}], {json.dumps(CV)}, {{track: true, vacancy: {destinations}}})", context, wait=True)
                fills = [{"id": page.eval(f"MiBusquedaForm.describe().find(f => f.name === '{n}').id", context), "action": "fill", "value": v}
                         for n, v in (("name", "Ana"), ("email", "ana@example.com"))]
                page.eval(f"MiBusquedaForm.apply({json.dumps(fills)}, {{}}, {{track: true, vacancy: {destinations}}})", context, wait=True)
                page.eval("new Promise((done) => setTimeout(done, 1700))", context, wait=True)
                if script:
                    page.eval(script)
                page.eval(native, context)
                page.eval(bridge, context)
                page.eval("MiBusquedaForm.hashFiles()", context, wait=True)  # what the bridge does once its own fill succeeds
                send_by_hand(page)
                if mode == "twice":
                    first = time.monotonic() + 15
                    while not any(m.get("type") == "medida" and "sent" not in m for m in Company.logs):
                        assert time.monotonic() < first, "the first click never reached Hunter as a measure without a receipt"
                        time.sleep(0.1)
                    send_by_hand(page)
                deadline = time.monotonic() + (2 if cancelled else 15)  # a submit that is cancelled has nothing to wait for
                while time.monotonic() < deadline and not (Company.posts and (mode in ("rewritten", "swapped") or any(m.get("sent") for m in Company.logs))):
                    time.sleep(0.1)
                time.sleep(0.5)  # a receipt that must not exist has nothing to wait for but a late message
            finally:
                page.close()
            receipts = [m for m in Company.logs if m.get("type") == "medida" and m.get("sent")]
            assert [m for m in Company.logs if m.get("type") == "medida" and "sent" not in m]  # the click itself is always on record
            if cancelled:
                assert not receipts and not Company.posts
                continue
            if mode == "rewritten":
                assert len(Company.posts) == 1 and not receipts and b"Beto" in Company.posts[0]
                continue
            if mode == "swapped":
                assert len(Company.posts) == 1 and not receipts and b"xxxx" in Company.posts[0]
                continue
            assert len(Company.posts) == 1 and len(receipts) == 1
            message = email.message_from_bytes(b"Content-Type: " + Company.types[0].encode() + b"\r\n\r\n" + Company.posts[0], policy=email.policy.default)
            received = []
            for part in message.iter_parts():
                name = part.get_param("name", header="content-disposition")
                payload = part.get_payload(decode=True)
                received.append((name, part.get_filename(), payload))
            assert [(n, p) for n, _, p in received if n in ("name", "email")] == [("name", b"Ana"), ("email", b"ana@example.com")]
            file_name, file_bytes = next((f, p) for n, f, p in received if n == "candidate[resume]")
            assert file_bytes == base64.b64decode(CV["resume"]["data"])
            # The same entries in the same order the browser sent them, and no extra one: this form has no technical field.
            travelled = [(n, f"{f}|{len(p)}|{hashlib.sha256(p).hexdigest()}" if f is not None else p.decode()) for n, f, p in received]
            assert [(e["name"], e["value"]) for e in receipts[0]["sent"]] == travelled
            if mode == "twice":
                clicks = [m["click"] for m in Company.logs if m.get("type") == "medida" and "sent" not in m]
                assert len(clicks) == 2 and receipts[0]["click"] == clicks[1]
            # What Hunter keeps after the window reports it, read back from its own record, equals what was received.
            win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
            for m in Company.logs:
                if m.get("type") == "medida":
                    win(running.app, "/llenar/ventana/medida", {"key": role, "load": "load-1", "url": FORM_URL, **{k: v for k, v in m.items() if k != "type"}}, cred=credential(running))
            if mode == "twice":  # the record is the first click's, which left no receipt: a later click's data is never offered as it
                assert envio_auto.receipt_of(role) is None and envio_auto.uncertain(role)
            else:
                assert [(e["name"], e["value"]) for e in envio_auto.receipt_of(role)] == travelled
            monkeypatch.setattr(envio_auto, "DIR", tmp_path / f"envio-{mode}")
        finally:
            server.shutdown()
