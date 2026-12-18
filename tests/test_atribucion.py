"""A reading or a send is credited to the provider that does it, never to Claude by default."""
from tooling import providers, second_reader as sr, triage


def test_credit_names_the_model_family_for_anthropic_and_the_company_otherwise():
    assert [providers.credit(p) for p in ("anthropic", None, "deepseek")] == ["Claude", "Claude", "DeepSeek"]


def test_the_daily_report_names_the_selected_providers_missing_key(capsys):
    sr.set_selection("calificacion", "deepseek", "deepseek-flash")
    summary = {"second_reader": {"key": "missing", "calls": 0, "failed": 0},
               "undispositioned": 0, "surfaced": 0, "scored": [], "needs_jd": []}
    triage._print_daily(summary)
    assert "evaluation: no DeepSeek key in the Keychain" in capsys.readouterr().out
