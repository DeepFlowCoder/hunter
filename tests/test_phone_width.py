"""No screen is wider than a phone (plan de pulido de pantallas, criterio 11), a phone shows every tab of a
strip whole (the design base, docs/design-language.md: tabs stand for the views of one place), and every button is
slim to the eye yet a full 44 px to a finger (the ask for a more compact look with buttons less thick, kept to the
design base's 44 px touch).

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
# Each button drawn on the screen (one in a closed <details> is not): its label, its height, how many lines its words take, and whether a touch on its
# top and bottom edges and 22 px above and below its middle lands on it (a touch only lands where it is in view).
BUTTONS = """JSON.stringify([...document.querySelectorAll('.btn, button, .acts summary, .groupby a')].filter(b => b.checkVisibility()).map(b => {
  b.scrollIntoView({block: 'center', inline: 'center'});
  const r = b.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
  const lands = dy => { const hit = document.elementFromPoint(x, y + dy); return !!hit && b.contains(hit); };
  const words = document.createRange();
  words.selectNodeContents(b);
  const reach = Math.max(22, r.height / 2) - .5;
  return {label: b.textContent.trim(), height: r.height,
          lines: new Set([...words.getClientRects()].filter(q => q.width).map(q => Math.round(q.top))).size,
          touch: [-reach, -r.height / 2 + .5, r.height / 2 - .5, reach].every(lands)};
}))"""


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
                              "cut": json.loads(page.eval(CUT_TABS)),
                              "buttons": json.loads(page.eval(BUTTONS))}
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


def test_a_button_is_slim_to_the_eye_and_44_px_to_a_finger(phone):
    buttons = [b for seen in phone.values() for b in seen["buttons"]]
    assert len(buttons) > 100
    thick = {name: sorted({b["label"] for b in seen["buttons"] if b["lines"] == 1 and b["height"] > 32.5})
             for name, seen in phone.items()}
    assert not any(thick.values()), f"one-line buttons drawn taller than 32px: {thick}"
    missed = {name: sorted({b["label"] for b in seen["buttons"] if not b["touch"]}) for name, seen in phone.items()}
    assert not any(missed.values()), f"buttons a 44px touch misses: {missed}"
