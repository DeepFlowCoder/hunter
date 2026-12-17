"""Intent (approved plan «Auditar la UX de Hunter», part primeros-minutos): the first search shows its progress as a
card on the Conversación, one line per source from `Search.status['lines']`, updated by a small fetch that never
reloads the page or drops what the person typed; the meta refresh stays only as the no-script fallback."""
import json
import re
import time
from pathlib import Path

import pytest

from tests.chrome_pipe import CHROME, Chrome
from tests.test_app import Browser, _db, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

LINES = [("Gmail", "sin conectar", True), ("Bolsas", "3 nuevas, 1 con error", False)]


def _searching(env, **status):
    env.app.search.status = {"running": True, "started": "09:00", "finished": "", "lines": list(LINES),
                             "first": True, "ended": None, **status}


def _open(running):
    a = running.app
    b = Browser(a.port)
    b.get(f"/entrar?t={a.mint_entry()}")
    return b


def test_while_the_first_search_runs_the_card_lists_one_line_per_source(running):
    _searching(running)
    page = _open(running).get("/")[2]
    card = page[page.index("id=primera-busqueda"):]
    assert "Tu primera búsqueda" in card and "<li>Gmail: sin conectar</li>" in card
    assert "<li>Bolsas: 3 nuevas, 1 con error · con aviso</li>" in card  # a warning is said in words, not by colour
    assert "<noscript><meta http-equiv=refresh content=5></noscript>" in page  # the fallback without scripts
    assert 'http-equiv=refresh content=5>' not in page.replace("<noscript><meta http-equiv=refresh content=5></noscript>", "")
    chat = re.search(r"<section class=chat.*?</section>", page, re.S).group(0)
    assert 'class="btn p"' not in chat  # the closing card's «Ver las que pasan» is the one filled button, once it comes


def test_the_fetch_answers_with_the_card_and_whether_the_search_still_runs(running):
    _searching(running)
    status, headers, body = _open(running).get("/busqueda/estado")
    answer = json.loads(body)
    assert status == 200 and headers["Content-Type"].startswith("application/json")
    assert answer["running"] is True and "<li>Gmail: sin conectar</li>" in answer["html"]
    running.app.search.status.update(running=False, ended=time.monotonic())
    answer = json.loads(_open(running).get("/busqueda/estado")[2])
    assert answer["running"] is False and answer["html"].startswith("<h2>Encontré ")


def test_a_search_that_is_not_the_first_keeps_the_hint_and_the_reload(running):
    _searching(running, first=False)
    page = _open(running).get("/")[2]
    assert "id=primera-busqueda" not in page and "Buscando…" in page
    assert "<noscript><meta http-equiv=refresh content=5></noscript>" in page  # scripts off: the page reloads
    assert "setTimeout(function(){location.reload()},5000)" in page  # scripts on, no card to update: the reload stays
    assert json.loads(_open(running).get("/busqueda/estado")[2])["html"] == ""


def test_the_closing_card_names_what_was_found_and_leads_to_the_roles_for_half_an_hour(running):
    _searching(running, **{"running": False, "finished": "09:04", "ended": time.monotonic()})
    page = _open(running).get("/")[2]
    assert f"Encontré {_db(running, 'SELECT count(*) FROM opportunities')[0][0]} vacantes; 2 pasan tu filtro" in page  # 2: the recorded roles over the threshold
    assert '<a class="btn p" href=/decidir>Ver las que pasan</a>' in page
    running.app.search.status["ended"] = time.monotonic() - 31 * 60
    assert "id=primera-busqueda" not in _open(running).get("/")[2]


@pytest.mark.skipif(not Path(CHROME).is_file(), reason="needs Chrome")
def test_the_page_updates_the_card_in_place_and_keeps_what_was_typed(running, tmp_path):
    _searching(running)
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Page.navigate", {"url": f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"}, page.session)
        page.wait("document.readyState === 'complete' && document.getElementById('primera-busqueda')")
        page.eval("window.stay = 1; window.polls = 0; document.getElementById('escribe').value = 'buscar acme'; "
                  "const f = window.fetch; window.fetch = function () { window.polls++; return f.apply(this, arguments); }")
        page.wait("window.polls >= 2", timeout=15)  # the first poll swaps in the server's own markup
        page.eval("window.node = document.getElementById('primera-busqueda').firstChild; window.mark = window.polls")
        page.wait("window.polls >= window.mark + 2", timeout=15)  # polls with nothing new must not rewrite the card
        assert page.eval("window.node === document.getElementById('primera-busqueda').firstChild")
        running.app.search.status["lines"].append(("Compuerta", "4 calificadas, 0 sin descripción", True))
        page.wait("document.getElementById('primera-busqueda').textContent.includes('4 calificadas')", timeout=8)
        running.app.search.status.update(running=False, ended=time.monotonic())
        page.wait("document.getElementById('primera-busqueda').textContent.includes('Encontré')", timeout=8)
        assert page.eval("[window.stay, document.getElementById('escribe').value]") == [1, "buscar acme"]  # no reload
    finally:
        chrome.close()


def test_only_the_first_profile_starts_the_first_search(running):
    b = running.browser
    form = {"csrf": b.csrf("/bienvenida"), "base": "ai-fde", "name": "Otro", "titles": "analista de datos: 25",
            "skills": "datos: sql", "pais": "MX", "ciudades": "Monterrey", "band_min": "0", "band_max": "0",
            "hard_floor": "0", "disqualifiers": "", "apply": "70", "consider": "50"}
    assert b.post("/bienvenida", form)[0] == 303
    assert running.app.search.status["first"] is False  # the fixture already has a profile: this one is an addition
    running.app.search.thread.join(30)
    for path in running.profiles.glob("*.yaml"):
        path.unlink()
    assert b.post("/bienvenida", {**form, "name": "Primero"})[0] == 303
    assert running.app.search.status["first"] is True
