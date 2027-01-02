"""Por enviar: one confirm prepares each role's case (tailored CV, cover note, answers) and per-person messages
(the plan's «Done» for this screen; the batch runs tooling/caso.py, whose gates tests/test_caso.py owns).

Every number below is typed from the synthetic fixtures, never read back from the code under test.
"""
import re
import sqlite3
import threading
import urllib.parse
from pathlib import Path

import pytest


from tests.support_prefill import FORM_URL
from tooling import (adelanto, app_core, applications, cv_gen, drafting, modelo_borrador, outreach, prefill, providers, referrals,
                     second_reader as sr)
from tests.support_app import _db
from tests.support_discover import TODAY
from tests.support_por_enviar import CV, FakeApi, NOTE, confirm, drafts_of, outcomes, reads, review

NAMES = ("Rosa", "Quintero", "Mario", "Vela")


def test_a_role_without_its_own_cv_names_the_pdf_the_fill_would_upload(batch):
    # Intent (SCR-1162, textos): «CV para la vacante» names the variant PDF «Llenar en Hunter» uploads, not «Sin CV».
    env, keys = batch
    variants = Path(applications.VARIANTS_DIR)
    variants.mkdir(parents=True, exist_ok=True)
    (variants / "Program-Regulated.pdf").write_bytes(b"%PDF-variant")
    page = env.browser.get("/por-enviar")[2]
    assert page.count("Sin CV hecho para esta vacante · se subirá Program-Regulated.pdf") == 3 and "Sin CV</p>" not in page


def test_one_confirm_prepares_three_roles_with_one_key_read_and_no_contact_name(batch, monkeypatch, stub_credential_store):
    env, keys = batch
    b = env.browser
    assert b.get("/por-enviar", cookie=False)[0] == 403
    page = b.get("/por-enviar")[2]
    assert page.count("Sin borrador") == 3 and page.count("Sin CV") == 3 and "Preparar borradores con Claude (3)" in page
    # The extension sentence is marked browser-only; Hunter's window shows «Llenar en Hunter» in its place.
    assert ("Greenhouse<span data-solo-navegador> · empareja la extensión en Prellenado para llenarlo.</span>"
            "<span data-solo-ventana> · ábrelo con «Llenar en Hunter».</span>") in page and "2 personas" in page  # Example Co has Rosa and Mario
    text, token = review(b)
    assert "Revisar antes de preparar 3 vacantes" in text and "Anthropic" in text
    # One role: the cv use's typical 8000 in and 3000 out tokens at claude-opus-5-5 prices (US$0.092) plus the
    # borradores use's 12000 and 4000 at claude-sonnet-5-5 prices (US$0.064); 3 × 0.156 = 0.468, rounded up.
    assert "Costo estimado: <b>US$0.47</b>" in text
    assert text.count("Petición completa · CV para la vacante") == 3 and reads(stub_credential_store) == []
    assert text.count("Tu CV maestro (una vez") == 1 and "Built a capacity model in SQL" in text
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    assert b.post("/por-enviar/redactar", dict(csrf=b.csrf(), revision=token))[0] == 303  # unconfirmed
    assert api.requests == [] and reads(stub_credential_store) == []
    lote = confirm(env, token)
    assert len(api.requests) == 6 and drafts_of(env, keys) == [1, 1, 1] and drafts_of(env, keys, "cv") == [1, 1, 1]
    assert len(reads(stub_credential_store)) == 1
    assert outcomes(lote) == {k: {"cv": "saved", "nota": "saved"} for k in keys}
    assert not any(name in sent for name in NAMES for sent, _ in api.requests)
    page = b.get("/por-enviar")[2]
    assert page.count("Por revisar") >= 6 and "Lote terminado: 6 borradores guardados." in page and "Gastaste" in page
    role = b.get("/vacante?k=" + urllib.parse.quote(keys[0], safe=""))[2]
    assert "Cómo la preparó Hunter (1 vez)" in role and "<code>cv_gen.draft</code>" in role


