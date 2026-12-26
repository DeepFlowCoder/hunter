"""tooling/app.sh and tooling/instalar-icono.sh, run for real against temp dirs.

Nothing here touches the real Desktop, opens a real browser or dialog, or
reads real data: BUSQUEDA_ESCRITORIO / BUSQUEDA_ABRIR / BUSQUEDA_DIALOGO and
the data-path variables all point into tmp.
"""
import http.client
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import time

import pytest
from tests.support_launcher import (APP_SH, INSTALL_TOOLS, MACH_O, NEEDS_MAC, ROOT, _wait, read_entry_link,
                                    servidor_over, start_servidor)

INSTALL_SH = os.path.join(ROOT, "tooling", "instalar-icono.sh")


def _entry_dir(shenv):
    """The per-install entry folder (uid and port)."""
    return shenv.tmp / "tmp" / f"busqueda-app-{os.getuid()}-{shenv.port}"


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


PRINTS_ITSELF = "salida"  # the BUSQUEDA_ABRIR value with which app.sh writes the link itself


@NEEDS_MAC
def test_for_the_window_app_sh_writes_the_link_itself_and_hands_it_to_no_program(shenv):
    """Intent: the entry link and the form window's credential never sit in another program's arguments, where the
    same user's `ps` reads them; app.sh writes them on its own standard output, the pipe Hunter's window reads."""
    bindir, ran = shenv.tmp / "bin", shenv.tmp / "ran.txt"
    bindir.mkdir()
    (bindir / PRINTS_ITSELF).write_text(f"#!/bin/sh\necho \"$*\" >> '{ran}'\n")
    (bindir / PRINTS_ITSELF).chmod(0o755)
    env = dict(shenv.env, BUSQUEDA_ABRIR=PRINTS_ITSELF, BUSQUEDA_VENTANA="/bin/echo",
               PATH=f"{bindir}{os.pathsep}{shenv.env['PATH']}")
    proc = subprocess.Popen(["bash", APP_SH, "abrir"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        link, seen = read_entry_link(proc)
        assert link and link.startswith(f"http://127.0.0.1:{shenv.port}/entrar?t=") and "&v=" in link, seen
        assert not ran.exists() and shenv.urls() == []
    finally:
        _stop(shenv, proc)


def test_the_window_launcher_asks_app_sh_to_write_the_link_itself(tmp_path):
    script, _ = servidor_over(tmp_path, 'printf "%s\\n" "$BUSQUEDA_ABRIR"\n')
    out = subprocess.run(["sh", str(script)], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    assert out.returncode == 0 and out.stdout == f"{PRINTS_ITSELF}\n", out.stderr


def test_a_failed_launch_shows_the_window_its_log_with_both_credentials_masked(tmp_path):
    script, _ = servidor_over(tmp_path, "echo 'no pude abrir http://127.0.0.1:1/entrar?t=tok3n_A-1&v=cr3d_B-2' >&2\n"
                                        "exit 1\n")
    out = subprocess.run(["sh", str(script)], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    assert out.returncode == 1
    assert "/entrar?t=…&v=…" in out.stdout and "tok3n" not in out.stdout and "cr3d" not in out.stdout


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
        assert "-m tooling.app --app" in command  # arch execs in place: same PID, recognized as ours
        assert shenv.sh(APP_SH, "estado").stdout.startswith("ENCENDIDA")
    finally:
        out = _stop(shenv, proc)
    calls = log.read_text().splitlines() if log.exists() else []
    launched = [c for c in calls if "-m tooling.app --app" in c]
    if machine == "apple-silicon":
        assert launched == [f"-arm64 {sys.executable} -m tooling.app --app --puerto {shenv.port} "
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
