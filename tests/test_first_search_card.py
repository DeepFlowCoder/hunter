"""Intent (approved plan «Auditar la UX de Hunter», part primeros-minutos): the first search shows its progress as a
card on the home, one line per source from `Search.status['lines']`, updated by a small fetch that never
reloads the page; the meta refresh stays only as the no-script fallback."""
import json
import time
import urllib.parse


from tooling import discover
from tests.chrome_pipe import Chrome, needs_chrome
from tests.support_app import Browser, _db
from tests.support_discover import TODAY

LINES = [("Gmail", "sin conectar", True), ("Bolsas", "3 nuevas, 1 con error", False)]


def _searching(env, **status):
    env.app.search.status = {"running": True, "started": "09:00", "finished": "", "finished_on": "",
                             "lines": list(LINES), "first": True, "ended": None, **status}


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
    assert 'class="btn p"' not in card.split("</article>")[0]  # a running search asks for nothing yet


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
    assert "location.reload()},5000)" in page  # scripts on, no card to update: the reload stays
    assert json.loads(_open(running).get("/busqueda/estado")[2])["html"] == ""


def test_the_closing_card_names_what_was_found_and_leads_to_the_roles_for_half_an_hour(running):
    _searching(running, **{"running": False, "finished": "09:04", "finished_on": TODAY, "ended": time.monotonic()})
    page = _open(running).get("/?carril=decidir")[2]
    assert f"Encontré {_db(running, 'SELECT count(*) FROM opportunities')[0][0]} vacantes; 2 pasan tu filtro" in page  # 2: the recorded roles over the threshold
    # the deck below holds the screen's filled button, so the card's own way to the roles is tinted
    assert '<a class="btn t" href="/?carril=decidir">Ver las que pasan</a>' in page
    running.app.search.status["ended"] = time.monotonic() - 31 * 60
    assert "id=primera-busqueda" not in _open(running).get("/")[2]


def _first_search_with_boards(running, monkeypatch, answering=()):
    """A real search where every board but `answering` fails as a page that will not answer, shown as the first one."""
    original = discover.fetch_target

    def fetch_board(client, target):
        if target["company"] in answering:
            return original(client, target)
        raise discover.FetchError(f"https://boards.example.test/{target['company']}/jobs", "HTTP 500 after 4 attempts", 500)

    monkeypatch.setattr(discover, "fetch_target", fetch_board)
    running.app.search._run()
    running.app.search.status.update(first=True, ended=time.monotonic())
    return _open(running)


def test_when_no_source_answers_the_card_blames_the_sources_not_the_profile(running, monkeypatch):
    b = _first_search_with_boards(running, monkeypatch)
    page = b.get("/?carril=decidir")[2]
    card = page[page.index("id=primera-busqueda"):page.index("</article>", page.index("id=primera-busqueda"))]
    assert "<h2>Ninguna de tus fuentes respondió</h2>" in card and "no es por lo que buscas" in card
    assert '<a class="btn t" href=/fuentes>Revisar mis fuentes</a>' in card
    assert '<a class="btn t" href="/?carril=decidir">Ver las que pasan</a>' in card  # the earlier roles stay one click away
    assert "pasan tu filtro" not in card and "href=/perfil" not in card  # no advice to change the profile
    assert json.loads(b.get("/busqueda/estado")[2])["html"].startswith("<h2>Ninguna de tus fuentes respondió</h2>")
    assert running.app.search.status["read"] == 0 and running.app.search.status["unread"] == 3


def test_a_page_that_does_not_answer_reads_in_words_without_its_address(running, monkeypatch):
    b = _first_search_with_boards(running, monkeypatch)
    plain = "La página falló de su lado; Hunter lo intenta de nuevo en la próxima búsqueda"
    assert ("Bolsa · Example Co", plain + ".", False) in running.app.search.status["lines"]
    home, decide = b.get("/")[2], b.get("/decidir")[2]
    assert f"<li>Bolsa · Example Co: {plain} · con aviso</li>" in home  # the sentence's period gives way to the tag
    assert f"Bolsa · Example Co: {plain}. ⚠</li>" in decide  # Decidir's search box shows the same lines
    for page in (home, decide):
        assert "FetchError" not in page and "after 4 attempts" not in page and "boards.example.test" not in page
    log = (running.tmp_path / "search-errors.log").read_text()  # the raw reason stays in the private log
    assert "HTTP 500 after 4 attempts (https://boards.example.test/Example Co/jobs)" in log