def test_por_enviar_reads_as_rows_with_what_is_missing_and_the_batch_action_in_the_head(batch):
    env, keys = batch
    page = env.browser.get("/por-enviar")[2].split("<main")[1].split("</main>")[0]
    head = page.split("<div class=head>")[1].split("</div></div>")[0]
    assert "<button class=p>Preparar borradores con Claude (3)</button>" in head and 'action=/por-enviar/revisar' in head
    rows = re.findall(r'<div class=po-row><span class="score[^"]*">.*?</span><div class=po-main><a href="/vacante\?k=[^"]+">'
                      r'([^<]+)</a><p>([^<]+)</p></div><div class=po-go><a class="btn t" href="([^"]+)">([^<]+)</a>', page)
    assert len(rows) == 3
    for name, falta, href, step in rows:
        assert falta.startswith("Falta: CV · borrador")
        assert step == "Preparar CV" and href.startswith("/cv?k=")
    assert any("2 conocidos" in falta for _, falta, _, _ in rows)  # Example Co has Rosa and Mario
    # the state of every step stays one tap away, under its row
    assert page.count("<details class=\"tap po-more\"><summary>Ver el estado de cada paso</summary>") == 3
    assert page.count("<h3>Preparar") == 0 and "Revisar lo que se enviará" not in page


def test_a_failing_role_shows_its_cause_while_the_others_save(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    _, token = review(b)
    # DemoOrg's role: Por enviar sorts by company, so the batch runs it first and both roles after it must still run.
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi(fail_for="Head of Operations"))
    lote = confirm(env, token)
    assert drafts_of(env, keys) == [1, 1, 0] and drafts_of(env, keys, "cv") == [1, 1, 0]
    failed = [k for k, r in outcomes(lote).items() if r == {"cv": "error", "nota": "error"}]
    assert failed == [keys[2]] and lote["order"][0] == keys[2]
    assert "No pude conectar" in lote["results"][failed[0]]["steps"]["nota"]["error"]
    page = b.get("/por-enviar")[2]
    assert page.count("No pude redactar: No pude consultar Claude. No pude conectar con Claude.") == 2  # CV and note
    assert "y 2 sin guardar (la causa está en su fila)" in page


def test_a_role_that_cannot_go_is_listed_apart_and_the_others_still_run(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    long_role = app_core.find_row(keys[1], env.targets)
    with open(long_role["jd_path"], "a", encoding="utf-8") as jd:
        jd.write("x" * drafting.MAX_SOURCE)  # past the longest description a request may carry
    text, token = review(b)
    assert "Revisar antes de preparar 2 vacantes" in text and "No entran: " in text
    assert f"{long_role['company']} · {long_role['title']}: La vacante es demasiado larga" in text
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    lote = confirm(env, token)
    assert len(api.requests) == 4 and sorted(lote["results"]) == sorted(k for k in keys if k != keys[1])
    assert drafts_of(env, keys) == [1, 0, 1]


def test_a_reply_its_gate_refuses_saves_nothing_for_that_step_and_says_so(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    _, token = review(b)
    invented = {**CV, "summary": "Led a team of 40 engineers at Initech."}
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi(replies={"cv": invented}))
    lote = confirm(env, token)
    assert outcomes(lote) == {k: {"cv": "gate", "nota": "saved"} for k in keys}
    assert drafts_of(env, keys, "cv") == [0, 0, 0] and drafts_of(env, keys) == [1, 1, 1]
    assert b.get("/por-enviar")[2].count("no guardé ese CV. El detalle está en la vacante.") == 3


def test_a_note_with_an_untraced_sentence_is_saved_with_its_mark_and_its_row_says_so(batch, monkeypatch):
    # Intent: a note failing its gate is saved with its marks and only its approval is refused (tests/test_caso.py).
    env, keys = batch
    b = env.browser
    _, token = review(b)
    untraced = {**NOTE, "cover_note": [*NOTE["cover_note"],
                                       {"source": "M4", "text": "I also led a team of 40 engineers at Initech."}]}
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi(replies={"application": untraced}))
    lote = confirm(env, token)
    assert outcomes(lote) == {k: {"cv": "saved", "nota": "marked"} for k in keys} and drafts_of(env, keys) == [1, 1, 1]
    page = b.get("/por-enviar")[2]
    assert ("Lote terminado: 6 borradores guardados (3 notas con afirmaciones sin respaldo que corregir antes de "
            "aprobar). Gastaste") in page
    assert page.count("Por revisar · 1 afirmación sin respaldo") == 3


