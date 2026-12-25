"""Helpers and fixtures of test_launcher.py that other test files share; imported from here, never from the test file."""
import os
import selectors
import shutil
import socket
import subprocess
import sys
import time
import pytest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


APP_SH = os.path.join(ROOT, "tooling", "app.sh")


NEEDS_MAC = pytest.mark.skipif(not (shutil.which("lsof") and sys.platform == "darwin"), reason="macOS only")


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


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


INSTALL_TOOLS = pytest.mark.skipif(not (shutil.which("sips") and shutil.which("iconutil") and shutil.which("swiftc")),
                                   reason="needs macOS sips/iconutil and swiftc")


MACH_O = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")  # arm64/x86_64 or universal


def start_servidor(env, servidor):
    """Run `servidor` as the window does: its stdout carries the one-time entry link.

    BUSQUEDA_ABRIR is dropped so the real default (salida) hands the link to stdout.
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


def servidor_over(tmp_path, app_sh):
    """The window's `servidor` (servidor.sh behind a packager's header) over a stand-in app.sh, so it runs on any
    system. Returns the script and the log it writes."""
    raiz = tmp_path / "raiz"
    (raiz / "tooling").mkdir(parents=True)
    (raiz / "tooling" / "app.sh").write_text(app_sh)
    log = tmp_path / "app.log"
    header = (f'RAIZ="{raiz}"\nPYTHON="{sys.executable}"\nPATH="/usr/bin:/bin"\nLOG_PREDETERMINADO="{log}"\n'
              "SIN_APP=a\nSIN_PYTHON=b\n")
    script = tmp_path / "servidor"
    script.write_text(header + open(os.path.join(ROOT, "tooling", "ventana", "servidor.sh")).read())
    return script, log
