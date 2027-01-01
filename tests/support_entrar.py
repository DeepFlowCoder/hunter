"""Helpers the sign-in script's browser tests share: the script's text, the call the window makes, the real headless Chrome and the page fixtures."""
import json

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome

SCRIPT = (EXTENSION.parent / "tooling" / "entrar_ventana.js").read_text(encoding="utf-8")
FUNCTION = "Object.getPrototypeOf(async function () {}).constructor"
SECRET = "Correct-Horse-9!"
STAR_KEY = "CorrectHorse9*Battery"  # fictitious
NO_STAR_KEY = "CorrectHorse9Battery!"  # fictitious
TWO_SYMBOLS = "CorrectHorse!Battery9#Staple"  # fictitious; kept outside the test bodies so a failure report never shows it


@pytest.fixture(scope="module")
def entrar_chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def run(page, world, mode, key=None, account=None):
    """What the window does: the script's text as the body of an async function, called with its three arguments."""
    call = f"new ({FUNCTION})('modo', 'clave', 'cuenta', {json.dumps(SCRIPT)})({json.dumps(mode)}, {json.dumps(key)}, {json.dumps(account)})"
    return page.eval(call, world, wait=True)


def unanswered(page, world):
    """The script's waits in this world end at once, for a page that never answers Sign In.

    The script then reads the page 60 times, 250 ms apart, before it says «sin_respuesta»: 15 s of timers inside the one
    Runtime.evaluate that Chrome has 20 s to answer, which the macOS runner's late timers overran. The same 60 reads run
    without the wait."""
    page.eval("globalThis.setTimeout = (done) => queueMicrotask(done)", world)


def open_page(chrome, name, query=""):
    page = chrome.open((FIXTURES / name).as_uri() + query)
    return page, page.isolated()


def values(page):
    return page.eval("Object.fromEntries([...document.querySelectorAll('input')].map(i => [i.id || i.name, i.value]))")
