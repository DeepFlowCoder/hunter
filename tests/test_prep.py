import datetime as dt
from pathlib import Path
import re
import urllib.parse
import zoneinfo

import pytest

from tooling import bank, documents, prep
from tooling import workflow
from tooling import app_core
from tests.chrome_pipe import Chrome, needs_chrome
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401
from tests.test_app import running, _key  # noqa: F401

JD = ("# Synthetic role\n- **URL:** https://fictional.example/fde\n---\n"
      "You will build the annual capacity plan with data and SQL.\n"
      "- Partner with the exec team and influence stakeholders.\n"
      "- Scale customer onboarding with automation.\n")
RESULT = {"fractions": {"title": 20, "seniority": 8, "geography": 15, "comp": 2, "skills": 9, "sector": 7},
          "dim_max": {"title": 25, "seniority": 10, "geography": 15, "comp": 15, "skills": 20, "sector": 15}}
DEBRIEFS = [dict(id=1, stage="Phone Screen", saved_on="2026-11-20", mood="Bien", question="Datos y planeación",
                 weakness="Me faltaron cifras", next_step="next")]


def seed_bank(company):
    told = bank.candidate("story", "Capacity rebalance", "Situation: demand moved.\nAction: I built a data model.\nResult: 12% less waiting.", tags=["datos"])
    fresh = bank.candidate("story", "Onboarding agent", "Situation: slow onboarding.\nAction: I automated it.\nResult: faster.", tags=["automatizacion", "cliente"])
    asked = bank.candidate("question", "How would you size an operations team?", tags=["datos"])
    asked["company"] = company
    generic = bank.candidate("question", "How do you plan with data?")
    bank.accept([told, fresh, asked, generic], {r["id"] for r in (told, fresh, asked, generic)})
    bank.record_use(told["id"], company, "2026-11-20", "Muy bien")
    return told, fresh, asked


def test_prep_combines_bank_debrief_recording_lessons_and_score_deterministically(prepared):
    _, row, _ = prepared
    told, fresh, asked = seed_bank(row["company"])
    first = prep.build(row, "Technical", JD, RESULT, debriefs=DEBRIEFS, lessons=["Cierra cada historia con un resultado explícito."])
    again = prep.build(row, "Technical", JD, RESULT, debriefs=DEBRIEFS, lessons=["Cierra cada historia con un resultado explícito."])
    assert first == again
    quotes = {x["theme"]: x["quote"] for x in first["assess"]}
    assert quotes["datos"] == "You will build the annual capacity plan with data and SQL."
    assert quotes["influencia"] == "Partner with the exec team and influence stakeholders."
    assert first["stories"][0]["id"] == fresh["id"]  # not yet told to this company
    told_entry = next(s for s in first["stories"] if s["id"] == told["id"])
    assert told_entry["told_here"][0]["date"] == "2026-11-20"
    assert first["rehearse"][0]["id"] == asked["id"] and first["asked_here"] == 1
    assert first["weak"] == {"dimension": "skills", "label": "Habilidades", "value": 9.0, "max": 20.0}
    assert first["gaps"] == ["Liderazgo", "Influencia y directivos"]
    assert first["previous"][0]["lesson"].startswith("Lleva cifras verificables")
    assert len(first["ask"]) == 3
    text = prep.markdown(first)
    assert "«Partner with the exec team" in text and "Habilidades (9/20)" in text
    assert "De tu primera llamada (2026-11-20)" in text and "Cierra cada historia" in text


