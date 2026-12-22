"""«Postular de todos modos» in a real browser: Todas' case and the deck's spring-back apply against the verdict only
with the one-line reason, and the decision keeps the verdict it went against.

Intent source: the request to override a «No pasa» verdict, or one that needs a referral, and apply anyway, keeping a
record that it was an override (the approved Vision line: on purpose, with a one-line reason that is saved). Runs the
real app and a headless Chrome over the synthetic search; skips without Chrome.
"""
from tests.chrome_pipe import needs_chrome
from tests.test_app import _db, _force_recommendation, _key, running  # noqa: F401 (fixture)
from tests.test_case_decide_browser import CASE, app_page, open_case, status, wait_for  # noqa: F401 (fixture)
from tests.test_deck_browser import APPLY_ROLE, _db_write, deck, drag, top_title  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

pytestmark = needs_chrome
REASON = "Conozco su producto por dentro y quiero intentarlo"
FOLD = f"{CASE} details.anyway"


def _decision(env, key):
    return _db(env, "SELECT choice, reason, against FROM app_decisions WHERE key=?", (key,))


def test_the_case_applies_against_no_pasa_from_its_fold_only_with_the_reason(app_page, running, monkeypatch):
    _force_recommendation(monkeypatch, "SKIP", 0.0, ["ubicación fuera de tu lista"])
    chrome, page = app_page
    key = _key(running, APPLY_ROLE)
    # Decidir lists a «No pasa» role only when the person sent it themself
    _db_write(running, f"INSERT INTO captured_roles VALUES ('{key}', '2020-01-01', 'manual')")
    open_case(running, page, key)
    # Folded until the person opens it: Descartar stays the gate's step in sight.
    assert page.eval(f"document.querySelector({FOLD!r}).open") is False
    assert page.eval(f"document.querySelector('{FOLD} > summary').textContent") == "Postular de todos modos"
    assert page.eval(f"document.querySelector('{FOLD} button').checkVisibility()") is False
    page.eval(f"document.querySelector('{FOLD} > summary').click()")
    assert page.eval(f"document.querySelector('{FOLD} input[name=motivo]').checkVisibility()") is True
    page.eval(f"document.querySelector({CASE!r}).dataset.wait = 300")
    page.eval(f"document.querySelector('{FOLD} button[value=aplicar]').click()")
    assert "Escribe la razón de una línea para postular." in page.eval(f"document.querySelector({CASE!r}).textContent")
    assert page.eval("window.__posts.length") == 0 and status(running, key) is None
    page.eval(f"document.querySelector('{FOLD} input[name=motivo]').value = {REASON!r}")
    page.eval(f"document.querySelector('{FOLD} button[value=aplicar]').click()")
    assert wait_for(lambda: status(running, key) == "To Apply")
    assert _decision(running, key) == [("To Apply", REASON, "SKIP")]
    assert '"contra":"1"' in page.eval("window.__posts[0]")


def test_the_decks_spring_back_offers_postular_de_todos_modos_with_the_reason(deck, running, monkeypatch):
    _force_recommendation(monkeypatch, "SKIP", 0.0, ["ubicación fuera de tu lista"])
    # a SKIP role is listed only when the person sent it themself
    _db_write(running, "INSERT INTO captured_roles SELECT key, '2020-01-01', 'manual' FROM opportunities")
    page = deck()
    role = top_title(page)
    key = _key(running, role)
    drag(running, 260, 0)
    assert top_title(page) == role and status(running, key) is None
    gate = "document.querySelector('.deck-gate')"
    assert page.eval(f"{gate}.textContent").startswith("No pasa tu puntaje mínimo")
    assert page.eval(f"{gate}.querySelector('button.t').textContent") == "Postular de todos modos"
    page.eval(f"{gate}.querySelector('button.t').click()")  # without the reason nothing leaves
    assert "Escribe la razón de una línea para postular." in page.eval(f"{gate}.textContent")
    assert top_title(page) == role and status(running, key) is None
    page.eval(f"{gate}.querySelector('input').value = {REASON!r}")
    page.eval(f"{gate}.querySelector('button.t').click()")
    assert wait_for(lambda: status(running, key) == "To Apply")
    assert _decision(running, key) == [("To Apply", REASON, "SKIP")]
