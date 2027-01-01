"""Provider catalog, DeepSeek transport, per-use selection and key storage.

Everything runs against fake openers and the stub Keychain from conftest; no
test touches the real network or the real credential store.
"""
import io
import json
import re
import urllib.error

import pytest

from tooling import evaluator, interview_coach as coach, providers, recordings as rec, second_reader as sr, ui_text
from tests.support_providers import KEY, Store, _response


def test_defaults_stay_on_anthropic_with_the_current_models():
    assert sr.selection("calificacion") == {"provider": "anthropic", "model": sr.MODEL}
    assert sr.selection("borradores") == {"provider": "anthropic", "model": rec.MODEL}
    assert sr.selection("coaching") == {"provider": "anthropic", "model": rec.MODEL}
    assert sr.selection("preparacion") == {"provider": "anthropic", "model": rec.MODEL}
    assert sr.selection("perfil") == {"provider": "anthropic", "model": "claude-haiku-5-5"}


def test_set_selection_validates_use_provider_and_model():
    sr.set_selection("coaching", "deepseek", "deepseek-flash")
    assert sr.selection("coaching") == {"provider": "deepseek", "model": "deepseek-flash"}
    sr.set_selection("coaching", "anthropic", "claude-sonnet-4-6")
    assert sr.selection("coaching") == {"provider": "anthropic", "model": "claude-sonnet-4-6"}
    for use, provider, model in [("otro", "deepseek", "deepseek-flash"),
                                 ("coaching", "openai", "gpt-5"),
                                 ("coaching", "deepseek", "claude-haiku-5-5"),
                                 ("coaching", "anthropic", "deepseek-flash")]:
        with pytest.raises(ValueError):
            sr.set_selection(use, provider, model)


def test_a_damaged_or_unknown_saved_choice_falls_back_to_the_default():
    sr._save_state(modelos={"calificacion": {"provider": "deepseek", "model": "modelo-que-ya-no-existe"}})
    assert sr.selection("calificacion") == {"provider": "anthropic", "model": sr.MODEL}


def test_every_catalog_model_is_priced_so_the_budget_never_fails_open():
    for info in providers.PROVIDERS.values():
        if info["keychain"] is None:  # the person's own plan: no price per call, no budget to fail open
            continue
        for model in info["models"]:
            assert model in providers.PRICES and model in sr.PRICES


def test_estimate_uses_the_use_tokens_and_the_model_price():
    assert providers.estimate("calificacion", "deepseek", "deepseek-flash") == pytest.approx(
        (4000 * 0.30 + 1500 * 1.20) / 1e6)
    assert providers.estimate("coaching", "anthropic", "claude-sonnet-4-6") == pytest.approx(
        (45000 * 3.00 + 1800 * 15.00) / 1e6)
    assert providers.estimate("calificacion", "deepseek", "sin-precio") is None


def test_deepseek_request_shape_json_mode_and_usage_mapping():
    sent = []

    def opener(request, timeout):
        sent.append(request)
        assert request.full_url == providers.DEEPSEEK_URL and request.method == "POST" and timeout == 33
        headers = {k.lower(): v for k, v in request.header_items()}
        assert headers == {"content-type": "application/json", "authorization": "Bearer " + KEY}
        payload = json.loads(request.data)
        assert payload["model"] == "deepseek-flash" and payload["max_tokens"] == 800
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["messages"][0]["role"] == "system" and payload["messages"][0]["content"].startswith("sistema")
        assert payload["messages"][1] == {"role": "user", "content": "texto"}
        assert "json" in payload["messages"][0]["content"] and '"profiles"' in payload["messages"][0]["content"]
        return _response({"choices": [{"finish_reason": "stop", "message": {"content": "  {}  "}}],
                          "usage": {"prompt_tokens": 12, "completion_tokens": 5}})

    usage = {}
    answer = providers.call("texto", KEY, opener, provider="deepseek", system="sistema", max_tokens=800,
                            schema=evaluator.SCHEMA, timeout=33, model="deepseek-flash", usage=usage)
    assert answer == "{}" and usage == {"input_tokens": 12, "output_tokens": 5}
    assert len(sent) == 1


def test_deepseek_without_schema_sends_no_response_format():
    def opener(request, timeout):
        payload = json.loads(request.data)
        assert "response_format" not in payload
        return _response({"choices": [{"finish_reason": "stop", "message": {"content": "texto libre"}}]})

    assert providers.call("t", KEY, opener, provider="deepseek", system="s", max_tokens=10,
                          model="deepseek-flash") == "texto libre"