def test_a_daily_budget_too_small_for_one_role_reads_no_key_and_each_step_says_why(batch, monkeypatch,
                                                                                  stub_credential_store):
    env, keys = batch
    b = env.browser
    sr.set_daily_budget(0.10)  # below one role's worst case: the CV's 8000-token output ceiling alone is US$0.16
    text, token = review(b)
    assert "Con lo que queda hoy no cabe ninguna vacante" in text
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    lote = confirm(env, token)
    assert api.requests == [] and reads(stub_credential_store) == []
    assert outcomes(lote) == {k: {"cv": "budget", "nota": "budget"} for k in keys} and lote["spent"] == 0
    assert b.get("/por-enviar")[2].count("No pude redactar: El presupuesto diario no alcanza") == 6


def test_stale_review_and_missing_key_start_nothing(batch, monkeypatch, stub_credential_store):
    env, keys = batch
    b = env.browser
    _, token = review(b)
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    b.post("/por-enviar/redactar", dict(csrf=b.csrf(), revision="old", confirmo="si"))
    assert "venció" in b.get("/por-enviar")[2] and api.requests == []


def test_known_people_get_one_message_each_and_receipts_hold_only_fingerprints(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    url = "/por-enviar/conocidos?k=" + urllib.parse.quote(keys[0], safe="")
    page = b.get(url)[2]
    assert "Hola Rosa, " in page and "Hola Mario, " in page and page.count("id=msg-") == 2 and page.count("readonly>Hola") == 2
    fps = re.findall(r'name="huella" value="([0-9a-f]{24})"', page)
    assert sorted(fps) == sorted(referrals.fingerprint(n, "Example Co") for n in ("Rosa Quintero", "Mario Vela"))
    for fp in fps:
        assert b.post("/por-enviar/enviado", dict(csrf=b.csrf(), k=keys[0], huella=fp))[0] == 303
    assert sorted(outreach.asked_contacts(keys[0])) == sorted(fps)
    assert {r[0] for r in _db(env, "SELECT fp FROM outreach_contacts")} == set(fps)
    stored = str(_db(env, "SELECT * FROM outreach")) + str(_db(env, "SELECT * FROM outreach_contacts"))
    assert not any(name in stored for name in NAMES)
    page = b.get(url)[2]
    assert page.count("✓ Enviado el") == 2 and "¿Lo enviaste?" not in page
    assert b.post("/por-enviar/enviado", dict(csrf=b.csrf(), k=keys[0], huella="0" * 24))[0] == 303
    assert len(_db(env, "SELECT * FROM outreach_contacts")) == 2  # an unknown person is refused


def test_next_role_link_goes_to_the_next_draft_to_review(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    _, token = review(b)
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi())
    confirm(env, token)
    first = "/borrador?k=" + urllib.parse.quote(keys[0], safe="")
    assert "Siguiente vacante" in b.get(first)[2]
    status, headers, _ = b.get("/por-enviar/siguiente?k=" + urllib.parse.quote(keys[0], safe=""))
    assert status == 303 and headers["Location"].startswith("/borrador?k=") and keys[0] not in urllib.parse.unquote(headers["Location"])


def test_per_person_receipt_survives_a_prior_first_ask(env):
    # outreach keeps one referral row per vacancy; the second person must still be remembered.
    from tooling import pipeline_db as db
    con = db.connect()
    con.execute("INSERT INTO opportunities(key,company,title,status) VALUES('k','Example Co','Role','To Apply')")
    db.commit_back(con)
    assert outreach.confirm("k", "referral", "", "", "sent", TODAY, fp="a" * 24) is True
    assert outreach.confirm("k", "referral", "", "", "sent", TODAY, fp="a" * 24) is False
    assert outreach.confirm("k", "referral", "", "", "sent", TODAY, fp="b" * 24) is True
    assert sorted(outreach.asked_contacts("k")) == ["a" * 24, "b" * 24]


def test_the_key_is_read_in_the_worker_not_the_request_thread(batch, monkeypatch):
    # llm-2: the POST runs under the app lock and the Keychain can wait on a dialog, so the read moved to the worker.
    env, keys = batch
    b = env.browser
    _, token = review(b)
    depths = []
    real = providers.api_key

    def watching(provider, keychain=None):
        lock = env.app.lock
        depths.append(lock.depth if lock.owner == threading.get_ident() else 0)
        return real(provider, keychain)

    monkeypatch.setattr(providers, "api_key", watching)
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi())
    confirm(env, token)
    assert depths == [0], "the key was read under the app lock, in the request thread"