def test_agenda_shows_both_time_zones_and_validates(prepared):
    _, row, _ = prepared
    prep.set_agenda(row, "Technical", "2026-12-17", "16:00", "Europe/Madrid")
    entry = prep.agenda(row)["Technical"]
    assert prep.when(entry, zoneinfo.ZoneInfo("America/Mexico_City")) == "jue 17 dic, 16:00 Madrid (09:00 tu hora)"
    assert prep.when(entry, zoneinfo.ZoneInfo("Europe/Madrid")) == "jue 17 dic, 16:00 Madrid"
    assert prep.when({"date": "2026-12-19", "time": "23:30", "zone": "America/Mexico_City"},
                     zoneinfo.ZoneInfo("Europe/Madrid")) == "sáb 19 dic, 23:30 Ciudad de México (06:30 tu hora, dom 20)"
    assert prep.when({"date": "2026-12-19", "time": "23:30", "zone": "America/New_York"}, MX).startswith("sáb 19 dic, 23:30 Nueva York")
    # The card's agent can save any zone; one outside the app's list keeps its own city word.
    assert prep.when({"date": "2026-12-19", "time": "23:30", "zone": "Asia/Tokyo"}, MX).startswith("sáb 19 dic, 23:30 Tokyo")
    for bad in (("Technical", "2026-13-01", "16:00", "Europe/Madrid"), ("Technical", "2026-12-17", "16:00", "Mars/Base"),
                ("Lunch", "2026-12-17", "16:00", "Europe/Madrid")):
        with pytest.raises(ValueError):
            prep.set_agenda(row, *bad)
    assert prep.round_for({"status": "Applied"}) == "Phone Screen"
    assert prep.round_for({"status": "Technical"}) == "Technical"
    assert prep.round_for({"status": "Technical"}, "Onsite") == "Onsite"


def test_saved_prep_file_is_created_once_and_keeps_human_edits(prepared):
    _, row, _ = prepared
    seed_bank(row["company"])
    prep.set_agenda(row, "Technical", "2026-12-17", "16:00", "Europe/Madrid")
    p = prep.build(row, "Technical", JD, RESULT, debriefs=[], schedule=prep.agenda(row)["Technical"])
    relative, created = prep.save(row, p, TODAY)
    assert (relative, created) == ("Prep/2026-12-17_tecnica.md", True)
    target = documents.role_root(row) / relative
    target.write_text(target.read_text() + "\nMy own notes\n")
    assert prep.save(row, p, TODAY) == (relative, False)
    assert "My own notes" in target.read_text()
    assert relative in documents.files(row)


MX = zoneinfo.ZoneInfo("America/Mexico_City")
MASTER = ("# Ana Synthetic\nana@fictional.example | https://fictional.example\n\n## Resumen\n"
          "Operations lead who orders teams with data. I ran planning for **6 teams** and cut response time 18%. "
          "I also shipped an AI support pilot.\n\n## Experiencia\n- Fictional Co, 2020-2026\n")


def test_relative_date_countdown_and_review_window():
    now = dt.datetime(2026, 12, 1, 21, 32, tzinfo=MX)
    tomorrow = {"date": "2026-12-02", "time": "10:00", "zone": "America/Mexico_City"}
    soon = {"date": "2026-12-01", "time": "22:30", "zone": "America/Mexico_City"}
    madrid = {"date": "2026-12-17", "time": "16:00", "zone": "Europe/Madrid"}
    assert prep.relative(tomorrow, now) == "Mañana · 10:00"
    assert prep.relative(soon, now) == "Hoy · 22:30"
    assert prep.relative(madrid, now) == "jue 17 dic · 09:00"  # on the reader's clock
    assert prep.relative(soon, now + dt.timedelta(days=1)) == "Ayer · 22:30"
    assert prep.countdown(prep.minutes_until(soon, now)) == "En 58 min"
    assert [prep.countdown(m) for m in (0, -5, 60, 80, 1439)] == ["Ya empezó", "Ya empezó", "En 1 h", "En 1 h 20 min",
                                                                  "En 23 h 59 min"]
    assert [prep.countdown(m) for m in (1440, 1500, 91 * 60 + 14, 2 * 1440 + 59)] == ["En 1 día", "En 1 día 1 h",
                                                                                     "En 3 días 19 h", "En 2 días"]
    assert prep.review_due(soon, now) and not prep.review_due(tomorrow, now) and not prep.review_due({}, now)
    assert prep.review_due(soon, dt.datetime(2026, 12, 1, 20, 30, tzinfo=MX))  # exactly two hours before
    assert not prep.review_due(soon, dt.datetime(2026, 12, 1, 20, 29, tzinfo=MX))
    assert not prep.review_due(soon, dt.datetime(2026, 12, 1, 22, 30, tzinfo=MX))  # started: the debrief follows


