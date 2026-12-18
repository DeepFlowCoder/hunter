"""tooling/app.sh and tooling/instalar-icono.sh, run for real against temp dirs.

Nothing here touches the real Desktop, opens a real browser or dialog, or
reads real data: BUSQUEDA_ESCRITORIO / BUSQUEDA_ABRIR / BUSQUEDA_DIALOGO and
the data-path variables all point into tmp.
"""
import http.client
import os
import plistlib
import selectors
import shutil
import socket
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_SH = os.path.join(ROOT, "tooling", "app.sh")
INSTALL_SH = os.path.join(ROOT, "tooling", "instalar-icono.sh")
NEEDS_MAC = pytest.mark.skipif(not (shutil.which("lsof") and sys.platform == "darwin"), reason="macOS only")


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _entry_dir(shenv):
    """The per-install entry folder (uid and port)."""
    return shenv.tmp / "tmp" / f"busqueda-app-{os.getuid()}-{shenv.port}"


def _wait(cond, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


@pytest.fixture
def shenv(tmp_path):
    opened = tmp_path / "opened.txt"
    abrir = tmp_path / "abrir"
    abrir.write_text(f"#!/bin/sh\necho \"$1\" >> '{opened}'\n")
    abrir.chmod(0o755)
    dialog = tmp_path / "dialogo"
    dialog.write_text(f"#!/bin/sh\necho \"$1\" >> '{tmp_path / 'dialog.txt'}'\n")
    dialog.chmod(0o755)
    (tmp_path / "tmp").mkdir()
    env = dict(os.environ,
               BUSQUEDA_PUERTO=str(_free_port()), BUSQUEDA_ABRIR=str(abrir), BUSQUEDA_DIALOGO=str(dialog),
               BUSQUEDA_LOG=str(tmp_path / "app.log"), BUSQUEDA_ESCRITORIO=str(tmp_path / "Desktop"),
               TMPDIR=str(tmp_path / "tmp"), PYTHON=sys.executable,
               PIPELINE_DB=str(tmp_path / "pipeline.sqlite"), OPPORTUNITIES_DIR=str(tmp_path / "Opps"),
               DISCOVER_TARGETS=str(tmp_path / "targets.yaml"), REPORTS_DIR=str(tmp_path / "reports"),
               GMAIL_STATE=str(tmp_path / "gmail.json"), PROFILES_DIR=str(tmp_path / "profiles"),
               LINKEDIN_INBOX=str(tmp_path / "inbox"))
    env.pop("BUSQUEDA_VENTANA", None)  # a terminal started this server; tests set it to simulate the launcher
    (tmp_path / "Desktop").mkdir()

    def sh(*args, timeout=20):
        return subprocess.run(["bash", *args], env=env, capture_output=True, text=True, timeout=timeout)

    def urls():
        return opened.read_text().split() if opened.exists() else []

    yield type("E", (), {"env": env, "sh": staticmethod(sh), "urls": staticmethod(urls),
                         "port": int(env["BUSQUEDA_PUERTO"]), "tmp": tmp_path})
    sh(APP_SH, "cerrar")


@NEEDS_MAC
def test_app_sh_opens_reenters_and_closes(shenv):
    proc = subprocess.Popen(["bash", APP_SH, "abrir"], env=shenv.env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        assert _wait(lambda: len(shenv.urls()) == 1), proc.stdout.read() if proc.poll() is not None else ""
        url = shenv.urls()[0]
        assert url.startswith(f"http://127.0.0.1:{shenv.port}/entrar?t=")
        entry = _entry_dir(shenv)
        assert oct(entry.stat().st_mode & 0o777) == "0o700"
        assert not (entry / "entrada").exists()  # read, then deleted
        assert shenv.sh(APP_SH, "estado").stdout.startswith(f"ENCENDIDA: puerto {shenv.port}")

        c = http.client.HTTPConnection("127.0.0.1", shenv.port, timeout=5)
        c.request("GET", url.split(str(shenv.port), 1)[1])
        assert c.getresponse().status == 303

        again = shenv.sh(APP_SH, "abrir")
        assert "ya estaba encendida" in again.stdout and len(shenv.urls()) == 2
        assert shenv.urls()[1] != url

        closed = shenv.sh(APP_SH, "cerrar")
        assert closed.returncode == 0 and "APAGADA" in closed.stdout
        proc.wait(10)
        assert shenv.sh(APP_SH, "estado").stdout.startswith("apagada")
    finally:
        if proc.poll() is None:
            proc.kill()


@NEEDS_MAC
def test_app_sh_hands_the_form_window_its_credential_and_a_browser_never_gets_it(shenv):
    """Intent: the form window's credential (formulario_ui) rides on the entry link only for the Hunter window, which
    exports BUSQUEDA_VENTANA; the link a terminal or a browser gets carries no `&v=`, and no file keeps it."""
    import json
    env = dict(shenv.env, BUSQUEDA_VENTANA="/bin/echo")
    proc = subprocess.Popen(["bash", APP_SH, "abrir"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        assert _wait(lambda: len(shenv.urls()) == 1), proc.stdout.read() if proc.poll() is not None else ""
        first = shenv.urls()[0]
        assert "&v=" in first and not (_entry_dir(shenv) / "entrada-ventana").exists()
        cred = first.split("&v=")[1]
        c = http.client.HTTPConnection("127.0.0.1", shenv.port, timeout=5)
        ask = lambda token: (c.request("POST", "/llenar/ventana/abrir", json.dumps({"key": "absent"}),  # noqa: E731
                                       {"Content-Type": "application/json", "X-Ventana-Clave": token}), c.getresponse())[1]
        answer = ask(cred)
        answer.read()
        assert answer.status == 404  # past the credential: there is just no such role
        answer = ask("not-the-credential")
        answer.read()
        assert answer.status == 401
        subprocess.run(["bash", APP_SH, "abrir"], env=shenv.env, capture_output=True, text=True, timeout=20)  # a terminal enters again
        assert len(shenv.urls()) == 2 and "&v=" not in shenv.urls()[1]
        assert not (_entry_dir(shenv) / "entrada-ventana").exists()
    finally:
        shenv.sh(APP_SH, "cerrar")
        if proc.poll() is None:
            proc.kill()


@NEEDS_MAC
def test_app_sh_refuses_a_port_held_by_another_process(shenv):
    s = socket.socket()
    s.bind(("127.0.0.1", shenv.port))
    s.listen()
    try:
        out = shenv.sh(APP_SH, "abrir")
        assert out.returncode == 1 and "OTRO proceso" in out.stdout
        assert shenv.sh(APP_SH, "estado").stdout.startswith("OCUPADO POR OTRO")
        assert shenv.sh(APP_SH, "cerrar").returncode == 1  # never kills a stranger
    finally:
        s.close()


def _start(shenv, shell=("bash",)):
    """Run `app.sh abrir` until the browser opens; -> (Popen, listener PID). Caller closes."""
    proc = subprocess.Popen([*shell, APP_SH, "abrir"], env=shenv.env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    assert _wait(lambda: len(shenv.urls()) == 1), proc.stdout.read() if proc.poll() is not None else ""
    pid = subprocess.run(["lsof", "-nP", "-tiTCP:%d" % shenv.port, "-sTCP:LISTEN"],
                         capture_output=True, text=True).stdout.split()[0]
    return proc, pid


def _stop(shenv, proc):
    assert shenv.sh(APP_SH, "cerrar").returncode == 0
    proc.wait(10)
    return proc.stdout.read()


@NEEDS_MAC
@pytest.mark.parametrize("machine", ["apple-silicon", "intel", "intel-only-python"])
def test_app_sh_starts_python_natively_on_apple_silicon_only(shenv, machine):
    """Stubbed sysctl/arch: arch -arm64 only on Apple Silicon and only if that python starts so."""
    stubs, log = shenv.tmp / "stubs", shenv.tmp / "arch.log"
    stubs.mkdir()
    (stubs / "sysctl").write_text("#!/bin/sh\n" + ("echo 1\n" if machine != "intel" else "exit 1\n"))
    (stubs / "arch").write_text(f"#!/bin/sh\necho \"$*\" >> '{log}'\n"
                                + ("exit 1\n" if machine == "intel-only-python" else "shift\nexec \"$@\"\n"))
    for stub in ("sysctl", "arch"):
        (stubs / stub).chmod(0o755)
    shenv.env["PATH"] = f"{stubs}{os.pathsep}{shenv.env['PATH']}"
    proc, pid = _start(shenv)
    try:
        command = subprocess.run(["ps", "-o", "command=", "-p", pid], capture_output=True, text=True).stdout
        assert "tooling/app.py --app" in command  # arch execs in place: same PID, recognized as ours
        assert shenv.sh(APP_SH, "estado").stdout.startswith("ENCENDIDA")
    finally:
        out = _stop(shenv, proc)
    calls = log.read_text().splitlines() if log.exists() else []
    launched = [c for c in calls if "tooling/app.py --app" in c]
    if machine == "apple-silicon":
        assert launched == [f"-arm64 {sys.executable} tooling/app.py --app --puerto {shenv.port} "
                            f"--entrada {_entry_dir(shenv)}/entrada"]
        assert "Python nativo arm64" in out
    else:
        assert launched == [] and "nativo" not in out
        assert calls == ([] if machine == "intel" else [f"-arm64 {sys.executable} -c import yaml"])


def _translated(pid):
    """A Rosetta-translated process maps Rosetta's runtime and AOT files under .../oah/."""
    maps = subprocess.run(["lsof", "-p", str(pid)], capture_output=True, text=True).stdout
    return "/oah/" in maps


APPLE_SILICON_UNIVERSAL = pytest.mark.skipif(
    not (sys.platform == "darwin" and shutil.which("arch")
         and subprocess.run(["sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True).stdout.strip() == "1"
         and subprocess.run(["arch", "-x86_64", sys.executable, "-c", "pass"], capture_output=True).returncode == 0),
    reason="needs Apple Silicon with Rosetta and a universal python")


@NEEDS_MAC
@APPLE_SILICON_UNIVERSAL
def test_app_sh_under_rosetta_still_runs_the_app_natively(shenv):
    """The icon's case for real: app.sh itself emulated, the app's python native."""
    probe = subprocess.Popen(["arch", "-x86_64", sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert _wait(lambda: _translated(probe.pid), 10)  # the detector sees an emulated python
    finally:
        probe.kill()
        probe.wait()
    # /bin/bash is universal (as /bin/sh, which the icon uses); a Homebrew bash may be arm64-only.
    proc, pid = _start(shenv, shell=("arch", "-x86_64", "/bin/bash"))
    try:
        assert not _translated(pid)
    finally:
        _stop(shenv, proc)


INSTALL_TOOLS = pytest.mark.skipif(not (shutil.which("sips") and shutil.which("iconutil") and shutil.which("swiftc")),
                                   reason="needs macOS sips/iconutil and swiftc")
MACH_O = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")  # arm64/x86_64 or universal


def start_servidor(env, servidor):
    """Run `servidor` as the window does: its stdout carries the one-time entry link.

    BUSQUEDA_ABRIR is dropped so the real default (echo) hands the link to stdout.
    """
    env = {k: v for k, v in env.items() if k != "BUSQUEDA_ABRIR"}
    proc = subprocess.Popen([str(servidor)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return proc, env


def read_entry_link(proc, timeout=30):
    """First stdout line that is the entry link, plus the lines before it. Gives up at the deadline."""
    seen, pending, end = [], b"", time.time() + timeout
    fd = proc.stdout.fileno()
    while time.time() < end:
        # select() refuses any fd at or above FD_SETSIZE (1024); a selector waits on any fd number.
        with selectors.DefaultSelector() as selector:
            selector.register(fd, selectors.EVENT_READ)
            if not selector.select(min(0.5, max(0.0, end - time.time()))):
                continue
        chunk = os.read(fd, 4096)
        if not chunk:
            break
        pending += chunk
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            seen.append(line.decode().strip())
            if seen[-1].startswith("http://127.0.0.1:") and "/entrar?t=" in seen[-1]:
                return seen[-1], seen
    return None, seen


@NEEDS_MAC
@INSTALL_TOOLS
def test_install_builds_a_window_bundle_whose_server_hands_the_entry_link_to_the_window(shenv):
    out = shenv.sh(INSTALL_SH, timeout=180)
    assert out.returncode == 0, out.stderr
    app = shenv.tmp / "Desktop" / "Hunter.app"
    plist = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert plist["CFBundleIdentifier"] == "local.job-search-as-a-process.busqueda"
    assert plist["CFBundleExecutable"] == "busqueda"
    from tooling.version import VERSION
    assert plist["CFBundleShortVersionString"] == VERSION  # one source for the version, in both packagers
    assert plist["LSMinimumSystemVersion"] == "12.0" and plist["CFBundleDevelopmentLocalizations"] == ["es"]
    assert (app / "Contents" / "Resources" / "es.lproj" / "InfoPlist.strings").is_file()
    assert (app / "Contents" / "Resources" / "busqueda.icns").stat().st_size > 1000
    window = app / "Contents" / "MacOS" / "busqueda"
    assert os.access(window, os.X_OK) and window.read_bytes()[:4] in MACH_O  # the window, not a script
    servidor = app / "Contents" / "MacOS" / "servidor"
    assert os.access(servidor, os.X_OK)
    # The installer bakes the repo path and this terminal's python with shell escaping
    # (`RAIZ=/a\ b`, `$'...'` for accents), so compare what the script's own /bin/sh reads,
    # not the escaped text: a project folder with spaces is legitimate.
    baked = [line for line in servidor.read_text().splitlines() if line.startswith(("RAIZ=", "PYTHON="))]
    read = subprocess.run(["/bin/sh", "-c", "\n".join(baked) + '\nprintf "%s\\n%s" "$RAIZ" "$PYTHON"'],
                          capture_output=True, text=True)
    assert read.stdout == f"{ROOT}\n{sys.executable}", read.stderr

    proc, env = start_servidor(shenv.env, servidor)
    try:
        link, seen = read_entry_link(proc)
        assert link and link.startswith(f"http://127.0.0.1:{shenv.port}/entrar?t="), seen
        assert shenv.sh(APP_SH, "estado").stdout.startswith("ENCENDIDA")
        closed = shenv.sh(APP_SH, "cerrar")
        assert closed.returncode == 0 and "APAGADA" in closed.stdout
        proc.wait(15)
    finally:
        if proc.poll() is None:
            proc.kill()
        shenv.sh(APP_SH, "cerrar")

    assert shenv.sh(INSTALL_SH, timeout=180).returncode == 0  # reinstalling our own is fine
    out = shenv.sh(INSTALL_SH, "quitar")
    assert out.returncode == 0 and not app.exists()


@NEEDS_MAC
def test_install_excludes_the_bundle_from_icloud_sync_only_when_the_desktop_is_icloud(shenv):
    # iCloud offloading Hunter.app's contents leaves the Desktop icon blank.
    mark = "com.apple.fileprovider.ignore#P"
    app = shenv.tmp / "Desktop" / "Hunter.app"
    plain = shenv.sh(INSTALL_SH, timeout=180)
    assert plain.returncode == 0, plain.stderr
    assert subprocess.run(["xattr", "-p", mark, str(app)], capture_output=True).returncode != 0
    assert "iCloud" not in plain.stdout

    shenv.env["BUSQUEDA_ICLOUD"] = "1"
    out = shenv.sh(INSTALL_SH, timeout=180)
    assert out.returncode == 0, out.stderr
    marked = subprocess.run(["xattr", "-p", mark, str(app)], capture_output=True, text=True)
    assert marked.returncode == 0 and marked.stdout.strip() == "1"
    assert "excluido de la sincronización" in out.stdout
    assert shenv.sh(INSTALL_SH, "quitar").returncode == 0 and not app.exists()


@NEEDS_MAC
def test_install_and_quitar_never_touch_a_foreign_app(shenv):
    app = shenv.tmp / "Desktop" / "Hunter.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_text("<string>com.someone.else</string>")

    assert shenv.sh(INSTALL_SH).returncode == 1
    assert shenv.sh(INSTALL_SH, "quitar").returncode == 1
    assert (app / "Contents" / "Info.plist").read_text() == "<string>com.someone.else</string>"


@NEEDS_MAC
@INSTALL_TOOLS
def test_install_removes_our_old_named_icon_but_never_a_foreign_one(shenv):
    old = shenv.tmp / "Desktop" / "Mi búsqueda.app"
    (old / "Contents").mkdir(parents=True)
    (old / "Contents" / "Info.plist").write_text("<string>local.job-search-as-a-process.busqueda</string>")
    out = shenv.sh(INSTALL_SH, timeout=180)
    assert out.returncode == 0, out.stderr
    assert not old.exists() and (shenv.tmp / "Desktop" / "Hunter.app").is_dir()

    (old / "Contents").mkdir(parents=True)
    (old / "Contents" / "Info.plist").write_text("<string>com.someone.else</string>")
    assert shenv.sh(INSTALL_SH, timeout=180).returncode == 0
    assert shenv.sh(INSTALL_SH, "quitar").returncode == 0
    assert (old / "Contents" / "Info.plist").read_text() == "<string>com.someone.else</string>"


@NEEDS_MAC
@INSTALL_TOOLS
def test_server_says_why_when_the_port_is_taken(shenv):
    """What the window shows in its alert is the server's own last lines."""
    assert shenv.sh(INSTALL_SH, timeout=180).returncode == 0
    servidor = shenv.tmp / "Desktop" / "Hunter.app" / "Contents" / "MacOS" / "servidor"
    s = socket.socket()
    s.bind(("127.0.0.1", shenv.port))
    s.listen()
    try:
        proc, _ = start_servidor(shenv.env, servidor)
        link, seen = read_entry_link(proc, timeout=15)
    finally:
        s.close()
    assert proc.wait(15) == 1 and link is None
    assert any("OTRO proceso" in line for line in seen), seen


@NEEDS_MAC
@INSTALL_TOOLS
def test_server_names_a_missing_repo_instead_of_failing_silently(shenv):
    assert shenv.sh(INSTALL_SH, timeout=180).returncode == 0
    servidor = shenv.tmp / "Desktop" / "Hunter.app" / "Contents" / "MacOS" / "servidor"
    lines = servidor.read_text().splitlines()
    servidor.write_text("\n".join(f"RAIZ=\"{shenv.tmp / 'nowhere'}\"" if l.startswith("RAIZ=") else l for l in lines) + "\n")
    proc, _ = start_servidor(shenv.env, servidor)
    out = proc.communicate(timeout=15)[0].decode()
    assert proc.returncode == 1 and "No encuentro el repo" in out


@NEEDS_MAC
def test_each_open_publishes_the_window_path_from_its_own_temporary(shenv):
    """Opens that overlap shared one `ventana.tmp`, so a mv could publish a file the other still held."""
    proc, _ = _start(shenv)
    try:
        entry_dir = _entry_dir(shenv)
        stubs, log = shenv.tmp / "stubs-mv", shenv.tmp / "mv.log"
        stubs.mkdir()
        (stubs / "mv").write_text(f'#!/bin/sh\necho "$2" >> "{log}"\nexec /bin/mv "$@"\n')
        (stubs / "mv").chmod(0o755)
        for n in "ab":
            run = subprocess.run(["bash", APP_SH, "abrir"], capture_output=True, text=True, timeout=30,
                                 env={**shenv.env, "BUSQUEDA_VENTANA": f"/x/{n}/busqueda", "PATH": f"{stubs}:{shenv.env['PATH']}"})
            assert run.returncode == 0, run
        sources = log.read_text().splitlines()
        assert len(sources) == 2 and sources[0] != sources[1]
        assert (entry_dir / "ventana").read_text() == "/x/b/busqueda"
        assert [p.name for p in entry_dir.iterdir() if p.name.startswith("ventana.")] == []
    finally:
        _stop(shenv, proc)


@NEEDS_MAC
def test_a_failure_leaving_the_window_path_does_not_keep_hunter_from_opening(shenv):
    """The marker only serves the WebKit PDF fallback, so failing to write it must not abort `abrir`."""
    proc, _ = _start(shenv)
    try:
        stubs = shenv.tmp / "stubs-mktemp"
        stubs.mkdir()
        (stubs / "mktemp").write_text("#!/bin/sh\nexit 1\n")
        (stubs / "mktemp").chmod(0o755)
        reused = subprocess.run(["bash", APP_SH, "abrir"], capture_output=True, text=True, timeout=20,
                                env={**shenv.env, "BUSQUEDA_VENTANA": "/x/Hunter.app/busqueda",
                                     "PATH": f"{stubs}:{shenv.env['PATH']}"})
        assert reused.returncode == 0 and "ya estaba encendida" in reused.stdout, reused
        assert len(shenv.urls()) == 2
    finally:
        _stop(shenv, proc)


@NEEDS_MAC
def test_app_sh_leaves_the_window_programs_path_for_a_server_that_started_first(shenv):
    proc, _ = _start(shenv)  # a server started from a terminal: it never saw BUSQUEDA_VENTANA
    try:
        entry_dir = _entry_dir(shenv)
        assert not (entry_dir / "ventana").exists()
        reused = subprocess.run(["bash", APP_SH, "abrir"], env={**shenv.env, "BUSQUEDA_VENTANA": "/x/Hunter.app/busqueda"},
                                capture_output=True, text=True, timeout=20)
        assert "ya estaba encendida" in reused.stdout
        assert (entry_dir / "ventana").read_text() == "/x/Hunter.app/busqueda"
        assert oct((entry_dir / "ventana").stat().st_mode & 0o777) == "0o600"
    finally:
        _stop(shenv, proc)


@NEEDS_MAC
@INSTALL_TOOLS
def test_server_keeps_a_local_log_and_never_prints_the_entry_token_into_it(shenv):
    assert shenv.sh(INSTALL_SH, timeout=180).returncode == 0
    servidor = shenv.tmp / "Desktop" / "Hunter.app" / "Contents" / "MacOS" / "servidor"
    proc, env = start_servidor(shenv.env, servidor)
    try:
        link, seen = read_entry_link(proc)
        assert link, seen
        token = link.split("t=", 1)[1]
        c = http.client.HTTPConnection("127.0.0.1", shenv.port, timeout=5)
        c.request("GET", link.split(str(shenv.port), 1)[1])
        assert c.getresponse().status == 303
        c.close()
    finally:
        shenv.sh(APP_SH, "cerrar")
        proc.wait(15)
    log = (shenv.tmp / "app.log").read_text()
    assert "listening on" in log and "GET /entrar?t=…" in log and token not in log

@NEEDS_MAC
@INSTALL_TOOLS
def test_the_server_keeps_running_when_the_window_that_started_it_goes_away(shenv):
    """The window only shows Hunter. Its end (the pipe it read the link from closes) leaves the server up."""
    assert shenv.sh(INSTALL_SH, timeout=180).returncode == 0
    servidor = shenv.tmp / "Desktop" / "Hunter.app" / "Contents" / "MacOS" / "servidor"
    proc, _ = start_servidor(shenv.env, servidor)
    try:
        link, seen = read_entry_link(proc)
        assert link, seen
        proc.stdout.close()
        time.sleep(1.5)
        assert proc.poll() is None
        assert shenv.sh(APP_SH, "estado").stdout.startswith("ENCENDIDA")
        c = http.client.HTTPConnection("127.0.0.1", shenv.port, timeout=5)
        c.request("GET", link.split(str(shenv.port), 1)[1])
        assert c.getresponse().status == 303
        c.close()
    finally:
        shenv.sh(APP_SH, "cerrar")
        proc.wait(15)


def _install(root):
    """A second install of the launcher: its own RAIZ, hence its own working directory."""
    (root / "tooling").mkdir(parents=True)
    shutil.copy(APP_SH, root / "tooling" / "app.sh")
    return root / "tooling" / "app.sh"


@pytest.fixture
def twin(shenv):
    return _install(shenv.tmp / "otra-instalacion")


@NEEDS_MAC
def test_second_install_refuses_fast_without_signalling_the_first(shenv, twin):
    """Two Hunters on one Mac used to share `esNuestro`; the second one's abrir sent SIGUSR2
    to the first and failed after 10 s with NO ARRANCÓ."""
    proc, pid = _start(shenv)
    try:
        t0 = time.time()
        out = subprocess.run(["bash", str(twin), "abrir"], env=shenv.env, capture_output=True, text=True, timeout=20)
        assert time.time() - t0 < 2
        assert out.returncode == 1
        assert "Otra Hunter está encendida en esta Mac (" in out.stderr
        assert "Apágala en su Ajustes → Apagar Hunter y abre esta de nuevo." in out.stderr
        assert f"({os.path.realpath(ROOT)})" in out.stderr  # says which Hunter holds the port
        assert len(shenv.urls()) == 1                      # no second sign-in was requested
        time.sleep(0.5)  # a SIGUSR2 makes the first server write a fresh entry; none must appear
        assert not (_entry_dir(shenv) / "entrada").exists()
        listener = subprocess.run(["lsof", "-nP", "-tiTCP:%d" % shenv.port, "-sTCP:LISTEN"],
                                  capture_output=True, text=True).stdout.split()
        assert listener == [pid]
    finally:
        _stop(shenv, proc)


@NEEDS_MAC
def test_second_install_cerrar_does_not_shut_the_first_down(shenv, twin):
    proc, pid = _start(shenv)
    try:
        out = subprocess.run(["bash", str(twin), "cerrar"], env=shenv.env, capture_output=True, text=True, timeout=20)
        assert out.returncode == 1 and "Otra Hunter está encendida en esta Mac (" in out.stderr
        assert subprocess.run(["kill", "-0", pid]).returncode == 0
        est = subprocess.run(["bash", str(twin), "estado"], env=shenv.env, capture_output=True, text=True)
        assert est.stdout.startswith("OCUPADO POR OTRA HUNTER")
        assert shenv.sh(APP_SH, "estado").stdout.startswith("ENCENDIDA")
    finally:
        _stop(shenv, proc)


@NEEDS_MAC
def test_install_in_a_folder_with_an_accent_and_a_space_still_owns_its_server(shenv):
    """The Dock starts Hunter with no UTF-8 locale, where lsof prints every non-ASCII byte of a
    working directory as \\xNN: the install must still recognise its own server, and stop it."""
    root = shenv.tmp / "búsqueda é"
    shutil.copytree(os.path.join(ROOT, "tooling"), root / "tooling",
                    ignore=shutil.ignore_patterns("__pycache__", "ventana", "sparkle"))
    for shared in ("extension", "templates", "docs"):
        if os.path.isdir(os.path.join(ROOT, shared)):
            shutil.copytree(os.path.join(ROOT, shared), root / shared)
    for var in ("LANG", "LC_ALL", "LC_CTYPE"):
        shenv.env.pop(var, None)
    app_sh = str(root / "tooling" / "app.sh")
    run = lambda *a: subprocess.run(["bash", app_sh, *a], env=shenv.env, capture_output=True, text=True, timeout=20)
    proc = subprocess.Popen(["bash", app_sh, "abrir"], env=shenv.env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        assert _wait(lambda: len(shenv.urls()) == 1), proc.stdout.read() if proc.poll() is not None else ""
        assert run("estado").stdout.startswith("ENCENDIDA")
        again = run("abrir")
        assert "ya estaba encendida" in again.stdout and len(shenv.urls()) == 2
        closed = run("cerrar")
        assert closed.returncode == 0 and "APAGADA" in closed.stdout
        proc.wait(10)
    finally:
        if proc.poll() is None:
            proc.kill()
