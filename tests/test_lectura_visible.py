"""The model's reading in plain view: who read the role, what counts against it, quotes marked in the
description, «Leer con el modelo» in the background, and no 3 s cut on pasted text.

Intent: the owner's words «no se ve muy clara la opción de evaluar una vacante con LLM» and the approved
plan for showing the reading, including «Por qué no encaja del todo». Readings are recorded model answers;
nothing reaches the network.
"""
import datetime
import inspect
import re
import threading
import urllib.parse

import yaml

from tooling import cards_html, fit_ui, role_fit, second_reader as sr, triage, workflow
from tests.test_app import TODAY, running, wait_reading  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests import test_second_reader as second
from tests.test_second_reader import Store
from tests.test_role_fit import JD, RESPS, _set_key, answer, fake_api, profile, score
from tests.test_triage import make_profile

K = "https://www.linkedin.com/jobs/view/4100000004/"  # a fixture role without description
QUOTE = "answer support tickets on weekends"


def _enable(running, **fit):
    sr.set_laboratory(True)
    (running.profiles / "test.yaml").write_text(yaml.safe_dump(profile(**fit)), encoding="utf-8")
    b = running.browser
    assert b.post("/perfil/encaje", {"csrf": b.csrf("/perfil"), "estado": "on", "centavos": "100"})[0] == 303


def _vacante(b, key=K):
    return b.get("/vacante?k=" + urllib.parse.quote(key, safe=""))[2]


def _paste(b, key=K, jd=JD):
    return b.post("/pegar", {"csrf": b.csrf(), "k": key, "jd": jd})


# ---- the label: who read it and when, or rules only and why ----

def test_chip_names_who_read_and_when():
    res = score(role_fit.Recorded(answer()))
    res["fit_reading"] = {"provider": "anthropic", "created": datetime.date.today().isoformat()}
    assert fit_ui.chip(res) == "Leída por Claude · hoy"
    res["fit_reading"] = {"provider": "anthropic", "created": "2020-03-03"}
    assert fit_ui.chip(res) == "Leída por Claude · 3 mar 2020"
    res["fit_reading"] = {"provider": "local", "created": ""}
    assert fit_ui.chip(res) == "Leída en tu Mac"


def test_rules_only_says_why(stub_credential_store):
    pending = score(sr.Caller(keychain=Store(key=None), api=fake_api([])))
    assert fit_ui.chip(pending, "role-1") == "Reglas · sin lectura · sin clave"
    assert fit_ui.chip(score(None, fit_mode=False)) == "Reglas · sin lectura · no se pidió una"


def test_filtered_role_says_which_reason():
    res = score(None, location="Chicago, IL", profiles=[("test", {**profile(), "geography": {"tier1": ["Berlin"]}})])
    assert res["fit"]["status"] == "filtered"
    assert fit_ui.chip(res) == "Reglas · sin lectura · no pasa un filtro"
    assert fit_ui.against(res)["items"][0]["text"] == ("No pasa el filtro de Ubicación: "
                                                      "el lugar de la vacante no está entre los tuyos")


# ---- «Por qué no encaja del todo»: built by code from the verified reading ----

def test_avoid_tagged_responsibility_leads_with_its_quote():
    found = fit_ui.against(score(role_fit.Recorded(answer())))

    assert found["reading"] is True
    assert found["items"][0] == {
        "rank": 3, "quote": QUOTE, "text": "soporte: está en lo que evitas (support tickets)",
        "brief": "toca lo que evitas (support tickets)", "avoid": ["support tickets"]}
    html = fit_ui.against_html(score(role_fit.Recorded(answer())))
    assert "Por qué no encaja del todo" in html and f"Cita de la vacante: «{QUOTE}»" in html


def test_central_work_without_strengths_new_share_and_unconfirmed_filter_all_count():
    resps = [{**RESPS[0], "strengths": [], "do": []}]  # central, uses no strength
    prof = {**profile(ideal_new=20), "comp": {"hard_floor": 80000}}  # the posting publishes no salary
    res = score(role_fit.Recorded(answer(resps)), profiles=[("test", prof)])

    texts = [i["text"] for i in fit_ui.against(res)["items"]]

    assert texts == ["núcleo: es central y no usa ninguna de tus fortalezas",
                     "100% del trabajo es nuevo para ti; tu punto ideal es 20%",
                     "Sueldo mínimo: sin confirmar (la vacante no publica sueldo)"]