def test_figure_and_opening_come_from_what_is_already_written():
    assert prep.figure({"body": "Situation: demand moved.\nAction: I built a data model.\nResult: 12% less waiting."}) == "12% less waiting."
    assert prep.figure({"body": "Situation: slow.\nAction: I automated it.\nResult: faster."}) == "Faster."
    assert prep.figure({"body": "Led 6 teams through a migration. Nobody noticed."}) == "Led 6 teams through a migration."
    assert prep.figure({"body": ""}) == "" and prep.figure(None) == ""
    assert prep.opening(MASTER) == ("Operations lead who orders teams with data. I ran planning for 6 teams and cut "
                                    "response time 18%. I also shipped an AI support pilot.")
    assert prep.opening("# Name\n\n- only\n- bullets\n") == ""
    long = "# X\n\n## Summary\n" + " ".join(["This sentence has exactly eight words in it."] * 12)
    assert len(prep.opening(long).split()) <= prep.OPENING_WORDS and prep.opening(long).endswith(".")


def test_plan_is_one_list_without_repetition_and_review_reuses_it(prepared):
    _, row, _ = prepared
    told, fresh, asked = seed_bank(row["company"])
    p = prep.build(row, "Technical", JD, RESULT, debriefs=DEBRIEFS, lessons=["Cierra cada historia con un resultado explícito."])
    items = prep.plan(p)
    asks = [x["ask"] for x in items]
    assert len(asks) == len(set(asks))
    assert asks[:len(p["assess"])] == [x["label"] for x in p["assess"]]
    data = next(x for x in items if x["ask"] == "Planeación con datos")
    assert data["theme"] and data["quote"].startswith("You will build") and data["status"] == "ok"
    assert next(x for x in items if x["ask"] == "Liderazgo")["status"] == "none"  # a gap stays visible
    first_question = items[len(p["assess"])]
    assert first_question["ask"] == asked["title"] and first_question["asked_here"]
    assert data["title"] == told["title"] and data["told"] == "2026-11-20"
    review = prep.review(p, items, "Opening line.")
    assert review["opening"] == "Opening line." and len(review["stories"]) <= 3
    assert {s["title"] for s in review["stories"]} == {told["title"], fresh["title"]}
    assert next(s for s in review["stories"] if s["title"] == told["title"])["figure"] == "12% less waiting."
    assert review["lesson"].startswith("Lleva cifras verificables") and review["lesson_from"] == "previous"
    assert review["ask"] == p["ask"]


def _in_hour():
    """An agenda entry about 58 minutes from now (UTC), for the review that offers itself."""
    start = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=58)).replace(second=0, microsecond=0)
    return start.date().isoformat(), start.strftime("%H:%M")


def _with_jd(running, key):
    """The synthetic role, applied to, with the synthetic posting as its description."""
    running.browser.post("/disposicion", dict(csrf=running.browser.csrf(), k=key, d="aplicar", volver="/"))
    row = app_core.find_row(key, running.targets)
    Path(row["jd_path"]).write_text(JD)
    return row


