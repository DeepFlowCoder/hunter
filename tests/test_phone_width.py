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

from tests.chrome_pipe import Chrome, needs_chrome

ROOT = Path(__file__).resolve().parents[1]
WIDTH = 390
pytestmark = needs_chrome

# The labels of the tabs that reach past either end of their strip.
CUT_TABS = """JSON.stringify([...document.querySelectorAll('.tabs a')].filter(a => {
  if (!a.getClientRects().length) return false;
  const tab = a.getBoundingClientRect(), strip = a.parentElement.getBoundingClientRect();
  return tab.left < strip.left - .5 || tab.right > strip.right + .5;
}).map(a => a.textContent.trim()))"""
# Each button a finger can reach: its label, its height, how many lines its words take, and how far above and below its
# middle a touch still lands on it, read in quarter pixels (a touch only lands where it is in view). One in a closed
# <details> is out of reach, and so is everything outside Decidir's case while the case is open on a phone, under its dim
# layer. Scrollbars are hidden first: a phone's take no touch, but headless Chrome's overlay scrollbar takes the bottom
# 4 px of a strip that scrolls sideways.
BUTTONS = """(() => {
  document.head.append(Object.assign(document.createElement('style'), {textContent: '*{scrollbar-width:none}'}));
  const sheet = document.querySelector('.decide.open .case');
  return JSON.stringify([...document.querySelectorAll('.btn, button, .acts summary, .groupby a')]
    .filter(b => b.checkVisibility() && (!sheet || sheet.contains(b))).map(b => {
      b.scrollIntoView({block: 'center', inline: 'center'});
      const r = b.getBoundingClientRect(), x = r.left + r.width / 2, mid = r.top + r.height / 2;
      const reach = dir => {
        let d = 0;
        while (d < 60 && b.contains(document.elementFromPoint(x, mid + dir * (d + .25)))) d += .25;
        return d;
      };
      const words = document.createRange();
      words.selectNodeContents(b);
      return {label: b.textContent.trim(), height: r.height,
              lines: new Set([...words.getClientRects()].filter(q => q.width).map(q => Math.round(q.top))).size,
              above: reach(-1), below: reach(1)};
    }));
})()"""


@pytest.fixture(scope="module")
def phone(tmp_path_factory):
    """What a 390 px phone makes of each exported screen: its width and the tabs it cuts off."""
    tmp_path = tmp_path_factory.mktemp("anchura")
    phase = f"anchura-{uuid.uuid4().hex[:8]}"
    out = tmp_path / "ux-review" / phase
    try:
        done = subprocess.run([sys.executable, str(ROOT / "tests" / "measure_ux.py"), phase, str(tmp_path / "ux-review")],
                              cwd=ROOT, capture_output=True, text=True, timeout=600)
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
    # the evaluation is on by default, so Decidir always has the map as its fourth view, and four tabs with their
    # counts are wider than the phone
    assert phone["decidir-mapa"]["tabs"] == phone["decidir-todas"]["tabs"] >= 4
    cut = {name: seen["cut"] for name, seen in phone.items() if seen["cut"]}
    assert not cut, f"tabs cut off at {WIDTH}px: {cut}"


def test_a_button_is_slim_to_the_eye_and_44_px_to_a_finger(phone):
    buttons = [b for seen in phone.values() for b in seen["buttons"]]
    assert len(buttons) > 100
    thick = {name: sorted({b["label"] for b in seen["buttons"] if b["lines"] == 1 and b["height"] > 32.5})
             for name, seen in phone.items()}
    assert not any(thick.values()), f"one-line buttons drawn taller than 32px: {thick}"
    # Chrome puts a touch area's edges up to a pixel from where the stylesheet does (the slim button's reaches 7 px
    # above it and 5 px below, where the next row's begins), so the band is read to within a pixel, and each side
    # must still reach the button's drawn edge.
    missed = {name: sorted({f'{b["label"]} ({b["above"]:g} above, {b["below"]:g} below)' for b in seen["buttons"]
                            if b["above"] + b["below"] < max(44, b["height"]) - 1
                            or min(b["above"], b["below"]) < b["height"] / 2 - 1})
              for name, seen in phone.items()}
    assert not any(missed.values()), f"buttons a finger reaches over less than 44px: {missed}"
