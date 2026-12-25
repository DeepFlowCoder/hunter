"""Helpers and fixtures of test_deck_browser.py that other test files share; imported from here, never from the test file."""
import time
from tests.chrome_pipe import settle_page, Chrome
import pytest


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


def _db_write(env, sql):
    import sqlite3
    con = sqlite3.connect(env.db)
    con.execute(sql)
    con.commit()
    con.close()


APPLY_ROLE, CONSIDER_ROLE = "Senior Program Manager, Operations", "Operations Manager"
