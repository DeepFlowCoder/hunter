"""Intent: the sidebar's «Última búsqueda» and Decidir's search box speak of the newest search that is over: the daily
one, which runs in its own process and leaves only its boards' report, after it ran and after the app restarts, or a
«Buscar ahora» that ended after it, with every line it wrote; a search that is running says «Buscando…». Worked
from the synthetic search of tests/test_app.py, whose today is Wednesday 25 Nov 2026."""
import datetime
import json
import re

from tooling import app as appmod, app_core, gmail_alerts
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import TODAY, env  # noqa: F401 (fixture)
from tests.test_inicio import _daily_search, _search

YESTERDAY = (datetime.date.fromisoformat(TODAY) - datetime.timedelta(days=1)).isoformat()


def _said(running, path="/decidir"):
    """(the sidebar's search line, Decidir's search box as (head, [line…])) of `path`, as the person reads them."""
    page = running.browser.get(path)[2]
    foot = re.search(r"<div class=foot>(?:<p>([^<]*)</p>)?<p><span class=\"dot", page).group(1)
    box = re.search(r"<div class=box><b>([^<]*)</b><ul>(.*?)</ul></div>", page, re.S)
    lines = box and [re.sub(r"<[^>]+>", "", li) for li in re.findall(r"<li[^>]*>.*?</li>", box.group(2))]
    return foot and foot.replace(" ", " "), box and (box.group(1), lines)


def _report_clock(running, day=TODAY):
    return json.loads((running.reports / f"{day}-discovery.json").read_text(encoding="utf-8"))["time"][:5]


def test_after_the_daily_search_the_sidebar_and_decidir_speak_of_it(running):
    # the app never searched: the daily search ran while it was closed, or the app restarted since
    _daily_search(running, failing={"SampleCorp"})
    at = _report_clock(running)
    sidebar, box = _said(running)
    assert sidebar == f"Última búsqueda: hoy, {at}"
    head, lines = box
    assert head == f"Búsqueda de las {at}"
    assert lines[0].startswith("Bolsa · SampleCorp: ") and lines[0].endswith(" ⚠")
    assert re.fullmatch(r"Bolsas: \d+ nuevas?, 1 con error ⚠", lines[1]) and len(lines) == 2
    assert all(_said(running, path)[0] == sidebar for path in ("/", "/fuentes", "/historial"))
    # Gmail that needs reconnecting leads, as the app's own search writes it
    gmail_alerts.save_state({"connected": False, "needs_reconnect": True}, running.app.gmail_state)
    assert _said(running)[1][1][0] == "Gmail: Reconecta Gmail en Fuentes ⚠"
    gmail_alerts.save_state({"connected": False, "needs_reconnect": False}, running.app.gmail_state)
    # every board answering: the box still says when the search ran and what the boards brought
    _daily_search(running)
    at = _report_clock(running)
    sidebar, (head, lines) = _said(running)
    assert sidebar == f"Última búsqueda: hoy, {at}" and head == f"Búsqueda de las {at}"
    assert len(lines) == 1 and re.fullmatch(r"Bolsas: \d+ nuevas?, 0 con error", lines[0])


def test_a_daily_search_newer_than_the_apps_own_speaks_instead_of_it(running):
    # a «Buscar ahora» of yesterday at 14:53 is still in the app's memory (the server stayed up)
    running.app.search.status.update(finished="14:53", finished_on=YESTERDAY, finished_at=f"{YESTERDAY}T14:53:00",
                                     lines=[("Bolsas", "3 nuevas, 0 con error", True),
                                            ("Puntaje", "4 calificadas, 0 sin descripción", True)])
    for report in running.reports.glob("*-discovery.json"):
        report.unlink()  # its own report is older than its end, so it never spoke for it
    assert _said(running) == ("Última búsqueda: ayer, 14:53",
                              ("Búsqueda de ayer a las 14:53",
                               ["Bolsas: 3 nuevas, 0 con error", "Puntaje: 4 calificadas, 0 sin descripción"]))
    # this morning's daily search wrote its report after that one ended
    _daily_search(running, failing={"DemoOrg"})
    at = _report_clock(running)
    sidebar, (head, lines) = _said(running)
    assert sidebar == f"Última búsqueda: hoy, {at}" and head == f"Búsqueda de las {at}"
    assert [line.split(":")[0] for line in lines] == ["Bolsa · DemoOrg", "Bolsas"]


def test_a_buscar_ahora_after_the_daily_search_speaks_for_itself_and_its_report_after_a_restart(running, monkeypatch):
    clock_day = datetime.date.today().isoformat()
    monkeypatch.setattr(app_core, "_today", lambda: clock_day)  # the clock the app's own search reads
    _daily_search(running, failing={"SampleCorp"}, day=clock_day)
    _search(running)  # every board answering; its report is written before it ends
    st = running.app.search.status
    sidebar, (head, lines) = _said(running)
    assert sidebar == f"Última búsqueda: hoy, {st['finished']}" and head == f"Búsqueda de las {st['finished']}"
    assert [line.split(":")[0] for line in lines] == [label for label, _, _ in st["lines"]]
    assert "Puntaje" in [label for label, _, _ in st["lines"]] and not any("SampleCorp" in line for line in lines)
    # the app restarts: its memory is gone and that search's own report is all that stays
    running.app.search.status = appmod.Search(running.app).status
    at = _report_clock(running, clock_day)
    sidebar, (head, lines) = _said(running)
    assert sidebar == f"Última búsqueda: hoy, {at}" and head == f"Búsqueda de las {at}"
    assert len(lines) == 1 and re.fullmatch(r"Bolsas: \d+ nuevas?, 0 con error", lines[0])


def test_an_earlier_daily_search_names_its_day(running):
    for days, sidebar_day, box_day in ((1, "ayer", "de ayer"), (3, "el domingo", "del domingo")):
        for report in running.reports.glob("*-discovery.json"):
            report.unlink()
        day = (datetime.date.fromisoformat(TODAY) - datetime.timedelta(days=days)).isoformat()
        _daily_search(running, day=day)
        at = _report_clock(running, day)
        sidebar, (head, _) = _said(running)
        assert sidebar == f"Última búsqueda: {sidebar_day}, {at}" and head == f"Búsqueda {box_day} a las {at}"
    # a newest report that cannot be read says no search, never the one before it
    (running.reports / f"{TODAY}-discovery.json").write_text("{", encoding="utf-8")
    assert _said(running) == (None, None)


def test_a_running_search_says_buscando_over_a_newer_report(running):
    running.app.search.status.update(running=True, started="09:00", lines=[])
    _daily_search(running, failing={"SampleCorp"})
    sidebar, box = _said(running)
    assert sidebar == "Buscando…" and box == ("Buscando… (desde 09:00; esta página se actualiza sola)", [])
    running.app.search.status["running"] = False
