"""A reading or a send is credited to the provider that does it, never to Claude by default."""
from tooling import cards_html, fit_ui, providers, second_reader as sr, triage
from tests import test_second_reader as second
from tests.test_second_reader import Store


def _deepseek(reasoning=None):
    sr.set_selection("calificacion", "deepseek", "deepseek-flash")
    calls = []
    caller = sr.Caller(keychain=Store(), api=second.fake_api(reasoning or second.VALID, calls))
    return second.score(caller, fit_mode=False)


def test_credit_names_the_model_family_for_anthropic_and_the_company_otherwise():
    assert [providers.credit(p) for p in ("anthropic", None, "deepseek")] == ["Claude", "Claude", "DeepSeek"]


def test_a_deepseek_adjustment_is_credited_to_deepseek_in_chip_reason_and_card(stub_credential_store):
    res = _deepseek()

    assert fit_ui.chip(res, "role-1") == "Reglas + ajuste de DeepSeek +23 · hoy"
    assert "y el ajuste de DeepSeek" in fit_ui.against_html(res)
    assert next(d for d in res["deltas"] if d["name"] == "second_reader")["reason"].startswith("DeepSeek, ")
    html = cards_html.second_html(res)
    assert "Segundo lector · DeepSeek" in html and "ajuste de DeepSeek" in html and "Claude" not in html


def test_the_pending_card_and_the_settings_box_name_the_selected_provider(stub_credential_store):
    sr.set_selection("calificacion", "deepseek", "deepseek-flash")
    html = cards_html.second_html(second.score())
    assert "Segundo lector · DeepSeek" in html and "Claude" not in html


def test_the_daily_report_names_the_selected_providers_missing_key(capsys):
    sr.set_selection("calificacion", "deepseek", "deepseek-flash")
    summary = {"second_reader": {"key": "missing", "calls": 0, "failed": 0}, "undispositioned": 0, "surfaced": 0, "scored": [], "needs_jd": []}
    triage._print_daily(summary)
    assert "second reader: no DeepSeek key in the Keychain" in capsys.readouterr().out