def test_when_a_source_answers_the_card_keeps_what_passed_the_filter(running, monkeypatch):
    b = _first_search_with_boards(running, monkeypatch, answering={"Example Co"})
    page = b.get("/")[2]
    assert "Ninguna de tus fuentes respondió" not in page and "pasan tu filtro</h2>" in page
    assert running.app.search.status["read"] == 1 and running.app.search.status["unread"] == 2
    # the boards that failed are named in the open, not only inside the fold, and the boards' summary line is not
    card = page[page.index("id=primera-busqueda"):page.index("<details>", page.index("id=primera-busqueda"))]
    assert ("pasan tu filtro</h2><p class=warn>Esta búsqueda no pudo leer Bolsa · SampleCorp, Bolsa · DemoOrg. "
            "<a href=/fuentes>Ver fuentes</a></p>") in card  # in the order the targets file lists them
    assert "Example Co" not in card and "Bolsas" not in card


def test_a_first_search_where_every_source_answers_names_no_failure(running, monkeypatch):
    b = _first_search_with_boards(running, monkeypatch, answering={"Example Co", "SampleCorp", "DemoOrg"})
    page = b.get("/")[2]
    card = page[page.index("id=primera-busqueda"):page.index("</article>", page.index("id=primera-busqueda"))]
    assert "pasan tu filtro</h2>" in card and "no pudo leer" not in card and "class=warn" not in card


@needs_chrome
def test_the_page_updates_the_card_in_place_without_reloading(running, tmp_path):
    _searching(running)
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Page.navigate", {"url": f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"}, page.session)
        page.wait("document.readyState === 'complete' && document.getElementById('primera-busqueda')")
        page.eval("window.stay = 1; window.polls = 0; "
                  "const f = window.fetch; window.fetch = function () { window.polls++; return f.apply(this, arguments); }")
        page.wait("window.polls >= 2", timeout=15)  # the first poll swaps in the server's own markup
        page.eval("window.node = document.getElementById('primera-busqueda').firstChild; window.mark = window.polls")
        page.wait("window.polls >= window.mark + 2", timeout=15)  # polls with nothing new must not rewrite the card
        assert page.eval("window.node === document.getElementById('primera-busqueda').firstChild")
        running.app.search.status["lines"].append(("Puntaje", "4 calificadas, 0 sin descripción", True))
        page.wait("document.getElementById('primera-busqueda').textContent.includes('4 calificadas')", timeout=8)
        running.app.search.status.update(running=False, ended=time.monotonic())
        page.wait("document.getElementById('primera-busqueda').textContent.includes('Encontré')", timeout=8)
        assert page.eval("window.stay") == 1  # no reload
    finally:
        chrome.close()


@needs_chrome
def test_the_card_that_finishes_beside_an_open_case_in_the_funnel_stays_tinted_and_leaves_the_cases_button_filled(running, tmp_path):
    """Review: the page's own update rebuilt the card with its button filled over the case's own filled one."""
    key = _db(running, "SELECT key FROM opportunities")[0][0]
    _searching(running)
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Page.navigate", {"url": f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"}, page.session)
        page.wait("document.readyState === 'complete'")
        chrome.send("Page.navigate", {"url": f"http://127.0.0.1:{running.app.port}/?carril=decidir&desde=panorama&etapa=0&k={urllib.parse.quote(key, safe='')}"}, page.session)
        page.wait("document.readyState === 'complete' && document.getElementById('primera-busqueda')")
        page.eval("window.stay = 1")
        running.app.search.status.update(running=False, ended=time.monotonic())
        page.wait("document.getElementById('primera-busqueda').textContent.includes('Encontré')", timeout=10)
        assert page.eval("window.stay") == 1  # swapped in place
        assert page.eval("document.querySelectorAll('#primera-busqueda .btn.p').length") == 0
        assert page.eval("document.querySelectorAll('#primera-busqueda a.btn.t[href=\"/?carril=decidir\"]').length") == 1
    finally:
        chrome.close()


@needs_chrome
def test_a_later_search_does_not_reload_the_page_while_a_decision_can_still_be_undone(running, tmp_path):
    """Review: the five-second reload of a running later search could unload the page inside Deshacer's eight seconds."""
    key = _db(running, "SELECT key FROM opportunities")[0][0]
    _searching(running, first=False)
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Page.navigate", {"url": f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"}, page.session)
        page.wait("document.readyState === 'complete'")
        chrome.send("Page.navigate", {"url": f"http://127.0.0.1:{running.app.port}/?carril=decidir&desde=panorama&etapa=0&k={urllib.parse.quote(key, safe='')}"}, page.session)
        page.wait("document.readyState === 'complete' && document.getElementById('deck')")
        page.eval("window.stay = 1; document.querySelector('[data-act=descartar]').click()")
        time.sleep(6.5)  # past the reload's five seconds, inside Deshacer's eight
        assert page.eval("window.stay") == 1 and page.eval("window.hunterBusy()") is True  # waiting, not reloaded
        page.wait("window.stay === undefined", timeout=20)  # once the answer is sent the page may reload again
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