def test_a_missing_key_is_one_read_for_the_whole_batch(batch, monkeypatch):
    # A missing or locked Keychain must not mean one read (one dialog, one wait) per role.
    env, keys = batch
    b = env.browser
    _, token = review(b)
    calls = []

    def no_key(provider, keychain=None):
        calls.append(provider)
        raise drafting.coach.NoKey("Falta tu clave de Anthropic en el Llavero; guárdala desde Mi perfil.")

    monkeypatch.setattr(providers, "api_key", no_key)
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi())
    lote = confirm(env, token)
    assert len(calls) == 1, "each role read the Keychain again"
    assert len(lote["results"]) == 3
    assert all("Llavero" in s["error"] for r in lote["results"].values() for s in r["steps"].values())



WORKDAY = ("https://exampleco.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Process-Analyst_JR-9",
           "https://samplecorp.wd1.myworkdayjobs.com/en-US/Jobs/job/Mexico-City/Operations-Manager_JR-11")
PANORAMA = "/?carril=panorama&etapa=1"


def _side(page):
    start = page.index("<section class=pano-side")
    return page[start:page.index("</main>", start)]


def _group(page, name):
    side = _side(page)
    start = side.index(f"data-group={name}")
    end = side.find("<section class=pn-group", start)
    return side[start:end if end != -1 else len(side)]


@pytest.fixture
def ahead(batch, monkeypatch):
    """Two roles with approved drafts at Workday pages (so the run takes them) and one still without drafts."""
    env, keys = batch
    db = sqlite3.connect(env.db)
    for key, url in zip(keys[:2], WORKDAY):
        db.execute("UPDATE opportunities SET url=? WHERE key=?", (url, key))
    db.commit()
    db.close()
    from tooling import por_enviar_ui
    real = por_enviar_ui.Views.drafts_state
    monkeypatch.setattr(por_enviar_ui.Views, "drafts_state",
                        lambda self, h, row: ("Aprobado", "approved") if row["key"] in keys[:2] else real(self, h, row))
    monkeypatch.setattr(modelo_borrador, "check", lambda row, score: {})
    return env, keys[:2], keys[2]


def _ticks(page, group):
    """(name, key) of each checkbox of a group, in page order: the order the roles are opened in."""
    return re.findall(r'name="(k\d+)" value="([^"]+)"', _group(page, group))


def test_preparando_draws_the_groups_by_next_step_with_one_filled_button_and_one_control_per_row(ahead):
    env, keys, left = ahead
    page = env.browser.get(PANORAMA)[2]
    side = _side(page)
    assert [h for h in re.findall(r"<h3 id=\"pn-g-\w+\">([^<]+?) <span", side)] == ["Listas para abrir", "Sin preparar"]
    assert "· 2</span>" in _group(page, "lista") and "· 1</span>" in _group(page, "sin_preparar")
    assert side.count('class="btn p"') == 1 and "Abrir y llenar" in _group(page, "lista") and "Elegir las listas" not in side
    assert "pn-bar" not in side and "checked" not in side  # nothing arrives ticked
    assert len(re.findall(r'type=checkbox name="k\d+"', _group(page, "lista"))) == 2
    assert "CV con Opus 5.5 y nota con Sonnet 5.5, los modelos que tienes elegidos." in _group(page, "lista")
    assert "Opus 5.5 escribe el CV y Sonnet 5.5 la nota. Antes de gastar ves el texto, quién lo recibe y el costo." in _group(page, "sin_preparar")
    for row in re.findall(r"<li class=pn-prep.*?</li>", side, re.S):
        assert row.count("type=checkbox") + row.count('class="btn t"') + row.count("data-llenar-hunter") <= 1


