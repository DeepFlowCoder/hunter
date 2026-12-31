"""No screen is wider than a phone (plan de pulido de pantallas, criterio 11), a phone shows every tab of a
strip whole (the design base, docs/design-language.md: tabs stand for the views of one place), and every button is
slim to the eye yet a full 44 px to a finger (the ask for a more compact look with buttons less thick, kept to the
design base's 44 px touch). A link inside a sentence stays on its line and still reaches 44 px to a finger (the UX
audit's part respuesta-al-toque: its touch area is an invisible extension that moves no layout).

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
  document.getAnimations().forEach(a => a.finish());
  document.head.append(Object.assign(document.createElement('style'), {textContent: '*{scrollbar-width:none}'}));
  const sheet = document.querySelector('.decide.open .case');
  return JSON.stringify([...document.querySelectorAll('.btn, button, .acts summary, .segmented a')]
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


# What the phone frame shows on the first view: the mark or a back link and title in the top bar, the three bottom
# labels with their 22 px icons, the moment's views as one compact segmented control (never another underline strip),
# and the screen's own chrome folded away where it repeats the frame.
FRAME = """(() => {
  if (!document.querySelector('.app')) return JSON.stringify({shell: false});
  const shown = e => !!e && e.checkVisibility();
  const views = [...document.querySelectorAll('.segmented.views')].filter(shown);
  const groups = [...document.querySelectorAll('.segmented.groupby')].filter(shown);
  const bar = [...document.querySelectorAll('.mobile-tabs a')];
  const label = a => (a.querySelector('span') || a).textContent.trim();
  const current = bar.find(a => a.hasAttribute('aria-current'));
  const back = document.querySelector('.topbar .back'), title = document.querySelector('.topbar .top-title');
  const act = document.querySelector('.topbar .top-act');
  const summary = document.querySelector('.groupby-phone > summary');
  return JSON.stringify({
    shell: true,
    topMark: shown(document.querySelector('.topbar .logo svg')),
    topBack: back ? back.textContent.trim() : '',
    topTitle: title ? title.textContent.trim() : '',
    topTitleShown: shown(title),
    topActRight: act && shown(act) ? Math.round(innerWidth - act.getBoundingClientRect().right) : null,
    parentLink: shown(document.querySelector('.parent-link')),
    viewsTabs: [...document.querySelectorAll('.tabs.views')].filter(shown).length,
    viewsSegments: views.map(n => { const a = n.querySelector('[aria-current]');
                                    return a ? a.childNodes[0].textContent.trim() : ''; }),
    viewsGap: Math.max(0, ...views.flatMap(n => [...n.querySelectorAll('a')]
      .map(a => parseFloat(getComputedStyle(a).columnGap) || 0))),
    viewsLines: views.map(n => new Set([...n.querySelectorAll('a')].map(a => Math.round(a.getBoundingClientRect().top))).size),
    viewsCurrentInSight: views.map(n => { const a = n.querySelector('[aria-current]'); if (!a) return true;
      const r = a.getBoundingClientRect(), box = n.closest('.views-row').getBoundingClientRect();
      return r.left >= box.left - 1 && r.right <= box.right + 1; }),
    decideHead: shown(document.querySelector('.head.decide-head')),
    groupbyPhone: shown(document.querySelector('.groupby-phone')),
    groupbyLabel: summary ? summary.textContent.trim() : '',
    groupbySegmented: groups.length > 0,
    barIcons: bar.map(a => { const s = a.querySelector('svg'); if (!s) return null;
      const r = s.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; }),
    barLabels: bar.map(label),
    barHeight: Math.round(document.querySelector('.mobile-tabs').getBoundingClientRect().height),
    barCurrent: current ? label(current) : '',
    barCurrentBg: current ? getComputedStyle(current).backgroundColor : '',
  });
})()"""
# Each link inside a sentence: how it sits (inline, so its line is untouched) and how far above and below its middle a
# touch still lands on it, in quarter pixels.
INLINE_LINKS = """(() => {
  document.getAnimations().forEach(a => a.finish());
  const sheet = document.querySelector('.decide.open .case');
  return JSON.stringify([...document.querySelectorAll('main :is(p, .hint, .sub, .why) a:not(.btn)')]
  .filter(a => a.checkVisibility() && a.getClientRects().length && (!sheet || sheet.contains(a))).map(a => {
    a.scrollIntoView({block: 'center', inline: 'center'});
    const r = a.getClientRects()[0], x = r.left + r.width / 2, mid = r.top + r.height / 2;
    // The reach stops where another control begins (its own touch area): that touch is its.
    const reach = dir => {
      let d = 0;
      for (; d < 60; d += .25) {
        const hit = document.elementFromPoint(x, mid + dir * (d + .25));
        if (a.contains(hit)) continue;
        const other = hit && hit.closest('a, button, summary, input, select, textarea, label');
        return other ? 60 : d;
      }
      return d;
    };
    return {label: a.textContent.trim().slice(0, 40), display: getComputedStyle(a).display, height: r.height,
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
            chrome.send("Emulation.setTouchEmulationEnabled", {"enabled": True}, page.session)  # a finger: (pointer: coarse)
            for name in names:
                url = (pages / f"{name}.html").as_uri()
                chrome.send("Page.navigate", {"url": url}, page.session)
                page.wait(f"location.href === {json.dumps(url)} && document.readyState === 'complete'")
                # FRAME reads the page as it arrives: BUTTONS and INLINE_LINKS scroll each target into view.
                seen[name] = {"width": page.eval("Math.max(document.documentElement.scrollWidth, document.body.scrollWidth)"),
                              "tabs": page.eval("document.querySelectorAll('.tabs a').length"),
                              "frame": json.loads(page.eval(FRAME)),
                              "cut": json.loads(page.eval(CUT_TABS)),
                              "buttons": json.loads(page.eval(BUTTONS)),
                              "links": json.loads(page.eval(INLINE_LINKS)),
                              "coarse": page.eval("matchMedia('(pointer: coarse)').matches")}
        finally:
            chrome.close()
        return seen
    finally:
        shutil.rmtree(out, ignore_errors=True)


def test_no_screen_is_wider_than_390_px_on_a_phone(phone):
    wide = {name: seen["width"] for name, seen in phone.items() if seen["width"] > WIDTH}
    assert not wide, f"wider than {WIDTH}px: {wide}"


def test_a_phone_shows_every_tab_of_a_strip_whole(phone):
    # the evaluation is on by default, so Decidir always has the map among its three views, its widest strip
    assert phone["decidir-mapa"]["tabs"] == phone["decidir-todas"]["tabs"] >= 3
    cut = {name: seen["cut"] for name, seen in phone.items() if seen["cut"]}
    assert not cut, f"tabs cut off at {WIDTH}px: {cut}"


def test_the_phone_frame_has_the_mark_icons_and_one_strip_of_views(phone):
    shells = {name: seen["frame"] for name, seen in phone.items() if seen["frame"]["shell"]}
    assert len(shells) > 10
    for name, frame in shells.items():
        assert frame["topMark"] or frame["topBack"], name
        assert frame["barIcons"] == [[22, 22]] * 3, (name, frame["barIcons"])
        assert frame["barLabels"] == ["Oportunidades", "Historial", "Biblioteca"], name
        assert frame["topActRight"] is None or frame["topActRight"] <= 12, name
        assert 56 <= frame["barHeight"] <= 58, (name, frame["barHeight"])
        assert frame["viewsTabs"] == 0, name
    # the moment's views are one compact segmented control; the screen's own filter stays underline tabs
    assert shells["decidir-todas"]["viewsSegments"] == ["Todas"]
    assert shells["decidir-todas"]["viewsGap"] >= 4  # a count sits off its label
    assert shells["inicio"]["viewsSegments"] == ["Panorama"]  # the home opens on Panorama
    for name, frame in shells.items():  # one row that scrolls sideways, never a second line, the current view (Todas, the last) in sight
        assert all(n == 1 for n in frame["viewsLines"]) and all(frame["viewsCurrentInSight"]), (name, frame["viewsLines"])
    assert shells["en-curso"]["viewsSegments"] == ["En curso"]
    assert shells["historial"]["viewsSegments"] == ["Historial"]
    assert shells["banco"]["viewsSegments"] == ["Historias"]
    assert shells["inicio"]["barCurrent"] == "Oportunidades"
    assert shells["inicio"]["barCurrentBg"] == "rgba(0, 0, 0, 0)"  # current item in --bar, no filled pill


def test_the_phone_answers_its_inner_pages_with_a_way_back_and_less_chrome(phone):
    shells = {name: seen["frame"] for name, seen in phone.items() if seen["frame"]["shell"]}
    assert shells["vacante-decidir"]["topBack"] == "‹ Todas"
    for name in ("vacante-preparando", "vacante-abre", "vacante-confirma", "vacante-entrevista"):
        assert shells[name]["topBack"] == "‹ En curso", name
    for name in ("vacante-decidir", "vacante-preparando", "vacante-abre", "vacante-confirma", "vacante-entrevista"):
        frame = shells[name]
        assert frame["topTitle"], name
        assert not frame["parentLink"], name  # the Mac's quiet link stays off the phone
        assert frame["topActRight"] is not None and frame["topActRight"] <= 12, name  # actions keep the right edge
        assert frame["viewsSegments"] == [], name  # an inner page hides the views strip
    assert not shells["vacante-preparando"]["topTitleShown"]  # the title leaves the bar when it does not fit
    # Decidir drops its repeated heading and folds its grouping into one control; the deck has no grouping
    assert not shells["decidir-todas"]["decideHead"] and not shells["por-decidir"]["decideHead"]
    assert shells["decidir-todas"]["groupbyPhone"] and not shells["decidir-todas"]["groupbySegmented"]
    assert shells["decidir-todas"]["groupbyLabel"] == "Agrupar: Empresa ▾"
    assert not shells["por-decidir"]["groupbyPhone"]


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


def test_a_link_inside_a_sentence_sits_on_its_line_and_is_44_px_to_a_finger(phone):
    assert all(seen["coarse"] for seen in phone.values())
    links = [link for seen in phone.values() for link in seen["links"]]
    assert len(links) >= 15  # a floor, so a measure that reads no link cannot pass
    off_line = {name: sorted({link["label"] for link in seen["links"] if link["display"] != "inline"})
                for name, seen in phone.items()}
    assert not any(off_line.values()), f"links in a sentence that are boxes, not words on the line: {off_line}"
    missed = {name: sorted({f'{link["label"]} ({link["above"]:g} above, {link["below"]:g} below)' for link in seen["links"]
                            if link["above"] + link["below"] < 43 or min(link["above"], link["below"]) < link["height"] / 2 - 1})
              for name, seen in phone.items()}
    assert not any(missed.values()), f"links in a sentence a finger reaches over less than 44px: {missed}"
