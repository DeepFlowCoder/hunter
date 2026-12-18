"""Hunter answers every press (part respuesta-al-toque of the UX audit): a press has a hover and a pressed state, a form
is sent once and shows it is working, a saved form keeps the person's place and says its result where they pressed, the
focus ring is Hunter's green, and page changes cross-fade. All of it off under prefers-reduced-motion.

Intent source: the goal of the part (hover, pressed and busy states; a form cannot be sent twice; view
transitions and short entries, off under reduced motion; green focus; the result where the person pressed). Runs the
real app and a headless Chrome over the synthetic search; skips without Chrome.
"""
import threading
import time

import pytest

from tests.chrome_pipe import Chrome, needs_chrome
from tests.test_app import _db, _key, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tooling import settings_ui

pytestmark = needs_chrome
APPLY_ROLE = "Senior Program Manager, Operations"


@pytest.fixture
def chrome_page(running, tmp_path):
    # Linux headless Chrome reports no hover and no fine pointer, so the @media (hover:hover) rules never match there;
    # this instance advertises the desktop mouse these tests describe (hover: hover, pointer: fine).
    chrome = Chrome(tmp_path / "profile", extra=(
        "--blink-settings=primaryHoverType=2,availableHoverTypes=2,primaryPointerType=4,availablePointerTypes=4",))
    page = chrome.open("about:blank")
    chrome.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 700, "deviceScaleFactor": 1, "mobile": False},
                page.session)
    # A machine with Reduce Motion on would start every check on the reduced-motion paths; tests that check them set
    # the media feature themselves.
    chrome.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "no-preference"}]},
                page.session)
    chrome.send("Page.navigate", {"url": f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"},
                page.session)
    page.wait("document.readyState === 'complete'")
    yield chrome, page
    chrome.close()


def go(page, path):
    page.eval("window.stale = true")
    # The navigation starts after this eval's answer, so Chrome cannot abort the reply with "target navigated".
    page.eval(f"setTimeout(() => {{ location.href = {path!r}; }}, 0)")
    page.wait("!window.stale && document.readyState === 'complete'")


def mouse(chrome, page, kind, x, y):
    chrome.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "buttons": 1 if kind != "mouseMoved" else 0,
                                             "clickCount": 1}, page.session)


def show(page, selector):
    """Scroll an element to the middle of the window and let the scroll settle, so its coordinates hold."""
    page.eval(f"document.querySelector({selector!r}).scrollIntoView({{block: 'center'}})")
    time.sleep(0.4)


def centre(page, selector):
    return page.eval(f"(() => {{ const r = document.querySelector({selector!r}).getBoundingClientRect(); "
                     "return [r.left + r.width / 2, r.top + r.height / 2]; })()")


def test_a_press_has_a_hover_fill_and_a_pressed_scale_and_stays_still_under_reduced_motion(chrome_page):
    chrome, page = chrome_page
    go(page, "/ajustes")
    button = "form[action='/ajustes/vistas'] button"
    show(page, button)
    at_rest = page.eval(f"getComputedStyle(document.querySelector({button!r})).backgroundColor")
    x, y = centre(page, button)
    mouse(chrome, page, "mouseMoved", x - 20, y)  # headless Chrome needs a move into the button before :hover holds
    mouse(chrome, page, "mouseMoved", x, y)
    time.sleep(0.4)
    hovered = page.eval(f"getComputedStyle(document.querySelector({button!r})).backgroundColor")
    assert hovered != at_rest  # a flat fill, no shadow
    assert page.eval(f"getComputedStyle(document.querySelector({button!r})).boxShadow") == "none"
    mouse(chrome, page, "mousePressed", x, y)
    time.sleep(0.4)
    assert page.eval(f"getComputedStyle(document.querySelector({button!r})).transform") == "matrix(0.97, 0, 0, 0.97, 0, 0)"
    mouse(chrome, page, "mouseMoved", 5, 5)  # let go elsewhere: no click, no send
    mouse(chrome, page, "mouseReleased", 5, 5)
    chrome.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]}, page.session)
    mouse(chrome, page, "mouseMoved", x, y)
    mouse(chrome, page, "mousePressed", x, y)
    time.sleep(0.4)
    assert page.eval(f"getComputedStyle(document.querySelector({button!r})).transform") == "none"
    assert page.eval(f"getComputedStyle(document.querySelector({button!r})).transitionDuration") == "0s"
    mouse(chrome, page, "mouseMoved", 5, 5)
    mouse(chrome, page, "mouseReleased", 5, 5)


