"""Intent: Oportunidades, the home of the approved plan of the card home: «Decidir ahora» takes a paused role back to
Por decidir without archiving it, the home names the sources the last search could not read (the app's own, or the
daily one that runs in its own process and leaves only its report), the deck's end says how
many roles are in motion and when the next paused one returns, the roles being prepared lead to Por enviar from
their lane, and on the phone a lane is only rows that open each role's page. Worked from the synthetic search of tests/test_app.py, whose today is Wednesday 25 Nov 2026."""
import datetime
import os
import re
import urllib.parse

import pytest

from tooling import discover, gmail_alerts, linkedin_alerts, phone, triage, workflow
from tests.test_app import Browser, _db, _key, running  # noqa: F401 (fixture)
from tests.test_discover import TODAY, env  # noqa: F401 (fixture)


def _main(page):
    return page.split("<main")[1].split("</main>")[0]


def _q(key):
    return urllib.parse.quote(key, safe="")


def _send(key, day):
    workflow.decide(key, "To Apply", day)
    workflow.transition(key, "Applied", "To Apply", day)


def _search(running):
    """«Buscar ahora», as the person presses it, to its end."""
    assert running.browser.post("/buscar", {"csrf": running.browser.csrf()})[0] == 303
    running.app.search.thread.join(30)


def test_decidir_ahora_brings_a_paused_role_back_and_deals_it_alone(running):
    b = running.browser
    key = _key(running, "Operations Manager")
    workflow.decide(key, "Hold", TODAY, return_on="2026-12-05")
    status, hdrs, _ = b.post("/decidir/ahora", {"csrf": b.csrf(), "k": key})
    assert status == 303 and hdrs["Location"] == "/?carril=decidir&k=" + _q(key)
    page = _main(b.get(hdrs["Location"])[2])
    assert "Volvió a Por decidir." in page
    cards = re.findall(r"<article class=deck-card.*?<h2[^>]*>(.*?)</h2>", page, re.S)
    assert len(cards) == 1 and "Operations Manager" in cards[0]
    assert (_db(running, "SELECT status FROM opportunities WHERE key=?", (key,))[0][0] or "") == ""  # waiting, never Skipped
    assert "Nada para después" in b.get("/?carril=despues")[2]
    # pressed again from a page left open: the role is no longer paused and nothing changes
    status, hdrs, _ = b.post("/decidir/ahora", {"csrf": b.csrf(), "k": key})
    assert status == 303 and hdrs["Location"] == "/?carril=despues"
    assert "Esa vacante ya no está en pausa; recarga la página." in b.get("/?carril=despues")[2]


def test_the_home_names_the_sources_the_last_search_could_not_read(running, monkeypatch):
    original = discover.fetch_target

    def fetch_board(client, target):
        if target["company"] == "Example Co":
            raise TypeError("synthetic board parser failure")
        return original(client, target)

    monkeypatch.setattr(discover, "fetch_target", fetch_board)
    _search(running)
    page = _main(running.browser.get("/")[2])
    # the failed board by its own name, never the boards' summary line beside it
    assert re.search(r"<p class=warn role=status>La búsqueda de las \d\d:\d\d no pudo leer Bolsa · Example Co\. "
                     r"<a href=/fuentes>Ver fuentes</a></p>", page)
    monkeypatch.setattr(discover, "fetch_target", original)
    _search(running)
    assert "no pudo leer" not in running.browser.get("/")[2]


def test_the_home_says_when_the_search_itself_stopped_on_an_error(running, monkeypatch):
    original = discover.fetch_target

    def fetch_board(client, target):
        if target["company"] == "Example Co":
            raise TypeError("synthetic board parser failure")
        return original(client, target)

    def scoring_fails(*args, **kwargs):
        raise RuntimeError("synthetic scoring failure")

    monkeypatch.setattr(discover, "fetch_target", fetch_board)
    monkeypatch.setattr(triage, "run_daily", scoring_fails)
    _search(running)
    page = _main(running.browser.get("/")[2])
    # the failed board by name and the stop in words, never «Error» read as if it were a source
    assert re.search(r"<p class=warn role=status>La búsqueda de las \d\d:\d\d no pudo leer Bolsa · Example Co y se "
                     r"detuvo por un error\. <a href=/fuentes>Ver fuentes</a></p>", page)
    monkeypatch.setattr(discover, "fetch_target", original)
    _search(running)
    assert re.search(r"<p class=warn role=status>La búsqueda de las \d\d:\d\d se detuvo por un error\. ", _main(running.browser.get("/")[2]))


def _daily_search(running, failing=(), day=TODAY):
    """The daily search's board read as tooling/daily.sh runs it (`discover.py run`): another process, so nothing of
    it reaches the app's memory; only its report."""
    original = discover.fetch_target

    def fetch_board(client, target):
        if target["company"] in failing:
            raise discover.FetchError("https://boards.example.test/jobs", "HTTP 500")
        return original(client, target)

    discover.fetch_target = fetch_board
    try:
        discover.run(running.targets, client=running.app.client_factory(), today=day, log=open(os.devnull, "w"))
    finally:
        discover.fetch_target = original


def _notice(running):
    found = re.search(r"<p class=warn role=status>(.*?)</p>", _main(running.browser.get("/")[2]))
    return found and re.sub(r"\d\d:\d\d", "HH:MM", found.group(1))


