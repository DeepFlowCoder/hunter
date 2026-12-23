"""The deck in a real browser: drags, keys, undo, the waits and the gates, against the running app.

Intent source: the approved plan of the deck, whose gestures are right = Postular, left = Descartar, up = En 7 días by
pointer drag, three buttons and arrow keys, a trackpad that decides nothing, 8 s before a decision is sent with
Deshacer in that time, pagehide sending what waits, and a plain form without JavaScript. What waits when the page
closes reaches the server in the order chosen, each decision once, in one request inside keepalive's 64 KiB (the
ordered close the deck first left out). Skips without Chrome.
"""
import json
import sqlite3
import threading
import time
import urllib.parse

import pytest

from tests.chrome_pipe import Chrome, needs_chrome, settle_page
from tests.test_app import _confirm_referral, _db, _key, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_grouping import _apply_elsewhere
from tooling import app_core, applications, deck_ui

pytestmark = needs_chrome
APPLY_ROLE, CONSIDER_ROLE = "Senior Program Manager, Operations", "Operations Manager"


@pytest.fixture
def deck(running, tmp_path):
    """(page, chrome) on Por decidir at 1280x800, the deck waiting 0.4 s instead of 8 s before it sends."""
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False},
                    page.session)
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")
        running.chrome, running.page = chrome, page
        yield lambda: load(running)
    finally:
        chrome.close()


def load(env, wait_ms=400):
    page = env.page
    page.navigate(f"http://127.0.0.1:{env.app.port}/?carril=decidir")
    page.wait("document.getElementById('deck') && document.getElementById('deck').classList.contains('live')")
    settle_page(page)
    page.eval(f"document.getElementById('deck').dataset.wait = {wait_ms}")
    return page


def top_title(page):
    return page.eval("(document.querySelector('.deck-card[data-depth=\"0\"]:not([data-leaving]) .deck-title') || {}).textContent")


def drag(env, dx, dy, steps=8, pause=0.02):
    """A real pointer drag from the middle of the top card, by Chrome's own input events.

    `pause` is the wait between moves: together with the distance it sets the release speed a quick flick decides on.
    """
    page, chrome = env.page, env.chrome
    r = page.eval("(() => { const r = document.querySelector('.deck-card[data-depth=\"0\"] .deck-title').getBoundingClientRect();"
                  " return [r.left + 20, r.top + 5]; })()")
    x, y = r

    def mouse(kind, px, py):
        chrome.send("Input.dispatchMouseEvent", {"type": kind, "x": px, "y": py, "button": "left", "buttons": 1,
                                                 "clickCount": 1}, page.session)
    mouse("mouseMoved", x, y)
    mouse("mousePressed", x, y)
    for i in range(1, steps + 1):
        mouse("mouseMoved", x + dx * i / steps, y + dy * i / steps)
        if pause:
            time.sleep(pause)
    mouse("mouseReleased", x + dx, y + dy)
    time.sleep(0.32)  # the card's flight is 0.25 s


def flick(env, dx, steps=2, stamp_step=0.01):
    """A short quick drag whose event times CDP sets, so a busy machine cannot slow its speed under 0.5 px/ms."""
    page, chrome = env.page, env.chrome
    r = page.eval("(() => { const r = document.querySelector('.deck-card[data-depth=\"0\"] .deck-title').getBoundingClientRect();"
                  " return [r.left + 20, r.top + 5]; })()")
    x, y = r
    base = time.time()
    for i in range(steps + 2):
        kind = "mousePressed" if i == 0 else "mouseReleased" if i == steps + 1 else "mouseMoved"
        px = x + dx * min(i, steps) / steps
        chrome.send("Input.dispatchMouseEvent", {"type": kind, "x": px, "y": y, "button": "left", "buttons": 1,
                                                  "clickCount": 1, "timestamp": base + i * stamp_step}, page.session)


def status(env, title):
    return _db(env, "SELECT status FROM opportunities WHERE title=?", (title,))[0][0] or None


def settle(env, title, want, timeout=5):
    deadline = time.monotonic() + timeout
    while status(env, title) != want and time.monotonic() < deadline:
        time.sleep(0.1)
    return status(env, title)


def test_three_drags_decide_and_the_requests_wait_before_they_go(deck, running):
    page = deck()
    assert page.eval("document.getElementById('deck').dataset.wait") == "400"
    assert top_title(page) == APPLY_ROLE
    drag(running, 260, 0)  # right: Postular, and the person stays in the deck
    assert top_title(page) == CONSIDER_ROLE and page.eval("location.pathname + location.search") == "/?carril=decidir"
    assert settle(running, APPLY_ROLE, "To Apply") == "To Apply"
    drag(running, 0, -240)  # up: En 7 días
    assert settle(running, CONSIDER_ROLE, "Hold") == "Hold"
    assert page.eval("location.pathname + location.search") == "/?carril=decidir" and top_title(page) is None
    assert "Viste las que había por decidir" in page.eval("document.querySelector('.deck-end').textContent")


def test_left_discards_and_a_short_drag_springs_back(deck, running):
    page = deck()
    drag(running, 40, 10)
    assert top_title(page) == APPLY_ROLE and page.eval("document.querySelector('.deck-card').style.transform") == ""
    drag(running, -260, 0)  # left: Descartar
    assert top_title(page) == CONSIDER_ROLE and settle(running, APPLY_ROLE, "Skipped") == "Skipped"
    assert status(running, CONSIDER_ROLE) is None


def test_deshacer_or_z_brings_the_newest_back_and_nothing_is_ever_sent_for_it(deck, running):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 3000")
    drag(running, 260, 0)
    drag(running, -260, 0)
    assert page.eval("document.querySelector('.deck-say').textContent").startswith("Descartada: ")
    assert page.eval("document.querySelector('.deck-why option:not([value=\"\"])') && "
                     "[...document.querySelectorAll('.deck-why option')].map(o => o.textContent).join()") == \
        "Sin indicar,sueldo,ubicación,nivel,sector,no me llama"
    page.eval("document.getElementById('deck').dispatchEvent(new KeyboardEvent('keydown', {key: 'z', bubbles: true}))")  # newest: the discard
    assert top_title(page) == CONSIDER_ROLE
    page.eval("document.querySelector('[data-undo]').click()")  # next newest: the apply
    assert top_title(page) == APPLY_ROLE
    time.sleep(3.5)  # past the wait: a decision whose timer was not cancelled would have gone by now
    assert (status(running, APPLY_ROLE), status(running, CONSIDER_ROLE)) == (None, None)


