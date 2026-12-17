import os
import sys
import time
from types import SimpleNamespace

import pytest

from tests.chrome_pipe import NO_CHROME_REASON

ROOT =os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


TOOLING = os.path.join(ROOT, "tooling")

# The pull-request gate's budget for the pytest step, in seconds; AGENTS.md states the same number.
PR_BUDGET_SECONDS = 300
# Tests skipped on the Linux CI runner. Shrink-only: a run that skips more fails; lower it when fewer are skipped.
LINUX_SKIP_BASELINE = 91
MACOS_SKIP_BASELINE = 52
_STARTED = time.monotonic()


def pytest_configure(config):
    config.addinivalue_line("markers", "browser: drives real Chrome; a pull-request run deselects these (-m 'not browser')")


def pytest_collection_modifyitems(items):
    """Every test that needs Chrome, or launches the real one, is a browser test."""
    for item in items:
        needs_chrome = any(m.kwargs.get("reason") == NO_CHROME_REASON for m in item.iter_markers("skipif"))
        if needs_chrome or "real_chrome" in item.fixturenames:
            item.add_marker(pytest.mark.browser)


def pytest_sessionfinish(session, exitstatus):
    """Fails the CI run that passes the pull-request budget or skips more tests than its runner's baseline."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    reporter = session.config.pluginmanager.getplugin("terminalreporter")
    problems = []
    elapsed = time.monotonic() - _STARTED
    if os.environ.get("GITHUB_EVENT_NAME") == "pull_request" and elapsed > PR_BUDGET_SECONDS:
        problems.append(f"the pull-request run took {elapsed:.0f} s, over its {PR_BUDGET_SECONDS} s budget")
    skipped = len(reporter.stats.get("skipped", []))
    if sys.platform.startswith("linux") and skipped > LINUX_SKIP_BASELINE:
        problems.append(f"{skipped} tests skipped on Linux, over the baseline of {LINUX_SKIP_BASELINE}")
    if sys.platform == "darwin" and skipped > MACOS_SKIP_BASELINE:
        problems.append(f"{skipped} tests skipped on macOS, over the baseline of {MACOS_SKIP_BASELINE}")
    if problems and session.exitstatus == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        for problem in problems:
            reporter.write_line(f"CI gate: {problem}", red=True)


def leaked_tooling(modules_before, path_before, modules_now, path_now):
    """What a test left behind that makes tooling load twice under two names.

    A tooling module sitting in sys.modules under its bare name (`triage`, not
    `tooling.triage`), or tooling/ itself on sys.path, makes the next test's
    `from tooling import x` see a second copy of the module, so monkeypatches
    land on the wrong one. Only what appeared during the test is reported, so
    the culprit is named instead of every test after it.
    """
    names = {f[:-3] for f in os.listdir(TOOLING) if f.endswith(".py")}
    bare = sorted(
        name for name, mod in modules_now.items()
        if name in names and name not in modules_before
        and os.path.dirname(os.path.abspath(getattr(mod, "__file__", None) or "")) == TOOLING
    )
    paths = [p for p in path_now if p not in path_before and os.path.abspath(p or ".") == TOOLING]
    return bare, paths


@pytest.fixture(autouse=True)
def no_bare_tooling_modules(request):
    modules_before, path_before = dict(sys.modules), list(sys.path)
    yield
    bare, paths = leaked_tooling(modules_before, path_before, sys.modules, sys.path)
    if bare or paths:
        pytest.fail(
            f"{request.node.nodeid} left tooling loaded without its package "
            f"(modules {bare}, sys.path {paths}); later tests would import a second copy. "
            "Import through `from tooling import x` and restore sys.path/sys.modules with monkeypatch.",
            pytrace=False,
        )


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    """Point pipeline_db at a throwaway SQLite DB and view files under tmp_path.

    pipeline_db resolves its DB/xlsx/js paths at import time, but every operation
    reads the module-level names at call time, so monkeypatching them here makes
    the whole suite deterministic and unable to touch real data.
    """
    from tooling import pipeline_db

    paths = SimpleNamespace(
        db=str(tmp_path / "pipeline.sqlite"),
        work=str(tmp_path / "pipeline_work.db"),
        xlsx=str(tmp_path / "pipeline.xlsx"),
        js=str(tmp_path / "pipeline_data.js"),
        fmap=str(tmp_path / "opp_folder_map.json"),
        sql=str(tmp_path / "pipeline.sql"),
        jh_tasks=str(tmp_path / "jh_tasks.json"),
    )
    monkeypatch.setattr(pipeline_db, "DB", paths.db)
    monkeypatch.setattr(pipeline_db, "WORK", paths.work)
    monkeypatch.setattr(pipeline_db, "BACKUP_DIR", str(tmp_path / "respaldos"))
    monkeypatch.setattr(pipeline_db, "XLSX", paths.xlsx)
    monkeypatch.setattr(pipeline_db, "JS", paths.js)
    monkeypatch.setattr(pipeline_db, "FMAP_PATH", paths.fmap)
    monkeypatch.setattr(pipeline_db, "SQL_DUMP", paths.sql)
    monkeypatch.setattr(pipeline_db, "JH_TASKS", paths.jh_tasks)
    paths.module = pipeline_db
    paths.tmp_path = tmp_path
    return paths


_STUB_SECURITY = r'''#!/usr/bin/env python3
# Test stub for macOS `security`: a JSON file stands in for the Keychain.
import json, os, sys
store, log = os.environ["STUB_KEYCHAIN"], os.environ["STUB_KEYCHAIN_LOG"]
args = sys.argv[1:]
with open(log, "a") as f:
    f.write(json.dumps(args) + "\n")
data = json.load(open(store)) if os.path.exists(store) else {}
def opt(flag):
    return args[args.index(flag) + 1] if flag in args and args.index(flag) + 1 < len(args) else None
key = f"{opt('-s')}|{opt('-a')}"
cmd = args[0] if args else ""
if cmd == "find-generic-password":
    if key not in data:
        print("security: The specified item could not be found in the keychain.", file=sys.stderr)
        sys.exit(44)
    if "-w" in args:
        print(data[key])
elif cmd == "add-generic-password":
    if key in data and "-U" not in args:
        sys.exit(45)
    data[key] = opt("-w")
    json.dump(data, open(store, "w"))
elif cmd == "delete-generic-password":
    if data.pop(key, None) is None:
        sys.exit(44)
    json.dump(data, open(store, "w"))
else:
    sys.exit(1)
'''

_STUB_OP = "#!/bin/sh\necho \"op stub: refused $*\" >&2\nexit 1\n"


@pytest.fixture(autouse=True)
def stub_credential_store(tmp_path, monkeypatch):
    """Every test runs with fake `security` and `op` first on PATH.

    Nothing under test may ever reach the real Keychain (a locked one opens a
    system dialog that blocks the machine), so the stubs are installed for the
    whole suite, not just the tests that mean to use them. Tests read the fake
    store and the call log from the returned namespace.
    """
    bindir = tmp_path / "stub-bin"
    bindir.mkdir()
    for name, body in (("security", _STUB_SECURITY), ("op", _STUB_OP)):
        p = bindir / name
        p.write_text(body)
        p.chmod(0o755)
    store, log = tmp_path / "stub-keychain.json", tmp_path / "stub-keychain.log"
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("STUB_KEYCHAIN", str(store))
    monkeypatch.setenv("STUB_KEYCHAIN_LOG", str(log))
    # «Mostrar la carpeta…» would open the real Finder: a recorder stands in for `open` in every test.
    shown_log = tmp_path / "mostrar.log"
    mostrar = bindir / "mostrar"
    mostrar.write_text(f"#!/bin/sh\necho \"$*\" >> '{shown_log}'\n")
    mostrar.chmod(0o755)
    monkeypatch.setenv("BUSQUEDA_MOSTRAR", str(mostrar))

    def shown():
        return shown_log.read_text().splitlines() if shown_log.exists() else []

    def calls():
        import json
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []

    def items():
        import json
        return json.loads(store.read_text()) if store.exists() else {}

    return SimpleNamespace(bindir=bindir, calls=calls, items=items, shown=shown)


@pytest.fixture(autouse=True)
def no_real_claude_code(monkeypatch):
    """The person's real `claude` is never launched: it may read its own session from the Keychain and spends the plan.

    A test that needs a program writes a stand-in executable and points `executable` at it."""
    from tooling import agente_ui, claude_code
    monkeypatch.setattr(claude_code, "executable", lambda: None)
    for name in (*claude_code.BILLING_ENV, *claude_code.ALIAS_ENV):  # a developer's own shell must not decide a test
        monkeypatch.delenv(name, raising=False)
    agente_ui.forget_status()
    yield
    agente_ui.forget_status()


@pytest.fixture(autouse=True)
def private_state_in_tmp(tmp_path, monkeypatch):
    """No test may write the repo's real data/: default state paths go to tmp."""
    from tooling import gmail_alerts
    from tooling import linkedin_connections
    from tooling import applications, documents, bank, retro_watch
    from tooling import daily_notice
    from tooling import board_discovery
    from tooling import mail_replies
    from tooling import phone
    from tooling import second_reader
    from tooling import prefill
    from tooling import grouping
    monkeypatch.setattr(grouping, "STATE_PATH", str(tmp_path / "default-misma-empresa.json"))
    monkeypatch.setattr(prefill, "DATA_PATH", tmp_path / "postular.yaml")
    monkeypatch.setattr(prefill, "STATE_DIR", tmp_path / "prellenado")
    monkeypatch.setattr(gmail_alerts, "STATE_PATH", str(tmp_path / "default-gmail-state.json"))
    monkeypatch.setattr(linkedin_connections, "CONNECTIONS_PATH", str(tmp_path / "Connections.csv"))
    monkeypatch.setattr(applications, "VARIANTS_DIR", tmp_path / "cv" / "variantes")
    monkeypatch.setattr(applications, "LEGACY_VARIANTS_DIR", tmp_path / "legacy-cv-variants")
    monkeypatch.setattr(documents, "CV_ROOT", tmp_path / "cv")
    monkeypatch.setattr(documents, "CHROMES", ())  # never launch the real Chrome by accident
    monkeypatch.setattr(documents, "VENTANA_ARCHIVO", None)
    monkeypatch.delenv("BUSQUEDA_VENTANA", raising=False)  # nor the window program's WebKit
    monkeypatch.setattr(bank, "ROOT", tmp_path / "banco")
    monkeypatch.setattr(retro_watch, "REC", str(tmp_path / "recordings"))
    monkeypatch.setattr(retro_watch, "EVAL", str(tmp_path / "evaluations"))
    monkeypatch.setattr(retro_watch, "ROOT", str(tmp_path))
    monkeypatch.setattr(phone, "STATE_PATH", str(tmp_path / "default-phone.json"))
    monkeypatch.setattr(second_reader, "DIR", tmp_path / "segundo_lector")
    monkeypatch.setattr(mail_replies, "EVENTS_PATH", str(tmp_path / "default-mail-events.json"))
    monkeypatch.setattr(daily_notice, "STATE_PATH", str(tmp_path / "default-notice.json"))
    monkeypatch.setattr(daily_notice, "EVENTS_PATH", str(tmp_path / "default-mail-events.json"))
    monkeypatch.setattr(board_discovery, "CACHE_PATH", str(tmp_path / "board_discovery.sqlite"))