def test_the_frame_keeps_its_layer_in_a_page_change_and_the_cross_fade_stops_under_reduced_motion(chrome_page):
    chrome, page = chrome_page
    go(page, "/proceso")
    names = "[...document.querySelectorAll('nav.side, .topbar, .mobile-tabs')].map(e => getComputedStyle(e).viewTransitionName)"
    assert page.eval(names) == ["frame-side", "frame-top", "frame-tabs"]
    walk = ("(function walk(rules) { return [...rules].some(r => r.cssText.startsWith('@view-transition') || "
            "(r.cssRules && walk(r.cssRules))); })([...document.styleSheets].flatMap(s => [...s.cssRules]))")
    assert page.eval(walk)  # the opt-in for cross-document navigations is in the sheet
    chrome.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]}, page.session)
    assert page.eval(names) == ["none", "none", "none"]  # no layers, so the browser has nothing to move


def test_focus_is_hunters_green_on_a_field_and_a_moved_focus_draws_no_ring(chrome_page):
    chrome, page = chrome_page
    go(page, "/ajustes")
    bar = page.eval("getComputedStyle(document.documentElement).getPropertyValue('--bar')")
    rgb = page.eval(f"(() => {{ const d = document.createElement('i'); d.style.color = {bar!r}; document.body.append(d); "
                    "const c = getComputedStyle(d).color; d.remove(); return c; })()")
    page.eval("document.body.insertAdjacentHTML('beforeend', '<input id=probe>')")
    chrome.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9}, page.session)
    page.eval("document.getElementById('probe').focus()")
    chrome.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9}, page.session)
    time.sleep(0.4)  # the ring fades in over 120 ms
    style = page.eval("(() => { const s = getComputedStyle(document.getElementById('probe')); "
                      "return [s.borderTopColor, s.outlineStyle, s.boxShadow]; })()")
    assert style[0] == rgb and style[1] == "none" and style[2] != "none"
    assert page.eval("(() => { const m = document.querySelector('main'); m.focus(); "
                     "return getComputedStyle(m).outlineStyle; })()") == "none"


def test_a_form_goes_once_shows_it_is_working_and_comes_back_where_it_was_with_its_note_beside_it(running, chrome_page, monkeypatch):
    chrome, page = chrome_page
    sent, release = [], threading.Event()

    def save(order, group):
        sent.append((order, group))
        release.wait(5)

    monkeypatch.setattr(settings_ui.vistas, "save", save)
    go(page, "/ajustes")
    button = "form[action='/ajustes/vistas'] button"
    show(page, button)
    before = page.eval("scrollY")
    assert before > 0
    # The page is blocked from the first press until the server answers, so what it shows meanwhile is written to the
    # session where the next page can read it.
    page.eval(f"""document.addEventListener('submit', () => setTimeout(() => {{
      const b = document.querySelector({button!r});
      sessionStorage.setItem('probe', JSON.stringify([b.getAttribute('aria-busy'), b.classList.contains('working'), b.textContent]));
    }}, 400))""")
    page.eval(f"""(() => {{ const b = document.querySelector({button!r}); b.form.requestSubmit(b); setTimeout(() => b.form.requestSubmit(b), 300); }})()""")  # a second press while the first waits
    time.sleep(1.2)
    release.set()
    page.wait("document.querySelector('form[action=\"/ajustes/vistas\"] + .flash')")
    assert page.eval("sessionStorage.getItem('probe')") == '["true",true,"Guardar"]'  # busy, with its ring and its label
    assert len(sent) == 1
    assert abs(page.eval("scrollY") - before) < 40
    assert page.eval("document.querySelector('form[action=\"/ajustes/vistas\"] + .flash').getAttribute('role')") == "status"
    assert page.eval("document.querySelector('main > .flash')") is None  # the note is no longer at the top