def test_pagehide_sends_what_waits_with_the_reason_chosen(deck, running):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 8000")
    drag(running, -260, 0)
    page.eval("const s = document.querySelector('.deck-why select'); s.value = 'sueldo'; s.dispatchEvent(new Event('change'))")
    page.eval("location.href = '/decidir?vista=todas'")
    assert settle(running, APPLY_ROLE, "Skipped") == "Skipped"
    assert _db(running, "SELECT reason FROM app_decisions WHERE key=?", (_key(running, APPLY_ROLE),))[0][0] == "sueldo"


def test_arrow_keys_decide_and_a_sideways_trackpad_scroll_does_nothing(deck, running):
    page = deck()
    prevented = page.eval("!document.querySelector('.deck-stage').dispatchEvent(new WheelEvent('wheel', "
                          "{deltaX: 80, deltaY: 3, bubbles: true, cancelable: true}))")
    assert prevented and top_title(page) == APPLY_ROLE
    assert page.eval("document.querySelector('.deck-stage').dispatchEvent(new WheelEvent('wheel', "
                     "{deltaX: 2, deltaY: 40, bubbles: true, cancelable: true}))")  # a vertical scroll is left alone
    page.eval("document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true}))")
    time.sleep(0.35)
    assert top_title(page) == CONSIDER_ROLE and settle(running, APPLY_ROLE, "Skipped") == "Skipped"


def test_right_on_consider_springs_back_with_the_gate_and_then_asks_for_the_reason(deck, running, monkeypatch):
    real = app_core.score_row

    def consider(row, profiles, caller=None, **memo):
        jd, res = real(row, profiles, caller, **memo)
        return jd, {**res, "recommendation": "CONSIDER", "final_score": 68.0}
    monkeypatch.setattr(app_core, "score_row", consider)
    page = deck()
    role = top_title(page)  # forcing every role to CONSIDER reorders the deck; whichever is on top is the one
    drag(running, 260, 0)
    assert top_title(page) == role and status(running, role) is None
    assert "Necesitas una referencia confirmada para postular" in page.eval("document.querySelector('.deck-gate').textContent")
    assert page.eval("document.querySelector('.deck-gate a.btn').textContent") == "Pedir referencia"
    _confirm_referral(running.browser, _key(running, role))
    page = load(running)
    drag(running, 260, 0)
    assert top_title(page) == role and page.eval("document.querySelector('.deck-gate input').maxLength") == 140
    page.eval("document.querySelector('.deck-gate button.t').click()")  # without the reason nothing leaves
    assert "razón de una línea" in page.eval("document.querySelector('.deck-gate').textContent")
    assert top_title(page) == role
    page.eval("const i = document.querySelector('.deck-gate input'); i.value = 'me la recomendó una colega'")
    page.eval("document.querySelector('.deck-gate button.t').click()")
    assert settle(running, role, "To Apply") == "To Apply"
    assert top_title(page) != role


def test_a_company_already_applied_to_asks_to_confirm_and_skip_springs_back(deck, running, monkeypatch):
    _apply_elsewhere(running, "Example Co")
    page = deck()
    assert top_title(page) == CONSIDER_ROLE  # the same-company role waits behind the rest
    drag(running, -260, 0)
    assert top_title(page) == APPLY_ROLE
    drag(running, 260, 0)
    assert top_title(page) == APPLY_ROLE and "Ya postulaste a Earlier Role" in page.eval("document.querySelector('.deck-gate').textContent")
    page.eval("document.querySelector('.deck-gate button.t').click()")
    assert status(running, APPLY_ROLE) is None and "Marca" in page.eval("document.querySelector('.deck-gate').textContent")
    page.eval("document.querySelector('.deck-gate input[type=checkbox]').checked = true")
    page.eval("document.querySelector('.deck-gate button.t').click()")
    assert settle(running, APPLY_ROLE, "To Apply") == "To Apply"


def refuse_apply_of(monkeypatch, title=None):
    """The server now finds the role under the gate (the person's profile changed under the open page)."""
    real = app_core.score_row

    def refuse(row, profiles, caller=None, **memo):
        jd, res = real(row, profiles, caller, **memo)
        return jd, ({**res, "recommendation": "SKIP"} if title in (None, row.get("title")) else res)
    monkeypatch.setattr(app_core, "score_row", refuse)


def test_a_refused_card_comes_back_as_the_server_deals_it_now(deck, running, monkeypatch):
    _db_write(running, "INSERT INTO captured_roles SELECT key, '2020-01-01', 'manual' FROM opportunities")  # listed whatever it scores
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 100")
    refuse_apply_of(monkeypatch)
    drag(running, 260, 0)
    page.wait("document.querySelector('.deck-msg')", timeout=5)
    assert top_title(page) == APPLY_ROLE and "No pasa tu puntaje mínimo" in page.eval("document.querySelector('.deck-msg').textContent")
    # the card is the server's new one: its verdict and form changed with the gate, so its only Postular is the fold's
    assert "No pasa tu puntaje mínimo" in page.eval("document.querySelector('.deck-card .deck-form').textContent")
    assert page.eval("[...document.querySelector('.deck-card .deck-form').querySelectorAll('button[value=aplicar]')]"
                     ".map(b => b.closest('details.anyway') !== null)") == [True]
    assert status(running, APPLY_ROLE) is None


def test_a_refused_role_the_list_no_longer_deals_is_not_offered_again(deck, running, monkeypatch):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 100")
    refuse_apply_of(monkeypatch)
    drag(running, 260, 0)
    page.wait("document.querySelector('.deck-say').textContent.includes('ya no aparece en Por decidir')", timeout=5)
    assert top_title(page) != APPLY_ROLE and status(running, APPLY_ROLE) is None