@pytest.mark.parametrize("finish", ["length", "content_filter"])
def test_deepseek_cut_or_filtered_answer_with_schema_is_an_error(finish):
    def opener(request, timeout):
        return _response({"choices": [{"finish_reason": finish, "message": {"content": "{\"profiles\":"}}]})

    with pytest.raises(coach.APIError) as exc:
        providers.call("t", KEY, opener, provider="deepseek", system="s", max_tokens=10,
                       schema=evaluator.SCHEMA, model="deepseek-flash")
    assert "incompleta" in exc.value.details["message"]


@pytest.mark.parametrize("status,match", [(401, "DeepSeek rechazó la clave"),
                                          (402, "no tiene saldo"),
                                          (429, "limitó las consultas"),
                                          (503, "está saturado")])
def test_deepseek_http_failures_are_safe_provider_named_diagnostics(status, match):
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, status, "err", {},
                                     io.BytesIO(json.dumps({"error": {"type": "auth failed: " + KEY,
                                                                      "code": "invalid"}}).encode()))

    with pytest.raises(coach.APIError, match=match) as exc:
        providers.call("texto", KEY, opener, provider="deepseek", system="s", max_tokens=10,
                       model="deepseek-flash")
    assert exc.value.details["status"] == status and KEY not in str(exc.value.details)


def test_deepseek_timeout_is_a_retryable_kind_error():
    def opener(request, timeout):
        raise TimeoutError()

    with pytest.raises(coach.APIError, match="DeepSeek tardó demasiado") as exc:
        providers.call("t", KEY, opener, provider="deepseek", system="s", max_tokens=10, model="deepseek-flash")
    assert exc.value.details["kind"] == "timeout"


def test_unknown_provider_is_rejected():
    with pytest.raises(ValueError, match="Proveedor desconocido"):
        providers.call("t", KEY, provider="openai", system="s", max_tokens=10, model="x")


# ---------- a key goes only to the provider it was read for ----------
# Intent: the security review's finding that a provider chosen between reading a key and sending could carry one
# company's key to the other; every transport refuses a key read for another provider before anything is sent.
@pytest.mark.parametrize("read_for, sent_to", [("anthropic", "deepseek"), ("deepseek", "anthropic")])
def test_a_key_read_for_one_provider_is_refused_by_the_other_before_anything_is_sent(read_for, sent_to):
    sent = []

    def opener(request, timeout=None):
        sent.append(request)
        raise AssertionError("nothing may be sent")
    key = providers.api_key(read_for, Store())
    assert key == KEY and key.provider == read_for
    model = "deepseek-flash" if sent_to == "deepseek" else "claude-sonnet-5-5"
    with pytest.raises(coach.APIError) as refused:
        providers.call("texto", key, opener, provider=sent_to, system="s", max_tokens=10, model=model)
    assert refused.value.details["kind"] == "key_mismatch"
    with pytest.raises(coach.APIError) as refused:
        providers.call_tools([{"role": "user", "text": "texto"}], [], key, opener, provider=sent_to, model=model,
                             system="s", max_tokens=10)
    assert refused.value.details["kind"] == "key_mismatch"
    assert sent == []


