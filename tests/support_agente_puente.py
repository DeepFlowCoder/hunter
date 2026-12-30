"""Constants and a key press shared by the browser tests of the form agent's window bridge (puente_ventana.js).

Intent: the bridge tests of two modules run the same real extension code and bridge in headless Chrome against a stood-in native side,
so the stand-in and the readers of the panel live once.
"""
import base64
import contextlib
import functools
import http.server
import threading
from pathlib import Path

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome

FORM_JS = "\n".join((EXTENSION / name).read_text(encoding="utf-8") for name in ("form_window.js", "form_workday.js", "form.js"))  # the window injects both, in this order
HOSTILE = "../formulario/hostil.html"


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
  if (message.type === "enviar") return Promise.resolve({ok: false, quiet: true});  // no permit for this role: sending is never in play
  if (message.type === "attach") return Promise.resolve({handed: false});  // the window hands no file: form.js makes it
  if (message.stop) return Promise.resolve({stopped: true});  // the server's stop is answered at once, apart from the pending turn
  return new Promise((resolve) => { window.release = () => resolve(window.agentReply); });
}}}};
""" % PDF_B64
OPEN_PANEL = """
const attach = Element.prototype.attachShadow;
Element.prototype.attachShadow = function (init) { return attach.call(this, { ...init, mode: "open" }); };
"""
PANEL_TEXT = "(document.getElementById('mi-busqueda-panel') || {shadowRoot: null}).shadowRoot?.textContent || ''"


def press_key(page):
    for kind in ("keyDown", "keyUp"):
        page.chrome.send("Input.dispatchKeyEvent", {"type": kind, "key": "Shift", "code": "ShiftLeft"}, page.session)


@pytest.fixture(scope="module")
def bridge_chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


@contextlib.contextmanager
def workday_page(tmp_path_factory, stub):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = functools.partial(Quiet, directory=str(FIXTURES))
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
