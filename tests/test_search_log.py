import stat

from tooling import search_log


def test_log_keeps_full_chained_traceback_without_locals(tmp_path):
    path = tmp_path / "data" / "search-errors.log"
    private_mail = "mail text must stay in memory"
    try:
        try:
            raise ValueError("underlying fault")
        except ValueError as cause:
            raise RuntimeError("source failed") from cause
    except RuntimeError as error:
        search_log.write(path, "Gmail", error)
    text = path.read_text()
    assert "test_log_keeps_full_chained_traceback_without_locals" in text
    assert "ValueError: underlying fault" in text
    assert "RuntimeError: source failed" in text
    assert "[Gmail]" in text and "Traceback (most recent call last)" in text
    assert private_mail not in text
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_log_bounds_history_and_oversized_exceptions(tmp_path, monkeypatch):
    path = tmp_path / "search-errors.log"
    monkeypatch.setattr(search_log, "MAX_BYTES", 1023)
    search_log.write(path, "old", RuntimeError("old failure"))
    for i in range(8):
        search_log.write(path, "board", RuntimeError(f"failure {i}: " + "á" * 300))
        assert path.stat().st_size <= 1024
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    text = path.read_text()
    assert "old failure" not in text and "failure 7" in text
    search_log.write(path, "oversize", RuntimeError("á" * 4000 + " latest failure"))
    assert path.stat().st_size <= 1024
    assert "oversized traceback clipped" in path.read_text()
    assert "latest failure" in path.read_text()
    assert not list(tmp_path.glob(".search-errors-*"))
