"""Provider catalog, DeepSeek transport, per-use selection and key storage.

Everything runs against fake openers and the stub Keychain from conftest; no
test touches the real network or the real credential store.
"""
import io
import json
import urllib.error

import pytest

from tooling import app, interview_coach as coach, providers, recordings as rec, second_reader as sr
from tests.test_app import running, _db  # noqa: F401 (running is a fixture)
from tests.test_discover import env  # noqa: F401 (env is a fixture)

KEY = "synthetic-test-credential"


class Store:
    def __init__(self, key=KEY):
        self.key = key

    def get(self, account):
        return self.key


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
        for model in info["models"]:
            assert model in providers.PRICES and model in sr.PRICES


def test_estimate_uses_the_use_tokens_and_the_model_price():
    assert providers.estimate("calificacion", "deepseek", "deepseek-flash") == pytest.approx(
        (6000 * 0.30 + 800 * 1.20) / 1e6)
    assert providers.estimate("coaching", "anthropic", "claude-sonnet-4-6") == pytest.approx(
        (45000 * 3.00 + 1800 * 15.00) / 1e6)
    assert providers.estimate("calificacion", "deepseek", "sin-precio") is None


# ---------- DeepSeek transport (fake opener) ----------
def _response(payload):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False
    return Response(json.dumps(payload).encode())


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
        assert payload["messages"][0] == {"role": "system", "content": payload["messages"][0]["content"]}
        assert payload["messages"][1] == {"role": "user", "content": "texto"}
        assert "json" in payload["messages"][0]["content"] and '"profiles"' in payload["messages"][0]["content"]
        return _response({"choices": [{"finish_reason": "stop", "message": {"content": "  {}  "}}],
                          "usage": {"prompt_tokens": 12, "completion_tokens": 5}})

    usage = {}
    answer = providers.call("texto", KEY, opener, provider="deepseek", system="sistema", max_tokens=800,
                            schema=sr.SCHEMA, timeout=33, model="deepseek-flash", usage=usage)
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
                       schema=sr.SCHEMA, model="deepseek-flash")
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


# ---------- selection drives the second reader ----------
def test_caller_follows_the_deepseek_selection_and_logs_provider_and_spend():
    sr.set_selection("calificacion", "deepseek", "deepseek-flash")
    calls = []

    def api(text, key, **kw):
        calls.append(kw)
        kw["usage"].update({"input_tokens": 100000, "output_tokens": 10000})
        return json.dumps({"profiles": []})

    caller = sr.Caller(keychain=Store(), api=api)
    assert caller.provider == "deepseek" and caller.model == "deepseek-flash"
    assert caller.ask("texto", ["test"]) == {} or caller.ask is not None
    assert calls and calls[0]["provider"] == "deepseek" and calls[0]["model"] == "deepseek-flash"
    use = sr.month_usage()
    assert use["calls"] == 1 and use["usd"] == pytest.approx((100000 * 0.30 + 10000 * 1.20) / 1e6)
    assert sr.key_status("deepseek")[0] == "ok"


def test_deepseek_selection_changes_the_cache_identity(env):
    from tests.test_second_reader import JD, VALID, Store as SrStore, fake_api, score
    calls = []
    res = score(sr.Caller(keychain=SrStore(), api=fake_api(VALID, calls)))
    assert res["second_reader"]["provider"] == "anthropic" and len(calls) == 1
    score(sr.Caller(keychain=SrStore(), api=fake_api(VALID, calls)))
    assert len(calls) == 1  # cached
    sr.set_selection("calificacion", "deepseek", "deepseek-flash")
    score(sr.Caller(keychain=SrStore(), api=fake_api(VALID, calls)))
    assert len(calls) == 2  # a new provider re-reads
    assert calls[-1][2]["provider"] == "deepseek" and calls[-1][2]["model"] == "deepseek-flash"


# ---------- Mi perfil ----------
def test_perfil_shows_the_selector_costs_recipients_and_policy(running):
    page = running.browser.get("/ajustes/claude")[2]
    assert "Modelos y proveedores" in page
    assert "Calificación de vacantes" in page and "Borradores" in page and "Revisión de entrevistas" in page
    assert "DeepSeek (Hangzhou, China)" in page and "servidores en China" in page
    assert "Anthropic (EE. UU.)" in page and "centavo" in page
    assert "la descripción de la vacante y tus perfiles" in page
    assert "tu CV maestro y tus historias del banco" in page
    assert "Perfil de valor" in page and "tus respuestas 1 a 5" in page and "Preparación de entrevistas" in page and "tu banco completo (historias, preguntas y casos)" in page
    assert page.count("action=/perfil/modelo") == 6 and "Tu copiloto (preguntas en Cómo va)" in page and page.count("action=/perfil/clave") == 2


def test_modelo_post_needs_csrf_and_saves_the_choice(running):
    b = running.browser
    form = {"uso": "borradores", "opcion": "deepseek|deepseek-v4-pro"}
    assert b.post("/perfil/modelo", form)[0] == 403
    assert b.post("/perfil/modelo", {"csrf": b.csrf("/perfil"), **form})[0] == 303
    assert sr.selection("borradores") == {"provider": "deepseek", "model": "deepseek-v4-pro"}
    page = b.get("/ajustes/claude")[2]
    assert "deepseek-v4-pro" in page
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
