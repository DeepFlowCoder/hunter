"""Helpers and fixtures of test_interaction.py that other test files share; imported from here, never from the test file."""
import pytest
from tests.chrome_pipe import Chrome, settle_page


@pytest.fixture
def chrome_page(running, tmp_path):
    # Linux headless Chrome reports no hover and no fine pointer, so the @media (hover:hover) rules never match there;
    # this instance advertises the desktop mouse these tests describe (hover: hover, pointer: fine).
    chrome = Chrome(tmp_path / "profile", extra=(
        "--blink-settings=primaryHoverType=2,availableHoverTypes=2,primaryPointerType=4,availablePointerTypes=4",))
    page = chrome.open("about:blank")
    chrome.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 700, "deviceScaleFactor": 1, "mobile": False},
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
    # The page change's cross-fade can outlast the load: a mouse event during it lands on the transition's snapshot,
    # and Chrome does not hover the element under the pointer again when the transition ends.
    settle_page(page)