def test_a_failed_preparation_keeps_its_role_link_and_warning_beside_a_later_decision(deck, running, monkeypatch):
    real_prepare = applications.prepare

    def broken(row, result, today):
        if row.get("title") == APPLY_ROLE:
            secret = "/".join(("", "Users", "someone", "private", "secret"))
            raise OSError(secret + " [Errno 2] sin espacio")
        return real_prepare(row, result, today)
    monkeypatch.setattr(applications, "prepare", broken)
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 100")
    key = _key(running, APPLY_ROLE)
    drag(running, 260, 0)
    page.wait("!document.querySelector('.deck-recover').hidden")
    assert page.eval("document.querySelector('.deck-recover').getAttribute('href')") == \
        "/vacante?k=" + urllib.parse.quote(key, safe="")
    assert page.eval("document.querySelector('.deck-open').hidden") is True
    said = page.eval("document.querySelector('.deck-say').textContent")
    assert f"Postulación guardada: Example Co — {APPLY_ROLE}." in said and "No pude preparar la carpeta" in said
    drag(running, 0, -240)  # a later accepted decision's sentence goes beside the warning, not instead of it
    page.wait("document.querySelector('.deck-end').classList.contains('on')")
    page.wait(f"document.querySelector('.deck-say').textContent.includes({json.dumps(CONSIDER_ROLE)})")
    said = page.eval("document.querySelector('.deck-say').textContent")
    assert said.count("No pude preparar la carpeta") == 1 and APPLY_ROLE in said
    assert page.eval("!document.querySelector('.deck-recover').hidden")
    assert page.eval("document.querySelector('.deck-recover').getAttribute('href')") == \
        "/vacante?k=" + urllib.parse.quote(key, safe="")


def test_without_javascript_the_top_card_is_a_plain_form(deck, running):
    deck()
    running.chrome.send("Emulation.setScriptExecutionDisabled", {"value": True}, running.page.session)
    running.page.goes(lambda: running.chrome.send("Page.reload", {}, running.page.session))
    visible = json.loads(running.chrome.send("Runtime.evaluate", {"expression": """JSON.stringify(
        [...document.querySelectorAll('.deck-card')].map(c => [c.querySelector('.deck-title').textContent,
        c.offsetParent !== null, c.querySelector('form button[name=d][value=aplicar]') !== null &&
        c.querySelector('form').offsetParent !== null]))""", "returnByValue": True}, running.page.session)["result"]["value"])
    assert visible == [[APPLY_ROLE, True, True], [CONSIDER_ROLE, False, False]]


def test_reduced_motion_cuts_instead_of_moving(deck, running):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 3000")
    running.chrome.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]},
                        running.page.session)
    assert page.eval("getComputedStyle(document.querySelector('.deck-card')).transitionDuration") == "0s"
    drag(running, 260, 0)  # no flight to wait for: the next card is on top at once
    assert top_title(page) == CONSIDER_ROLE
    clicked = page.eval("(() => { document.querySelector('[data-undo]').click();"
                        " const c = document.querySelector('.deck-card[data-depth=\"0\"]');"
                        " return [c.querySelector('.deck-title').textContent, c.style.transform]; })()")
    assert clicked == [APPLY_ROLE, ""]  # the transform is read in the same frame as the click, before any move


def test_a_fast_flick_decides_while_a_short_slow_drag_springs_back(deck, running):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 100")
    drag(running, 40, 0, steps=8, pause=0.03)  # short and slow: it goes back where it was
    assert top_title(page) == APPLY_ROLE and page.eval("document.querySelector('.deck-card').style.transform") == ""
    assert status(running, APPLY_ROLE) is None
    flick(running, 80)  # short of the distance but quick: the flick decides right
    assert settle(running, APPLY_ROLE, "To Apply") == "To Apply" and top_title(page) == CONSIDER_ROLE


def test_the_card_underneath_is_visible_dimmed_and_moves_with_the_undo(deck, running):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 3000")
    behind = page.eval("(() => { const c = document.querySelector('.deck-card[data-depth=\"1\"]');"
                       " const bg = getComputedStyle(c).backgroundColor;"
                       " return [c.querySelector('.deck-title').textContent, Boolean(c.querySelector('.score')),"
                       " getComputedStyle(c.querySelector('.deck-title')).visibility, Number(getComputedStyle(c).opacity),"
                       " Number(getComputedStyle(c.querySelector('.deck-head')).opacity), bg, c.inert,"
                       " document.querySelector('.deck-card[data-depth=\"0\"]').inert]; })()")
    assert behind[0] == CONSIDER_ROLE and behind[1] and behind[2] == "visible" and behind[3] == 1
    assert 0 < behind[4] < 1 and behind[6] is True and behind[7] is False
    assert not behind[5].startswith("rgba") or behind[5].endswith(", 1)")  # the card keeps an opaque background
    stamps = page.eval("[...document.querySelectorAll('.deck-card[data-depth=\"1\"] .deck-stamp')]"
                       ".map(s => Number(getComputedStyle(s).opacity))")
    assert len(stamps) == 3 and all(v == 0 for v in stamps)  # dimming the next card never shows its stamps
    third = page.eval("(() => { const c = document.querySelector('.deck-card[data-depth=\"1\"]').cloneNode(true);"
                      " c.dataset.depth = '2'; document.querySelector('.deck-stage').append(c);"
                      " const v = getComputedStyle(c.querySelector('.deck-title')).visibility; c.remove(); return v; })()")
    assert third == "hidden"  # the third card's content stays hidden
    assert "0.25s" in page.eval("getComputedStyle(document.querySelector('.deck-card')).transitionDuration")
    drag(running, -260, 0)
    assert top_title(page) == CONSIDER_ROLE
    starts = page.eval("(() => { document.querySelector('[data-undo]').click();"
                       " return document.querySelector('.deck-card[data-depth=\"0\"]').style.transform; })()")
    assert starts != ""  # it starts where it left, read before the frame moves it back
    time.sleep(0.4)
    assert top_title(page) == APPLY_ROLE and page.eval("document.querySelector('.deck-card').style.transform") == ""


