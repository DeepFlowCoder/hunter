"""The apply screens inside Hunter's window and in a plain browser, in real headless Chrome.

Intent source: the approved plan for the window apply screens, part «textos»: inside the Mac window «Llenar en Hunter» is the primary button
of Vacante's step 2 (the official page turns secondary and the Chrome-icon sentence goes), its hint sits under the
button, and En curso's «sent» card leads with «Continuar postulación»; a plain browser keeps what it showed. The window
is stood in for by what the real one injects: the `ventana` class at document start and the `llenar` message handler
(tooling/ventana/Ventana.swift). Skips without Chrome.
"""
import urllib.parse
from pathlib import Path

import pytest

from tests.chrome_pipe import Chrome, needs_chrome, settle_page
from tests.test_app import _db, _key, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tooling import applications, workflow

pytestmark = needs_chrome
ROLE = "Senior Program Manager, Operations"
# Chrome runs the script before <html> exists, WebKit after: the observer adds the class as soon as it does.
WINDOW = ("new MutationObserver((_, done) => { if (document.documentElement) { "
          "document.documentElement.classList.add('ventana'); done.disconnect(); } }).observe(document, {childList: true});"
          "window.webkit = {messageHandlers: {llenar: {postMessage() {}}}};")


@pytest.fixture
def open_page(running, tmp_path):
    chrome = Chrome(tmp_path / "profile")
    def go(path, window):
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 900, "deviceScaleFactor": 1, "mobile": False},
                    page.session)
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")
        if window:
            chrome.send("Page.addScriptToEvaluateOnNewDocument", {"source": WINDOW}, page.session)
        page.navigate(f"http://127.0.0.1:{running.app.port}{path}")
        settle_page(page)
        return page
    try:
        yield go
    finally:
        chrome.close()


def _step_two(running):
    b = running.browser
    key = _key(running, ROLE)
    variants = Path(applications.VARIANTS_DIR)
    variants.mkdir()
    (variants / "Program-Regulated.pdf").write_bytes(b"%PDF-synthetic-only")
    b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar"})
    return key, "/vacante?paso=2&k=" + urllib.parse.quote(key, safe="") + "#postular"


PROBE = """(() => {
  const q = s => document.querySelector(s), shown = e => !!e && getComputedStyle(e).display !== 'none';
  const llenar = q('[data-llenar-clave]'), oficial = q('[data-secundario-en-ventana]'), chrome = q('[data-solo-navegador]');
  return {llenar: shown(llenar.closest('[data-llenar-hunter]')), llenarPrimary: llenar.classList.contains('p'),
          oficialPrimary: oficial.classList.contains('p'), chromeSentence: shown(chrome),
          hintBelow: llenar.getBoundingClientRect().bottom <= q('[data-llenar-hunter] .hint').getBoundingClientRect().top};
})()"""


def test_inside_the_window_fill_is_the_primary_button_and_the_chrome_sentence_goes(running, open_page):
    _, path = _step_two(running)
    seen = open_page(path, window=True).eval(PROBE)
    assert seen == {"llenar": True, "llenarPrimary": True, "oficialPrimary": False, "chromeSentence": False, "hintBelow": True}


def test_in_a_plain_browser_the_official_page_stays_primary_and_the_fill_button_hidden(running, open_page):
    _, path = _step_two(running)
    seen = open_page(path, window=False).eval(PROBE)
    assert seen["llenar"] is False and seen["oficialPrimary"] is True and seen["chromeSentence"] is True


CARD = """(() => {
  const go = document.querySelector('.acts-sent .continuar'), sent = document.querySelector('.acts-sent form button');
  const fill = e => getComputedStyle(e).backgroundColor;
  return {continuarFirst: go.getBoundingClientRect().left < sent.getBoundingClientRect().left,
          continuarFilled: fill(go) !== 'rgba(0, 0, 0, 0)', sentFilled: fill(sent) !== 'rgba(0, 0, 0, 0)'};
})()"""


def test_the_sent_card_leads_with_continuing_inside_the_window_only(running, open_page):
    key = _key(running, ROLE)
    workflow.decide(key, "To Apply", "2026-12-01")
    path = "/?carril=curso&k=" + urllib.parse.quote(key, safe="")
    assert open_page(path, window=True).eval(CARD) == {"continuarFirst": True, "continuarFilled": True, "sentFilled": False}
    assert open_page(path, window=False).eval(CARD) == {"continuarFirst": False, "continuarFilled": False, "sentFilled": True}
