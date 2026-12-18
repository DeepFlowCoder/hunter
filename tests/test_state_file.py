"""Private state files: a failed read is refused, never overwritten (audit finding data-4)."""
import ast
import contextlib
import datetime as dt
import json
import os
import threading

import pytest

try:
    import gmail_alerts
    import grouping
    import memoria
    import perfil_publico
    import phone
    import second_reader
    import state_file
    import vistas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import gmail_alerts, grouping, memoria, perfil_publico, phone, second_reader, state_file, vistas

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLING = os.path.join(ROOT, "tooling")

# Modules that still replace a file by hand (os.replace/os.rename, discover._write_atomic,
# survey.write_private) instead of state_file.write/update. Only shrinks.
MANUAL_REPLACERS = {
    "app", "app_core", "applications", "daily_notice", "daily_schedule", "datos_zip", "discover",
    "documents", "linkedin_alerts", "mail_replies", "paquete", "pipeline_db", "profile_edit",
    "recordings", "report", "search_log", "sources_ui", "survey", "survey_ai", "targets_edit",
}

MIGRATED = {"bank", "second_reader", "memoria", "grouping", "phone", "gmail_alerts", "perfil_publico"}


@contextlib.contextmanager
def unreadable(path):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("running as root: chmod cannot make a file unreadable")
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(0o600)


class Exploding:
    def get(self, *args, **kwargs):
        raise AssertionError("the key must not be read")


def test_a_failed_read_of_the_state_file_is_never_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(second_reader, "DIR", tmp_path)
    estado = tmp_path / "estado.json"
    original = b'{"enabled": false, "modelos": {"calificacion": {"provider": "anthropic", "model": "claude-opus-5-5"}}}'
    estado.write_bytes(original)
    with unreadable(estado):
        with pytest.raises(state_file.Unreadable):
            second_reader.set_laboratory(True)
        with pytest.raises(state_file.Unreadable):
            state_file.update(estado, {"laboratory": True})
        with pytest.raises(state_file.Unreadable):
            second_reader.strict_selection("calificacion")
        assert second_reader._reserve_call("hola", system="s", schema={}) == (None, "unreadable")
    assert estado.read_bytes() == original
    assert second_reader.laboratory() is False


def test_a_budget_read_failure_makes_no_call(tmp_path, monkeypatch):
    monkeypatch.setattr(second_reader, "DIR", tmp_path)
    cupo = tmp_path / "cupo.json"
    original = b'{"limit_usd": 0.25}'
    cupo.write_bytes(original)
    api_calls = []
    caller = second_reader.Caller(keychain=Exploding(), api=lambda *a, **k: api_calls.append(1),
                                  lock=threading.RLock())
    with unreadable(cupo):
        assert second_reader._reserve_call("hola", system="s", schema={}) == (None, "unreadable")
        assert caller.ask("hola", set(), system="s", schema={}, validate=lambda a, b: True, via="evaluador") is None
        assert caller.budget_reason == "unreadable"
        with pytest.raises(state_file.Unreadable):
            second_reader.daily_usage()
        shown = second_reader.shown_usage()
        assert shown["unreadable"] is True and shown["limit_usd"] == 0.0
    assert api_calls == []
    assert cupo.read_bytes() == original


def test_a_corrupt_file_is_set_aside_with_its_date_and_a_fresh_one_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(second_reader, "DIR", tmp_path)
    estado = tmp_path / "estado.json"
    estado.write_text("{roto", encoding="utf-8")
    second_reader.set_laboratory(True)
    aside = tmp_path / f"estado.json.corrupt-{dt.date.today().isoformat()}"
    assert aside.read_text(encoding="utf-8") == "{roto"
    assert json.loads(estado.read_text(encoding="utf-8")) == {"laboratory": True}
    assert second_reader.laboratory() is True


