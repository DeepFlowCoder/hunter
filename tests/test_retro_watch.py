from tooling import retro_watch


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(retro_watch, "ROOT", str(tmp_path))
    monkeypatch.setattr(retro_watch, "REC", str(tmp_path / "recordings"))
    monkeypatch.setattr(retro_watch, "EVAL", str(tmp_path / "data" / "evaluations"))
    return tmp_path


def test_scan_flags_ready_short_and_undated(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    _write(tmp_path / "recordings" / "Acme" / "2024-01-01_r1.txt", "word " * 300)
    _write(tmp_path / "recordings" / "Acme" / "2024-01-02_r1.txt", "word " * 10)
    _write(tmp_path / "recordings" / "Acme" / "memo.txt", "word " * 50)

    result = retro_watch.scan()

    assert result["retro_lag"] == 1
    assert len(result["short"]) == 1
    assert len(result["undated"]) == 1
    assert result["ready"][0]["company"] == "Acme"
    assert result["ready"][0]["date"] == "2024-01-01"


def test_scan_skips_already_evaluated_transcript(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    _write(tmp_path / "recordings" / "Stripe Support PM" / "2024-01-01_r1.txt", "word " * 300)
    _write(tmp_path / "data" / "evaluations" / "Stripe_2024-01-01_retro.md", "")

    result = retro_watch.scan()

    assert result["retro_lag"] == 0
    assert result["short"] == []
    assert result["undated"] == []


def test_scan_skips_narration_scripts(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    _write(tmp_path / "recordings" / "Acme" / "2024-01-01_narration.txt", "word " * 300)

    result = retro_watch.scan()

    assert result["retro_lag"] == 0
    assert result["short"] == []
    assert result["undated"] == []


def test_is_evaluated_matches_company_prefix():
    idx = {"2024-01-01": {"stripe"}}

    assert retro_watch.is_evaluated("stripesupportpm", "2024-01-01", idx)
    assert not retro_watch.is_evaluated("acme", "2024-01-01", idx)


def test_is_evaluated_matches_when_eval_name_is_longer():
    idx = {"2024-01-01": {"stripesupportpm"}}

    assert retro_watch.is_evaluated("stripe", "2024-01-01", idx)


def test_norm_strips_punctuation_and_lowercases():
    assert retro_watch.norm("Stripe Support PM!") == "stripesupportpm"
    assert retro_watch.norm(None) == ""


def test_eval_index_groups_companies_by_date(tmp_path, monkeypatch):
    monkeypatch.setattr(retro_watch, "EVAL", str(tmp_path))
    _write(tmp_path / "Stripe_2024-01-01_retro.md", "")
    _write(tmp_path / "Acme_Support_2024-01-02_r1_retro.md", "")

    assert retro_watch.eval_index() == {
        "2024-01-01": {"stripe"},
        "2024-01-02": {"acmesupport"},
    }


def test_company_of_legacy_flat_file(tmp_path, monkeypatch):
    monkeypatch.setattr(retro_watch, "REC", str(tmp_path))
    path = tmp_path / "recording.txt"
    path.write_text("hello", encoding="utf-8")

    assert retro_watch.company_of(str(path)) == "recording"


def test_word_count_counts_tokens(tmp_path):
    path = tmp_path / "recording.txt"
    path.write_text("hello world\nfoo bar baz\n", encoding="utf-8")

    assert retro_watch.word_count(path) == 5


def test_word_count_missing_file_returns_zero(tmp_path):
    assert retro_watch.word_count(tmp_path / "missing.txt") == 0


def test_scan_orders_ready_by_date(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    _write(tmp_path / "recordings" / "Acme" / "2024-02-01_r1.txt", "word " * 300)
    _write(tmp_path / "recordings" / "Acme" / "2024-01-01_r1.txt", "word " * 300)

    result = retro_watch.scan()

    assert [r["date"] for r in result["ready"]] == ["2024-01-01", "2024-02-01"]