def test_the_keys_work_at_page_level_and_stay_out_of_fields(deck, running):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 3000")
    drag(running, -260, 0)  # APPLY waits as discarded; CONSIDER is still on top and the reason field is showing
    assert top_title(page) == CONSIDER_ROLE
    page.eval("document.querySelector('.deck-why select').focus()")
    assert page.eval("document.activeElement.tagName") == "SELECT"
    page.eval("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true}))")
    time.sleep(0.3)
    assert top_title(page) == CONSIDER_ROLE and status(running, CONSIDER_ROLE) is None  # the field kept its arrow
    page.eval("const nav = document.querySelector('nav.side a[href]'); nav.focus()")
    assert page.eval("Boolean(document.activeElement.closest('nav'))") is True
    page.eval("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true}))")
    time.sleep(0.3)
    assert top_title(page) == CONSIDER_ROLE and status(running, CONSIDER_ROLE) is None  # the menu kept its key too
    page.eval("document.activeElement.blur()")
    page.eval("document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true}))")
    assert top_title(page) is None and settle(running, CONSIDER_ROLE, "Skipped") == "Skipped"


def test_the_buttons_show_their_keys_on_the_mac_and_the_page_takes_them_without_a_click(deck, running):
    page = deck()
    labels = page.eval("[...document.querySelectorAll('.deck-bar button')].map(b => b.textContent.trim())")
    assert labels == ["\u2190 Descartar", "\u2191 En 7 d\u00edas", "\u2192 Postular"]
    assert page.eval("getComputedStyle(document.querySelector('.deck-bar kbd')).display") != "none"
    assert page.eval("document.activeElement === document.getElementById('deck')") is False
    page.eval("document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowUp', bubbles: true}))")
    time.sleep(0.35)
    assert top_title(page) == CONSIDER_ROLE and settle(running, APPLY_ROLE, "Hold") == "Hold"


def test_the_phone_shows_the_touch_hint_once_and_hides_it_when_the_deck_is_empty(deck, running, monkeypatch):
    page = deck()
    running.chrome.send("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True},
                        page.session)
    page.navigate(f"http://127.0.0.1:{running.app.port}/?carril=decidir")
    page.wait("document.getElementById('deck') && document.getElementById('deck').classList.contains('live')")
    page.eval("localStorage.removeItem('deck-touch-hint')")
    page.navigate(f"http://127.0.0.1:{running.app.port}/?carril=decidir")
    page.wait("document.getElementById('deck') && document.getElementById('deck').classList.contains('live')")
    settle_page(page)
    hint = "document.querySelector('.deck-touch')"
    assert page.eval(f"!{hint}.hidden && getComputedStyle({hint}).display !== 'none'")
    assert page.eval(f"{hint}.textContent") == "Desliza a la derecha para postular, a la izquierda para descartar."
    assert page.eval("getComputedStyle(document.querySelector('.deck-bar kbd')).display") == "none"
    assert page.eval("document.querySelector('.deck-keys')") is None
    page.eval("document.getElementById('deck').dataset.wait = 100")
    click(running, ".deck-bar [data-act=descartar]")
    page.wait(f"{hint}.hidden")
    page.navigate(f"http://127.0.0.1:{running.app.port}/?carril=decidir")
    page.wait("document.getElementById('deck') && document.getElementById('deck').classList.contains('live')")
    assert page.eval(f"{hint}.hidden")  # shown once, not again
    page.eval("localStorage.removeItem('deck-touch-hint')")
    monkeypatch.setattr(app_core, "queues", lambda *a, **k: ([], []))  # an empty deck shows no hint
    page.navigate(f"http://127.0.0.1:{running.app.port}/?carril=decidir")
    page.wait("document.getElementById('deck') && document.getElementById('deck').classList.contains('live')")
    assert page.eval(f"{hint}.hidden")


def _db_write(env, sql):
    import sqlite3
    con = sqlite3.connect(env.db)
    con.execute(sql)
    con.commit()
    con.close()


def log_posts(page):
    page.eval("(() => { window.__posts = []; const f = window.fetch; window.fetch = (u, o) => { "
              "if (String(u).includes('/disposicion')) window.__posts.push([Date.now(), String(o.body), !!o.keepalive]); return f(u, o); }; })()")


def test_one_key_press_is_one_decision_and_the_send_waits_the_real_eight_seconds(deck, running):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 8000")
    log_posts(page)
    t0 = time.monotonic()
    page.eval("for (let i = 0; i < 3; i++) document.getElementById('deck').dispatchEvent("
              "new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true, repeat: i > 0}))")
    assert top_title(page) == CONSIDER_ROLE  # the repeats of a held key decided nothing
    time.sleep(7)
    assert page.eval("window.__posts.length") == 0 and status(running, APPLY_ROLE) is None
    assert settle(running, APPLY_ROLE, "Skipped", timeout=4) == "Skipped"
    assert time.monotonic() - t0 >= 8 and page.eval("window.__posts.length") == 1


def test_a_second_decision_while_the_first_is_leaving_decides_the_next_card(deck, running):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 3000")
    page.eval("const d = document.getElementById('deck'); d.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true}));"
              " d.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowUp', bubbles: true}))")
    assert top_title(page) is None
    assert settle(running, APPLY_ROLE, "Skipped", timeout=6) == "Skipped" and settle(running, CONSIDER_ROLE, "Hold") == "Hold"


def test_leaving_for_another_page_sends_what_waits_first_and_the_next_page_does_not_offer_it_again(deck, running):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 8000")
    page.eval("document.getElementById('deck').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true}))")
    page.goes(lambda: page.eval("document.querySelector('a[href=\"/historial\"]').click()"))
    assert page.eval("location.pathname") == "/historial" and status(running, APPLY_ROLE) == "Skipped"
    load(running)
    assert top_title(page) == CONSIDER_ROLE


def test_cancelar_and_escape_close_the_question_and_the_card_stays(deck, running, monkeypatch):
    _apply_elsewhere(running, "Example Co")
    page = deck()
    drag(running, -260, 0)
    drag(running, 260, 0)
    assert page.eval("!document.querySelector('.deck-gate').hidden")
    page.eval("[...document.querySelectorAll('.deck-gate button')].find(b => b.textContent === 'Cancelar').click()")
    assert page.eval("document.querySelector('.deck-gate').hidden") and top_title(page) == APPLY_ROLE
    drag(running, 260, 0)
    page.eval("document.querySelector('.deck-gate').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
    assert page.eval("document.querySelector('.deck-gate').hidden") and status(running, APPLY_ROLE) is None


def touch(env, points):
    page, chrome = env.page, env.chrome
    for kind, pts in points:
        chrome.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(pts)]},
                    page.session)


