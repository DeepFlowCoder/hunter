"""The «Comprobar ahora» button stays legible on a page that declares light and dark support, in dark appearance.

Intent: in the Mac form window such a page turned the panel's button label white on white (a native window observation);
the panel paints its own light colours, so the button must keep them whatever the page's colour scheme is.
"""
import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_comprobar import PANEL, panel_node

pytestmark = needs_chrome
FORM_JS = "\n".join((EXTENSION / name).read_text(encoding="utf-8") for name in ("form_window.js", "form_workday.js", "form.js"))  # the window injects both, in this order
# The button's own computed colours: the panel box is light, so its text is the panel's dark ink on white whatever the
# page's scheme. (Chrome blends a dark scheme into an opaque grey that stays readable; the Mac window's native controls
# blended it into translucent white on the white panel, so the colours themselves are what is pinned.)
COLOURS = "function () { const s = getComputedStyle(this); return [s.color, s.backgroundColor]; }"


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


@pytest.mark.parametrize("appearance", ["light", "dark"])
def test_the_check_button_is_readable_on_a_page_that_declares_light_and_dark(chrome, appearance):
    page = chrome.open((FIXTURES / "lever.html").as_uri() + "?job=1234567")
    page.chrome.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": appearance}]}, page.session)
    page.eval("document.head.insertAdjacentHTML('beforeend', '<meta name=color-scheme content=\"light dark\">')")
    context = page.isolated()
    page.eval(FORM_JS, context)
    page.eval(PANEL % "[]", context)
    button = panel_node(page, "BUTTON", "Comprobar ahora")
    remote = page.chrome.send("DOM.resolveNode", {"backendNodeId": button}, page.session)["object"]["objectId"]
    got = page.chrome.send("Runtime.callFunctionOn", {"objectId": remote, "returnByValue": True,
                                                      "functionDeclaration": COLOURS}, page.session)["result"]["value"]
    assert got == ["rgb(28, 28, 26)", "rgb(255, 255, 255)"]
