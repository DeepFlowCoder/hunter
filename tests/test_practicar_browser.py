"""Practicar's timer and keys work in a real browser (the approved UX plan, part 2).

Runs the real app over the synthetic search with a headless Chrome; skips without Chrome. The timer only counts and
the keys never take what a field or a focused control does with them."""
import json
import urllib.parse

from tests.chrome_pipe import Chrome, needs_chrome, settle_page
from tests.test_app import _key, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_prep import _with_jd, seed_bank

pytestmark = needs_chrome


def _press(chrome, page, key, code, text=""):
    for kind in ("keyDown", "keyUp"):
        chrome.send("Input.dispatchKeyEvent", {"type": kind, "key": key, "code": code, "text": text if kind == "keyDown" else ""},
                    page.session)


def test_space_starts_and_stops_the_silent_timer_and_the_arrows_move_between_questions(running, tmp_path):
    key = _key(running, "Senior Program Manager, Operations")
    row = _with_jd(running, key)
    seed_bank(row["company"])
    base = "/preparar?" + urllib.parse.urlencode({"k": key, "ronda": "Technical", "vista": "practicar"})
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")
        page.navigate(f"http://127.0.0.1:{running.app.port}{base}&n=2")
        settle_page(page)
        assert page.eval("document.querySelector('[data-timer]').hidden") is False  # scripts show it
        assert page.eval("document.querySelector('[data-clock]').textContent") == "2:00"
        _press(chrome, page, " ", "Space", " ")
        page.wait("document.querySelector('[data-go]').textContent === 'Parar'")
        page.wait("document.querySelector('[data-clock]').textContent !== '2:00'", timeout=5)
        _press(chrome, page, " ", "Space", " ")
        page.wait("document.querySelector('[data-go]').textContent === 'Seguir'")
        frozen = page.eval("document.querySelector('[data-clock]').textContent")
        assert page.eval("new Promise(done => setTimeout(() => done(document.querySelector('[data-clock]').textContent), 1300))",
                         wait=True) == frozen  # stopped means stopped
        assert "calif" not in page.eval("document.querySelector('[data-timer]').textContent").replace("no califica", "")
        # the right arrow goes on, the left one comes back
        page.goes(lambda: _press(chrome, page, "ArrowRight", "ArrowRight"))
        assert json.loads(page.eval("JSON.stringify(location.search)")).count("n=3") == 1
        page.goes(lambda: _press(chrome, page, "ArrowLeft", "ArrowLeft"))
        assert "n=2" in page.eval("location.search")
    finally:
        chrome.close()
