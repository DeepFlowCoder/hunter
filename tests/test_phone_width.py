"""No screen is wider than a phone (plan de pulido de pantallas, criterio 11), and a phone shows every tab of a
strip whole (the design base, docs/design-language.md: tabs stand for the views of one place).

Exports every synthetic screen of tests/measure_ux.py and opens each in headless Chrome emulating a 390 px
phone. Skipped without Chrome. Fonts are the app's own files.
"""
import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from tests.chrome_pipe import CHROME, Chrome

ROOT = Path(__file__).resolve().parents[1]
WIDTH = 390
pytestmark = pytest.mark.skipif(not Path(CHROME).exists(), reason="needs Chrome")

# The labels of the tabs that reach past either end of their strip.
CUT_TABS = """JSON.stringify([...document.querySelectorAll('.tabs a')].filter(a => {
  if (!a.getClientRects().length) return false;
  const tab = a.getBoundingClientRect(), strip = a.parentElement.getBoundingClientRect();
  return tab.left < strip.left - .5 || tab.right > strip.right + .5;
}).map(a => a.textContent.trim()))"""


@pytest.fixture(scope="module")
def phone(tmp_path_factory):
    """What a 390 px phone makes of each exported screen: its width and the tabs it cuts off."""
    tmp_path = tmp_path_factory.mktemp("anchura")
    phase = f"anchura-{uuid.uuid4().hex[:8]}"
    out = ROOT / "data" / "ux-review" / phase
    try:
        done = subprocess.run([sys.executable, str(ROOT / "tests" / "measure_ux.py"), phase], cwd=ROOT,
                              capture_output=True, text=True, timeout=600)
        assert done.returncode == 0, done.stderr[-2000:]
        names = json.loads((out / "screens.json").read_text())
        assert len(names) > 20
        fonts = (ROOT / "tooling" / "fonts").as_uri()
        pages = tmp_path / "pages"
        pages.mkdir()
        for name in names:
            html = (out / f"{name}.html").read_text().replace("url(/assets/fonts/", f"url({fonts}/")
            (pages / f"{name}.html").write_text(html)
        chrome = Chrome(tmp_path / "profile")
        seen = {}
        try:
            page = chrome.open("about:blank")
            chrome.send("Emulation.setDeviceMetricsOverride", {"width": WIDTH, "height": 844, "deviceScaleFactor": 1,
                                                               "mobile": True}, page.session)
            for name in names:
                url = (pages / f"{name}.html").as_uri()
                chrome.send("Page.navigate", {"url": url}, page.session)
                page.wait(f"location.href === {json.dumps(url)} && document.readyState === 'complete'")
                seen[name] = {"width": page.eval("Math.max(document.documentElement.scrollWidth, document.body.scrollWidth)"),
                              "tabs": page.eval("document.querySelectorAll('.tabs a').length"),
                              "cut": json.loads(page.eval(CUT_TABS))}
        finally:
            chrome.close()
        return seen
    finally:
        shutil.rmtree(out, ignore_errors=True)


def test_no_screen_is_wider_than_390_px_on_a_phone(phone):
    wide = {name: seen["width"] for name, seen in phone.items() if seen["width"] > WIDTH}
    assert not wide, f"wider than {WIDTH}px: {wide}"


def test_a_phone_shows_every_tab_of_a_strip_whole(phone):
    # the map gives Decidir a fourth view, and four tabs with their counts are wider than the phone
    assert phone["decidir-mapa"]["tabs"] > phone["decidir-todas"]["tabs"]
    cut = {name: seen["cut"] for name, seen in phone.items() if seen["cut"]}
    assert not cut, f"tabs cut off at {WIDTH}px: {cut}"
