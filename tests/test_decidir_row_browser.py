"""A Decidir row keeps its second line inside the row, in a real browser.

Intent source: the owner's screenshot of Todas, asking to fix it: a role read by the model showed «Lectura del modelo.»
one letter per line, and its caution «Ojo: nivel bajo: …» ran past the row into the case beside it. Runs the real app
over the synthetic search with a recorded model reading and a headless Chrome; skips without Chrome.
"""
import json
import urllib.parse

import pytest
import yaml

from tests.chrome_pipe import Chrome, needs_chrome, settle_page
from tests.test_app import running, wait_reading  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_role_fit import JD, _set_key, profile
from tooling import evaluator, second_reader as sr

pytestmark = needs_chrome
LEVEL_WHY = ("La vacante pide nivel junior o medio con 1 a 3 años de experiencia relevante, "
             "por debajo del nivel del perfil")
# A reading shaped like the screenshot's: a low level whose reason is a whole sentence, so the row's caution is long.
READING = {"profiles": [{"profile": "test", "confidence": "alta", "disqualifiers": [], "criteria": [
    {"criterion": "role", "points": 14, "quote": "lead continuous improvement programs across operations",
     "why": "Coordina programas de mejora continua"},
    {"criterion": "strengths", "points": 12, "quote": "analyze data with SQL and Python", "why": "Usa datos"},
    {"criterion": "level", "points": 3, "quote": "We are hiring a Program Manager", "why": LEVEL_WHY},
    {"criterion": "learning", "points": 12, "quote": "analyze data with SQL and Python", "why": "Python nuevo"},
    {"criterion": "sector", "points": 0, "quote": "", "why": "sin sector"}]}]}
# Per part of the row's second line: its text, how many lines it takes, and how far it reaches past the row's right edge.
SECOND_LINE = """(key => {
  const row = [...document.querySelectorAll('a[data-row]')].find(a => new URL(a.href).searchParams.get('caso') === key);
  const edge = row.querySelector('.item-main').getBoundingClientRect().right;
  return JSON.stringify([...row.querySelectorAll('.item-s > span')].map(part => {
    const words = document.createRange();
    words.selectNodeContents(part);
    const rects = [...words.getClientRects()].filter(r => r.width);
    return {text: part.textContent, lines: new Set(rects.map(r => Math.round(r.top))).size,
            past: Math.max(...rects.map(r => r.right)) - edge};
  }));
})"""


def model_api(text, key, **kw):
    kw["usage"].update({"input_tokens": 3000, "output_tokens": 400})
    assert kw.get("system") == evaluator.SYSTEM
    return json.dumps(READING)


@pytest.fixture
def read_role(running, stub_credential_store, monkeypatch):
    """A role the person sent through ＋, read by the model: it fails the gate, so Todas lists it with the reading's
    reason and caution."""
    (running.profiles / "test.yaml").write_text(yaml.safe_dump({**profile(), "cv_variant": "Program-Regulated"}),
                                                encoding="utf-8")
    _set_key(stub_credential_store)
    monkeypatch.setattr(sr.coach, "call_api", model_api)
    b = running.browser
    status, headers, _ = b.post("/capturar", {"csrf": b.csrf("/capturar"), "texto": "", "title": "AI Engineer",
                                              "company": "Fictional Co", "location": "Remote US", "jd": JD})
    assert status == 303
    wait_reading(b)
    return urllib.parse.parse_qs(urllib.parse.urlparse(headers["Location"]).query)["k"][0]


@pytest.mark.parametrize("width", [1416, 390])
def test_the_reason_stays_whole_and_the_caution_wraps_inside_the_row(running, read_role, tmp_path, width):
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride",
                    {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": width < 500}, page.session)
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")
        page.navigate(f"http://127.0.0.1:{running.app.port}/decidir?vista=todas&caso="
                      + urllib.parse.quote(read_role, safe=""))
        settle_page(page)
        page.eval("document.fonts.ready.then(() => true)", wait=True)
        parts = json.loads(page.eval(f"({SECOND_LINE})({json.dumps(read_role)})"))
        texts = [p["text"] for p in parts]
        assert texts == ["Fictional Co · Remote US", "Lectura del modelo.", f"Ojo: nivel bajo: {LEVEL_WHY}."]
        reason = parts[1]
        assert reason["lines"] == 1, reason
        assert all(p["past"] <= 0.5 for p in parts), parts
        assert page.eval("document.documentElement.scrollWidth <= innerWidth")
    finally:
        chrome.close()
