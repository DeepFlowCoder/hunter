"""Decidir's map in real Chrome: a click chooses a quadrant, a click or tap on a dot opens its card, and without script
the same page still works.

Intent source: the approved plan of the third UX wave, part «Mapa con clic»: on the Mac a click on a quadrant chooses it
and shows its list beside the plot (the page used to stack the lists of all four); a click on a dot marks it, chooses
its quadrant, highlights its row and opens a small card with the name, role fit, learning and «Abrir el caso»; pointing
at a dot shows its name; on the phone a tap opens that card instead of leaving, with 44 px to touch around each dot and
the quadrants as buttons with their name; without script the quadrants are links (?cuadrante=) and the dots links to the
case. The fit readings come from a stand-in at score_row (as tests/measure_ux.py does), spread over the four quadrants:
the evaluation itself is covered where it is read. Skips without Chrome.
"""
import time

import pytest

from tests.chrome_pipe import Chrome, needs_chrome, settle_page
from tooling import app_core, role_fit

pytestmark = needs_chrome

# (role, strengths, learning) readings, one per quadrant; each cycle moves a little so dots do not sit on one another.
SPREAD = {"tr": (0.9, 0.8, 0.8), "br": (0.9, 0.8, 0.1), "tl": (0.2, 0.2, 0.9), "bl": (0.1, 0.1, 0.1)}


@pytest.fixture
def mapa(running, tmp_path, monkeypatch):
    """(open(width, height, mobile), page, chrome): the map of the running app over roles spread in every quadrant."""
    real, seen = app_core.score_row, {}

    def with_fit(row, profiles, **kw):
        jd, res = real(row, profiles, **kw)
        n = seen.setdefault(row["key"], len(seen))
        role, strengths, learning = SPREAD[list(SPREAD)[n % 4]]
        shift = 0.03 * (n // 4)
        res["final_score"], res["recommendation"] = 85, "APPLY"  # every role passes the threshold, so Decidir lists it
        res["fit"] = {"status": "ok", "maxima": {"role": 30, "strengths": 25, "learning": 15},
                      "parts": {"role": role - shift, "strengths": strengths - shift, "learning": learning + shift / 2}}
        return jd, res
    monkeypatch.setattr(app_core, "score_row", with_fit)
    role_fit.set_enabled(True)
    # A headless Chrome reports no hover and no fine pointer; the mouse of a Mac has both.
    chrome = Chrome(tmp_path / "profile", extra=("--blink-settings=primaryHoverType=2,availableHoverTypes=2,"
                                                  "primaryPointerType=4,availablePointerTypes=4",))
    try:
        page = chrome.open("about:blank")
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")

        def open_map(width=1280, height=900, mobile=False, query=""):
            chrome.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1,
                                                               "mobile": mobile}, page.session)
            if mobile:
                chrome.send("Emulation.setTouchEmulationEnabled", {"enabled": True}, page.session)
            page.navigate(f"http://127.0.0.1:{running.app.port}/decidir?vista=mapa{query}")
            settle_page(page)
            page.eval("window.sameDocument = true")
            return page
        yield open_map, page, chrome
    finally:
        chrome.close()


def center_of(page, selector):
    """The middle of the first element matching `selector` that is really on top at that point, as [x, y, id]."""
    return page.eval("""(() => { for (const el of document.querySelectorAll(%r)) {
      const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
      const top = document.elementFromPoint(x, y);
      if (r.width && top && (top === el || el.contains(top))) return [x, y, el.id]; } return null; })()""" % selector)


def mouse(chrome, page, kind, x, y):
    chrome.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "buttons": 1 if kind != "mouseMoved" else 0,
                                             "clickCount": 1}, page.session)


def click(chrome, page, x, y):
    mouse(chrome, page, "mouseMoved", x, y)
    mouse(chrome, page, "mousePressed", x, y)
    mouse(chrome, page, "mouseReleased", x, y)


