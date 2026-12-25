"""On a role's page, the note after a mail line reads inline and muted, in a real browser.

Intent source: a defect seen on a role's page: after «Rechazo detectado en el correo · <date>», the note «(solo se
guarda el estado, no el texto)» was drawn as one of Historial's event rows (its own two-column grid in the page's text
colour, with a rule above it), so it wrapped in a narrow column under the line. Runs the real app over the discover
fixtures and a headless Chrome; skips without Chrome.
"""
import json
import urllib.parse

from tests.chrome_pipe import Chrome, needs_chrome, settle_page
from tests.support_app import _db
from tests.support_discover import TODAY
from tooling import mail_replies, ui_text, workflow

pytestmark = needs_chrome
NOTE = "(solo se guarda el estado, no el texto)"
# The mail line holding the note: its text, the note's display and colour, the line's own colour, and how many lines
# the whole line takes on screen.
MAIL_LINE = """(note => {
  const span = [...document.querySelectorAll('main span')].find(s => s.textContent === note);
  const line = span.closest('p'), words = document.createRange();
  words.selectNodeContents(line);
  return JSON.stringify({text: line.textContent, display: getComputedStyle(span).display,
                         color: getComputedStyle(span).color, lineColor: getComputedStyle(line).color,
                         lines: new Set([...words.getClientRects()].filter(r => r.width).map(r => Math.round(r.top))).size});
})"""


def test_the_mail_note_reads_inline_and_muted_on_the_role_page(running, monkeypatch, tmp_path):
    monkeypatch.setattr(mail_replies, "EVENTS_PATH", str(tmp_path / "mail_events.json"))
    key = _db(running, "SELECT key FROM opportunities WHERE company='Example Co' LIMIT 1")[0][0]
    workflow.decide(key, "To Apply", TODAY)
    workflow.transition(key, "Applied", "To Apply", TODAY)
    workflow.apply_mail(key, "rejection", TODAY)
    mail_replies.save_events([{"id": "r1", "company": "Example Co", "kind": "rejection", "at": TODAY, "key": key}])
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride",
                    {"width": 1416, "height": 900, "deviceScaleFactor": 1, "mobile": False}, page.session)
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")
        page.navigate(f"http://127.0.0.1:{running.app.port}/vacante?k=" + urllib.parse.quote(key, safe=""))
        settle_page(page)
        page.eval("document.fonts.ready.then(() => true)", wait=True)
        line = json.loads(page.eval(f"({MAIL_LINE})({json.dumps(NOTE)})"))
        assert line["text"] == f"✉ Rechazo detectado en el correo · {ui_text.date(TODAY)} {NOTE}"
        assert line["display"] == "inline", line
        assert line["color"] == line["lineColor"], line
        assert line["lines"] == 1, line
    finally:
        chrome.close()