def test_the_home_names_the_boards_the_daily_search_could_not_read(running):
    # the app never searched (the daily search ran while it was closed, or the app restarted since)
    _daily_search(running, failing={"SampleCorp", "DemoOrg"})
    assert _notice(running) == ("La búsqueda de las HH:MM no pudo leer Bolsa · SampleCorp, Bolsa · DemoOrg. "
                                "<a href=/fuentes>Ver fuentes</a>")
    # Gmail that needs reconnecting is named too, as the app's own search names it
    gmail_alerts.save_state({"connected": False, "needs_reconnect": True}, running.app.gmail_state)
    assert _notice(running).startswith("La búsqueda de las HH:MM no pudo leer Gmail, Bolsa · SampleCorp, ")
    gmail_alerts.save_state({"connected": False, "needs_reconnect": False}, running.app.gmail_state)
    # a later «Buscar ahora» speaks for itself, every board answering, even though its report is older than its end
    _search(running)
    assert _notice(running) is None
    # the next daily search, after that one ended, speaks again; it dates its report by the clock, as the app's
    # search did, and not by this test's fixed today
    running.app.search.status["finished_at"] = "2000-01-01T00:00:00"
    clock_day = datetime.date.today().isoformat()
    _daily_search(running, failing={"DemoOrg"}, day=clock_day)
    assert _notice(running) == "La búsqueda de las HH:MM no pudo leer Bolsa · DemoOrg. <a href=/fuentes>Ver fuentes</a>"
    _daily_search(running, day=clock_day)
    assert _notice(running) is None


def test_the_apps_own_search_keeps_its_lines_over_its_own_report(running, monkeypatch):
    def unreadable(*args, **kwargs):
        raise OSError("synthetic saved-mail failure")

    monkeypatch.setattr(linkedin_alerts, "read_inputs", unreadable)
    _search(running)  # its report, every board answering, is written before this search ends
    assert _notice(running) == "La búsqueda de las HH:MM no pudo leer Correos guardados. <a href=/fuentes>Ver fuentes</a>"


def test_an_earlier_daily_search_says_its_day_until_the_search_reminder_takes_its_place(running):
    today = datetime.date.fromisoformat(TODAY)  # Wednesday
    for days, when in ((1, "de ayer a las HH:MM"), (2, "del lunes a las HH:MM")):
        for report in running.reports.glob("*-discovery.json"):
            report.unlink()
        _daily_search(running, failing={"SampleCorp"}, day=(today - datetime.timedelta(days=days)).isoformat())
        assert _notice(running) == f"La búsqueda {when} no pudo leer Bolsa · SampleCorp. <a href=/fuentes>Ver fuentes</a>"
    for report in running.reports.glob("*-discovery.json"):
        report.unlink()
    _daily_search(running, failing={"SampleCorp"}, day=(today - datetime.timedelta(days=3)).isoformat())
    page = _main(running.browser.get("/")[2])
    assert "no pudo leer" not in page and "La última búsqueda terminó hace 3 días" in page
    # a newest report that cannot be read names no failure, never the older search's
    (running.reports / f"{TODAY}-discovery.json").write_text("{", encoding="utf-8")
    assert running.browser.get("/")[0] == 200 and _notice(running) is None


def test_the_decks_end_says_what_is_in_motion_and_when_the_next_paused_role_returns(running):
    _send(_key(running, "Senior Program Manager, Operations"), "2026-11-20")
    _send(_key(running, "Head of Operations"), "2026-11-23")
    workflow.decide(_key(running, "Operations Manager"), "Hold", TODAY, return_on="2026-12-05")
    page = _main(running.browser.get("/?carril=decidir")[2])
    end = page.split("<div class=\"deck-end")[1].split("<div class=deck-gate")[0]
    assert ('<p class=hint><a href="/?carril=curso">2 siguen en curso</a> · '
            '<a href="/?carril=despues">la próxima en pausa vuelve el 5 dic</a>.</p>') in end
    assert "<a href=/decidir>Ver todas</a>" in end


def test_the_roles_being_prepared_lead_to_por_enviar_from_their_lane(running):
    b = running.browser
    door = '<span>2 postulaciones por preparar</span><a class="btn t" href=/por-enviar>Preparar en orden</a>'
    for title in ("Senior Program Manager, Operations", "Head of Operations"):
        workflow.decide(_key(running, title), "To Apply", TODAY)
    assert door in _main(b.get("/?carril=curso")[2])
    assert "<h1>Por enviar</h1>" in b.get("/por-enviar")[2]
    for title in ("Senior Program Manager, Operations", "Head of Operations"):
        workflow.transition(_key(running, title), "Applied", "To Apply", TODAY)
    assert "por preparar" not in _main(b.get("/?carril=curso")[2])  # both sent: nothing left to prepare


def test_on_the_phone_a_lane_is_rows_that_open_each_roles_page(running):
    late, fresh = _key(running, "Senior Program Manager, Operations"), _key(running, "Head of Operations")
    _send(late, "2026-11-02")
    _send(fresh, "2026-11-23")
    a = running.app
    sid = a.new_session(via="phone")
    b = Browser(a.port)
    b.cookie = f"{a.cookie}={sid}"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(phone, "allowed_hosts", lambda cfg, port: {f"127.0.0.1:{port}"})
        page = _main(b.get("/?carril=curso")[2])
    assert "<section class=case" not in page
    # the overdue one first, as its own lane orders them, and only its step is filled
    assert re.findall(r'<div class=paso-role><a href="([^"]+)">', page) == [f"/vacante?k={_q(late)}", f"/vacante?k={_q(fresh)}"]
    assert len(re.findall(r'class="btn p"', page)) == 1
