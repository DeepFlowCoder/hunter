"""The current Anthropic models, explicit effort, per-model ceilings, the notices of a cut or refused answer and the
weekly catalog check. No network: the opener is injected."""
import io
import json
import urllib.error

import pytest

from tooling import cards_html, interview_coach as coach, modelos_vigentes, providers, second_reader as sr
from tests.support_providers import KEY, _response

NEW = ("claude-opus-5-6", "claude-sonnet-5-6", "claude-fable-5-2")


def test_the_new_models_are_offered_priced_and_the_5_5_pair_points_to_them():
    for model in NEW:
        assert model in providers.PROVIDERS["anthropic"]["models"] and model in providers.CATALOG
        assert providers.cost(model, {"input_tokens": 1_000_000}) == providers.PRICES[model][0]
        assert model in providers.CACHE_PRICES
    assert providers.PRICES["claude-fable-5-2"] == (8.0, 40.0) and providers.CACHE_PRICES["claude-fable-5-2"][1] == 0.20
    assert providers.successor("claude-opus-5-5") == "claude-opus-5-6"
    assert providers.successor("claude-sonnet-5-5") == "claude-sonnet-5-6"
    assert providers.successor("claude-opus-5-6") is None


def test_fable_serves_only_the_cv_and_drafts_and_is_never_a_factory_model():
    for use in providers.USES:
        allowed = use in ("cv", "borradores")
        assert providers.offers("anthropic", "claude-fable-5-2", use) is allowed
        assert sr.factory_model(use) != "claude-fable-5-2"
        assert "claude-fable-5-2" not in providers.PROVIDERS["claude_plan"]["models"]
    sr.set_selection("cv", "anthropic", "claude-fable-5-2")
    assert sr.selection("cv")["model"] == "claude-fable-5-2"
    with pytest.raises(ValueError):
        sr.set_selection("coaching", "anthropic", "claude-fable-5-2")
    sr._save_state(modelos={"calificacion": {"provider": "anthropic", "model": "claude-fable-5-2"}})
    assert sr.selection("calificacion")["model"] == sr.MODEL


def test_a_case_with_fable_reserves_about_the_whole_daily_budget_and_its_row_says_so():
    assert providers.case_reserve("claude-fable-5-2") >= 0.9 * sr.DEFAULT_DAILY_USD
    assert providers.case_reserve("claude-haiku-5-5") < 0.1 * sr.DEFAULT_DAILY_USD
    row = cards_html._fine_print("cv", "claude-fable-5-2")
    assert "30 días" in row and "presupuesto diario" in row and "fábrica" in row
    assert sr.DEFAULT_DAILY_USD == 1.0


def _capture(reply):
    sent = []

    def opener(request, timeout):
        sent.append(json.loads(request.data))
        return _response(reply)
    return sent, opener


OK = {"content": [{"type": "text", "text": "hola"}], "stop_reason": "end_turn", "usage": {}}


def test_effort_goes_out_only_when_the_use_fixes_it():
    sent, opener = _capture(OK)
    coach.call_api("texto", KEY, opener, model="claude-opus-5-6")
    coach.call_api("texto", KEY, opener, model="claude-opus-5-6", schema={"type": "object"})
    coach.call_api("texto", KEY, opener, model="claude-opus-5-6", effort="high")
    coach.call_api("texto", KEY, opener, model="claude-opus-5-6", effort="high", schema={"type": "object"})
    assert "output_config" not in sent[0]
    assert set(sent[1]["output_config"]) == {"format"}
    assert sent[2]["output_config"] == {"effort": "high"}
    assert sent[3]["output_config"]["effort"] == "high" and "format" in sent[3]["output_config"]
    assert providers.effort("cv") is None and providers.effort("borradores") is None


def test_the_ceiling_is_per_model_and_use_with_today_s_value():
    assert providers.output_ceiling("cv", "claude-fable-5-2") == 8000
    assert providers.output_ceiling("borradores", "claude-opus-5-5") == 8000


@pytest.mark.parametrize("schema", [None, {"type": "object"}])
@pytest.mark.parametrize("stop, word", [("max_tokens", "cortó"), ("refusal", "rechazó")])
def test_a_cut_or_refused_answer_has_its_own_sentence_with_or_without_a_schema(stop, word, schema):
    _, opener = _capture({**OK, "stop_reason": stop})
    with pytest.raises(coach.APIError) as caught:
        coach.call_api("texto", KEY, opener, model="claude-opus-5-6", schema=schema)
    assert word in str(caught.value) and "se guardó nada" in str(caught.value)


def test_the_retention_error_names_the_model_and_the_30_days():
    def opener(request, timeout):
        body = json.dumps({"error": {"type": "invalid_request_error",
                                     "message": "This model requires a 30-day data retention policy (zero data retention is not supported)."}})
        raise urllib.error.HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(body.encode()))
    with pytest.raises(coach.APIError) as caught:
        coach.call_api("texto", KEY, opener, model="claude-fable-5-2")
    message = str(caught.value)
    assert "Fable 5.2" in message and "30 días" in message
    assert caught.value.details["status"] == 400


PAGE = "| Feature | A | B |\n| Claude API ID | `claude-fable-5-2` | `claude-opus-5-6` | `claude-haiku-5-5` |\n"


def test_the_weekly_check_passes_when_the_catalog_has_every_current_model(capsys):
    assert modelos_vigentes.main(lambda request, timeout: _response_text(PAGE)) == 0


def test_the_weekly_check_fails_naming_a_missing_model(monkeypatch, capsys):
    page = PAGE.replace("claude-haiku-5-5`", "claude-haiku-9-9`")
    assert modelos_vigentes.missing(page) == ["claude-haiku-9-9"]
    assert modelos_vigentes.main(lambda request, timeout: _response_text(page)) == 1
    assert "claude-haiku-9-9" in capsys.readouterr().err


def test_the_weekly_check_fails_when_the_page_has_no_id_row():
    assert modelos_vigentes.main(lambda request, timeout: _response_text("nada")) == 2


def _response_text(text):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False
    return Response(text.encode())