def test_a_reading_with_nothing_against_says_so_instead_of_vanishing():
    resps = [RESPS[0], {**RESPS[1], "weight": "secondary"}]
    res = score(role_fit.Recorded(answer(resps)), profiles=[("test", {**profile(ideal_new=20), "comp": {"hard_floor": 0}})])

    assert fit_ui.against(res) == {"reading": True, "adjusted": False, "items": []}
    assert "La lectura no encontró nada en contra" in fit_ui.against_html(res)
    assert "La lectura no encontró nada en contra" in cards_html.short_why(res)


def test_card_line_carries_the_strongest_reason_against():
    line = cards_html.short_why(score(role_fit.Recorded(answer())))
    assert line == ("<p class=why>Puntaje de la lectura del modelo. "
                    "En contra: toca lo que evitas (support tickets).</p>")


def test_with_a_verified_reading_the_criteria_are_its_three_parts_out_of_their_share_of_100():
    """Intent (approved redesign of Decidir and the vacancy page): each criterion shows its points of its maximum."""
    html = cards_html.criteria_html(score(role_fit.Recorded(answer())))
    # weights 5, 4 and 3 of 12 are worth 42, 33 and 25 points; the reading gives 0.25, 0.75 and 0.25 of them,
    # which add up to its score of 41.7. A part under half of its maximum is flagged.
    assert html.startswith("<p class=eyebrow>Encaje según la lectura</p><div class=criteria>")
    assert re.findall(r'<span>(\w+)</span><div class=bar><i( class=is-warn)? style="width:(\d+)%"></i></div>'
                      r'<span class="num( ojo)?">(\d+ de \d+)</span>', html) == [
        ("Rol", " class=is-warn", "25", " ojo", "10 de 42"), ("Fortalezas", "", "75", "", "25 de 33"),
        ("Aprendizaje", " class=is-warn", "25", " ojo", "6 de 25")]


def test_the_verdict_header_names_the_adjustments_so_its_rows_add_up_to_the_score():
    """Intent (approved redesign: the score stands above its criteria's points): a contact's bonus and a preferred
    company's must not move the score while the rows under it add up to less."""
    jd = "Program Manager, senior, SaaS. SQL, Python, Lean, Six Sigma, stakeholder management. No salary."
    p = make_profile()
    html = cards_html.verdict_html(triage.score_jd(jd, company="Acme", title="Program Manager", warm=True, profile=p),
                                   [("test", p)])
    # title 25, level 10, place 0, undisclosed salary 10, skills 20 and sector 15 are 80; the contact adds 5 and
    # the preferred company 8
    assert "<p class=verdict-num>93</p>" in html
    assert re.findall(r'<span class="num[^"]*">(\d+) de \d+</span>', html) == ["25", "10", "0", "10", "20", "15"]
    assert html.endswith("</div><p class=hint>Ajustes: Contacto en la empresa +5 · Empresa preferida +8</p>")
    # a contact's bonus the guard withheld (criteria under 60) changed nothing and is not named
    held = triage.score_jd("Program Manager. No salary.", company="Gamma", title="Program Manager", warm=True, profile=p)
    assert [(d["name"], d["points"]) for d in held["deltas"]] == [("warm_path_bonus", 0.0)]
    assert cards_html.verdict_html(held, [("test", p)]).endswith('<span class="num ojo">0 de 15</span></div>')


def test_the_verdict_header_names_a_related_roles_cap_which_holds_the_verdict_without_moving_a_point():
    """Intent (approved redesign: the verdict stands beside its score and ruler): a related role must not draw its
    score past the «postular» mark beside CONSIDERAR with the reason two folds away."""
    p = make_profile()
    capped = triage.score_jd("Operations Manager in customer success and support. Senior SaaS role, Remote US. "
                             "SQL, Python, Lean, Six Sigma, stakeholder management. $120,000.",
                             title="Operations Manager", location="Remote US", company="Gamma", profile=p)
    html = cards_html.verdict_html(capped, [("test", p)])
    assert [d["name"] for d in capped["deltas"]] == ["adjacent_lane_cap"]
    # title 20, level 10, place 15, salary 15, skills 20 and sector 15 are the 95, over the 75 that would apply
    assert '<p class=verdict-num>95</p><span class="chip is-warn">CONSIDERAR</span>' in html
    assert html.endswith('<span class="num">15 de 15</span></div>'
                         "<p class=hint>Ajustes: Puesto afín: requiere una referencia</p>")


def test_without_a_reading_the_weakest_rules_dimension_is_named_and_flagged():
    res = score(None, fit_mode=False)
    html = fit_ui.against_html(res)
    assert "Lo más flojo según las reglas:" in html and "Sin lectura del modelo" in html


# ---- quotes marked in the description ----