def test_a_key_reaches_the_provider_it_was_read_for():
    sent = []

    def opener(request, timeout=None):
        sent.append(request)
        return _response({"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}], "usage": {}})
    key = providers.api_key("deepseek", Store())
    assert providers.call("texto", key, opener, provider="deepseek", system="s", max_tokens=10,
                          model="deepseek-flash") == "{}"
    assert [r.full_url for r in sent] == [providers.DEEPSEEK_URL]


# ---------- keys in the Keychain (stub from conftest) ----------
def test_deepseek_key_roundtrip_through_the_stub_keychain(stub_credential_store):
    providers.save_key("deepseek", "sk-sintetica-123")
    assert stub_credential_store.items()["job-search-as-a-process.deepseek|api-key"] == "sk-sintetica-123"
    assert providers.api_key("deepseek") == "sk-sintetica-123"
    providers.delete_key("deepseek")
    with pytest.raises(coach.NoKey, match="DeepSeek"):
        providers.api_key("deepseek")


def test_save_key_rejects_a_malformed_secret_and_stores_nothing(stub_credential_store):
    with pytest.raises(ValueError, match="No pude guardar"):
        providers.save_key("deepseek", "clave con espacios")
    assert "job-search-as-a-process.deepseek|api-key" not in stub_credential_store.items()


# ---------- selection drives the shared caller ----------
def test_caller_follows_the_deepseek_selection_and_logs_provider_and_spend():
    sr.set_selection("calificacion", "deepseek", "deepseek-flash")
    calls = []

    def api(text, key, **kw):
        calls.append(kw)
        kw["usage"].update({"input_tokens": 100000, "output_tokens": 10000})
        return json.dumps({"profiles": []})

    caller = sr.Caller(keychain=Store(), api=api)
    assert caller.provider == "deepseek" and caller.model == "deepseek-flash"
    assert caller.ask("texto", ["test"], system=evaluator.SYSTEM, schema=evaluator.SCHEMA,
                      validate=evaluator._validate, via=evaluator.VIA) == {}
    assert calls and calls[0]["provider"] == "deepseek" and calls[0]["model"] == "deepseek-flash"
    use = sr.month_usage()
    assert use["calls"] == 1 and use["usd"] == pytest.approx((100000 * 0.30 + 10000 * 1.20) / 1e6)
    assert sr.key_status("deepseek")[0] == "ok"


def test_deepseek_selection_changes_the_cache_identity(env):
    from tests.support_role_fit import fake_api
    from tests.support_role_fit import score
    calls = []
    res = score(sr.Caller(keychain=Store(), api=fake_api(calls)))
    assert res["fit_reading"]["provider"] == "anthropic" and len(calls) == 1
    score(sr.Caller(keychain=Store(), api=fake_api(calls)))
    assert len(calls) == 1  # cached
    sr.set_selection("calificacion", "deepseek", "deepseek-flash")
    score(sr.Caller(keychain=Store(), api=fake_api(calls)))
    assert len(calls) == 2  # a new provider re-reads
    assert calls[-1][2]["provider"] == "deepseek" and calls[-1][2]["model"] == "deepseek-flash"


# ---------- Ajustes → Claude y gastos ----------
def _row(page, name):
    """The markup of one use's row, from its name to the next row."""
    return next(r for r in page.split("<div class=mrow>")[1:] if f"<b>{name}</b>" in r)


def _summary(row):
    """What the row shows before «Cambiar» is opened: the chosen model, its tag and its cost."""
    return row.split("<div class=mfoot>")[0]


def _checked(row):
    """The provider|model of the radio that is checked in the row's options."""
    return re.search(r'value="([^"]+)" checked', row).group(1)


def _factory(row):
    """The provider|model of the option that carries «De fábrica»."""
    label = next(l for l in row.split("<label class=opt>")[1:] if "De fábrica" in l)
    return re.search(r'value="([^"]+)"', label).group(1)


def _sent(row):
    """The folded «Qué se envía» text of the row."""
    return row.split("<details class=msend>")[1]


def test_cents_round_up_and_say_under_one_cent():
    assert ui_text.cents(0.001) == "< 1 ¢" and ui_text.cents(0.01) == "1 ¢"
    assert ui_text.cents(0.092) == "10 ¢" and ui_text.cents(None) == "sin precio"


def test_catalog_names_and_prices_every_selectable_model_and_older_ones_have_a_cheaper_successor():
    selectable = {m for i in providers.PROVIDERS.values() for m in i["models"]}
    priced = {m for p, i in providers.PROVIDERS.items() if providers.uses_key(p) for m in i["models"]}  # the plan has no price
    assert set(providers.CATALOG) == selectable and priced <= set(providers.PRICES)  # PRICES may keep retired models
    assert ui_text.MODELS["deepseek-v4-pro"] == "DeepSeek V4 Pro" and ui_text.MODELS["claude-sonnet-4-6"] == "Sonnet 4.6"
    assert {m for m, i in providers.CATALOG.items() if "successor" in i} == {
        "claude-haiku-4-5", "claude-sonnet-4-6", "claude-sonnet-5-5", "claude-opus-5-5"}
    for model, info in providers.CATALOG.items():
        if "successor" in info:
            assert providers.estimate("borradores", "anthropic", info["successor"]) <= providers.estimate("borradores", "anthropic", model)


def test_ajustes_lists_one_row_per_use_with_name_tag_and_cents(running):
    page = running.browser.get("/ajustes/claude")[2]
    assert "¢ = centavos de dólar, estimados por cada vez" in page
    assert len(providers.USES) == 10  # «asistente» is the agent in each card and has its own row; «negociacion» drafts the counteroffer wording; «correo» reads the mail of a process; «formulario» is the form window's agent
    assert page.count("<div class=mrow>") == 10 and page.count("action=/perfil/modelo") == 10
    assert "Agente del formulario" in page
    assert "Agente en la tarjeta" in page
    row = _row(page, "Calificar vacantes")
    summary = _summary(row)
    assert "Haiku 5.5" in summary and "Rápido y barato" in summary and "&lt; 1 ¢" in summary and "por vacante" in summary
    assert _checked(row) == _factory(row) == "anthropic|claude-haiku-5-5"
    assert "Anthropic · EE. UU." in row and "Tus textos se guardan en China" in row
    assert "DeepSeek V4 Pro" in row and "Barato y capaz" in row
    assert page.count("action=/perfil/clave") == 2 and "Tope diario" in page and "Generador de CV" in page


def test_models_come_first_and_the_secondary_boxes_are_folded(running):
    page = running.browser.get("/ajustes/claude")[2]
    assert page.index("Modelos de IA</h3>") < page.index("Evaluación de vacantes · Claude") < page.index("Generador de CV</h3>")
    assert "Tope diario: US$1.00</b> · hoy llevas US$0.00." in page
    assert "<details class=box><summary>Evaluación de vacantes y presupuesto diario</summary>" in page
    assert "<details class=box><summary>Generador de CV: páginas e instrucciones</summary>" in page


def test_each_row_has_no_filled_button_so_the_screen_keeps_its_single_primary_action(running):
    page = running.browser.get("/ajustes/claude")[2]
    models = page.split("Modelos de IA</h3>")[1].split("Claves de Anthropic")[0]
    assert "<button class=p>" not in models and models.count("<button class=t>Guardar</button>") == len(providers.USES)


def test_each_use_says_what_it_sends_and_to_whom(running):
    page = running.browser.get("/ajustes/claude")[2]
    for name, text in [("Calificar vacantes", "la descripción de la vacante y lo que dicen tus perfiles"),
                       ("Borradores", "tu CV maestro y tus historias del banco"),
                       ("Conversación de perfil con Hunter", "lo que escribes en la conversación"),
                       ("Agente en la tarjeta", "tu CV maestro sin tu nombre completo ni tus datos de contacto"),
                       ("Preparar entrevistas", "tu banco completo (historias, preguntas y casos)")]:
        row = _row(page, name)
        sent = _sent(row)
        assert "<b>Anthropic (EE. UU.)</b> recibe: " in row and text in re.search(r"<p class=consent>(.*?)</p>", row)[1]
        assert text not in sent and "Lo recibe <b>Anthropic (EE. UU.)</b>" in sent and "no usa lo que envías para entrenar" in sent


def test_each_option_group_states_its_own_company_conditions(running):
    options = _row(running.browser.get("/ajustes/claude")[2], "Calificar vacantes").split("<div class=opts")[1]
    anthropic, rest = options.split("DeepSeek · China")
    deepseek, older = rest.split("<details class=older>")
    older = older.split("</details>")[0]  # the folded group only, not «Qué se envía» after it
    assert "Anthropic no usa lo que envías" in anthropic and "servidores en China" not in anthropic
    assert "servidores en China" in deepseek and "Anthropic no usa" not in deepseek
    assert "Anthropic no usa lo que envías" in older and "servidores en China" not in older


def test_older_models_stay_folded_unless_the_chosen_one_is_older(running):
    sr.set_selection("borradores", "anthropic", "claude-sonnet-4-6")
    page = running.browser.get("/ajustes/claude")[2]
    assert "<details class=older>" in _row(page, "Calificar vacantes")
    drafts = _row(page, "Borradores")
    summary = _summary(drafts)
    assert "<details class=older open>" in drafts and "Sonnet 4.6" in summary and "Anterior" in summary
    assert _checked(drafts) == "anthropic|claude-sonnet-4-6" and _factory(drafts) == "anthropic|claude-sonnet-5-5"
    assert "Sonnet 5.6, más nuevo, cuesta 7 ¢ por borrador." in drafts
    assert drafts.count("De fábrica") == 1


def test_drafts_and_interviews_ship_with_the_newest_sonnet_the_screen_recommends(running):
    # These three uses shipped with Sonnet 4.6, tagged «Anterior» at 10, 17 and 10 ¢, while this same screen offered
    # Sonnet 5.5 for 7, 11 and 7 ¢: the typical tokens of each use at US$2 in and US$10 out per million, rounded up.
    page = running.browser.get("/ajustes/claude")[2]
    for name, cents in (("Borradores", "7 ¢"), ("Revisar entrevistas", "11 ¢"), ("Preparar entrevistas", "7 ¢")):
        row = _row(page, name)
        summary = _summary(row)
        assert "<b>Sonnet 5.5</b>" in summary and "Equilibrado" in summary and cents in summary
        assert "Anterior" not in summary and "<details class=older open>" in row  # 5.5 has a successor now: the chosen model opens its group
        assert _checked(row) == _factory(row) == "anthropic|claude-sonnet-5-5"
    assert "Sonnet 5.6, más nuevo, cuesta 7 ¢ por borrador." in _row(page, "Borradores")  # 5.5 → 5.6, same price


def test_ajustes_shows_a_deepseek_choice_with_its_warning(running):
    sr.set_selection("coaching", "deepseek", "deepseek-flash")
    row = _row(running.browser.get("/ajustes/claude")[2], "Revisar entrevistas")
    summary = _summary(row)
    assert "DeepSeek Flash" in summary and "Muy barato" in summary and "China" in summary
    assert _checked(row) == "deepseek|deepseek-flash" and _factory(row) == "anthropic|claude-sonnet-5-5"
    assert "Lo recibe <b>DeepSeek (Hangzhou, China)</b>" in _sent(row)


def test_de_fabrica_marks_the_shipped_model_not_an_environment_override(running, monkeypatch):
    monkeypatch.setattr(sr, "MODEL", "claude-sonnet-5-5")  # SECOND_READER_MODEL set locally to another catalog model
    row = _row(running.browser.get("/ajustes/claude")[2], "Calificar vacantes")
    assert _checked(row) == "anthropic|claude-sonnet-5-5" and _factory(row) == "anthropic|claude-haiku-5-5"


def test_the_page_reads_the_daily_spend_once(running, monkeypatch):
    reads = []
    real = sr.daily_usage
    monkeypatch.setattr(sr, "daily_usage", lambda *a, **k: reads.append(1) or real(*a, **k))
    running.browser.get("/ajustes/claude")
    assert len(reads) == 1


def test_a_model_set_only_through_the_environment_still_opens_the_page(running, monkeypatch):
    monkeypatch.setattr(sr, "MODEL", "claude-haiku-9-9")
    page = running.browser.get("/ajustes/claude")[2]
    row = _row(page, "Calificar vacantes")
    assert "claude-haiku-9-9" in _summary(row) and "sin precio" in _summary(row)
    assert "checked" not in row and page.count("<div class=mrow>") == len(providers.USES)


def test_modelo_post_needs_csrf_and_saves_the_choice(running):
    b = running.browser
    form = {"uso": "borradores", "opcion": "deepseek|deepseek-v4-pro"}
    assert b.post("/perfil/modelo", form)[0] == 403
    assert b.post("/perfil/modelo", {"csrf": b.csrf("/perfil"), **form})[0] == 303
    assert sr.selection("borradores") == {"provider": "deepseek", "model": "deepseek-v4-pro"}
    row = _row(b.get("/ajustes/claude")[2], "Borradores")
    assert "DeepSeek V4 Pro" in _summary(row) and _checked(row) == "deepseek|deepseek-v4-pro"
    bad = {"csrf": b.csrf("/perfil"), "uso": "borradores", "opcion": "deepseek|claude-haiku-5-5"}
    assert b.post("/perfil/modelo", bad)[0] == 303  # rejected with a flash, choice unchanged
    assert sr.selection("borradores")["model"] == "deepseek-v4-pro"


def test_clave_post_saves_and_deletes_only_in_the_keychain(running, stub_credential_store):
    b = running.browser
    assert b.post("/perfil/clave", {"proveedor": "deepseek", "clave": "sk-app-123"})[0] == 403
    form = {"csrf": b.csrf("/perfil"), "proveedor": "deepseek", "clave": "sk-app-123"}
    assert b.post("/perfil/clave", form)[0] == 303
    assert stub_credential_store.items()["job-search-as-a-process.deepseek|api-key"] == "sk-app-123"
    assert "sk-app-123" not in json.dumps(dict(sr._state()))
    assert "guardada desde la app" in b.get("/ajustes/claude")[2]
    borrar = {"csrf": b.csrf("/perfil"), "proveedor": "deepseek", "borrar": "1"}
    assert b.post("/perfil/clave", borrar)[0] == 303
    assert "job-search-as-a-process.deepseek|api-key" not in stub_credential_store.items()
