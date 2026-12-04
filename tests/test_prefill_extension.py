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
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import threading
import time
import urllib.parse

import pytest

from tooling import app as appmod, applications, prefill
from tooling import app_core
from tests.chrome_pipe import CHROME, EXTENSION, FIXTURES, Chrome
from tests.test_app import running, _key  # noqa: F401
from tests.test_discover import env  # noqa: F401
from tests.test_prefill import ANA, FORM_URL, fields

pytestmark = pytest.mark.skipif(not os.access(CHROME, os.X_OK), reason="needs Google Chrome")
FORM_JS = (EXTENSION / "form.js").read_text(encoding="utf-8")
PDF = b"%PDF-1.4 synthetic cv for tests\n"
FILE = {"name": "CV_Ana_Ficticia.pdf", "data": base64.b64encode(PDF).decode()}
LEVER_RADIO = "Are you legally authorized to work in Mexico?"


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def load(chrome, system, world):
    page = chrome.open((FIXTURES / f"{system}.html").as_uri())
    context = page.isolated() if world == "content-script" else None
    page.eval(FORM_JS, context)
    return page, context


@pytest.mark.parametrize("system", ["greenhouse", "lever", "ashby"])
def test_describe_reads_labels_and_options_never_values(chrome, system):
    page, context = load(chrome, system, "content-script")
    try:
        recorded = json.loads((FIXTURES / f"{system}.fields.json").read_text(encoding="utf-8"))
        assert page.eval("MiBusquedaForm.describe()", context) == recorded
        names = {f["name"] for f in recorded}
        assert not names & {"g-recaptcha-response", "h-captcha-response", "linkedInData"}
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
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, {json.dumps(FILE)})", context)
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
        page.eval("MiBusquedaForm.apply([], null)", context)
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
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_end_to_end_pair_lookup_and_fill_through_the_real_extension(running, tmp_path, stub_credential_store):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar"})
    Path(applications.VARIANTS_DIR).mkdir(parents=True, exist_ok=True)
    (Path(applications.VARIANTS_DIR) / "Program-Regulated.pdf").write_bytes(PDF)
    b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA})
    b.post("/prellenado/emparejar", {"csrf": b.csrf()})
    code = "".join(re.search(r">([A-Z0-9]{4})-([A-Z0-9]{4})<", b.get("/prellenado")[2]).groups())
    # The same extension, pointed at this test app's port instead of 8094.
    copy = tmp_path / "extension"
    shutil.copytree(EXTENSION, copy)
    manifest = json.loads((copy / "manifest.json").read_text())
    manifest["host_permissions"] = [f"http://127.0.0.1:{running.app.port}/*"]
    (copy / "manifest.json").write_text(json.dumps(manifest))
    server = _https_server(tmp_path)
    browser = Chrome(tmp_path / "profile", extra=(
        "--enable-unsafe-extension-debugging", "--ignore-certificate-errors",
        # The form tab ends up behind the popup tab. Under heavy CPU load, without these
        # options the form tab stopped answering and the test timed out; with all three
        # it passed. The cause (a low-priority backgrounded renderer) and which option
        # matters were not isolated.
        "--disable-renderer-backgrounding", "--disable-background-timer-throttling",
        "--disable-backgrounding-occluded-windows",
        f"--host-resolver-rules=MAP job-boards.greenhouse.io 127.0.0.1:{server.server_address[1]}"))
    try:
        extension = browser.send("Extensions.loadUnpacked", {"path": str(copy)})["id"]
        form = browser.open(FORM_URL)
        popup = browser.open(f"chrome-extension://{extension}/popup.html")
        popup.wait("!document.getElementById('pair').hidden")
        popup.eval(f"document.getElementById('code').value = '{code}';"
                   "document.getElementById('pair-form').requestSubmit()")
        popup.wait("document.getElementById('pair').hidden", timeout=15)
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