def test_quotes_are_marked_across_accents_spacing_and_punctuation_and_markup_stays_escaped():
    text = 'Atención  al cliente:\nlidera el programa de "Mejora Continua" en <b>Operaciones</b> & más.'

    got = fit_ui.mark_quotes(text, ["atencion al cliente", "Lidera el programa de mejora continua", "no está aquí"])

    assert got == ('<mark>Atención  al cliente</mark>:\n<mark>lidera el programa de &quot;Mejora Continua'
                   '</mark>&quot; en &lt;b&gt;Operaciones&lt;/b&gt; &amp; más.')


def test_overlapping_quotes_never_nest_marks():
    got = fit_ui.mark_quotes("one two three four", ["one two three", "two three four"])
    assert got == "<mark>one two three</mark><mark> four</mark>"


# ---- the pages ----

def test_vacante_shows_the_reading_open_above_the_rules_with_quotes_marked(running, stub_credential_store, monkeypatch):
    _enable(running)
    _set_key(stub_credential_store)
    calls = []
    monkeypatch.setattr(sr.coach, "call_api", fake_api(calls))
    _paste(running.browser)
    wait_reading(running.browser)

    page = _vacante(running.browser)

    assert len(calls) == 1
    assert "Leída por Claude · hoy" in page and "Reglas · sin lectura" not in page
    open_part = page[:page.index("Reglas por palabras clave")]
    assert "<h2>Cómo leyó la vacante</h2>" in open_part and "<h2>Por qué no encaja del todo</h2>" in open_part
    assert "<mark>lead continuous improvement programs across operations</mark>" in page and "con las citas marcadas" in page
    assert "<summary>Reglas por palabras clave: " in page and "<details class=box open" not in page
    for old in (">Encaje<", ">Filtrada<", ">Sistema actual<"):
        assert old not in page


def test_leer_con_el_modelo_returns_at_once_reads_in_the_background_and_refuses_a_second_start(
        running, stub_credential_store, monkeypatch):
    _enable(running)
    b = running.browser
    _paste(b)  # no key: rules only
    wait_reading(b)
    assert "Reglas · sin lectura · sin clave" in _vacante(b) and "Leer con el modelo" not in _vacante(b)
    _set_key(stub_credential_store)
    sr.key_saved("anthropic")  # what saving the key in Claude y gastos records
    sr._log_usage({"input_tokens": 3000, "output_tokens": 400}, sr.MODEL, True, via="encaje", elapsed_ms=16000)
    page = _vacante(b)
    assert "Reglas · sin lectura · se pedirá en la próxima búsqueda" in page and "Leer con el modelo" in page
    release, started, calls = threading.Event(), threading.Event(), []
    inner = fake_api(calls)

    def slow(text, key, **kw):
        started.set()
        assert release.wait(10)
        return inner(text, key, **kw)

    monkeypatch.setattr(sr.coach, "call_api", slow)
    form = {"k": K}

    assert b.post("/vacante/leer", form)[0] == 403  # CSRF is required
    assert b.post("/vacante/leer", {**form, "csrf": b.csrf()})[0] == 303
    assert started.wait(10)
    reading = _vacante(b)
    assert "Leyendo la descripción… ≈16 s" in reading and "Leer con el modelo" not in reading
    assert b.post("/vacante/leer", {**form, "csrf": b.csrf()})[0] == 303  # already reading: no second call
    release.set()
    wait_reading(b)

    assert len(calls) == 1
    assert "Leída por Claude · hoy" in _vacante(b)


def test_without_budget_the_page_says_so_and_offers_no_button(running, stub_credential_store, monkeypatch):
    _enable(running)
    b = running.browser
    _set_key(stub_credential_store)
    sr.set_daily_budget(0)
    monkeypatch.setattr(sr.coach, "call_api", fake_api([]))
    _paste(b)
    wait_reading(b)

    page = _vacante(b)

    assert "Reglas · sin lectura · sin presupuesto del día" in page and "El tope diario de gasto ya se usó" in page
    assert "Leer con el modelo" not in page


def test_a_description_pasted_with_a_slow_model_is_no_longer_cut_at_three_seconds(
        running, stub_credential_store, monkeypatch):
    _enable(running)
    _set_key(stub_credential_store)
    timeouts, inner = [], fake_api([])

    def api(text, key, **kw):
        timeouts.append(kw["timeout"])
        if kw["timeout"] < 10:  # a model that needs more than three seconds answers only to a longer wait
            raise sr.coach.APIError("timeout", "slow")
        return inner(text, key, **kw)

    monkeypatch.setattr(sr.coach, "call_api", api)
    _paste(running.browser)
    wait_reading(running.browser)

    assert timeouts == [inspect.signature(sr.Caller).parameters["timeout"].default]
    assert "Leída por Claude · hoy" in _vacante(running.browser)