def test_open_and_fill_starts_the_run_and_abiertas_says_which_one_fills_and_how_long_each_took(ahead, monkeypatch):
    env, keys, left = ahead
    b, run, now = env.browser, env.app.adelanto, [100.0]
    run.clock = lambda: now[0]
    (n0, first), (n1, second) = _ticks(b.get(PANORAMA)[2], "lista")
    status, hdrs, _ = b.post("/por-enviar/elegidas", {"csrf": b.csrf(), "accion": "abrir", n0: first, n1: second, "volver": PANORAMA})
    assert status == 303 and hdrs["Location"] == PANORAMA
    assert run.state(first) == ("cola", 0) and run.state(second) == ("cola", 0)
    page = b.get(PANORAMA)[2]
    assert "Hunter llena 2 detrás, una a la vez. Sigue con lo tuyo: aquí ves cuál va y cuánto lleva." in page
    assert "Abiertas" in page and "En fila" in _group(page, "abiertas") and "Detener la fila" in _group(page, "abiertas")
    fragment = b.get(PANORAMA + "&parcial=1")[2]  # what the page fetches every 3 s: the groups alone, drawn as the page draws them
    assert fragment.startswith("<div class=pn-groups data-live") and "<html" not in fragment and "Hunter llenó 0 de 2." in fragment
    assert "Hunter llenó 0 de 2." in page and "data-llenar-clave" not in _group(page, "abiertas")  # a queued role has no window yet
    assert "pn-groups data-live data-ahead" in page and "pn-groups data-live data-ahead" in fragment  # a queued role makes the page ask the window for the next one
    assert "adelantar: true" in page
    assert run.next(lambda key: True) == first
    assert "pn-groups data-live data-ahead" in b.get(PANORAMA)[2]  # the second is still queued
    now[0] += 90
    page = b.get(PANORAMA)[2]
    assert "Hunter llenó 0 de 2. Llena ahora Example Co; 1 esperan en fila." not in page  # the singular is «espera»
    assert "Llena ahora" in page and "1 espera en fila." in page and "lleva 1 min" in page and "Las anteriores" not in page
    now[0] += 30
    assert run.report(first, "revision") and run.next(lambda key: True) == second
    now[0] += 30
    page = b.get(PANORAMA)[2]
    assert "Hunter llenó 1 de 2." in page and "Las anteriores tardaron cerca de 2 min cada una." in page
    assert "En Revisión: falta tu Submit" in page and "hace 0 min" not in page
    assert run.report(second, "preguntas", 2) and run.next(lambda key: True) == ""
    page = b.get(PANORAMA)[2]
    assert "<div class=pn-groups data-ahead" not in page and " data-ahead data-refresh" not in page  # nothing queued: the page stops asking
    assert "Hunter terminó de llenar: 1 espera tu Submit y 1 tiene preguntas para ti." in page and "Hunter llenó" not in page
    assert "Hunter terminó de llenar" not in b.get(PANORAMA)[2]  # said once