def test_a_touch_swipe_decides_and_a_second_finger_cancels_the_first(deck, running):
    page = deck()
    log_posts(page)
    x, y = page.eval("(() => { const r = document.querySelector('.deck-card[data-depth=\"0\"] .deck-title').getBoundingClientRect();"
                     " return [r.left + 20, r.top + 5]; })()")
    # Postular is allowed for the top card, so only the second finger can be why nothing was decided
    touch(running, [("touchStart", [(x, y)]), ("touchStart", [(x, y), (x + 50, y)]), ("touchMove", [(x + 260, y), (x + 310, y)]),
                    ("touchEnd", [])])
    time.sleep(0.6)
    assert top_title(page) == APPLY_ROLE and page.eval("window.__posts.length") == 0
    assert page.eval("document.querySelector('.deck-gate').hidden") and page.eval("document.querySelector('.deck-say').textContent") == ""
    touch(running, [("touchStart", [(x, y)]), ("touchMove", [(x - 60, y)]), ("touchMove", [(x - 260, y)]), ("touchEnd", [])])
    time.sleep(0.35)
    assert top_title(page) == CONSIDER_ROLE and settle(running, APPLY_ROLE, "Skipped") == "Skipped"


def click(env, selector):
    """A real mouse click in the middle of the element, by Chrome's own input events, scrolled into sight first as a
    person would: on the home the deck can sit below the week's sentence and the cards above it."""
    page, chrome = env.page, env.chrome
    x, y = page.eval(f"(() => {{ const e = document.querySelector({json.dumps(selector)});"
                     " e.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});"
                     " const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
    for kind in ("mousePressed", "mouseReleased"):
        chrome.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "buttons": 1, "clickCount": 1},
                    page.session)


def test_the_three_buttons_decide_like_the_gestures(deck, running):
    page = deck()
    for act, role, want in (("descartar", APPLY_ROLE, "Skipped"), ("despues", CONSIDER_ROLE, "Hold")):
        assert top_title(page) == role
        click(running, f".deck-bar [data-act={act}]")
        assert settle(running, role, want) == want
        time.sleep(0.3)
    assert top_title(page) is None
    page.goes(lambda: page.eval("location.reload()"))
    page.wait("document.getElementById('deck') && document.getElementById('deck').classList.contains('live')")
    assert top_title(page) is None  # nothing decided is dealt again


def test_postular_by_button_and_the_notice_offers_to_open_it(deck, running):
    page = deck()
    click(running, ".deck-bar [data-act=aplicar]")
    assert top_title(page) == CONSIDER_ROLE
    assert page.eval("!document.querySelector('.deck-open').hidden")  # offered beside Deshacer while it waits
    assert page.eval("document.querySelector('.deck-open').getAttribute('href')").startswith("/vacante?k=")
    page.goes(lambda: page.eval("document.querySelector('.deck-open').click()"))
    assert page.eval("location.pathname") == "/vacante"
    assert status(running, APPLY_ROLE) == "To Apply"


def test_a_role_that_is_skip_when_the_deck_opens_springs_back_from_postular(deck, running, monkeypatch):
    real = app_core.score_row

    def skip(row, profiles, caller=None, **memo):
        jd, res = real(row, profiles, caller, **memo)
        return jd, {**res, "recommendation": "SKIP"}
    monkeypatch.setattr(app_core, "score_row", skip)
    _db_write(running, "INSERT INTO captured_roles SELECT key, '2020-01-01', 'manual' FROM opportunities")  # the roles you sent yourself are listed whatever they score
    page = deck()
    log_posts(page)
    role = top_title(page)
    drag(running, 260, 0)
    assert top_title(page) == role and not page.eval("document.querySelector('.deck-gate').hidden")
    assert page.eval("document.querySelector('.deck-gate').textContent").startswith("No pasa tu puntaje mínimo")
    assert page.eval("window.__posts.length") == 0 and status(running, role) is None


def test_a_refusal_while_the_link_waits_for_another_decision_keeps_the_person_on_the_card(deck, running, monkeypatch):
    _db_write(running, "INSERT INTO captured_roles SELECT key, '2020-01-01', 'manual' FROM opportunities")
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 8000")
    refuse_apply_of(monkeypatch, APPLY_ROLE)  # A is refused, B is accepted: B's result must not hide A's
    drag(running, 260, 0)
    drag(running, 0, -240)
    page.eval("document.querySelector('a[href=\"/historial\"]').click()")
    page.wait("document.querySelector('.deck-msg')", timeout=8)
    time.sleep(0.8)
    assert page.eval("location.pathname + location.search") == "/?carril=decidir" and top_title(page) == APPLY_ROLE
    assert status(running, CONSIDER_ROLE) == "Hold" and status(running, APPLY_ROLE) is None


def test_the_link_to_the_next_batch_is_a_reload_and_sends_first(deck, running):
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 8000")
    drag(running, -260, 0)
    page.goes(lambda: page.eval("const a = document.createElement('a'); a.href = location.href; a.id = 'again'; "
                                "a.textContent = 'x'; document.getElementById('deck').append(a); a.click()"))
    assert status(running, APPLY_ROLE) == "Skipped" and top_title(page) == CONSIDER_ROLE


def test_the_destination_page_no_longer_offers_the_decided_role(deck, running):
    page = deck()
    key = _key(running, APPLY_ROLE)
    assert page.eval(f"document.querySelector('input[name=k][value={json.dumps(key)}]') !== null")
    page.eval("document.getElementById('deck').dataset.wait = 8000")
    drag(running, -260, 0)
    page.goes(lambda: page.eval("document.querySelector('a[href=\"/decidir\"]').click()"))  # Todas, every role to decide
    assert page.eval("location.pathname") == "/decidir"
    assert page.eval(f"document.querySelector('input[name=k][value={json.dumps(key)}]')") is None
    assert APPLY_ROLE not in page.eval("document.body.textContent")



