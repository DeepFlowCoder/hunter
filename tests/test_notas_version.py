"""Release notes and the price-table gate.

Intent source: the approved plan ("GitHub Actions arma el zip ... con su SHA256 y notas en español, revisando la
tabla de precios de IA"). Dates and prices come from the real providers.py comment and table.
"""
import datetime as dt

from tooling import notas_version, providers, version

ANTHROPIC, DEEPSEEK = dt.date(2026, 12, 21), dt.date(2026, 12, 27)  # the dates written in providers.py's comment today


def test_real_table_passes_the_day_it_was_verified_and_fails_when_stale():
    assert notas_version.verification_dates() == {"Anthropic": ANTHROPIC, "DeepSeek": DEEPSEEK}
    assert notas_version.price_problems(ANTHROPIC + dt.timedelta(days=45)) == []
    older = notas_version.price_problems(ANTHROPIC + dt.timedelta(days=46))
    assert len(older) == 1 and "Anthropic" in older[0]
    stale = notas_version.price_problems(DEEPSEEK + dt.timedelta(days=46))
    assert len(stale) == 2 and "Anthropic" in stale[0] and "DeepSeek" in stale[1]


def test_a_model_the_app_offers_without_a_price_blocks_the_release():
    prices = {m: p for m, p in providers.PRICES.items() if m != "deepseek-flash"}
    got = notas_version.price_problems(ANTHROPIC, prices=prices)
    assert got == ["Falta el precio de deepseek-flash (DeepSeek)."]


def test_missing_verification_date_blocks_the_release():
    got = notas_version.price_problems(ANTHROPIC, dates={"Anthropic": ANTHROPIC})
    assert got == ["La tabla de precios de DeepSeek no dice cuándo se verificó."]


NOTA = "## Qué hay de nuevo\n\n- Hunter se instala arrastrándolo a Aplicaciones desde una imagen de disco.\n"


def test_notes_name_both_disk_images_the_whats_new_and_the_prices():
    text = notas_version.notes("1.2", NOTA)
    assert "Hunter-apple-silicon.dmg" in text and "Hunter-intel.dmg" in text
    assert "## Qué hay de nuevo" in text and "- Hunter se instala arrastrándolo" in text
    assert "| `claude-haiku-5-5` | 0.10 | 0.50 |" in text
    assert "Anthropic verificado el 2026-12-21" in text


def test_notes_start_with_the_download_page_link_in_spanish():
    # The approved plan (download page): people who reach a release from GitHub find the page first.
    first = notas_version.notes("1.2", NOTA).splitlines()[0]
    assert first == "Descarga la última versión estable de Hunter desde su página: https://deepflowcoder.github.io/hunter/download/"


def test_a_version_without_whats_new_in_spanish_cannot_be_published(tmp_path):
    text, problems = notas_version.whats_new("1.2", tmp_path)
    assert text == "" and "docs/novedades/1.2.md" in problems[0]
    (tmp_path / "1.2.md").write_text("## Qué hay de nuevo\n\n", encoding="utf-8")  # heading without a bullet
    assert notas_version.whats_new("1.2", tmp_path)[1]
    (tmp_path / "1.2.md").write_text("- algo que cambió hace tiempo\n", encoding="utf-8")  # bullet without the heading
    assert notas_version.whats_new("1.2", tmp_path)[1]
    (tmp_path / "1.2.md").write_text(NOTA, encoding="utf-8")
    assert notas_version.whats_new("1.2", tmp_path) == (NOTA.strip(), [])


def test_every_whats_new_file_in_the_repository_is_publishable():
    files = sorted(notas_version.NOVEDADES.glob("*.md"))
    assert files
    for f in files:
        assert notas_version.whats_new(f.stem)[1] == [], f.name


def test_the_version_hunter_shows_has_its_notes_and_no_notes_are_newer():
    # One release pull request carries the bump and its notes: without them the tag's release job stops after the
    # tag is public, and notes for a later version would describe a release nobody has prepared.
    assert notas_version.whats_new(version.VERSION)[1] == []
    newest = max(notas_version.NOVEDADES.glob("*.md"), key=lambda f: version.order_key(f.stem) or ((), 0, 0))
    assert newest.stem == version.VERSION


def test_cli_refuses_without_notes_or_on_stale_prices_and_writes_nothing(tmp_path, capsys):
    out, novedades = tmp_path / "n.md", tmp_path / "novedades"
    novedades.mkdir()
    base = ["--version", "1.0", "--salida", str(out), "--novedades", str(novedades)]
    assert notas_version.main([*base, "--hoy", "2026-12-02"]) == 1
    assert not out.exists() and "Falta la nota «Qué hay de nuevo» de la versión 1.0" in capsys.readouterr().err
    (novedades / "1.0.md").write_text(NOTA, encoding="utf-8")
    assert notas_version.main([*base, "--hoy", "2027-06-01"]) == 1
    assert not out.exists() and "se verificaron el 2026-12-21" in capsys.readouterr().err
    assert notas_version.main([*base, "--hoy", "2026-12-02"]) == 0
    assert "\n# Hunter 1.0\n" in out.read_text(encoding="utf-8")
