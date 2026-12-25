"""Private state files: a failed read is refused, never overwritten."""
import ast
import contextlib
import datetime as dt
import json
import os
import threading

import pytest

try:
    import daily_notice
    import gmail_alerts
    import grouping
    import mail_replies
    import memoria
    import perfil_publico
    import phone
    import second_reader
    import state_file
    import vistas
    import voz
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import (daily_notice, gmail_alerts, grouping, mail_replies, memoria, perfil_publico, phone, second_reader,
                         state_file, vistas, voz)

from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_daily_notice import seeded  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLING = os.path.join(ROOT, "tooling")

# The only places (module.Class.function, or a bare module for its top level) that still reach
# os.replace/os.rename themselves, by a call or by a name bound to them, each with why state_file.write cannot do
# its job. Only shrinks; every other private write goes through state_file.write/write_bytes.
HAND_REPLACES = {
    "app.App._mint_entry": "the launcher reads and deletes the entry file the moment it appears, so the read-back "
                           "after the rename would race it",
    "datos_zip": "`_rename = os.rename`: the import's swap moves each whole folder through that one name, which "
                 "tests replace to break the swap midway",
    "datos_zip.export": "the .zip is streamed file by file into its temporary copy, never held as one write",
    "datos_zip._undo": "it moves whole folders back to undo an import",
    "paquete.sync_extension": "it swaps the extension's whole folder so Chrome never reads a half-copied one",
    "pipeline_db.backup_daily": "sqlite's backup API writes the day's copy itself before it is renamed into place",
    "pipeline_db.commit_back": "the SQLite database is streamed from its work copy and fsynced before the rename",
    "recordings.receive": "an interview recording of up to 256 MB is streamed and hash-checked, never held in memory",
}

MIGRATED = {"app_core", "applications", "bank", "daily_notice", "daily_schedule", "datos_zip", "discover", "documents",
            "gmail_alerts", "grouping", "linkedin_alerts", "mail_replies", "memoria", "perfil_publico", "phone",
            "pipeline_db", "profile_edit", "report", "search_log", "second_reader", "sources_ui", "survey",
            "survey_ai", "targets_edit"}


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
         lambda: grouping.write_state({"window_days": 3}), lambda: vistas.historial_agrupar()),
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
            assert result in ({}, "vacante") or (result.get("draft") is None and result.get("approved") is None), (name, result)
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


REJECTION = ("From: talent@exampleco.com\r\nSubject: Your application\r\nDate: Tue, 24 Nov 2026 09:00:00 -0600\r\n"
             "Content-Type: text/plain; charset=utf-8\r\n\r\n"
             "Thank you for applying. Unfortunately we are not moving forward.").encode()


def test_mail_event_writers_never_save_over_an_unreadable_events_file(tmp_path):
    """Intent: the approved part «Todas las escrituras privadas por un solo camino». Before it, a new company mail, a
    settled mail or an offer's reply-by date read an unreadable events file as empty and saved itself alone over it."""
    path = tmp_path / "mail_events.json"
    key = "https://example.com/jobs/1"
    original = json.dumps([{"id": "m1", "company": "Example Co", "kind": "reply", "at": "2026-11-20", "key": key}]).encode()
    path.write_bytes(original)
    writers = [
        lambda: mail_replies.process("r1", "Talent Team <talent@exampleco.com>", lambda: REJECTION,
                                     companies={"exampleco": "Example Co"}, events_path=str(path), today="2026-12-20"),
        lambda: mail_replies.settle("m1", "answered", today="2026-12-20", path=str(path)),
        lambda: mail_replies.set_offer_deadline(key, "Example Co", "2026-12-30", "2026-12-20", path=str(path)),
    ]
    with unreadable(path):
        for write in writers:
            with pytest.raises(state_file.Unreadable):
                write()
        assert mail_replies.load_events(str(path)) == []
    assert path.read_bytes() == original
    path.write_text("{roto", encoding="utf-8")
    writers[0]()
    assert (tmp_path / f"mail_events.json.corrupt-{dt.date.today().isoformat()}").read_text(encoding="utf-8") == "{roto"
    assert [e["id"] for e in mail_replies.load_events(str(path))] == ["r1"]