def test_without_javascript_discard_submits_the_visible_form_past_the_same_company_box(deck, running):
    _apply_elsewhere(running, "Example Co")
    b = running.browser
    b.post("/disposicion", {"csrf": b.csrf(), "k": _key(running, CONSIDER_ROLE), "d": "despues"})  # the same-company role is on top
    deck()
    running.chrome.send("Emulation.setScriptExecutionDisabled", {"value": True}, running.page.session)
    page = running.page
    page.goes(lambda: running.chrome.send("Page.reload", {}, page.session))
    assert top_title_plain(page) == APPLY_ROLE and page.eval("document.querySelector('.deck-card input[name=misma_empresa]').required")
    click(running, ".deck-card:first-child button[value=descartar]")
    assert settle(running, APPLY_ROLE, "Skipped") == "Skipped"


def top_title_plain(page):
    return page.eval("document.querySelector('.deck-card .deck-title').textContent")


def hold_posts(page, count, before=False):
    """The first `count` /disposicion sends are held until `window.__release(i)`: their answer (the send has reached
    the server) or, with `before`, their arrival (the send has not), so one stays in flight as long as the scenario
    needs, with no clock to beat. Every gate exists from the start, so a release that comes before the server has
    answered (or before the send has begun) lets it through when it gets there."""
    page.eval(f"(() => {{ const f = window.fetch; let n = 0; const gates = Array.from({{length: {count}}}, () => {{ "
              f"let open; const shut = new Promise(ok => {{ open = ok; }}); return {{shut, open}}; }}); "
              f"window.__release = i => gates[i].open(); "
              f"window.fetch = async (u, o) => {{ const mine = String(u).includes('/disposicion') && n++ < {count} ? n - 1 : -1; "
              f"if (mine >= 0 && {'true' if before else 'false'}) await gates[mine].shut; const r = await f(u, o); "
              f"if (mine >= 0 && {'false' if before else 'true'}) await gates[mine].shut; return r; }}; }})()")


def lotes(page):
    """The decisions of each logged request, in the order the page started them: each a list in the order chosen."""
    return [json.loads(urllib.parse.parse_qs(b)["lote"][0]) for b in page.eval("window.__posts.map(p => p[1])")]


def sent(page):
    """The decision of each logged send, in the order the page started them."""
    return [entry["d"] for lote in lotes(page) for entry in lote]


def test_a_refusal_keeps_the_person_here_whatever_the_clicks_before_and_after_it(deck, running, monkeypatch):
    _db_write(running, "INSERT INTO captured_roles SELECT key, '2020-01-01', 'manual' FROM opportunities")
    page = deck()
    hold_posts(page, 2)
    log_posts(page)
    refuse_apply_of(monkeypatch, APPLY_ROLE)
    page.eval("document.getElementById('deck').dataset.wait = 100")
    drag(running, 260, 0)  # A: sent after 0.1 s, its refusal is held
    page.wait("window.__posts.length === 1")
    drag(running, 0, -240)  # B's wait ends behind A in the queue
    page.eval("document.querySelector('a[href=\"/historial\"]').click()")  # the one navigation: it waits for A and B
    assert page.eval("location.pathname + location.search") == "/?carril=decidir" and sent(page) == ["aplicar"]
    page.eval("window.__release(0)")  # A's refusal arrives; B's send begins and is held in its turn
    page.wait("document.querySelector('.deck-msg') && window.__posts.length === 2", timeout=10)
    page.eval("document.querySelector('a[href=\"/historial\"]').click()")  # a second click while only B is left to answer
    page.eval("window.__release(1)")  # B is accepted
    time.sleep(1.5)
    assert page.eval("location.pathname + location.search") == "/?carril=decidir" and top_title(page) == APPLY_ROLE
    assert page.eval("!!document.querySelector('.deck-card .deck-msg')")
    assert status(running, CONSIDER_ROLE) == "Hold" and sent(page) == ["aplicar", "despues"]


def test_closing_before_a_send_arrives_sends_it_again_and_decides_each_role_once(deck, running):
    page = deck()
    hold_posts(page, 1, before=True)
    log_posts(page)
    page.eval("document.getElementById('deck').dataset.wait = 100")
    drag(running, -260, 0)  # A leaves for the server but has not arrived
    page.wait("window.__posts.length === 1")
    drag(running, 0, -240)  # B is due behind A
    page.eval("window.dispatchEvent(new Event('pagehide'))")
    assert settle(running, CONSIDER_ROLE, "Hold") == "Hold" and settle(running, APPLY_ROLE, "Skipped") == "Skipped"
    page.eval("window.__release(0)")  # A's own request finally arrives: the server answers it from its receipt
    time.sleep(1)
    assert sent(page) == ["descartar", "descartar", "despues"]  # A alone, then the close: A again and B, as chosen
    assert [len(lote) for lote in lotes(page)] == [1, 2] and page.eval("window.__posts.map(p => p[2])") == [False, True]
    for title in (APPLY_ROLE, CONSIDER_ROLE):
        assert _db(running, "SELECT count(*) FROM app_decisions WHERE key=?", (_key(running, title),))[0][0] == 1


def test_closing_with_an_answer_held_delivers_each_decision_once(deck, running):
    page = deck()
    hold_posts(page, 1)
    log_posts(page)
    page.eval("document.getElementById('deck').dataset.wait = 100")
    drag(running, -260, 0)
    page.wait("window.__posts.length === 1")
    drag(running, 0, -240)
    page.eval("window.dispatchEvent(new Event('pagehide'))")
    assert settle(running, CONSIDER_ROLE, "Hold") == "Hold"
    page.eval("window.__release(0)")
    time.sleep(1)
    for title in (APPLY_ROLE, CONSIDER_ROLE):
        assert _db(running, "SELECT count(*) FROM app_decisions WHERE key=?", (_key(running, title),))[0][0] == 1