def tap(chrome, page, x, y):
    chrome.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]}, page.session)
    chrome.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []}, page.session)


def visible_lists(page):
    return page.eval("[...document.querySelectorAll('.qlist')].filter(l => !l.hidden && l.offsetParent).map(l => l.dataset.q)")


def test_a_click_on_a_quadrant_shows_its_list_beside_the_plot(mapa):
    open_map, page, chrome = mapa
    open_map()
    assert visible_lists(page) == ["tr"]
    box = page.eval("(() => { const p = document.querySelector('.qplot').getBoundingClientRect(),"
                    " l = document.querySelector('.qlist:not([hidden])').getBoundingClientRect();"
                    " return {plotRight: p.right, listLeft: l.left, plotBottom: p.bottom, listTop: l.top}; })()")
    assert box["listLeft"] >= box["plotRight"] and box["listTop"] < box["plotBottom"]  # beside it, not under it
    x, y, _ = center_of(page, ".qq.tl")
    click(chrome, page, x + 40, y + 60)  # an empty spot of «Apuesta de aprendizaje», clear of its dots
    page.wait("document.querySelector('.qlist[data-q=tl]:not([hidden])')")
    assert visible_lists(page) == ["tl"]
    assert page.eval("window.sameDocument") is True  # chosen in place, no new page
    assert page.eval("location.search") == "?vista=mapa&cuadrante=tl"
    assert page.eval("document.querySelector('.qq.tl').getAttribute('aria-pressed')") == "true"
    assert page.eval("document.querySelector('.qq.tr').getAttribute('aria-pressed')") == "false"
    # the page is as tall as the plot and one list, never the four lists one under the other
    assert page.eval("document.documentElement.scrollHeight") < 2200


def test_a_click_on_a_dot_marks_it_chooses_its_quadrant_and_opens_its_card_instead_of_leaving(mapa):
    open_map, page, chrome = mapa
    open_map()
    x, y, dot = center_of(page, ".qq.bl ~ .pt[data-q=bl]")
    click(chrome, page, x, y)
    page.wait("!document.querySelector('.qcard').hidden")
    assert page.eval("window.sameDocument") is True and visible_lists(page) == ["bl"]
    assert page.eval("document.getElementById(%r).classList.contains('sel')" % dot)
    card = page.eval("(() => { const c = document.querySelector('.qcard'), d = document.getElementById(%r);"
                     " return {text: c.innerText, href: c.querySelector('a').getAttribute('href'),"
                     " label: c.querySelector('a').textContent, dotHref: d.getAttribute('href'), name: d.dataset.n,"
                     " row: [...document.querySelectorAll('.qlist li.on a')].map(a => a.getAttribute('href')),"
                     " inside: c.getBoundingClientRect().left >= document.querySelector('.qarea').getBoundingClientRect().left}; })()" % dot)
    assert card["label"] == "Abrir el caso" and card["href"] == card["dotHref"] and card["row"] == [card["dotHref"]]
    assert card["name"] in card["text"] and "rol 10 · aprendizaje 10" in card["text"] and card["inside"]
    chrome.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27},
                page.session)
    page.wait("document.querySelector('.qcard').hidden")
    assert page.eval("document.querySelector('.pt.sel')") is None and page.eval("document.querySelector('.qlist li.on')") is None


def test_pointing_at_a_dot_shows_its_name(mapa):
    open_map, page, chrome = mapa
    open_map()
    x, y, dot = center_of(page, ".pt")
    mouse(chrome, page, "mouseMoved", x, y)
    page.wait("getComputedStyle(document.getElementById(%r).querySelector('.tip')).display === 'block'" % dot)
    shown = page.eval("document.getElementById(%r).querySelector('.tip').textContent" % dot)
    assert shown == page.eval("document.getElementById(%r).dataset.n + ' · ' + document.getElementById(%r).dataset.t" % (dot, dot))


