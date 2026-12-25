"""Helpers and fixtures of test_case_decide_browser.py that other test files share; imported from here, never from the test file."""
import time
import urllib.parse
import pytest
from tests.chrome_pipe import Chrome, settle_page
from tests.support_app import _db


CASE = ".case[data-disp]"


POSTS = ("(() => { window.__posts = []; const f = window.fetch; window.fetch = (u, o) => { "
         "if (String(u).includes('/disposicion')) window.__posts.push(decodeURIComponent(String(o.body).split('lote=')[1])); "
         "return f(u, o); }; })()")


@pytest.fixture
def app_page(running, tmp_path):
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 860, "deviceScaleFactor": 1, "mobile": False},
                    page.session)
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")
        running.chrome, running.page = chrome, page
        yield chrome, page
    finally:
        chrome.close()


def status(env, key):
    return _db(env, "SELECT status FROM opportunities WHERE key=?", (key,))[0][0] or None


def wait_for(check, timeout=6):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return check()


def open_case(running, page, key):
    k = urllib.parse.quote(key, safe="")
    page.navigate(f"http://127.0.0.1:{running.app.port}/decidir?vista=todas&caso={k}")
    page.wait("document.querySelector('.case[data-disp] form') && document.readyState === 'complete'")
    settle_page(page)
    page.eval(POSTS)