def test_an_answered_conversacion_card_says_its_result_in_its_own_words_where_the_card_was(running, chrome_page):
    chrome, page = chrome_page
    b = running.browser
    key = _key(running, APPLY_ROLE)
    assert b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar"})[0] == 303
    go(page, "/")
    card = "article[data-card=sent]"
    assert page.eval(f"Boolean(document.querySelector({card!r}))")
    show(page, card)
    x, y = centre(page, f"{card} form[action='/etapa'] button")
    mouse(chrome, page, "mouseMoved", x, y)
    mouse(chrome, page, "mousePressed", x, y)
    mouse(chrome, page, "mouseReleased", x, y)
    page.wait("document.querySelector('main > .flash, .dcard ~ .flash, .flash + .dcard')")
    note = page.eval("(() => { const n = document.querySelector('.flash'); return [n.textContent, n.getAttribute('role'), "
                     "n.parentElement.tagName]; })()")
    company = _db(running, "SELECT company FROM opportunities WHERE title=?", (APPLY_ROLE,))[0][0]
    assert note[0] == f"Anotado: la enviaste a {company}." and note[1] == "status"
    # the note stands in the cards' own column, beside the next card, not above everything
    assert page.eval("(() => { const n = document.querySelector('.flash'); "
                     "return [n.previousElementSibling, n.nextElementSibling].some(e => e && e.classList.contains('dcard')); })()")


def test_a_checkbox_and_a_radio_draw_the_green_ring_when_focused_by_keyboard(chrome_page):
    chrome, page = chrome_page
    go(page, "/ajustes")
    bar = page.eval("(() => { const d = document.createElement('i'); d.style.color = getComputedStyle(document.documentElement)"
                    ".getPropertyValue('--bar'); document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; })()")
    page.eval("document.body.insertAdjacentHTML('beforeend', '<input type=checkbox id=c1><input type=radio id=r1>')")
    chrome.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9}, page.session)
    for field in ("c1", "r1"):
        page.eval(f"document.getElementById({field!r}).focus()")
        style = page.eval(f"(() => {{ const s = getComputedStyle(document.getElementById({field!r})); "
                          "return [s.outlineStyle, s.outlineColor, s.outlineWidth]; })()")
        assert style == ["solid", bar, "2px"], field
    chrome.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9}, page.session)


@pytest.mark.parametrize("path,link", [("/ajustes", "nav.side a:not([aria-current]):not(.add)"),
                                       ("/decidir?vista=todas", ".tabs:not(.views) a:not([aria-current])"),
                                       ("/", "a.row-link")])
def test_a_press_on_a_tab_is_answered_with_a_flat_fill_even_under_reduced_motion(chrome_page, path, link):
    chrome, page = chrome_page
    chrome.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]}, page.session)
    go(page, path)
    x, y = centre(page, link)
    at_rest = page.eval(f"getComputedStyle(document.querySelector({link!r})).backgroundColor")
    mouse(chrome, page, "mouseMoved", x - 5, y)
    mouse(chrome, page, "mouseMoved", x, y)
    mouse(chrome, page, "mousePressed", x, y)
    mouse(chrome, page, "mouseMoved", 700, 400)  # off the tab but still held: it is pressed, no longer hovered
    time.sleep(0.2)
    assert page.eval(f"document.querySelector({link!r}).matches(':active:not(:hover)')")
    assert page.eval(f"getComputedStyle(document.querySelector({link!r})).backgroundColor") != at_rest
    mouse(chrome, page, "mouseReleased", 700, 400)  # let go elsewhere: no click


@pytest.mark.parametrize("path", ["/perfil/encuesta", "/bienvenida?paso=3&base=ops"])
def test_a_full_screen_page_refuses_a_second_send_of_its_form(chrome_page, path):
    chrome, page = chrome_page
    go(page, path)
    assert page.eval("document.body.classList.contains('focus')"), path
    seen = page.eval("""(() => {
      const form = [...document.forms].find(f => f.method === 'post' && f.querySelector('button:not([type=button]), input[type=submit]') && !f.querySelector('input[type=file]'));
      form.querySelectorAll('[required]').forEach(f => { if (!f.value) f.value = f.tagName === 'SELECT' ? f.options[1].value : 'x'; });
      const log = [];
      window.addEventListener('submit', e => { log.push(e.defaultPrevented); e.preventDefault(); });
      form.requestSubmit(); form.requestSubmit();
      return log;
    })()""")
    assert seen == [False, True]  # the first goes (held back here by the probe), the second is refused


