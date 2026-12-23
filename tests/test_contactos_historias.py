"""Contactos e Historias (the approved UX plan, part 2): company rows grouped by what to do next, the interview-first
prep header, Practicar as a spoken question, the story list before its machinery, the one drafting panel and the
Biblioteca's shelves. Everything runs on the synthetic fixtures and asserts the rendered HTML."""
import re
import urllib.parse


from tooling import bank, interview_coach, linkedin_connections, prep, providers, referrals, ui_text
from tests.test_app import _key, running  # noqa: F401 (fixture)
from tests.test_app import TODAY
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_documents import prepared  # noqa: F401 (fixture)
from tests.test_drafting import setup_material
from tests.test_prep import _with_jd, seed_bank


def _text(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def _connections(tmp_path, monkeypatch):
    csv = tmp_path / "Connections.csv"
    csv.write_text("First Name,Last Name,Company,Position,Email Address,URL\n"
                   "Ana,Pérez,Example Co,Operations Director,ana@fictional.example,https://www.linkedin.com/in/fictional\n"
                   "Luis,Mora,SampleCorp,Talent Acquisition,luis@fictional.example,https://www.linkedin.com/in/fictional2\n",
                   encoding="utf-8")
    monkeypatch.setattr(linkedin_connections, "CONNECTIONS_PATH", str(csv))


def _rows(page):
    return re.findall(r'<div class=cx>.*?</div></div>', page.split("<main")[1].split("</main>")[0], re.S)


def test_contactos_are_one_row_per_company_in_groups_with_one_notice(running, tmp_path, monkeypatch):
    _connections(tmp_path, monkeypatch)
    b = running.browser
    page = b.get("/contactos")[2]
    main = page.split("<main")[1].split("</main>")[0]
    # the notice is said once, in the header; the old per-company sentences are gone
    assert main.count("no confirma que lleve la vacante") == 1 and "Podrías pedir apoyo" not in main
    assert main.index("no confirma que lleve la vacante") < main.index("<div class=cx>")
    assert re.search(r"<h2 class=groupline>Pide una intro · 2</h2>", main)
    # a row: company, its best role with the others counted, the person to ask, a state chip and the action at the end
    example = next(r for r in _rows(page) if "<b>Example Co</b>" in r)
    assert re.search(r"<span>(\d+ · )?[^<]+ · y \d+ más</span>", example)
    assert "Ana Pérez · Operations Director" in example and "<span class=chip>Sin pedir</span>" in example
    assert example.rindex("Pedir intro") > example.index("</summary>") and "&amp;tipo=referral" in example
    # whoever has nobody known is folded away
    assert re.search(r"<details class=more><summary>Sin contactos · \d+</summary>", main)
    assert "<form method=get action=/contactos><label for=buscar>Buscar empresa o persona</label>" in main


def test_contactos_follow_each_ask_with_short_dates_and_no_promise_that_hunter_sends(running, tmp_path, monkeypatch):
    _connections(tmp_path, monkeypatch)
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    form = dict(csrf=b.csrf(), k=key, tipo="referral", actual="", desde="", huella=referrals.fingerprint("Ana Pérez", "Example Co"))
    b.post("/mensaje/confirmar", {**form, "accion": "sent"})
    main = b.get("/contactos")[2].split("<main")[1].split("</main>")[0]
    waiting = main.split("<h2 class=groupline>Esperando respuesta · 1</h2>")[1].split("<h2 class=groupline>")[0]
    sent = ui_text.short_date(TODAY)
    assert f"Enviada el {sent}" in waiting and "te lo recordamos el " in waiting and "Abrir vacante" in waiting
    assert not re.search(r"\d{4}-\d{2}-\d{2}", _text(main))  # dates read «24 nov», never the stored form
    b.post("/mensaje/confirmar", {**form, "accion": "confirmed"})
    main = b.get("/contactos")[2].split("<main")[1].split("</main>")[0]
    done = main.split("<h2 class=groupline>Referencia confirmada · 1</h2>")[1]
    assert "<span class=\"chip is-ok\">Confirmada</span>" in done and "Esperando respuesta" not in main
    # opening a row shows its contacts and every role
    assert "<h3>Contactos</h3>" in done and "te refirió antes" in done and "<h3>Roles</h3>" in done


def test_contactos_filter_by_company_or_person(running, tmp_path, monkeypatch):
    _connections(tmp_path, monkeypatch)
    b = running.browser
    by_person = b.get("/contactos?q=luis")[2].split("<main")[1].split("</main>")[0]
    assert "<b>SampleCorp</b>" in by_person and "<b>Example Co</b>" not in by_person
    by_company = b.get("/contactos?q=example")[2].split("<main")[1].split("</main>")[0]
    assert "<b>Example Co</b>" in by_company and "<b>SampleCorp</b>" not in by_company
    assert "Ninguna empresa ni persona coincide" in b.get("/contactos?q=zzz")[2]


def test_the_interview_is_the_heading_and_each_gap_is_said_once(running, monkeypatch):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    row = _with_jd(running, key)
    seed_bank(row["company"])
    url = "/preparar?" + urllib.parse.urlencode({"k": key, "ronda": "Technical"})
    page = b.get(url)[2]
    assert f"<p class=eyebrow>{row['title']}</p><h1 class=when>Técnica · {row['company']}</h1>" in page
    assert page.count("<form class=ag-row ") == 1 and "Guardar fecha" not in page
    # the two themes with no story are named in the list, not again under «Prepara esto»
    assert page.count("Sin historia que encaje.") >= 2 and "Falta una historia de" not in page
    assert "Considera preparar una" not in page and "considera preparar una" not in page
    # one quiet button opens the add form on a sheet inside the mode and returns to the plan
    assert page.count("data-sheet=hoja-historia") == 1
    sheet = page.split("<dialog id=hoja-historia")[1].split("</dialog>")[0]
    assert "action=/banco/agregar" in sheet and 'name="volver" value="/preparar?k=' in sheet and " open" not in sheet.split(">")[0]
    opened = b.get(url + "&hoja=historia")[2]
    assert "<dialog id=hoja-historia class=sheet aria-labelledby=hoja-historia-t open>" in opened


def test_a_story_saved_from_the_interview_returns_to_the_plan_and_nowhere_else(running):
    b = running.browser
    back = "/preparar?k=abc&ronda=Technical&vista=plan"
    form = dict(csrf=b.csrf(), tipo="story", titulo="Cierre mensual", texto="Situación. Acción. Resultado: 5 días.", temas="datos")
    status, headers, _ = b.post("/banco/agregar", {**form, "volver": back})
    assert (status, headers["Location"]) == (303, back)
    assert len(bank.library()) == 1
    for elsewhere in ("//evil.example/x", "https://evil.example", "/ajustes", "/preparar?k=a\r\nX: y"):
        status, headers, _ = b.post("/banco/agregar", {**form, "titulo": "Otra " + elsewhere[:3], "volver": elsewhere})
        assert headers["Location"] == "/banco"


def test_practice_asks_a_spoken_question_hides_the_story_and_never_calls_a_model(running, monkeypatch):
    assert set(prep.SPOKEN) == set(bank.THEMES)  # every fixed theme has fixed wording
    assert prep.SPOKEN["liderazgo"] == "Cuéntame de una vez que lideraste un cambio difícil."

    def no_model(*args, **kwargs):
        raise AssertionError("Practicar never calls a model")
    monkeypatch.setattr(providers, "call", no_model)
    monkeypatch.setattr(interview_coach, "call_api", no_model)
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    row = _with_jd(running, key)
    told, fresh, _ = seed_bank(row["company"])
    url = "/preparar?" + urllib.parse.urlencode({"k": key, "ronda": "Technical", "vista": "practicar"})
    screens = [b.get(f"{url}&n={n}")[2] for n in range(1, 8)]
    asks = [re.search(r"<h1 class=ask>([^<]+)</h1>", s).group(1) for s in screens]
    spoken = {a for a in asks if a in prep.SPOKEN.values()}
    assert spoken and not any(a in ("Planeación con datos", "Liderazgo") for a in asks)  # the theme label is not the question
    first = screens[0]
    assert first.count("<h1 class=ask>") == 1 and "data-next" in first and "prefers-reduced-motion:no-preference" in first
    # the timer and the keys need scripts: the markup is hidden until they run, and nothing grades
    assert "<div class=timer data-timer hidden>" in first and "Solo cuenta; no califica" in first
    assert "ArrowRight" in first and "Escape" in first
    # the story waits behind «Ver mi historia»; nothing of it shows before
    story = next(s for s in screens if "<details class=gate>" in s)
    gate = story.index("<details class=gate>")
    assert story.index("Ver mi historia") > gate - 1 and "Tu historia" not in story[:gate]
    assert "<b>Capacity rebalance</b>" not in story[:gate] and "<b>Onboarding agent</b>" not in story[:gate]


def test_historias_open_with_the_rows_and_one_line_of_theme_chips(running):
    b = running.browser
    story = bank.candidate("story", "Cierre mensual", "Situación: lento.\nAcción: lo automaticé.\nResultado: bajó a 5 días.", tags=["datos"])
    plain = bank.candidate("story", "Equipo nuevo", "Situación: equipo sin dueño. Acción: lo ordené.", tags=["liderazgo"])
    question = bank.candidate("question", "¿Cómo decides con datos?", tags=["datos"])
    bank.accept([story, plain, question], {r["id"] for r in (story, plain, question)})
    bank.record_use(story["id"], "Synthetic Co", "2026-11-20", "Bien")
    bank.record_use(story["id"], "Other Co", "2026-11-21", "Bien")
    page = b.get("/banco")[2]
    main = page.split("<main")[1].split("</main>")[0]
    assert "2 historias, 1 pregunta y 0 casos." in main  # plurals follow the count
    # filled «Agregar historia» and flat «Importar», both opening a sheet; one filled button on the screen
    assert main.count('class="btn p"') == 1 and '<a class="btn p" href="/banco?hoja=agregar" data-sheet=agregar>Agregar historia</a>' in main
    assert '<a class=btn href="/banco?hoja=importar" data-sheet=importar>Importar</a>' in main
    assert "Una página HTML con tus preguntas de práctica" in main and "una página HTML" not in main
    # the search sits above the rows; the coverage is one line of chips, a missing theme a quiet link that opens the form
    assert main.index("Buscar título, tema o texto") < main.index("<ul class=cover") < main.index("<details class=sr>")
    assert "<span class=chip>Datos <b>1</b></span>" in main and "<table" not in main
    assert 'href="/banco?hoja=agregar&amp;tema=ambiguedad"' in main and 'aria-label="Agregar una historia de Ambigüedad"' in main
    # each row: title, theme chips, the state of its figure and its use
    rows = {re.search(r"<b>([^<]+)</b>", r).group(1): r for r in main.split("<details class=sr>")[1:]}
    assert "contada 2 veces" in rows["Cierre mensual"] and "cifra por verificar" in rows["Cierre mensual"]
    assert "sin cifra" in rows["Equipo nuevo"] and "<span class=chip>Liderazgo</span>" in rows["Equipo nuevo"]
    assert "<span class=chip>Pregunta</span>" in rows["¿Cómo decides con datos?"]
    opened = b.get("/banco?hoja=agregar&tema=ambiguedad")[2]
    assert "<dialog id=agregar class=sheet aria-labelledby=agregar-t open>" in opened and 'name="temas" value="Ambigüedad"' in opened


def test_the_draft_has_one_panel_a_way_back_in_the_header_and_a_readable_model(running):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    from tooling import app_core
    setup_material(app_core.find_row(key, running.targets))
    b.post("/disposicion", dict(csrf=b.csrf(), k=key, d="aplicar", volver="/"))
    page = b.get("/borrador?k=" + urllib.parse.quote(key, safe=""))[2]
    main = page.split("<main")[1].split("</main>")[0]
    assert "Claude propone cambios a tu CV, una nota y preguntas probables; nada se guarda sin respaldo en tu CV maestro." in main
    assert "Primero ves el texto exacto que sale a Anthropic." in main
    assert main.count("Revisar lo que se enviará") == 1 and main.count("<button class=p>") == 1 and "Empezar" not in main
    assert "claude-opus-5-5" not in page and re.search(r"Modelo: Claude (Opus|Sonnet|Haiku) \d", main)
    assert main.index("Revisar lo que se enviará") < main.index("<h3>CV completo</h3>")  # the full CV is the secondary option
    k = urllib.parse.quote(key, safe="")
    assert f'<p class=parent-link><a href="/vacante?k={k}">‹ Postulación</a></p>' in main
    # «En curso» is marked here too
    side = page.split("<nav class=side aria-label=Principal>")[1].split("</nav>")[0]
    assert '<a aria-current=page href="/?carril=curso">En curso</a>' in side
