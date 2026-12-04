"""Release notes and the price-table gate.

Intent source: the approved plan ("GitHub Actions arma el zip ... con su SHA256 y notas en español, revisando la
tabla de precios de IA"). Dates and prices come from the real providers.py comment and table.
"""
import datetime as dt

from tooling import notas_version, providers

VERIFIED = dt.date(2026, 12, 1)  # the dates written in providers.py's comment today


def test_real_table_passes_the_day_it_was_verified_and_fails_when_stale():
    assert notas_version.verification_dates() == {"Anthropic": VERIFIED, "DeepSeek": VERIFIED}
    assert notas_version.price_problems(VERIFIED + dt.timedelta(days=45)) == []
    stale = notas_version.price_problems(VERIFIED + dt.timedelta(days=46))
    assert len(stale) == 2 and "Anthropic" in stale[0] and "DeepSeek" in stale[1]


def test_a_model_the_app_offers_without_a_price_blocks_the_release():
    prices = {m: p for m, p in providers.PRICES.items() if m != "deepseek-flash"}
    got = notas_version.price_problems(VERIFIED, prices=prices)
    assert got == ["Falta el precio de deepseek-flash (DeepSeek)."]


def test_missing_verification_date_blocks_the_release():
    got = notas_version.price_problems(VERIFIED, dates={"Anthropic": VERIFIED})
    assert got == ["La tabla de precios de DeepSeek no dice cuándo se verificó."]


def test_notes_name_both_zips_the_changes_and_the_prices(tmp_path):
    text = notas_version.notes("1.2", ["fix(app): una cosa"])
    assert "Hunter-1.2-apple-silicon.zip" in text and "Hunter-1.2-intel.zip" in text
    assert "- fix(app): una cosa" in text
    assert "| `claude-haiku-5-5` | 0.10 | 0.50 |" in text
    assert "Anthropic verificado el 2026-12-01" in text


def test_cli_refuses_on_stale_prices_and_writes_nothing(tmp_path, capsys):
    out = tmp_path / "n.md"
    assert notas_version.main(["--version", "1.0", "--salida", str(out), "--hoy", "2027-06-01"]) == 1
    assert not out.exists() and "se verificaron el 2026-12-01" in capsys.readouterr().err
    assert notas_version.main(["--version", "1.0", "--salida", str(out), "--hoy", "2026-12-02"]) == 0
    assert out.read_text(encoding="utf-8").startswith("# Hunter 1.0")