def test_interview_mode_is_full_screen_with_plan_practice_and_review(running, monkeypatch):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    row = _with_jd(running, key)
    told, fresh, asked = seed_bank(row["company"])
    url = "/preparar?" + urllib.parse.urlencode({"k": key, "ronda": "Technical"})
    assert b.get(url, cookie=False)[0] == 403
    page = b.get(url)[2]
    # Focus mode: no general navigation, a clear exit, one filled button.
    assert "<nav aria-label=Principal" not in page and "<nav class=mobile-tabs" not in page and "Apagar" not in page
    assert f'<a href="/vacante?k={urllib.parse.quote(key, safe="")}">‹ Cerrar</a>' in page
    assert 'aria-current=page href="/preparar?' in page and '>Plan</a>' in page and page.count('class="btn p') == 1 and "Practicar una por una" in page
    # the heading is the interview; with no date it asks for it in one compact row beside the title
    assert "<h1 class=when>Técnica · " in page
    assert "<form class=ag-row " in page and "¿Cuándo es?" in page and "Sin fecha todavía" not in page
    assert page.index("<h1 class=when>") < page.index("¿Cuándo es?") < page.index("Lo que van a evaluar")
    assert "Registrar uso" not in page and "/banco/uso" not in page
    bar = page[page.index("<header class=fbar>"):page.index("</header>", page.index("<header class=fbar>"))]
    assert "Guardar copia en la carpeta" in bar and "Grabaciones y comentarios" in bar
    assert page.index("Lo que van a evaluar") < page.index("selección por temas fijos")  # provenance at the foot
    assert page.count(f"<b>{told['title']}</b>") == 0 and page.count(f"→ {told['title']}") >= 1

    # A date well ahead: a date near today falls inside the review window (REVIEW_MINUTES) and the page changes with the clock.
    form = dict(k=key, ronda="Technical", fecha="2030-06-20", hora="16:00", zona="Europe/Madrid")
    assert b.post("/preparar/agenda", form)[0] == 403
    form["csrf"] = b.csrf()
    assert b.post("/preparar/agenda", form)[0] == 303
    page = b.get(url)[2]
    assert "jue 20 jun, 16:00 Madrid" in page and "Fecha guardada." in page
    assert page.index("<h1 class=when>") < page.index("Lo que van a evaluar")
    assert "<form class=ag-row " not in page and "Cambiar fecha" in page[page.index("<details class=menu>"):]
    groups, options = zone_list(page)
    assert groups[:3] == ["Alemania", "Argentina", "Brasil"] and groups[-1] == "Otra"
    assert {"España", "Estados Unidos", "México"} <= set(groups)
    assert ("Europe/Madrid", " selected", "Madrid") in options and ("America/Mexico_City", "", "Ciudad de México") in options
    assert ("America/New_York", "", "Nueva York") in options and ("UTC", "", "UTC (tiempo universal)") in options
    assert len(options) < 50 and not {"Mexico City", "New York", "Sao Paulo", "Bogota"} & {label for _, _, label in options}
    review = b.get(url + "&vista=repaso")[2]
    assert re.search(r"role=timer aria-live=off>En \d+ días( \d{1,2} h)?<", review)

    practice = b.get(url + "&vista=practicar&n=1")[2]
    assert "Practicar: 1 de" in practice and "Van a evaluar" in practice and practice.count("<h1 class=ask>") == 1
    assert "&amp;n=2" in practice and "Anterior" not in practice and practice.count('class="btn p') == 1
    last = b.get(url + "&vista=practicar&n=999")[2]
    assert "Terminar y ver el repaso" in last and "‹ Anterior" in last
    story_screen = next(b.get(url + f"&vista=practicar&n={n}")[2] for n in range(1, 12)
                        if f"<b>{told['title']}</b>" in b.get(url + f"&vista=practicar&n={n}")[2])
    assert "12% less waiting." in story_screen and "Ver la historia completa" in story_screen
    assert "Cifras por verificar" in story_screen

    assert b.post("/preparar/guardar", dict(csrf=form["csrf"], k=key, ronda="Technical"))[0] == 303
    assert (documents.role_root(row) / "Prep" / "2030-06-20_tecnica.md").is_file()
    b.post("/preparar/guardar", dict(csrf=form["csrf"], k=key, ronda="Technical"))
    assert "se conservó tu versión" in b.get(url)[2]
    assert b.get("/preparar?k=missing")[0] == 404


def test_review_offers_itself_two_hours_before_and_never_calls_a_model(running, monkeypatch, stub_credential_store):
    from tooling import interview_coach, providers
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    row = _with_jd(running, key)
    told, fresh, _ = seed_bank(row["company"])
    master = documents.CV_ROOT / "maestro.md"
    master.parent.mkdir(parents=True, exist_ok=True)
    master.write_text(MASTER)

    def no_model(*args, **kwargs):
        raise AssertionError("the review never calls a model")
    monkeypatch.setattr(providers, "call", no_model)
    monkeypatch.setattr(interview_coach, "call_api", no_model)
    day, hour = _in_hour()
    prep.set_agenda(row, "Technical", day, hour, "UTC")
    url = "/preparar?" + urllib.parse.urlencode({"k": key, "ronda": "Technical"})
    page = b.get(url)[2]
    assert 'aria-current=page href="/preparar?' in page and '>Repaso</a>' in page and "Ya lo preparaste. Esto es solo un repaso." in page
    assert re.search(r"data-start=\"\d+\" role=timer aria-live=off>En (5[789]|60) min<", page)
    assert "Abre con esto (30 s)" in page and "I ran planning for 6 teams and cut response time 18%." in page
    assert f"<b>{told['title']}</b><span>12% less waiting. · cifra por verificar</span>" in page
    assert f"<b>{fresh['title']}</b>" in page and "Para preguntarles" in page
    assert 'class="btn p' not in page and "<nav aria-label=Principal" not in page
    assert stub_credential_store.calls() == []
    plan = b.get(url + "&vista=plan")[2]
    assert 'aria-current=page href="/preparar?' in plan and '>Plan</a>' in plan  # the plan is one tap away
    master.unlink()
    assert "Quién eres, qué problema resuelves y una cifra" in b.get(url)[2]