def test_a_single_page_form_is_filled_behind_and_says_lista_while_a_system_not_allowed_waits_for_the_person(ahead):
    env, keys, left = ahead
    b, run = env.browser, env.app.adelanto
    db = sqlite3.connect(env.db)
    db.execute("UPDATE opportunities SET url=? WHERE key=?", (FORM_URL, keys[0]))
    db.execute("UPDATE opportunities SET url=? WHERE key=?", ("https://apply.workable.com/acme/j/ABC123DEF4/", keys[1]))
    db.commit()
    db.close()
    (n0, first), (n1, second) = _ticks(b.get(PANORAMA)[2], "lista")
    assert {first, second} == set(keys)
    b.post("/por-enviar/elegidas", {"csrf": b.csrf(), "accion": "abrir", n0: first, n1: second, "volver": PANORAMA})
    taken, waits = (first, second) if first == keys[0] else (second, first)
    assert run.state(taken) == ("cola", 0) and run.state(waits) is None
    assert "En fila: se llena cuando la abras" in _group(b.get(PANORAMA)[2], "abiertas")
    assert run.next(lambda key: True) == taken and run.report(taken, "lista")
    page = b.get(PANORAMA)[2]
    assert "Llena: falta tu Submit" in page and "Hunter terminó de llenar: 1 espera tu Submit." in page


def test_a_press_with_nothing_ticked_says_so_and_stop_keeps_the_open_windows(ahead):
    env, keys, left = ahead
    b, run = env.browser, env.app.adelanto
    assert b.post("/por-enviar/elegidas", dict(csrf=b.csrf(), accion="abrir", volver=PANORAMA))[0] == 303
    assert "Marca la casilla de las que quieres abrir." in b.get(PANORAMA)[2] and run.state(keys[0]) is None
    assert b.post("/por-enviar/elegidas", dict(csrf=b.csrf(), accion="preparar", volver=PANORAMA))[0] == 303
    assert "Marca la casilla de las que quieres preparar." in b.get(PANORAMA)[2]
    b.post("/por-enviar/elegidas", dict(csrf=b.csrf(), accion="abrir", k0=keys[0], k1=keys[1], volver=PANORAMA))
    assert run.next(lambda key: True) == keys[0]
    b.post("/por-enviar/elegidas", dict(csrf=b.csrf(), accion="detener", volver=PANORAMA))
    assert run.state(keys[0]) == ("trabajando", 0) and run.state(keys[1]) is None
    page = b.get(PANORAMA)[2]
    assert "Detener la fila" not in page and keys[0] in page


def test_at_most_five_windows_stay_open_and_stop_leaves_them_alone():
    run = adelanto.Adelanto(clock=lambda: 0.0)
    keys = [f"r{i}" for i in range(8)]
    run.start(keys, "v")
    opened = []
    for _ in range(adelanto.MAX):
        opened.append(run.next(lambda key: True))
        assert run.report(opened[-1], "revision")
    assert opened == keys[:5] and run.next(lambda key: True) == "" and run.waiting()  # the page asks again once one closes
    assert run.stop() == 3 and not run.waiting() and [run.state(k)[0] for k in opened] == ["revision"] * 5
    assert run.next(lambda key: True) == ""
    assert run.next(lambda key: key != "r0") == "" and run.close("r1") and run.next(lambda key: True) == ""  # nothing waits
    run.start(["r8"], "v")
    assert run.next(lambda key: key != "r0") == "r8"  # a closed window and a role the run no longer takes hold no place


def test_the_first_send_click_makes_a_row_ask_and_the_answers_move_it(ahead, monkeypatch):
    env, keys, left = ahead
    b = env.browser
    b.post("/por-enviar/elegidas", dict(csrf=b.csrf(), accion="abrir", k0=keys[0], volver=PANORAMA))
    assert "¿La enviaste?" not in _group(b.get(PANORAMA)[2], "abiertas")  # opening or closing a window never asks by itself
    from tooling import envio_auto
    monkeypatch.setattr(envio_auto, "uncertain", lambda key: key == keys[0])
    page = b.get(PANORAMA)[2]
    assert "¿La enviaste?" in _group(page, "abiertas") and "Sí, la envié" in page and "Todavía no" in page
    assert re.search(r'<form method=post action=/etapa data-undo=8000 data-say="[^"]+">', page)
    b.post("/por-enviar/elegidas", dict(csrf=b.csrf(), accion="todavia", k0=keys[0], volver=PANORAMA))
    page = b.get(PANORAMA)[2]
    assert "¿La enviaste?" not in _group(page, "abiertas") and 'data-state="cola"' in _group(page, "abiertas")  # back in its group
    b.post("/por-enviar/elegidas", dict(csrf=b.csrf(), accion="abrir", k0=keys[1], volver=PANORAMA))
    assert "<h3 id=\"pn-g-abiertas\">Abiertas" in b.get(PANORAMA)[2]


