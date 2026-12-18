"""Private state files: a failed read is refused, never overwritten."""
import ast
import contextlib
import datetime as dt
import json
import os
import threading

import pytest

try:
    import agente
    import gmail_alerts
    import grouping
    import memoria
    import perfil_publico
    import phone
    import second_reader
    import state_file
    import vistas
    import voz
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import agente, gmail_alerts, grouping, memoria, perfil_publico, phone, second_reader, state_file, vistas, voz

from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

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


@contextlib.contextmanager
def failing_next_read(monkeypatch, target):
    """Make the next read of `target` raise a transient OSError, then let later reads succeed."""
    original, left = state_file.Path.read_text, {"n": 1}
    wanted = os.path.abspath(str(target))

    def read_text(self, *args, **kwargs):
        if os.path.abspath(str(self)) == wanted and left["n"]:
            left["n"] -= 1
            raise OSError(24, "Too many open files")
        return original(self, *args, **kwargs)
    monkeypatch.setattr(state_file.Path, "read_text", read_text)
    try:
        yield
    finally:
        monkeypatch.setattr(state_file.Path, "read_text", original)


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
    assert second_reader.enabled() is False
    assert second_reader.selection("calificacion") == {"provider": "anthropic", "model": "claude-opus-5-5"}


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
    corrupt = b'{"limit_usd": '
    cupo.write_bytes(corrupt)
    api_calls.clear()
    caller = second_reader.Caller(keychain=Exploding(), api=lambda *a, **k: api_calls.append(1),
                                  lock=threading.RLock())
    assert second_reader._reserve_call("hola", system="s", schema={}) == (None, "unreadable")
    assert caller.ask("hola", set(), system="s", schema={}, validate=lambda a, b: True, via="evaluador") is None
    assert caller.budget_reason == "unreadable"
    assert cupo.read_bytes() == corrupt
    assert not (tmp_path / f"cupo.json.corrupt-{dt.date.today().isoformat()}").exists()
    assert api_calls == []


def test_a_corrupt_file_is_set_aside_with_its_date_and_a_fresh_one_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(second_reader, "DIR", tmp_path)
    estado = tmp_path / "estado.json"
    estado.write_text("{roto", encoding="utf-8")
    with pytest.raises(state_file.Unreadable):
        state_file.read(estado, {})
    assert estado.read_text(encoding="utf-8") == "{roto"
    state_file.update(estado, {"laboratory": True})
    aside = tmp_path / f"estado.json.corrupt-{dt.date.today().isoformat()}"
    assert aside.read_text(encoding="utf-8") == "{roto"
    assert json.loads(estado.read_text(encoding="utf-8")) == {"laboratory": True}
    assert second_reader.laboratory() is True


def test_a_failed_memory_read_never_replaces_the_persons_words(tmp_path, monkeypatch, running):
    path = tmp_path / "perfil.json"
    monkeypatch.setattr(memoria, "PATH", str(path))
    mid = memoria.add_message("do", memoria.steps("do")[0], "palabras", "2026-12-15")
    memoria.confirm(memoria.load(), "do", mid)
    original = path.read_bytes()
    with unreadable(path):
        with pytest.raises(state_file.Unreadable):
            memoria.load()
        with pytest.raises(state_file.Unreadable):
            memoria.add_message("do", memoria.steps("do")[0], "otra cosa", "2026-12-15")
        assert memoria.shown()["topics"]["do"]["messages"] == []
    assert path.read_bytes() == original
    b = running.browser
    csrf = b.csrf("/perfil")
    with unreadable(path):
        status, _, _ = b.post("/perfil/encuesta", {"csrf": csrf, "accion": "responder", "tema": "do",
                                                  "paso": memoria.steps("do")[0], "texto": "otra cosa"})
        assert status == 303
    page = b.get("/perfil/encuesta")[2]
    assert "No pude leer perfil.json; no lo sobrescribí." in page
    assert path.read_bytes() == original
    recovered = memoria.load()
    assert recovered["topics"]["do"]["notes"][0]["quote"] == "palabras"
    assert all(m["text"] != "otra cosa" for m in recovered["topics"]["do"]["messages"])