def test_a_note_that_cannot_go_beside_its_form_stays_at_the_top_in_view(running, chrome_page, monkeypatch):
    chrome, page = chrome_page
    monkeypatch.setattr(settings_ui.vistas, "save", lambda order, group: None)
    go(page, "/ajustes")
    button = "form[action='/ajustes/vistas'] button"
    show(page, button)
    # the form is not there after the save (its place record names another action)
    page.eval("""addEventListener('submit', () => {
      const kept = JSON.parse(sessionStorage.getItem('lugar')); kept.action = '/otra'; sessionStorage.setItem('lugar', JSON.stringify(kept));
    })""")
    x, y = centre(page, button)
    mouse(chrome, page, "mouseMoved", x, y)
    mouse(chrome, page, "mousePressed", x, y)
    mouse(chrome, page, "mouseReleased", x, y)
    page.wait("document.querySelector('main > .flash')")
    time.sleep(0.4)
    assert page.eval("scrollY") == 0
    assert page.eval("(() => { const r = document.querySelector('.flash').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()")


def test_a_save_from_the_interview_menu_leaves_the_dropdown_closed_with_its_note_at_the_top(running, chrome_page):
    chrome, page = chrome_page
    key = _key(running, APPLY_ROLE)
    go(page, "/preparar?k=" + key.replace(" ", "%20"))
    button = "details.menu form[action='/preparar/guardar'] button"
    page.eval("document.querySelector('details.menu').open = true")
    show(page, button)
    x, y = centre(page, button)
    mouse(chrome, page, "mouseMoved", x, y)
    mouse(chrome, page, "mousePressed", x, y)
    mouse(chrome, page, "mouseReleased", x, y)
    page.wait("document.querySelector('.flash')")
    time.sleep(0.3)
    assert page.eval("[document.querySelector('.flash').classList.contains('err'), document.querySelector('details.menu').open, "
                     "Boolean(document.querySelector('.flash').closest('details')), scrollY]") == [False, False, False, 0]


def test_a_form_that_answers_with_a_file_lets_go_after_4_seconds(chrome_page):
    chrome, page = chrome_page
    chrome.send("Browser.setDownloadBehavior", {"behavior": "deny"})
    go(page, "/ajustes")
    form = "form[action='/ajustes/exportar']"
    show(page, form + " button")
    x, y = centre(page, form + " button")
    mouse(chrome, page, "mouseMoved", x, y)
    mouse(chrome, page, "mousePressed", x, y)
    mouse(chrome, page, "mouseReleased", x, y)
    time.sleep(0.5)
    assert page.eval(f"[location.pathname, document.querySelector({form!r}).dataset.sending]") == ["/ajustes", "1"]
    time.sleep(4)
    assert page.eval(f"[document.querySelector({form!r}).dataset.sending, document.querySelector({form!r} + ' button').hasAttribute('aria-busy')]") == [None, False]


def test_a_page_restored_from_the_back_forward_cache_shows_its_buttons_as_they_were(chrome_page):
    chrome, page = chrome_page
    go(page, "/ajustes")
    assert page.eval("""(() => {
      const form = document.querySelector("form[action='/ajustes/vistas']"), button = form.querySelector('button');
      form.dataset.sending = '1'; button.setAttribute('aria-busy', 'true'); button.classList.add('working');
      dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}));
      return [form.dataset.sending, button.hasAttribute('aria-busy'), button.classList.contains('working')];
    })()""") == [None, False, False]


def test_a_stage_move_on_the_role_page_leaves_the_menu_of_next_steps_closed_with_its_note_after_it(running, chrome_page):
    chrome, page = chrome_page
    b = running.browser
    key = _key(running, APPLY_ROLE)
    b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar"})
    b.post("/etapa", {"csrf": b.csrf(), "k": key, "etapa": "Applied", "actual": "To Apply"})
    b.post("/etapa", {"csrf": b.csrf(), "k": key, "etapa": "Phone Screen", "actual": "Applied"})
    go(page, "/vacante?k=" + key.replace(" ", "%20").replace(",", "%2C"))
    button = "details.stage-menu form button"
    page.eval("document.querySelector('details.stage-menu').open = true")
    show(page, button)
    x, y = centre(page, button)
    mouse(chrome, page, "mouseMoved", x, y)
    mouse(chrome, page, "mousePressed", x, y)
    mouse(chrome, page, "mouseReleased", x, y)
    page.wait("document.querySelector('.flash')")
    time.sleep(0.3)
    assert page.eval("[document.querySelector('.flash').classList.contains('err'), document.querySelector('details.stage-menu').open, "
                     "document.querySelector('details.stage-menu').nextElementSibling === document.querySelector('.flash')]") \
        == [False, False, True]