def test_closing_the_window_of_a_chosen_role_returns_it_to_listas_para_abrir(ahead):
    env, keys, left = ahead
    b = env.browser
    b.post("/por-enviar/elegidas", dict(csrf=b.csrf(), accion="abrir", k0=keys[0], volver=PANORAMA))
    status, hdrs, _ = b.get("/vacante?k=" + urllib.parse.quote(keys[0], safe="") + "&paso=3")
    assert status == 303 and hdrs["Location"].startswith(PANORAMA + "&foco=")
    page = b.get(hdrs["Location"])[2]
    assert "Cerraste la ventana de Example Co sin pulsar Submit: volvió a «Listas para abrir»." in page
    assert "pn-g-abiertas" not in page and "Listas para abrir" in page


def test_a_role_on_a_phone_has_no_checkboxes_and_is_told_where_forms_open(ahead):
    env, keys, left = ahead
    for session in env.app.sessions.values():
        session["via"] = "phone"
    page = env.browser.get(PANORAMA)[2]
    assert "Sus formularios se abren en la ventana de Hunter, en tu Mac." in _group(page, "lista")
    assert "type=checkbox name=" not in _group(page, "lista") and 'class="btn p"' not in page
    assert env.browser.post("/por-enviar/elegidas", dict(csrf=env.browser.csrf(), accion="abrir", k0=keys[0], volver=PANORAMA))[0] == 303
    assert env.app.adelanto.state(keys[0]) is None
    assert "type=checkbox name=" not in _group(page, "sin_preparar") and "value=preparar" not in page
    assert "Para elegir cuáles preparar, abre Hunter en tu Mac." in _group(page, "sin_preparar")
    assert env.browser.post("/por-enviar/elegidas", dict(csrf=env.browser.csrf(), accion="preparar", k0=left[0], volver=PANORAMA))[0] == 303
    assert not any(session.get("preparadas") for session in env.app.sessions.values())


# ---------- which model wrote it ----------
def _saved(model, approved=True):
    return {"id": "d", "model": model, "approved": "CV/x.md" if approved else "", "created_at": "2027-01-01"}


@pytest.fixture
def chosen(monkeypatch):
    def pick(cv="claude-opus-5-5", note="claude-sonnet-5-5"):
        monkeypatch.setattr(sr, "selection", lambda use, state=None: {"provider": "anthropic", "model": cv if use == "cv" else note})
    pick()
    return pick


def test_a_draft_of_another_model_or_none_saved_reads_as_lesser_and_todays_own_choice_never_does(chosen, monkeypatch):
    row = {"key": "k"}
    note = lambda model: {"approved": {"cv": "a", "note": "b"}, "model": model}  # noqa: E731
    monkeypatch.setattr(cv_gen, "drafts", lambda r: [_saved("claude-haiku-5-5")])
    monkeypatch.setattr(drafting, "drafts", lambda r, kind: [note(None)])
    assert modelo_borrador.check(row, None) == {"cv": "CV con Haiku 5.5; hoy usas Opus 5.5",
                                               "nota": "Nota sin modelo anotado; hoy usas Sonnet 5.5"}
    monkeypatch.setattr(cv_gen, "drafts", lambda r: [_saved("claude-opus-5-5")])
    monkeypatch.setattr(drafting, "drafts", lambda r, kind: [note("claude-sonnet-5-5")])
    assert modelo_borrador.check(row, None) == {}
    # A model with a successor that the person chose on purpose is today's choice: it is never lesser, so a redo ends it.
    assert providers.successor("claude-haiku-4-5") and providers.successor("claude-sonnet-4-6")
    chosen(cv="claude-haiku-4-5", note="claude-sonnet-4-6")
    monkeypatch.setattr(cv_gen, "drafts", lambda r: [_saved("claude-haiku-4-5")])
    monkeypatch.setattr(drafting, "drafts", lambda r, kind: [note("claude-sonnet-4-6")])
    assert modelo_borrador.check(row, None) == {}
    chosen(cv="claude-opus-5-5", note="claude-haiku-5-5")  # a better model than the draft's is a change too: only the equal one is quiet
    assert modelo_borrador.check(row, None) == {"cv": "CV con Haiku 4.5; hoy usas Opus 5.5", "nota": "Nota con Sonnet 4.6; hoy usas Haiku 5.5"}


