"""«Sí, la envié» and «Ya no voy a postular» on a role's En curso card wait with Deshacer before they apply.

Intent source: the approved plan for SCR-1162's «deshacer» part: both buttons wait a few seconds like the Decidir
deck, Deshacer keeps the role in the stage it had, letting the time pass applies the stage, and with scripts off the
form posts as before (that last case is pinned in tests/test_decision_cards.py). Skips without Chrome."""
import time
import urllib.parse

import pytest

from tests.chrome_pipe import Chrome, needs_chrome, settle_page
from tests.test_app import _db, _key, running  # noqa: F401 (fixture)
from tests.test_decision_cards import ROLE, TODAY
from tests.test_discover import env  # noqa: F401 (fixture)
from tooling import workflow

pytestmark = needs_chrome


@pytest.fixture
def card(running, tmp_path):
    """The case of a role being prepared at 1280x800, its stage forms waiting 0.6 s instead of 8 s."""
    key = _key(running, ROLE)
    workflow.decide(key, "To Apply", TODAY)
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False},
                    page.session)
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")
        running.chrome, running.page, running.key = chrome, page, key
        url = f"http://127.0.0.1:{running.app.port}/?carril=curso&k=" + urllib.parse.quote(key, safe="")
        page.navigate(url)
        page.wait("document.querySelector('form[data-undo]')")
        settle_page(page)
        page.eval("document.querySelectorAll('form[data-undo]').forEach(f => f.dataset.undo = 600)")
        yield running
    finally:
        chrome.close()


def stage(env):
    return _db(env, "SELECT status FROM opportunities WHERE key=?", (env.key,))[0][0]


def tap(page, label):
    page.eval("[...document.querySelectorAll('form[data-undo] button')].find(b => b.textContent === " + repr(label) + ").click()")


@pytest.mark.parametrize("label,applied", [("Sí, la envié", "Applied"), ("Ya no voy a postular", "Withdrawn")])
def test_deshacer_keeps_the_role_in_its_stage_and_the_time_applies_the_other(card, label, applied):
    page = card.page
    page.eval("document.querySelectorAll('form[data-undo]').forEach(f => f.dataset.undo = 1500)")
    tap(page, label)
    assert page.eval("document.querySelector('[data-undo-stage]').textContent") == "Deshacer"
    assert page.eval("[...document.querySelectorAll('.acts')].filter(a => a.style.display === 'none').length") == 1
    page.eval("document.querySelector('[data-undo-stage]').click()")
    assert page.eval("document.querySelector('[data-undo-stage]')") is None
    assert page.eval("[...document.querySelectorAll('form[data-undo]')].every(f => f.closest('.acts').style.display === '')")
    time.sleep(2.0)  # past the wait: a timer that Deshacer did not cancel would have posted by now
    assert stage(card) == "To Apply"
    page.eval("document.querySelectorAll('form[data-undo]').forEach(f => f.dataset.undo = 400)")
    tap(page, label)
    deadline = time.monotonic() + 5
    while stage(card) != applied and time.monotonic() < deadline:
        time.sleep(0.1)
    assert stage(card) == applied