def test_a_sent_role_saves_its_rules_score_and_opens_while_the_model_reads(running, stub_credential_store, monkeypatch):
    _enable(running)
    _set_key(stub_credential_store)
    sr.key_saved("anthropic")
    release, calls = threading.Event(), []
    inner = fake_api(calls)

    def slow(text, key, **kw):
        assert release.wait(10)
        return inner(text, key, **kw)

    monkeypatch.setattr(sr.coach, "call_api", slow)
    b = running.browser
    form = {"csrf": b.csrf("/capturar"), "texto": "", "title": "Program Manager", "company": "Fictional Co",
            "location": "Remote US", "jd": JD}

    status, hdrs, _ = b.post("/capturar", form)

    assert status == 303 and hdrs["Location"].startswith("/vacante?k=")  # did not wait for the model
    page = b.get(hdrs["Location"])[2]
    assert "Leyendo la descripción…" in page and "el puntaje por ahora es de reglas" in page
    release.set()
    wait_reading(b)
    assert len(calls) == 1 and "Leída por Claude · hoy" in b.get(hdrs["Location"])[2]


def test_a_score_with_the_second_readers_adjustment_is_never_labeled_rules_only(stub_credential_store):
    calls = []
    caller = sr.Caller(keychain=Store(), api=second.fake_api(second.VALID, calls))
    res = second.score(caller)

    assert [d["points"] for d in res["deltas"] if d["name"] == "second_reader"] == [23.0]  # 10 + 13, within ±25
    assert fit_ui.chip(res, "role-1") == "Reglas + ajuste de Claude +23 · hoy"
    found = fit_ui.against(res)
    assert found["reading"] is False and found["adjusted"] is True
    assert "y el ajuste de Claude" in fit_ui.against_html(res)


def test_a_failed_background_read_shows_its_cause_on_the_vacante(running, stub_credential_store, monkeypatch):
    _enable(running)
    b = running.browser
    _paste(b)  # no key: rules only
    wait_reading(b)
    _set_key(stub_credential_store)
    sr.key_saved("anthropic")

    def overloaded(text, key, **kw):
        raise sr.coach.APIError("http", "overloaded", status=529)

    monkeypatch.setattr(sr.coach, "call_api", overloaded)
    assert b.post("/vacante/leer", {"k": K, "csrf": b.csrf()})[0] == 303
    wait_reading(b)

    page = _vacante(b)

    assert "Anthropic está saturado. Intenta más tarde." in page
    assert "Leída por" not in page


def test_another_calls_failure_is_not_shown_on_a_role_whose_own_reading_landed(
        running, stub_credential_store, monkeypatch):
    _enable(running)
    b = running.browser
    _paste(b)
    wait_reading(b)
    _set_key(stub_credential_store)
    sr.key_saved("anthropic")
    inner = fake_api([])

    def api(text, key, **kw):
        # a concurrent automatic reading of another role fails while this one is in flight
        sr._save_state(last_error={"at": "2999-01-01T00:00:00", "status": 529, "company": "Anthropic"})
        return inner(text, key, **kw)

    monkeypatch.setattr(sr.coach, "call_api", api)
    b.post("/vacante/leer", {"k": K, "csrf": b.csrf()})
    wait_reading(b)

    page = _vacante(b)

    assert "Leída por Claude · hoy" in page
    assert "saturado" not in page


def test_while_reading_the_status_line_appears_once_and_an_applied_role_keeps_its_stage_first(
        running, stub_credential_store, monkeypatch):
    _enable(running)
    b = running.browser
    _paste(b)
    wait_reading(b)  # the paste's own read must finish or the next one is refused as busy
    _set_key(stub_credential_store)
    sr.key_saved("anthropic")
    release = threading.Event()
    inner = fake_api([])

    def slow(text, key, **kw):
        assert release.wait(10)
        return inner(text, key, **kw)

    monkeypatch.setattr(sr.coach, "call_api", slow)
    b.post("/vacante/leer", {"k": K, "csrf": b.csrf()})
    assert _vacante(b).count("Leyendo la descripción…") == 1
    release.set()
    wait_reading(b)
    workflow.decide(K, "To Apply", TODAY)
    workflow.transition(K, "Applied", "To Apply", TODAY)

    page = _vacante(b)

    assert "Leída por Claude · hoy" in page
    assert page.index("Siguiente paso") < page.index("Leída por Claude · hoy")
