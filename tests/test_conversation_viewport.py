"""A submitted question must land on its answer, even after a long thread of decisions."""

import pytest

from tests.chrome_pipe import Chrome, needs_chrome
from tests.test_app import _db, running  # noqa: F401 (fixture)
from tests.test_discover import TODAY, env  # noqa: F401 (fixture)
from tooling import workflow


@needs_chrome
@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_answer_is_visible_without_scrolling_after_submit(running, tmp_path, width, height):
    for key, in _db(running, "SELECT key FROM opportunities ORDER BY key LIMIT 5"):
        workflow.decide(key, "To Apply", TODAY)
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1,
                                                           "mobile": width < 500}, page.session)
        url = f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"
        chrome.send("Page.navigate", {"url": url}, page.session)
        page.wait("document.readyState === 'complete' && document.querySelector('#escribe')")
        page.eval("const input = document.querySelector('#escribe'); input.focus(); "
                  "input.value = '¿Cómo voy?'; input.form.requestSubmit()")
        page.wait("document.readyState === 'complete' && document.querySelector('.reply p')")
        # Document load can finish before Chrome paints the new page and applies autofocus.
        page.eval("document.fonts.ready.then(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))))",
                  wait=True)
        # While the page-change transition runs, hit-testing answers the root, not the text.
        page.wait("document.getAnimations({subtree: true}).every(a => a.playState !== 'running')")
        # Geometry alone misses text covered by the sticky header or composer.
        assert page.eval("""(() => {
            const p = document.querySelector('.reply p'), r = p.getBoundingClientRect();
            return [r.top + 1, r.bottom - 1].every(y => p.contains(document.elementFromPoint(r.left + r.width / 2, y)));
        })()""")
    finally:
        chrome.close()
