"""Shared pieces of the Workday advance tests: the invented tenant served on a Workday host, the door's decisions and the bridge's scripts."""
import http.server
import json
import threading

import pytest

from tooling import paso_workday, prefill
from tests.support_prefill import ANA
from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome
from tests.support_form_scripts import WINDOW_JS as FORM_JS


ADVANCE_JS = (EXTENSION.parent / "tooling" / "avanzar_ventana.js").read_text(encoding="utf-8")

HOST = "example.wd1.myworkdayjobs.com"
# The bridge's side, replaced: whether the person touched the page, and the one line the window would show.

BRIDGE = "globalThis.lines = []; globalThis.HunterPuente = Object.freeze({touched: () => false, touches: () => globalThis.person | 0, fresh: () => { globalThis.person = 0; }, note: (t) => lines.push(t)});"

ASKED = {"answers": [], "logical": "", "row": {"url": "", "key": "k"}}

def decide(fields, own):
    """What Hunter's side says of one fill message: prefill.plan over the real field ids, and the identity the real door gives the logical address."""
    plan = {d["id"]: d for d in prefill.plan(prefill.descriptors(fields), {**ANA, "answers": ASKED["answers"]}, "k", "workday", pdf=True)}
    shown = paso_workday.page(ASKED["row"], ASKED["logical"])
    return {"fields": [plan.get(f["id"], {"action": "leave", "id": f["id"]}) for f in fields], "vacancy": {"page": own} if shown else None}

@pytest.fixture(scope="module")
def workday(tmp_path_factory):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(FIXTURES), **k)

        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            data = json.dumps(decide(body["fields"], body["own"])).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = Chrome(tmp_path_factory.mktemp("chrome-avanzar"), extra=("--host-resolver-rules=MAP *.myworkdayjobs.com 127.0.0.1",))
    yield browser, server.server_address[1]
    browser.close()
    server.shutdown()

def load(workday, host=HOST, before=""):
    browser, port = workday
    page = browser.open(f"http://{host}:{port}/workday-avanza.html")
    context = page.isolated()
    page.eval(FORM_JS, context)
    page.eval(BRIDGE + ADVANCE_JS, context)
    if before:
        page.eval(before)
    return page, context

def step(page, context, vacancy=True, pending=0, address=None):
    """What the bridge does after a fill: the fill marks the step by the address the server confirmed (`apply`), reads its questions, and
    passes the step on screen, that address, the page and the pending count."""
    found = "{page: own}" if vacancy else "null"
    return page.eval(f"""(async () => {{
      const own = location.origin + location.pathname + location.search;
      await MiBusquedaForm.apply([], {{}}, {{track: true, windowOnly: true, vacancy: {found}, page: location.href}});
      return HunterAvanzar.step({{id: HunterAvanzar.id(), vacancy: {found}, page: {json.dumps(address) if address else 'location.href'},
        read: HunterAvanzar.shape(), pending: () => {pending}}});
    }})()""", context, wait=True)

def visible_step(page):
    return page.eval("document.getElementById('step1').hidden ? 2 : 1")

POSTING = "https://exampleco.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Process-Analyst_JR-9"

OTHER = "https://exampleco.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Other-Role_JR-77"

WINDOW_JS = (EXTENSION.parent / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")

NATIVE = """globalThis.posted = [];
globalThis.webkit = {messageHandlers: {hunter: {postMessage: async (m) => {
  posted.push(m);
  if (m.type === 'fill') {
    if (globalThis.slow) await new Promise((r) => setTimeout(r, 1500));
    if (globalThis.refuse) return {quiet: true};  // the door turned this fill down
    const answer = await (await fetch('/decide', {method: 'POST', body: JSON.stringify({fields: m.fields, own: location.origin + location.pathname + location.search})})).json();
    return {ok: true, company: 'Example Co', title: 'Synthetic', warnings: [], ...answer, file: globalThis.cv};
  }
  if (m.type === 'attach') { await new Promise((r) => setTimeout(r, 1500)); return globalThis.attachAnswer || {handed: false}; }  // the window's own picker is not there: form.js would make the file itself
  return {quiet: true};
}}}};"""

def load_fixture(workday, name):
    browser, port = workday
    page = browser.open(f"http://{HOST}:{port}/{name}.html")
    context = page.isolated()
    page.eval(FORM_JS, context)
    return page, context

def journey(workday, answers=(), before="", logical=POSTING + "/apply/autofillWithResume", fixture="workday-pasos.html"):
    ASKED.update(answers=[{"question": q, "answer": a, "scope": "all", "kind": "choice"} for q, a in answers], logical=logical, row={"url": POSTING, "key": "k"})
    browser, port = workday
    page = browser.open(f"http://{HOST}:{port}/{fixture}")
    context = page.isolated()
    page.eval(NATIVE + before, context)
    page.eval(FORM_JS, context)
    page.eval(ADVANCE_JS, context)  # the window serves the advance script before the bridge, whose first fill reads the step from it
    page.eval(WINDOW_JS, context)
    return page, context

def settle(page, seconds=2):
    page.eval(f"new Promise((r) => setTimeout(r, {seconds * 1000}))", wait=True)