def test_the_persons_own_pdf_is_never_flagged_and_the_variant_pdf_is_said_and_follows_the_same_answer(chosen, monkeypatch):
    row = {"key": "k"}
    monkeypatch.setattr(cv_gen, "drafts", lambda r: [])
    monkeypatch.setattr(drafting, "drafts", lambda r, kind: [])
    monkeypatch.setattr(applications, "packet", lambda r: None)
    monkeypatch.setattr(applications, "variant", lambda r, result: "Program-Regulated")
    monkeypatch.setattr(prefill, "choose_pdf", lambda r, variant: (Path("CV/mine.pdf"), "PDF guardado para esta vacante: CV/mine.pdf"))
    assert modelo_borrador.check(row, lambda r: {}) == {}
    monkeypatch.setattr(prefill, "choose_pdf", lambda r, variant: (Path("v.pdf"), "PDF de la variante Program-Regulated"))
    assert modelo_borrador.check(row, lambda r: {}) == {"cv": "Va el CV de tu variante, sin ajustar"}


def test_a_lesser_draft_sends_the_role_back_to_sin_preparar_and_the_redo_keeps_the_earlier_draft_until_approved(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    text, token = review(b)
    confirm(env, token)
    row = lambda: app_core.find_row(keys[0], env.targets)  # noqa: E731

    def approve(model):
        for saved in cv_gen.drafts(row()):
            cv_gen._store(row(), {**saved, "approved": "CV/x.md", "model": model})  # noqa: SLF001
        for saved in drafting.drafts(row(), "application"):
            drafting._store(row(), {**saved, "approved": {"cv": "CV/a.md", "note": "N.md"}, "model": "claude-sonnet-5-5"})  # noqa: SLF001
    approve("claude-haiku-5-5")
    page = b.get(PANORAMA)[2]
    assert "CV con Haiku 5.5; hoy usas Opus 5.5" in _group(page, "sin_preparar") and "Listas para abrir" not in page
    boxes = dict(re.findall(r'name="(k\d+)" value="([^"]+)"', _group(page, "sin_preparar")))
    index = next(n for n, k in boxes.items() if k == keys[0])
    status, _, body = b.post("/por-enviar/elegidas", {"csrf": b.csrf(), "accion": "preparar", index: keys[0], "volver": PANORAMA})
    assert status == 200 and "Revisar antes de preparar 1 vacante" in body
    assert body.count("Petición completa · CV para la vacante") == 1 and "Petición completa · nota" not in body
    token = re.search(r'name="revision" value="([^"]+)"', body).group(1)
    sent = len(api.requests)
    confirm(env, token)
    assert len(api.requests) == sent + 1 and len(cv_gen.drafts(row())) == 2 and cv_gen.drafts(row())[0]["approved"] == "CV/x.md"
    page = b.get(PANORAMA)[2]
    assert "Por aprobar" in page and keys[0] in _group(page, "aprobar")  # the new CV waits for review; the old one stays meanwhile
    assert "Hunter terminó de escribir: los borradores están en «Por aprobar»." in page
    approve("claude-opus-5-5")
    assert "hoy usas" not in b.get(PANORAMA)[2] and keys[0] in _group(b.get(PANORAMA)[2], "lista")
