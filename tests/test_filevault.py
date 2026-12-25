"""FileVault's reading and notice (the Vision's encryption promise: warn quietly when it is off, never block, say the
.zip of Tus datos is not encrypted)."""
import stat

import pytest

from tooling import filevault
from tests.test_app import running  # noqa: F401
from tests.test_discover import env  # noqa: F401


@pytest.fixture(autouse=True)
def _mac(monkeypatch):
    monkeypatch.setattr(filevault, "MAC", True)  # the reading is macOS-only; the stand-in program lets Linux run it too


def _program(tmp_path, text, code=0, sleep=0):
    path = tmp_path / "fdesetup"
    path.write_text(f"#!/bin/sh\nsleep {sleep}\necho '{text}'\nexit {code}\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def _reading(monkeypatch, tmp_path, text, **kw):
    monkeypatch.setattr(filevault, "PROGRAM", _program(tmp_path, text, **kw))
    monkeypatch.setitem(filevault._state, "value", "")
    return filevault.status()


@pytest.mark.parametrize("text,code,expected", [
    ("FileVault is On.", 0, "on"),
    ("FileVault is Off.", 0, "off"),
    ("Encryption in progress: Percent completed = 12", 0, "unknown"),
    ("FileVault is Off.", 1, "unknown"),
])
def test_reads_only_the_three_words(monkeypatch, tmp_path, text, code, expected):
    assert _reading(monkeypatch, tmp_path, text, code=code) == expected


def test_a_missing_or_slow_program_is_unknown(monkeypatch, tmp_path):
    monkeypatch.setattr(filevault, "TIMEOUT", 0.2)
    assert _reading(monkeypatch, tmp_path, "FileVault is Off.", sleep=2) == "unknown"
    monkeypatch.setattr(filevault, "PROGRAM", str(tmp_path / "nada"))
    monkeypatch.setitem(filevault._state, "value", "")
    assert filevault.status() == "unknown"


def test_off_warns_on_welcome_step_one_and_settings_without_blocking(running, monkeypatch, tmp_path):
    b = running.browser
    assert "FileVault" not in b.get("/bienvenida")[2].split("<main", 1)[1]  # unknown: no notice
    _reading(monkeypatch, tmp_path, "FileVault is Off.")
    for url in ("/bienvenida", "/ajustes"):
        code, _, page = b.get(url)
        assert code == 200 and "FileVault está apagado" in page and "Configuración del Sistema" in page
    assert "FileVault está apagado" not in b.get("/bienvenida?paso=2")[2]
    _reading(monkeypatch, tmp_path, "FileVault is On.")
    assert "FileVault está apagado" not in b.get("/ajustes")[2]


def test_export_says_the_zip_is_not_encrypted(running):
    assert "El .zip no va cifrado" in running.browser.get("/ajustes")[2]


def test_off_macos_the_reading_is_unknown_without_running_anything(monkeypatch, tmp_path):
    monkeypatch.setattr(filevault, "MAC", False)
    assert _reading(monkeypatch, tmp_path, "FileVault is Off.") == "unknown"
