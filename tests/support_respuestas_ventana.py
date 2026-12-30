"""Shared pieces of the form-window browser tests (test_respuestas_fijas_browser.py and test_respuestas_fijas_window_browser.py):
the Chrome fixture, the stub of the macOS window's native handler wired to the real door, and the readers of the panel it draws."""
import json
import itertools
import time

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome
from tests.support_formulario_ui import credential, win
from tests.support_prefill import FORM_URL

FORM_JS = "\n".join((EXTENSION / name).read_text(encoding="utf-8") for name in ("form_window.js", "form_workday.js", "form.js"))  # the window injects both, in this order
BRIDGE_JS = (EXTENSION.parent / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")
BASE = "/prellenado/respuestas"
PAY = "MXN 90,000 per month"
ALL = {"consent_consent_required": "yes", "consent_certify_truth": "yes", "consent_marketing": "yes", "consent_talent_pool": "no",
       "demo_gender": "prefer_not", "salary": PAY}
OPEN_PANEL = """(() => { const real = Element.prototype.attachShadow; window.panels = [];
  Element.prototype.attachShadow = function (init) { const root = real.call(this, {...init, mode: "open"}); window.panels.push(root); return root; };
})()"""
LOADS = itertools.count()
VACANCY = json.dumps({"destinations": [FORM_URL]})  # what the door sends with its answer for this vacancy
ORIGINAL = "original"  # run_bridge's `action`: leave the synthetic sample's form exactly as stored
# The recorded samples carry no method or action of their own. The positive cases below configure the form to post to the
# application address the app builds for the vacancy, the one sign of which form it is: that shows the rule's behaviour with
# such a form, not that a vendor's real forms expose that method and address.
APPLICATION_FORM = "document.querySelectorAll('form').forEach((f) => {{ f.setAttribute('method', 'post'); f.setAttribute('action', {url}); }})"


@pytest.fixture(scope="module")
def window_chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def run_bridge(window_chrome, running, role, fixture="greenhouse-reglas", saved=None, before="", at_answer="", url=FORM_URL, action=None, agent=False, hook=""):
    """Saves the rules and opens the fixture. The bridge's own native message is read, its fields go to the real door and
    the door's answer is what the bridge gets back; `at_answer` runs just before, as a page changing under the person would. With
    `hook` runs in the script world between form.js and the bridge; with `agent` the answer asks for the form agent's turn, which the stand-in leaves waiting until the test releases it (`window.release`)."""
    b = running.browser
    scope = {"salary_scope": role} if (saved or ALL).get("salary") else {}
    assert b.post(BASE, {"csrf": b.csrf(), **(saved or ALL), **scope})[0] == 303
    page = window_chrome.open((FIXTURES / f"{fixture}.html").as_uri())
    if action != ORIGINAL:
        page.eval(APPLICATION_FORM.format(url=json.dumps(action or url)))
    context = page.isolated()
    page.eval(OPEN_PANEL, context)
    page.eval(FORM_JS, context)
    if hook:
        page.eval(hook, context)
    if before:
        page.eval(before)
    page.eval("""globalThis.webkit = {messageHandlers: {hunter: {postMessage: (m) => new Promise((resolve) => {
      if (m.type === "attach") return resolve({handed: false});  // no native file chooser here: form.js makes the file itself
      if (m.type === "agent") return m.stop ? resolve({stopped: true}) : (window.release = () => resolve(window.agentReply));
      if (["enviar", "medida", "resultado"].includes(m.type)) return resolve({quiet: true});  // the sending questions are not the fill
      window.sent = m; window.reply = resolve; })}}};""", context)
    page.eval(BRIDGE_JS, context)
    page.wait("window.sent", context=context)
    sent = page.eval("window.sent", context)
    assert sent["type"] == "fill"
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    status, answer = win(running.app, "/llenar/ventana/llenar",
                         {"key": role, "load": f"l{next(LOADS)}", "url": url, "main": True, "fields": sent["fields"]},
                         cred=credential(running))
    assert status == 200
    page.eval(f"{at_answer}; window.reply({json.dumps({'ok': True, **answer, **({'agente': True} if agent else {})})})", context)
    page.wait("window.panels && window.panels.length", context=context)
    return page, context


def rows(page, context):
    return page.eval("[...window.panels.at(-1).querySelectorAll('details li')].map((li) => li.textContent)", context)


def left_rows(page, context):
    return page.eval("[...window.panels.at(-1).querySelectorAll('li')].filter((li) => !li.closest('details'))"
                     ".map((li) => li.querySelector('b').textContent)", context)


def checked(page, name):
    return page.eval(f"document.getElementsByName({json.dumps(name)})[0].checked")


SHOWN = "(() => { const s = getComputedStyle(document.getElementById('question_15')); return [s.outlineStyle, s.outlineColor, s.outlineWidth].join(' '); })()"
HIDE_OPTION = "[...document.getElementById('question_15').options].find((o) => o.text === 'MXN 90,000 per month')"


def door(running, role, raw, load):
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    status, answer = win(running.app, "/llenar/ventana/llenar", {"key": role, "load": load, "url": FORM_URL, "main": True, "fields": raw},
                         cred=credential(running))
    assert status == 200
    return {d["label"]: d for d in answer["fields"]}


LOWER_PAY, HIGHER_PAY = "MXN 80,000 per month", "MXN 100,000 per month"  # the salary menu's options before and after PAY in greenhouse-reglas.html
KEY_STEP = 0.05  # seconds between two of type_choice's key events on their own timeline


def type_choice(page, label):
    """The person types an option's label into the focused closed menu: the browser's type-ahead selects it and itself sends
    the trusted input and change events of a person's choice, on every platform. No arrow key does that on macOS, where Chrome
    opens a closed menu's popup on ArrowDown or ArrowUp and leaves the choice alone on the other arrows.
    Type-ahead forgets the letters a second after the last one, and a space after that opens the popup instead, so each key
    carries a timestamp KEY_STEP after the one before: a slow runner cannot split the label. A second label typed into the
    same menu within that second would extend the first, so type one label per menu and page."""
    start = time.time() - 2 * len(label) * KEY_STEP  # the whole timeline lies in the past, as every real key event does
    for n, char in enumerate(label):
        page.chrome.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": char, "text": char, "timestamp": start + 2 * n * KEY_STEP}, page.session)
        page.chrome.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": char, "timestamp": start + (2 * n + 1) * KEY_STEP}, page.session)


PAIR = """document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div id=ash><label>Are you a veteran?</label>
  <button type=button aria-pressed=false>Yes</button><button type=button aria-pressed=false>No</button></div>`);
  for (const b of document.querySelectorAll('#ash button')) b.addEventListener('click', () => { for (const o of document.querySelectorAll('#ash button')) o.setAttribute('aria-pressed', String(o === b)); })"""