def test_the_daily_notice_never_replaces_an_unreadable_state_and_sets_a_corrupt_one_aside(seeded, tmp_path, monkeypatch,
                                                                                          capsys):
    """Intent: the same approved part. Before it, `daily_notice.py send` read an unreadable state as «not sent yet»,
    so it could notify twice, and replaced the file; now daily.sh gets one sentence and the file stays."""
    path = tmp_path / "daily_notice.json"
    original = b'{"last_sent": "2026-11-30", "last_text": "Va bien", "last_at": "2026-11-30T07:00:00-06:00"}'
    path.write_bytes(original)
    shown = []
    monkeypatch.setattr(daily_notice, "STATE_PATH", str(path))
    monkeypatch.setattr(daily_notice, "_notify", lambda text, runner=None: shown.append(text) or True)
    with unreadable(path):
        assert daily_notice.main(["send", "--force"]) == 1
    assert capsys.readouterr().out == "aviso: No pude leer daily_notice.json; no lo sobrescribí.\n"
    assert path.read_bytes() == original and shown == []
    path.write_text("{roto", encoding="utf-8")
    assert daily_notice.main(["send", "--force"]) == 0
    assert (tmp_path / f"daily_notice.json.corrupt-{dt.date.today().isoformat()}").read_text(encoding="utf-8") == "{roto"
    assert json.loads(path.read_text(encoding="utf-8"))["last_text"] == shown[0]
    assert oct(path.stat().st_mode & 0o777) == "0o600"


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
        lambda: second_reader.set_confirmed_account("otra-cuenta"),
        lambda: voz.activate("anthropic", "claude-haiku-5-5", "2026-12-15"),
    ]
    for write in writers:
        with failing_next_read(monkeypatch, estado):
            with pytest.raises(state_file.Unreadable):
                write()
        assert estado.read_bytes() == bytes_before
    assert second_reader.selection("calificacion")["model"] == "claude-opus-5-5"
    assert second_reader.cv_config()["instructions"] == "instrucciones viejas"
    assert second_reader._shown_state()["copiloto"] == original["copiloto"]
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
            assert "<details class=srow id=gmail" in page


def _called_name(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def hand_replaces(folder=TOOLING):
    """`module.Class.function` (or `module` for top-level code) of every place that names os.replace/os.rename:
    a call, or an alias such as `_rename = os.rename` that a later call goes through."""
    found = set()

    def walk(node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                walk(child, scope + [child.name])
                continue
            if isinstance(child, ast.Attribute) and _called_name(child) in {"os.replace", "os.rename"}:
                found.add(".".join(scope))
            walk(child, scope)

    for filename in sorted(os.listdir(folder)):
        if not filename.endswith(".py") or filename == "state_file.py":
            continue
        with open(os.path.join(folder, filename), encoding="utf-8") as f:
            walk(ast.parse(f.read()), [filename[:-3]])
    return found


def test_no_tooling_module_replaces_a_file_by_hand_outside_its_named_exceptions(tmp_path):
    """Intent: the approved part «Todas las escrituras privadas por un solo camino»: the old list of modules that
    replace files by hand ends empty, and each place that still must is named with its reason."""
    found = hand_replaces()
    assert found == set(HAND_REPLACES), (
        f"new: {sorted(found - set(HAND_REPLACES))}; fixed, remove from the shrink-only list: "
        f"{sorted(set(HAND_REPLACES) - found)}")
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
    (tmp_path / "planted.py").write_text(
        "import os\ndef f(a, b):\n    os.replace(a, b)\nclass K:\n    def m(self, a, b):\n        os.rename(a, b)\n"
        "os.replace('x', 'y')\ndef g(a, b):\n    move = os.rename\n    move(a, b)\n", encoding="utf-8")
    assert hand_replaces(str(tmp_path)) == {"planted.f", "planted.K.m", "planted", "planted.g"}