def test_a_failed_memory_read_never_replaces_the_persons_words(tmp_path, monkeypatch):
    path = tmp_path / "perfil.json"
    monkeypatch.setattr(memoria, "PATH", str(path))
    mem = memoria.load()
    mem["topics"]["do"]["messages"].append({"id": "m1", "step": "text", "at": "2026-12-15", "text": "palabras"})
    memoria.save(mem)
    original = path.read_bytes()
    with unreadable(path):
        with pytest.raises(state_file.Unreadable):
            memoria.load()
        with pytest.raises(state_file.Unreadable):
            memoria.add_message("do", memoria.steps("do")[0], "otra cosa", "2026-12-15")
        assert memoria.shown()["topics"]["do"]["messages"] == []
    assert path.read_bytes() == original


def test_grouping_phone_and_gmail_never_overwrite_an_unreadable_state(tmp_path, monkeypatch):
    monkeypatch.setattr(grouping, "STATE_PATH", str(tmp_path / "misma_empresa.json"))
    monkeypatch.setattr(phone, "STATE_PATH", str(tmp_path / "phone.json"))
    monkeypatch.setattr(gmail_alerts, "STATE_PATH", str(tmp_path / "gmail_state.json"))
    monkeypatch.setattr(memoria, "PATH", str(tmp_path / "perfil.json"))
    cases = [
        (grouping.STATE_PATH, b'{"window_days": 7}', lambda: grouping.read_state(),
         lambda: grouping.write_state({"window_days": 3}), lambda: vistas.proceso_orden()),
        (phone.STATE_PATH, b'{"enabled": true}', lambda: phone.load(),
         lambda: phone.save({"enabled": False}), lambda: phone.shown()),
        (gmail_alerts.STATE_PATH, b'{"connected": true}', lambda: gmail_alerts.load_state(),
         lambda: gmail_alerts.save_state({"connected": False}), lambda: gmail_alerts.shown_state()),
        (str(perfil_publico.path()), b'{"draft": {"text": "algo"}}', lambda: perfil_publico.load(),
         lambda: perfil_publico.save(perfil_publico._empty()), lambda: perfil_publico.shown()),
    ]
    for name, original, read, write, shown in cases:
        path = tmp_path / os.path.basename(name)
        path.write_bytes(original)
        with unreadable(path):
            with pytest.raises(state_file.Unreadable):
                read()
            with pytest.raises(state_file.Unreadable):
                write()
            result = shown()
            assert result in ({}, "urgencia") or (result.get("draft") is None and result.get("approved") is None), (name, result)
        assert path.read_bytes() == original, name


def _called_name(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def manual_replacers(folder=TOOLING):
    """Modules that call os.replace/os.rename or a hand write helper themselves."""
    found = set()
    for filename in sorted(os.listdir(folder)):
        if not filename.endswith(".py") or filename == "state_file.py":
            continue
        with open(os.path.join(folder, filename), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _called_name(node.func)
            if name in {"os.replace", "os.rename"} or name.endswith((".write_private", "._write_atomic")):
                found.add(filename[:-3])
                break
    return found


def test_no_other_tooling_module_replaces_a_state_file_by_hand(tmp_path):
    found = manual_replacers()
    assert found == MANUAL_REPLACERS, (
        f"new: {sorted(found - MANUAL_REPLACERS)}; fixed, remove from the shrink-only list: "
        f"{sorted(MANUAL_REPLACERS - found)}")
    assert not (MIGRATED & found), sorted(MIGRATED & found)
    imported = set()
    for module in MIGRATED:
        with open(os.path.join(TOOLING, module + ".py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[-1] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.update(alias.name for alias in node.names)
        assert "state_file" in names, module
        imported.add(module)
    assert imported == MIGRATED
    (tmp_path / "planted.py").write_text("import os\ndef f(a, b):\n    os.replace(a, b)\n", encoding="utf-8")
    assert manual_replacers(str(tmp_path)) == {"planted"}