def test_a_read_only_memory_action_keeps_a_corrupt_file_in_place(running, tmp_path, monkeypatch):
    path = tmp_path / "perfil.json"
    monkeypatch.setattr(memoria, "PATH", str(path))
    mid = memoria.add_message("do", memoria.steps("do")[0], "palabras", "2026-12-15")
    memoria.confirm(memoria.load(), "do", mid)
    path.write_text("{roto", encoding="utf-8")
    original = path.read_bytes()
    b = running.browser
    status, _, _ = b.post("/perfil/encuesta", {"csrf": b.csrf("/perfil"), "accion": "pasar"})
    assert status == 303
    page = b.get("/perfil/encuesta")[2]
    assert '<p class="flash err">No pude leer perfil.json; no lo sobrescribí.</p>' in page
    assert '<p class="flash err">Todavía no anoté nada.</p>' not in page
    assert path.read_bytes() == original
    assert not list(tmp_path.glob("perfil.json.corrupt-*"))


def test_grouping_phone_and_gmail_never_overwrite_an_unreadable_state(tmp_path, monkeypatch):
    monkeypatch.setattr(grouping, "STATE_PATH", str(tmp_path / "misma_empresa.json"))
    monkeypatch.setattr(phone, "STATE_PATH", str(tmp_path / "phone.json"))
    monkeypatch.setattr(gmail_alerts, "STATE_PATH", str(tmp_path / "gmail_state.json"))
    monkeypatch.setattr(memoria, "PATH", str(tmp_path / "perfil.json"))
    cases = [
        (grouping.STATE_PATH, b'{"window_days": 7}', lambda: grouping.read_state(),
         lambda: grouping.write_state({"window_days": 3}), lambda: vistas.proceso_orden()),
        (phone.STATE_PATH, b'{"enabled": true}', lambda: phone.load(),
         lambda: phone.enable("mac-ejemplo.colas-alfa.ts.net"), lambda: phone.shown()),
        (gmail_alerts.STATE_PATH, b'{"connected": true}', lambda: gmail_alerts.load_state(),
         lambda: gmail_alerts.mark_reconnect("revoked"), lambda: gmail_alerts.shown_state()),
        (str(perfil_publico.path()), b'{"draft": {"text": "algo"}}', lambda: perfil_publico.load(),
         lambda: perfil_publico.load_for_write(), lambda: perfil_publico.shown()),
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


def test_a_corrupt_store_is_set_aside_by_its_writer(tmp_path, monkeypatch):
    day = dt.date.today().isoformat()
    mem_path = tmp_path / "perfil.json"
    phone_path = tmp_path / "phone.json"
    gmail_path = tmp_path / "gmail_state.json"
    grouping_path = tmp_path / "misma_empresa.json"
    monkeypatch.setattr(memoria, "PATH", str(mem_path))
    monkeypatch.setattr(phone, "STATE_PATH", str(phone_path))
    monkeypatch.setattr(gmail_alerts, "STATE_PATH", str(gmail_path))
    monkeypatch.setattr(grouping, "STATE_PATH", str(grouping_path))
    pub_path = tmp_path / "perfil_publico.json"
    mem_path.write_text("{roto", encoding="utf-8")
    memoria.add_message("do", memoria.steps("do")[0], "palabras", "2026-12-15")
    assert (tmp_path / f"perfil.json.corrupt-{day}").read_text(encoding="utf-8") == "{roto"
    assert json.loads(mem_path.read_text(encoding="utf-8"))["topics"]["do"]["messages"][0]["text"] == "palabras"
    phone_path.write_text("{roto", encoding="utf-8")
    phone.enable("mac-ejemplo.colas-alfa.ts.net")
    assert (tmp_path / f"phone.json.corrupt-{day}").read_text(encoding="utf-8") == "{roto"
    assert json.loads(phone_path.read_text(encoding="utf-8"))["enabled"] is True
    gmail_path.write_text("{roto", encoding="utf-8")
    gmail_alerts.mark_reconnect("revoked", str(gmail_path))
    assert (tmp_path / f"gmail_state.json.corrupt-{day}").read_text(encoding="utf-8") == "{roto"
    assert json.loads(gmail_path.read_text(encoding="utf-8"))["needs_reconnect"] is True
    pub_path.write_text("{roto", encoding="utf-8")
    state = perfil_publico.load_for_write()
    assert state == perfil_publico._empty()
    assert (tmp_path / f"perfil_publico.json.corrupt-{day}").read_text(encoding="utf-8") == "{roto"
    perfil_publico.build(state, memoria._empty(), "", {}, {}, via="notas", today="2026-12-15")
    assert json.loads(pub_path.read_text(encoding="utf-8"))["draft"]["via"] == "notas"
    grouping_path.write_text("{roto", encoding="utf-8")
    grouping.write_state({"window_days": 3})
    assert (tmp_path / f"misma_empresa.json.corrupt-{day}").read_text(encoding="utf-8") == "{roto"
    assert json.loads(grouping_path.read_text(encoding="utf-8"))["window_days"] == 3


def test_a_writer_that_failed_its_first_read_keeps_the_rest_of_the_state(tmp_path, monkeypatch):
    monkeypatch.setattr(second_reader, "DIR", tmp_path)
    estado = tmp_path / "estado.json"
    original = {
        "modelos": {"calificacion": {"provider": "anthropic", "model": "claude-opus-5-5"}},
        "cv": {"pages": 2, "instructions": "instrucciones viejas", "previous": "anteriores"},
        "copiloto": {"on": True, "extra_off": True, "keys": {"deepseek": True}},
        "copiloto_plan": {"day": "2026-12-14", "n": 3},
        "voz_activaciones": {"anthropic/claude-haiku-5-5": "2026-12-14"},
    }
    estado.write_text(json.dumps(original), encoding="utf-8")
    bytes_before = estado.read_bytes()
    writers = [
        lambda: second_reader.set_selection("borradores", "deepseek", "deepseek-flash"),
        lambda: second_reader.set_cv_config(1, "nuevas instrucciones", "Hunter"),
        lambda: agente._write(on=True),
        lambda: agente.set_key_consent("deepseek", False),
        lambda: agente.count_question("2026-12-15"),
        lambda: voz.activate("anthropic", "claude-haiku-5-5", "2026-12-15"),
    ]
    for write in writers:
        with failing_next_read(monkeypatch, estado):
            with pytest.raises(state_file.Unreadable):
                write()
        assert estado.read_bytes() == bytes_before
    assert second_reader.selection("calificacion")["model"] == "claude-opus-5-5"
    assert second_reader.cv_config()["instructions"] == "instrucciones viejas"
    assert agente.key_consent("deepseek") is True
    assert voz.activated("anthropic", "claude-haiku-5-5") is True


def test_display_pages_show_empty_when_a_state_file_is_unreadable(running, tmp_path, monkeypatch):
    b = running.browser
    gmail_path, phone_path = tmp_path / "gmail_state.json", tmp_path / "phone.json"
    running.app.gmail_state = str(gmail_path)
    running.app.phone_state = str(phone_path)
    monkeypatch.setattr(grouping, "STATE_PATH", str(tmp_path / "misma_empresa.json"))
    for path in (gmail_path, phone_path, tmp_path / "misma_empresa.json"):
        path.write_text("{roto", encoding="utf-8")
    for route in ("/ajustes", "/ajustes/telefono", "/fuentes", "/"):
        status, _, page = b.get(route)
        assert status == 200, (route, status)
        if route == "/":
            assert "Gmail sin conectar" in page
        if route == "/fuentes":
            assert "Gmail: alertas y respuestas" in page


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