def test_on_the_phone_a_tap_opens_the_card_and_every_dot_has_44_px_to_touch(mapa):
    open_map, page, chrome = mapa
    open_map(width=390, height=844, mobile=True)
    sizes = page.eval("[...document.querySelectorAll('.pt')].map(p => { const r = p.getBoundingClientRect();"
                      " return [Math.round(r.width), Math.round(r.height)]; })")
    assert sizes and all(w >= 44 and h >= 44 for w, h in sizes)
    quads = page.eval("[...document.querySelectorAll('.qq')].map(q => [q.getAttribute('role'), q.getAttribute('aria-label'),"
                      " q.textContent])")
    assert len(quads) == 4 and all(role == "button" and label.startswith(text) for role, label, text in quads)
    x, y, dot = center_of(page, ".pt")
    tap(chrome, page, x, y)
    page.wait("!document.querySelector('.qcard').hidden")
    assert page.eval("window.sameDocument") is True and page.eval("location.pathname") == "/decidir"
    assert page.eval("document.getElementById(%r).classList.contains('sel')" % dot)
    fits = page.eval("(() => { const r = document.querySelector('.qcard').getBoundingClientRect();"
                     " return r.left >= 0 && r.right <= innerWidth; })()")
    assert fits and page.eval("document.documentElement.scrollWidth <= innerWidth")


def nodes(chrome, page, selector):
    """[(attributes, (x, y) middle of its box)] read through the DOM, since a page without script answers no evaluation."""
    root = chrome.send("DOM.getDocument", {"depth": 0}, page.session)["root"]["nodeId"]
    out = []
    for node in chrome.send("DOM.querySelectorAll", {"nodeId": root, "selector": selector}, page.session)["nodeIds"]:
        flat = chrome.send("DOM.getAttributes", {"nodeId": node}, page.session)["attributes"]
        try:
            quad = chrome.send("DOM.getBoxModel", {"nodeId": node}, page.session)["model"]["border"]
        except Exception:  # a hidden element has no box
            quad = None
        out.append((dict(zip(flat[::2], flat[1::2])), quad and ((quad[0] + quad[4]) / 2, (quad[1] + quad[5]) / 2)))
    return out


def test_without_script_quadrants_are_links_and_dots_open_the_case(mapa, running):
    open_map, page, chrome = mapa
    chrome.send("Emulation.setScriptExecutionDisabled", {"value": True}, page.session)
    chrome.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 900, "deviceScaleFactor": 1, "mobile": False},
                page.session)
    page.navigate(f"http://127.0.0.1:{running.app.port}/decidir?vista=mapa")
    time.sleep(0.5)  # the page's view transition ends before a click can reach it
    quads = nodes(chrome, page, "a.qq")
    assert len(quads) == 4 and all(a.get("aria-label") and a["href"] for a, _ in quads)
    assert [a["data-q"] for a, _ in quads if a.get("aria-current") == "true"] == ["tr"]
    dots = nodes(chrome, page, "a.pt")
    assert dots and all(a.get("aria-label") and a["href"] for a, _ in dots)
    assert [a["data-q"] for a, _ in nodes(chrome, page, ".qlist") if "hidden" not in a] == ["tr"]
    (_, (x, y)) = next(q for q in quads if q[0]["data-q"] == "bl")
    page.goes(lambda: click(chrome, page, x + 40, y + 60))
    time.sleep(0.5)
    assert chrome.send("Target.getTargetInfo", {"targetId": page.target})["targetInfo"]["url"].endswith(
        "/decidir?vista=mapa&cuadrante=bl")
    assert [a["data-q"] for a, _ in nodes(chrome, page, ".qlist") if "hidden" not in a] == ["bl"]
    (attrs, (x, y)) = next(d for d in nodes(chrome, page, "a.pt") if d[0]["data-q"] == "bl")
    page.goes(lambda: click(chrome, page, x, y))
    assert "&caso=" in chrome.send("Target.getTargetInfo", {"targetId": page.target})["targetInfo"]["url"]
