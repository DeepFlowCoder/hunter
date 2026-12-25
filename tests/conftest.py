import atexit
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Every private path and tempfile must point at a scratch folder before any tooling
# module is imported: modules fix their defaults at import time.
from tests import private_env

SESSION_TMP = tempfile.mkdtemp(prefix="hunter-pytest-")
atexit.register(shutil.rmtree, SESSION_TMP, True)
private_env.point_private_paths(SESSION_TMP)

from tests.chrome_pipe import NO_CHROME_REASON  # noqa: E402

# Shared fixtures live in these modules, registered here once: a test file never imports a fixture from another
# test file. They import tooling, so they load only after the private paths above point at the scratch folder.
pytest_plugins = [
    "tests.support_agente_tarjeta",
    "tests.support_discover",
    "tests.support_gmail_alerts",
    "tests.support_mail_process",
    "tests.support_app",
    "tests.support_app_routes",
    "tests.support_case_decide_browser",
    "tests.support_caso_auto",
    "tests.support_cv_format",
    "tests.support_daily_notice",
    "tests.support_deck_browser",
    "tests.support_document_pdfs",
    "tests.support_documents",
    "tests.support_drafting",
    "tests.support_formulario_ui",
    "tests.support_interaction",
    "tests.support_launcher",
    "tests.support_ofertas",
    "tests.support_por_enviar",
    "tests.support_ventana",
]


TOOLING = os.path.join(ROOT, "tooling")

# The pull-request gate's budget for the pytest step, in seconds; AGENTS.md states the same number.
PR_BUDGET_SECONDS = 300
# Tests skipped on the Linux CI runner. Shrink-only: a run that skips more fails; lower it when fewer are skipped.
LINUX_SKIP_BASELINE = 113
MACOS_SKIP_BASELINE = 1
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
    try:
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
    finally:
        shutil.rmtree(SESSION_TMP, ignore_errors=True)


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
# Test stub for macOS `security`: a JSON file stands in for the Keychain. `-i` reads commands from stdin, one per line
# split like a shell, as the real tool does; each command is logged, and each process's own arguments apart.
import json, os, shlex, sys
store, log = os.environ["STUB_KEYCHAIN"], os.environ["STUB_KEYCHAIN_LOG"]
with open(log + ".argv", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
def run(args):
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
            return 44
        if "-w" in args:
            print(data[key])
    elif cmd == "add-generic-password":
        if key in data and "-U" not in args:
            return 45
        data[key] = opt("-w")
        json.dump(data, open(store, "w"))
    elif cmd == "delete-generic-password":
        if data.pop(key, None) is None:
            return 44
        json.dump(data, open(store, "w"))
    else:
        return 1
    return 0
if sys.argv[1:] == ["-i"]:
    status = 0
    for line in sys.stdin.read().splitlines():
        if line.strip():
            status = run(shlex.split(line))
    sys.exit(status)
sys.exit(run(sys.argv[1:]))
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

    def argv():
        """Each `security` process's own arguments, which the same user's `ps` could read; `calls` are its commands."""
        import json
        path = log.with_name(log.name + ".argv")
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []

    def forget():
        """Start the call log over once a fixture's own setup is done: saving a key reads it back once to check
        the save (gmail_alerts.Keychain.set), which is setup, not a read by the code a test watches."""
        log.unlink(missing_ok=True)

    return SimpleNamespace(bindir=bindir, calls=calls, items=items, shown=shown, argv=argv, forget=forget)


@pytest.fixture(autouse=True)
def no_real_claude_code(monkeypatch):
    """The person's real `claude` is never launched: it may read its own session from the Keychain and spends the plan.

    A test that needs a program writes a stand-in executable and points `executable` at it."""
    from tooling import claude_code
    monkeypatch.setattr(claude_code, "executable", lambda: None)
    for name in (*claude_code.BILLING_ENV, *claude_code.ALIAS_ENV):  # a developer's own shell must not decide a test
        monkeypatch.delenv(name, raising=False)
    claude_code.forget_status()
    yield
    claude_code.forget_status()


# Resolved once per session: resolving every folder again for each constant made the autouse scan below cost
# about 25 ms per test, a minute of the pull-request run.
_CHECKOUT_FOLDERS = private_env.protected_folders()
_SESSION_FOLDERS = private_env.protected_folders([SESSION_TMP])


def _private_replacement(text):
    """tmp_path target for a module constant that points at protected private data, or None."""
    if not os.path.isabs(text):
        return None
    real = os.path.realpath(text)
    for root, base in _CHECKOUT_FOLDERS:
        if real == base or real.startswith(base + os.sep):
            return Path(os.path.relpath(real, root))
    for session, base in _SESSION_FOLDERS:
        if real == base or real.startswith(base + os.sep):
            relative = Path(os.path.relpath(real, session))
            parts = relative.parts
            return Path(*parts[1:]) if parts and parts[0] == "data" else relative
    return None


@pytest.fixture(autouse=True)
def private_state_in_tmp(tmp_path, monkeypatch):
    """No test may read or write the repo's real data/: every loaded private-path constant goes to tmp.

    Tests run with the environment already pointed at SESSION_TMP; this keeps the default
    paths per test and also redirects any constant that resolves under the checkout's
    data/, Opportunities/ or recordings/ folders (or the main checkout's, from a worktree).
    """
    from tooling import applications, documents, filevault, pipeline_db, prefill, triage
    for mod_name, module in list(sys.modules.items()):
        if not (mod_name == "tooling" or mod_name.startswith("tooling.")):
            continue
        for attr, value in list(vars(module).items()):
            if attr.startswith("__") or not isinstance(value, (str, os.PathLike)):
                continue
            relative = _private_replacement(os.fspath(value))
            if relative is None:
                continue
            target = tmp_path / relative
            monkeypatch.setattr(module, attr, target if isinstance(value, Path) else str(target))
    # LinkedIn's connections export is written directly by tests; data/ itself stays absent so a test
    # can create it private with mkdir(mode=0o700) as search_log and profile tests do.
    (tmp_path / "linkedin").mkdir(exist_ok=True, mode=0o700)
    monkeypatch.setattr(pipeline_db, "WORK", str(tmp_path / "pipeline_work.db"))
    root = Path(ROOT)
    # Shipped files stay under the code root while the data root points at scratch.
    monkeypatch.setattr(applications, "COVER_TEMPLATE", root / "templates" / "cover-letter.md")
    monkeypatch.setattr(prefill, "EXTENSION_DIR", root / "extension")
    monkeypatch.setattr(triage, "EXAMPLE_PROFILE", str(root / "tooling" / "targeting_profile.yaml"))
    monkeypatch.setattr(triage, "EXAMPLE_PROFILES_DIR", str(root / "tooling" / "profiles"))
    monkeypatch.setattr(documents, "CHROMES", ())  # never launch the real Chrome by accident
    monkeypatch.setattr(documents, "VENTANA_ARCHIVO", None)
    monkeypatch.setattr(filevault, "PROGRAM", str(Path(SESSION_TMP) / "sin-fdesetup"))  # reads «unknown» on every host
    monkeypatch.setitem(filevault._state, "value", "")
    # BUSQUEDA_VENTANA points at a missing file under SESSION_TMP (private_env), so WebKit is never launched.
