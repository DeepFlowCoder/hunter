"""Helpers and fixtures of test_ventana.py that other test files share; imported from here, never from the test file."""
import json
import os
import re
import shutil
import subprocess
import sys
import pytest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


VENTANA = os.path.join(ROOT, "tooling", "ventana")


NEEDS_SWIFT = pytest.mark.skipif(not (sys.platform == "darwin" and shutil.which("swiftc")),
                                 reason="needs macOS and swiftc")


# ── the real Ventana class (real WKWebView, menu and window) driven from inside its own process ──
HARNESS = os.path.join(ROOT, "tests", "ventana_harness", "main.swift")


PAGE = """<!doctype html><meta charset=utf-8><title>Inicio</title>
<a id=ext href="https://example.org/vacante" target=_blank>vacante</a>
<a id=ext2 href="https://example.org/otra">otra</a>
<a id=nav href="/entrar?t=otro">navegador</a>
<a id=mail href="mailto:alguien@example.com">correo</a>
<a id=script href="javascript:document.title='ejecutado'">script</a>
<a id=interno href="/segunda" target=_blank>interna</a>
<a id=datos href="/Hunter-datos-2026-12-10.zip">datos</a><a id=adj href="/cv.pdf">cv</a><a id=lento href="/lento.pdf">lento</a>
<form method=post action=/apagar><button id=apagar>Apagar</button></form>
<a data-sheet=mandar href=/capturar onclick="document.title='Hoja';return false">mandar</a>
<input type=file id=f><div id=out></div>
<script>document.getElementById('f').onchange=async e=>{const f=e.target.files[0];
document.getElementById('out').textContent=f.name+':'+(await f.text()).trim()}</script>"""


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    work = tmp_path_factory.mktemp("harness")
    binary = work / "harness"
    built = subprocess.run(["swiftc", "-O", "-swift-version", "5", *sorted(
                                os.path.join(VENTANA, f) for f in os.listdir(VENTANA) if f.endswith(".swift") and f != "main.swift"),
                            HARNESS, "-o", str(binary)],
                           capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    return binary


@pytest.fixture
def site(tmp_path):
    """A loopback site standing in for Hunter's server, and a fake `servidor` that points the window at it."""
    import http.server
    import threading

    posts = []  # the routes the window's forms reached, in order
    agents = []  # the User-Agent of each «Conectar Gmail» press

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            posts.append(self.path)
            title = "Apagada — Hunter" if self.path == "/apagar" else "Versión revisada"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<title>{title}</title>".encode())

        def do_GET(self):
            if self.path.startswith("/entrar"):  # the real server trades the one-time link for a cookie and lands on the home page
                self.send_response(303)
                self.send_header("Location", "/")
                self.end_headers()
                return
            if self.path == "/gmail/conectar":  # the real server sends the press on to Google, whose answer comes back to it
                agents.append(self.headers.get("User-Agent", ""))
                self.send_response(303)
                self.send_header("Location", google)
                self.end_headers()
                return
            if self.path == "/lento.pdf":  # headers now, body in pieces: the file is partial for a while
                import time
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", 'attachment; filename="CV.pdf"')
                self.send_header("Content-Length", "21")
                self.end_headers()
                self.wfile.write(b"%PDF-parcial")
                self.wfile.flush()
                time.sleep(2)
                self.wfile.write(b"-completo")
                return
            ajustes = ("<title>Ajustes</title><form method=post action=/apagar><button>Sí, apagar Hunter</button></form>"
                       "<form method=post action=/ajustes/buscar-version><button>Buscar versión nueva</button></form>")
            routes = {"/": ("text/html", PAGE, {}), "/segunda": ("text/html", "<title>Segunda</title>", {}),
                      "/ajustes": ("text/html", ajustes, {}), "/decidir": ("text/html", "<title>Decidir</title>", {}),
                      "/en-curso": ("text/html", "<title>En curso</title>", {}),
                      "/historial": ("text/html", "<title>Historial</title>", {}),
                      "/biblioteca": ("text/html", "<title>Biblioteca</title>", {}),
                      "/cv.pdf": ("application/pdf", "%PDF-nuevo", {"Content-Disposition": 'attachment; filename="CV.pdf"'}),
                      "/Hunter-datos-2026-12-10.zip": ("application/zip", "PK-datos", {"Content-Disposition": 'attachment; filename="Hunter-datos-2026-12-10.zip"'})}
            ctype, body, extra = routes.get(self.path.split("?")[0], ("text/html", "<title>Entrada</title>", {}))
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body.encode())

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    port = server.server_address[1]
    google = f"https://accounts.google.com/o/oauth2/v2/auth?client_id=x&redirect_uri=http%3A%2F%2F127.0.0.1%3A{port}%2F&state=S"
    (tmp_path / "importar.csv").write_text("a,b\n")

    def servidor(body):
        path = tmp_path / "servidor"
        (tmp_path / "app.log").write_text("registro\n")
        path.write_text("#!/bin/sh\n" f'[ "$1" = "--log" ] && {{ echo "{tmp_path / "app.log"}"; exit 0; }}\n'
                        f'LINK="http://127.0.0.1:{port}/entrar?t=secreto123"\n'
                        f'export HUNTER_LOCK="{tmp_path / "vive.lock"}" HUNTER_STOP="{tmp_path / "parar"}"\n'
                        f'VIVE="{write_vive(tmp_path)}"\n' + body)
        path.chmod(0o755)
        return path

    yield type("S", (), {"port": port, "tmp": tmp_path, "servidor": staticmethod(servidor), "posts": posts,
                         "agents": agents, "google": google})
    server.shutdown()