def zone_list(page):
    """(country groups, [(zone, ' selected' or '', label)]) of the ⋯ menu's «Ciudad de la invitación»."""
    start = page.index("<select id=menu-zona")
    select = page[start:page.index("</select>", start)]
    return (re.findall(r'<optgroup label="([^"]*)">', select),
            re.findall(r'<option value="([^"]+)"( selected)?>([^<]*)</option>', select))


def test_review_without_a_chosen_story_does_not_say_it_is_prepared(running):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    row = _with_jd(running, key)
    prep.set_agenda(row, "Technical", "2030-06-20", "16:00", "Europe/Madrid")
    url = "/preparar?" + urllib.parse.urlencode({"k": key, "ronda": "Technical", "vista": "repaso"})
    page = b.get(url)[2]
    assert "Todavía no hay historias elegidas para esta ronda." in page and "Ya lo preparaste" not in page
    assert "Para preguntarles" in page
    seed_bank(row["company"])
    assert "Ya lo preparaste. Esto es solo un repaso." in b.get(url)[2]
    # The card's agent can save a zone outside the list; the form keeps it chosen.
    prep.set_agenda(row, "Technical", "2030-06-20", "16:00", "Asia/Tokyo")
    groups, options = zone_list(b.get(url)[2])
    assert groups[-1] == "Otra" and options[-2:] == [("UTC", "", "UTC (tiempo universal)"), ("Asia/Tokyo", " selected", "Tokyo")]


@needs_chrome
def test_the_review_page_ticks_the_same_countdown_the_server_draws(running, tmp_path):
    key = _key(running, "Senior Program Manager, Operations")
    row = _with_jd(running, key)
    prep.set_agenda(row, "Technical", "2030-06-20", "16:00", "Europe/Madrid")
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        base = f"http://127.0.0.1:{running.app.port}"
        page.navigate(f"{base}/entrar?t={running.app.mint_entry()}")
        page.navigate(base + "/preparar?" + urllib.parse.urlencode({"k": key, "ronda": "Technical", "vista": "repaso"}))
        assert page.eval("document.querySelector('[data-start]').textContent").startswith("En ")
        minutes = [-5, 0, 1, 59, 60, 80, 1439, 1440, 1500, 91 * 60 + 14, 2 * 1440 + 59, 30 * 1440 + 61]
        assert page.eval(f"{minutes}.map(countdown)") == [prep.countdown(m) for m in minutes]
    finally:
        chrome.close()


def test_debrief_records_the_stories_told_instead_of_the_prep_page(running):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    row = _with_jd(running, key)
    workflow.transition(key, "Applied", "To Apply", TODAY)
    workflow.transition(key, "Phone Screen", "Applied", TODAY)
    told, fresh, _ = seed_bank("Another Co")
    page = b.get("/resumen?k=" + urllib.parse.quote(key, safe=""))[2]
    assert "¿Qué historias contaste?" in page and f'name="conte_{fresh["id"]}"' in page
    assert page.count("<fieldset>") == 5  # the five taps stay five steps
    form = dict(csrf=b.csrf(), k=key, actual="Phone Screen", desde=TODAY, mood="Muy bien", question="Caso práctico",
                weakness="SQL en vivo", next_step="next", days="7", **{"conte_" + fresh["id"]: "si", "conte_forged": "si"})
    assert b.post("/resumen", form)[0] == 303
    uses = {r["id"]: r["uses"] for r in bank.library() if r["kind"] == "story"}
    assert uses[fresh["id"]] == [{"company": row["company"], "date": TODAY, "outcome": "Muy bien"}]
    assert uses[told["id"]] == [{"company": "Another Co", "date": "2026-11-20", "outcome": "Muy bien"}]
    assert "Anoté 1 historia que contaste." in b.get("/vacante?k=" + urllib.parse.quote(key, safe=""))[2]