def test_coming_back_to_the_deck_shows_what_is_left_and_decides_it(deck, running):
    _db_write(running, "INSERT INTO captured_roles SELECT key, '2020-01-01', 'manual' FROM opportunities")
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 100")
    drag(running, -260, 0)  # A is decided, then the person goes to Historial and comes back
    page.goes(lambda: page.eval("document.querySelector('a[href=\"/historial\"]').click()"))
    assert page.eval("location.pathname") == "/historial" and status(running, APPLY_ROLE) == "Skipped"
    history = running.chrome.send("Page.getNavigationHistory", session=page.session)
    previous = history["entries"][history["currentIndex"] - 1]["id"]
    # the browser's Back button
    page.goes(lambda: running.chrome.send("Page.navigateToHistoryEntry", {"entryId": previous}, page.session))
    page.wait("location.pathname + location.search === '/?carril=decidir' && document.getElementById('deck') && document.getElementById('deck').classList.contains('live')")
    settle_page(page)  # the transition back
    left = top_title(page)
    assert left and left != APPLY_ROLE  # never offered again
    page.eval("document.getElementById('deck').dataset.wait = 100")
    drag(running, -260, 0)
    assert settle(running, left, "Skipped") == "Skipped"
    page.goes(lambda: page.eval("window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))"))
    page.wait("document.getElementById('deck') && document.getElementById('deck').classList.contains('live')")


def test_a_second_role_of_the_company_just_applied_to_can_be_confirmed_without_reloading(deck, running, monkeypatch):
    from tests.test_app import _force_recommendation
    _force_recommendation(monkeypatch, "APPLY", 90.0)
    _db_write(running, "UPDATE opportunities SET company = 'Example Co'")  # every role is of one company
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 100")
    first, second = top_title(page), None
    drag(running, 260, 0)
    assert settle(running, first, "To Apply") == "To Apply"
    second = top_title(page)
    drag(running, 260, 0)  # the card was dealt before the first application: the server asks for the box
    page.wait("document.querySelector('.deck-msg')", timeout=8)
    drag(running, 260, 0)  # now its own card asks, and it can be confirmed
    assert not page.eval("document.querySelector('.deck-gate').hidden")
    page.eval("document.querySelector('.deck-gate input[type=checkbox]').checked = true")
    page.eval("document.querySelector('.deck-gate button.t').click()")
    assert settle(running, second, "To Apply") == "To Apply"


def test_closing_with_postular_on_two_roles_of_one_company_prepares_the_first_chosen(deck, running, monkeypatch):
    from tests.test_app import _force_recommendation
    _force_recommendation(monkeypatch, "APPLY", 90.0)
    _db_write(running, "UPDATE opportunities SET company = 'Example Co'")  # neither card was dealt with the box
    page = deck()
    log_posts(page)
    page.eval("document.getElementById('deck').dataset.wait = 8000")
    first = top_title(page)
    drag(running, 260, 0)  # Postular, chosen first
    second = top_title(page)
    drag(running, 260, 0)  # Postular on the other role of the same company
    page.eval("window.dispatchEvent(new Event('pagehide'))")
    assert settle(running, first, "To Apply") == "To Apply"
    time.sleep(0.5)
    assert status(running, second) is None  # the second now meets the same-company box, as it would have by hand
    assert sent(page) == ["aplicar", "aplicar"] and page.eval("window.__posts.map(p => p[2])") == [True]  # one request
    assert [e["r"] for e in lotes(page)[0]] == [deck_ui.ref(_key(running, t)) for t in (first, second)]


def test_a_reason_with_what_a_form_reads_as_syntax_arrives_as_typed(deck, running, monkeypatch):
    """The list goes raw past escaping % & + ;, so those, quotes, a backslash and accents all arrive as typed."""
    from tests.test_app import _force_recommendation
    _force_recommendation(monkeypatch, "CONSIDER", 68.0)
    role = top_title(deck())
    _confirm_referral(running.browser, _key(running, role))
    page = load(running, wait_ms=100)
    typed = 'Ana dijo "sí" al 100% & + ; café ☕ \\ fin'
    click(running, ".deck-bar [data-act=aplicar]")
    page.eval(f"document.querySelector('.deck-gate input').value = {json.dumps(typed)}")
    page.eval("document.querySelector('.deck-gate button.t').click()")
    assert settle(running, role, "To Apply") == "To Apply"
    assert _db(running, "SELECT reason FROM app_decisions WHERE key=?", (_key(running, role),))[0][0] == typed