# What the launcher doubles keep running instead of `sleep`: it holds a shared lock for as long as it lives
# and ends by itself when the stop file appears. The cleanup then needs no pid and signals nothing: it
# asks the doubles to end, and what is still running is read from the lock the kernel releases on exit.
# With HUNTER_READY set it prints one line once it holds the lock: a test waits for that line, never for a
# time, because a loaded Mac can take seconds to start Python. Scenarios leave it unset, so the window
# reads nothing extra on the launcher's stdout.
VIVE_PY = """import fcntl, os, time
lock = open(os.environ["HUNTER_LOCK"], "a")
fcntl.flock(lock, fcntl.LOCK_SH)
if os.environ.get("HUNTER_READY"):
    print("ready", flush=True)
end = time.time() + 120
while not os.path.exists(os.environ["HUNTER_STOP"]) and time.time() < end:
    time.sleep(0.05)
"""


def write_vive(folder):
    """Writes the double into `folder`; -> one program to run as `exec "$VIVE"`, so a folder with spaces stays whole."""
    (folder / "vive.py").write_text(VIVE_PY)
    vive = folder / "vive"
    vive.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{folder / "vive.py"}"\n')
    vive.chmod(0o755)
    return vive


STAYS_ALIVE = 'echo "$LINK"\nexec "$VIVE"\n'  # prints the entry link, then keeps "serving"


def _remove_harness_plist(suite):
    # `defaults delete` leaves an empty plist behind, so remove the harness's own file too.
    try:
        os.unlink(os.path.expanduser(f"~/Library/Preferences/{suite}.plist"))
    except FileNotFoundError:
        pass


USED_SUITES = set()


def vive_held(folder):
    import fcntl
    lock = folder / "vive.lock"
    if not lock.exists():
        return False
    with open(lock, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def stop_vive(folder, wait=10):
    """Asks every double of a scenario to end and waits until none runs; -> whether any was running."""
    import time
    held = vive_held(folder)
    (folder / "parar").write_text("")  # stays for the life of the folder: a double that starts late ends at once
    end = time.time() + wait
    while vive_held(folder) and time.time() < end:
        time.sleep(0.05)
    assert not vive_held(folder), "a launcher double of the scenario did not end"
    return held


def run_harness(harness, scenario, servidor, folder, plazo=None, timeout=60, nombre=None):
    """Runs one scenario and returns its JSON and the process; `run.left` is whether a launcher double the
    scenario started was still running when the window program ended (the window never stops the server
    it started). The doubles are then ended by their own stop file; no process is signalled by number."""
    USED_SUITES.add("hunter-harness-" + folder.name)  # the suite whose preferences the module teardown forgets
    proc = subprocess.Popen([str(harness), scenario, str(servidor), str(folder), str(plazo or 20), *([nombre] if nombre else [])],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()  # our own child, not yet collected: its pid cannot belong to anything else
        proc.communicate()
        stop_vive(folder)
        raise
    left = stop_vive(folder)
    lines = [l for l in out.splitlines() if l.startswith("{")]
    # A harness that printed no result says how it ended and how much it wrote, never what: its output can hold a page's fields.
    assert lines, f"the harness printed no result (exit {proc.returncode}, {len(out)} characters out, {len(err)} err)"
    done = subprocess.CompletedProcess(proc.args, proc.returncode, out, err)
    done.left = left
    got = json.loads(lines[0])
    assert got["enPantalla"] == 0  # no test window is on the screen of whoever runs the suite
    # Nor does it take their keyboard: a key typed into their own app would reach the scenario (Delete goes back a page).
    assert got["pidioFoco"] == 0
    return got, done


def _palettes(css):
    """A sheet's roles by name: its first :root block (light), then the one under prefers-color-scheme:dark."""
    light = re.search(r":root\{([^}]*)\}", css).group(1)
    dark = re.search(r"@media \(prefers-color-scheme:dark\)\{:root\{([^}]*)\}", css).group(1)
    return [dict(re.findall(r"(--[\w-]+):([^;]+)", block)) for block in (light, dark)]