def _sixty_roles_that_ask_for_everything(env, monkeypatch):
    """Copies of the test search's roles, so the deck is full: each is of a company already applied to and has a
    confirmed referral, so each card asks for the one-line reason and for «Sí, postular también a esta»."""
    from tests.test_app import _force_recommendation
    _force_recommendation(monkeypatch, "CONSIDER", 68.0)
    _apply_elsewhere(env, "Example Co")
    con = sqlite3.connect(env.db)
    try:
        cols = [c[1] for c in con.execute("PRAGMA table_info(opportunities)")]
        pick = ", ".join("? || key" if c == "key" else "title || ?" if c == "title" else c for c in cols)
        for i in range(1, deck_ui.MAX_CARDS // 2):
            con.execute(f"INSERT INTO opportunities({', '.join(cols)}) SELECT {pick} FROM opportunities WHERE title IN (?, ?)",
                        (f"copy-{i}-", f" {i}", APPLY_ROLE, CONSIDER_ROLE))
        con.execute("UPDATE opportunities SET company = 'Example Co'")
        con.execute("INSERT INTO outreach(key, kind, stage, since, state, sent_on, confirmed_on) "
                    "SELECT key, 'referral', '', '', 'confirmed', '2026-11-15', '2026-11-16' FROM opportunities")
        con.commit()
    finally:
        con.close()


def test_closing_with_sixty_decisions_and_the_longest_reasons_fits_one_keepalive_request(deck, running, monkeypatch):
    _sixty_roles_that_ask_for_everything(running, monkeypatch)
    prepared = []
    monkeypatch.setattr(applications, "prepare", lambda row, *a: prepared.append(row["key"]))
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 60000")
    chosen = page.eval("[...document.querySelectorAll('.deck-card')].map(c => c.dataset.k)")
    assert len(chosen) == deck_ui.MAX_CARDS
    # The longest reason the gate takes (140 units) in the characters JSON escapes the widest (six bytes each).
    page.eval("""(() => { for (let i = 0; i < 60; i++) {
        document.querySelector('.deck-bar [data-act=aplicar]').click();
        const gate = document.querySelector('.deck-gate');
        gate.querySelector('input:not([type=checkbox])').value = '\\u0001'.repeat(140);
        gate.querySelector('input[type=checkbox]').checked = true;
        gate.querySelector('button.t').click();
      }
      const f = window.fetch;
      window.fetch = (u, o) => { if (o && o.keepalive) localStorage.setItem('closing', String(new Blob([o.body]).size)); return f(u, o); };
    })()""")
    assert top_title(page) is None and status(running, APPLY_ROLE) is None
    page.navigate(f"http://127.0.0.1:{running.app.port}/historial", timeout=60)  # the page goes, all sixty waiting
    deadline = time.monotonic() + 60
    while len(prepared) < len(chosen) and time.monotonic() < deadline:
        time.sleep(0.2)
    assert 50_000 < int(page.eval("localStorage.getItem('closing')")) <= 64 * 1024
    assert prepared == chosen  # every one, once, in the order chosen
    assert _db(running, "SELECT count(*), count(DISTINCT key) FROM app_decisions")[0] == (60, 60)


LONG = "k" * 3000


def _give_long_keys(env):
    """Real roles whose keys are as long as a URL with a long query can be (the key is the role's database key)."""
    _db_write(env, f"UPDATE opportunities SET key = key || '{LONG}'")
    _db_write(env, "INSERT INTO captured_roles SELECT key, '2020-01-01', 'manual' FROM opportunities")


def test_leaving_the_window_with_a_send_still_arriving_records_every_decision_once(deck, running, monkeypatch):
    """A's request has reached the server and waits there; B still waits in the page, which really goes away."""
    _give_long_keys(running)
    entered, release, real = threading.Event(), threading.Event(), app_core.workflow.decide

    def slow_first(*args, **kwargs):
        if not entered.is_set():
            entered.set()
            assert release.wait(30)
        return real(*args, **kwargs)
    monkeypatch.setattr(app_core.workflow, "decide", slow_first)
    page = deck()
    log_posts(page)
    page.eval("document.getElementById('deck').dataset.wait = 100")
    drag(running, -260, 0)  # A: Descartar, at the server and held there
    assert entered.wait(10)
    page.eval("document.getElementById('deck').dataset.wait = 8000")
    drag(running, 0, -240)  # B: En 7 días, still waiting in the page
    try:
        # The page is destroyed for a document that needs no app lock, which A's held request owns: only what the
        # browser keeps alive reaches the server.
        page.navigate("about:blank")
    finally:
        release.set()
    assert settle(running, APPLY_ROLE, "Skipped") == "Skipped" and settle(running, CONSIDER_ROLE, "Hold") == "Hold"
    assert _db(running, "SELECT COUNT(*) FROM app_decisions")[0][0] == 2


def test_a_card_dragged_while_a_navigation_waits_goes_back_and_decides_nothing(deck, running):
    page = deck()
    hold_posts(page, 1)
    log_posts(page)
    page.eval("document.getElementById('deck').dataset.wait = 100")
    drag(running, -260, 0)
    page.wait("window.__posts.length === 1")
    page.eval("document.querySelector('a[href=\"/historial\"]').click()")  # the navigation waits for A's answer
    drag(running, 0, -240)  # the person drags the next card meanwhile
    assert page.eval("document.querySelector('.deck-card:not([data-leaving])').style.transform") == ""
    assert top_title(page) == CONSIDER_ROLE and len(sent(page)) == 1
    page.goes(lambda: page.eval("window.__release(0)"))
    assert page.eval("location.pathname") == "/historial" and status(running, CONSIDER_ROLE) is None


def test_the_windows_quit_hook_sends_what_waits_and_settles_once_the_server_has_answered(deck, running):
    """Hunter's own window calls `hunterBeforeQuit` before it quits (tests/test_ventana_deck.py): every decision not yet
    answered, the one on its way included, goes as one request in the order chosen, and it settles once the server has
    decided them, each once."""
    page = deck()
    hold_posts(page, 1)
    log_posts(page)
    page.eval("document.getElementById('deck').dataset.wait = 100")
    drag(running, -260, 0)  # A: at the server, its answer held
    page.wait("window.__posts.length === 1")
    page.eval("document.getElementById('deck').dataset.wait = 8000")
    drag(running, 0, -240)  # B: still waiting in the page
    page.eval("window.__quit = 'waiting'; window.hunterBeforeQuit().then(() => { window.__quit = 'settled'; })")
    page.wait("window.__quit === 'settled'", timeout=10)
    assert (status(running, APPLY_ROLE), status(running, CONSIDER_ROLE)) == ("Skipped", "Hold")
    assert sent(page) == ["descartar", "descartar", "despues"] and page.eval("window.__posts.map(p => p[2])") == [False, False]
    page.eval("window.__release(0)")  # A's own answer arrives last: the server answers it from its receipt
    time.sleep(1)
    assert len(sent(page)) == 3 and _db(running, "SELECT COUNT(*) FROM app_decisions")[0][0] == 2


def test_letter_keys_decide_and_a_saved_role_can_come_back_on_a_chosen_day(deck, running, monkeypatch):
    """The deck's letter keys: A applies, G saves and D discards; saving asks when the role comes back."""
    import datetime  # the fixtures pin the server's day; the page's own clock is the real one
    monkeypatch.setattr(app_core, "_today", lambda: datetime.date.today().isoformat())
    page = deck()
    page.eval("document.getElementById('deck').dataset.wait = 3000")
    page.eval("document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'g', bubbles: true}))")
    assert top_title(page) == CONSIDER_ROLE
    assert page.eval("document.querySelector('.deck-when').hidden") is False
    page.eval("const s = document.querySelector('.deck-when select'); s.value = '14'; s.dispatchEvent(new Event('change'))")
    assert settle(running, APPLY_ROLE, "Hold") == "Hold"
    (due,) = _db(running, "SELECT due_on FROM status_history WHERE title=? AND status='Hold'", (APPLY_ROLE,))[-1]
    assert due == (datetime.date.today() + datetime.timedelta(days=14)).isoformat()
    page.eval("document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'D', bubbles: true}))")
    assert settle(running, CONSIDER_ROLE, "Skipped") == "Skipped"
