"""Checks a built Hunter.app the way the release workflow needs it: slim, signed, and able to show its cover.

    python3 tooling/probar_paquete.py dist/Hunter.app [--max-mb 65]

Run by the release workflow on each chip's bundle before it becomes a disk image. It fails (exit 1) when the
bundle carries something the slimming removed, is bigger than the limit, does not pass codesign's strict
verification, lacks the Info.plist keys the person's Mac reads, or does not answer its cover page when started
as the window starts it, with a scratch HOME and a free port. It stops what it started.
"""
import argparse
import http.client
import os
import plistlib
import selectors
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MAX_MB = 65
# Names that must not appear anywhere in the bundle: tests, packaging tools, the editor, Tcl/Tk and 2to3.
FORBIDDEN = {"pytest", "_pytest", "pygments", "pip", "ensurepip", "idlelib", "lib2to3", "tkinter",
             "tcl9.0", "tk9.0", "tcl8.6", "tk8.6", "libtcl9.0.dylib", "libtk9.0.dylib", "libtcl9tk9.0.dylib"}
PLIST_KEYS = ("CFBundleShortVersionString", "LSMinimumSystemVersion", "CFBundleDevelopmentLocalizations",
              "LSApplicationCategoryType", "NSHumanReadableCopyright")


def size_mb(app):
    out = subprocess.run(["du", "-sk", str(app)], capture_output=True, text=True, check=True).stdout
    return int(out.split()[0]) / 1024


def problems_static(app, max_mb=MAX_MB):
    app = Path(app)
    out = []
    for p in app.rglob("*"):
        if p.name in FORBIDDEN or p.name.startswith(("pytest-", "pip-", "Pygments-")):
            out.append(f"el paquete no debe llevar {p.relative_to(app)}")
    mb = size_mb(app)
    if mb > max_mb:
        out.append(f"el paquete mide {mb:.1f} MB; el límite son {max_mb} MB")
    try:
        info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    except (OSError, ValueError):
        return out + ["Info.plist no se puede leer"]
    out += [f"a Info.plist le falta {k}" for k in PLIST_KEYS if not info.get(k)]
    try:
        from version import VERSION
    except ImportError:
        from tooling.version import VERSION
    if info.get("CFBundleShortVersionString") != VERSION:
        out.append(f"Info.plist dice {info.get('CFBundleShortVersionString')}, tooling/version.py dice {VERSION}")
    if not (app / "Contents" / "Resources" / "es.lproj" / "InfoPlist.strings").is_file():
        out.append("falta Contents/Resources/es.lproj")
    sign = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], capture_output=True, text=True)
    if sign.returncode != 0:
        out.append("la firma no pasa la verificación estricta: " + sign.stderr.strip())
    return out


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _entry_link(proc, timeout=60):
    end, pending = time.time() + timeout, b""
    fd = proc.stdout.fileno()
    while time.time() < end:
        # select() refuses any fd at or above FD_SETSIZE (1024); a selector waits on any fd number.
        with selectors.DefaultSelector() as selector:
            selector.register(fd, selectors.EVENT_READ)
            if not selector.select(0.5):
                continue
        chunk = os.read(fd, 4096)
        if not chunk:
            return None
        pending += chunk
        for line in pending.decode(errors="replace").splitlines():
            if line.startswith("http://127.0.0.1:") and "/entrar?t=" in line:
                return line.strip()
    return None


def cover(app, extra_env=None):
    """Starts the bundle as the window does and asks for the cover page. Returns a problem or None.

    `extra_env` is only for tests whose stand-in runtime has no libraries of its own."""
    port = _free_port()
    with tempfile.TemporaryDirectory() as home:
        env = {k: v for k, v in os.environ.items() if k not in ("BUSQUEDA_ABRIR", "PYTHONPATH", "PYTHONHOME")}
        env.update(HOME=home, BUSQUEDA_PUERTO=str(port), **(extra_env or {}))
        servidor = Path(app) / "Contents" / "MacOS" / "servidor"
        app_sh = Path(app) / "Contents" / "Resources" / "app" / "tooling" / "app.sh"
        proc = subprocess.Popen([str(servidor)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            link = _entry_link(proc)
            if not link:
                return "el paquete no entregó su enlace de entrada"
            host = {"Host": f"127.0.0.1:{port}"}
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
            c.request("GET", link.split(str(port), 1)[1], headers=host)
            r = c.getresponse()
            r.read()
            cookie = (r.getheader("Set-Cookie") or "").split(";", 1)[0]
            if r.status != 303 or not cookie:
                return f"el enlace de entrada respondió {r.status}"
            # A new person's cover is the Bienvenida: either answer is the app showing its first screen.
            for path in ("/", "/bienvenida"):
                c.request("GET", path, headers={**host, "Cookie": cookie})
                r = c.getresponse()
                body = r.read().decode(errors="replace")
                if r.status == 200 and "Hunter" in body:
                    return None
            return f"la portada respondió {r.status} sin la página de Hunter"
        finally:
            subprocess.run(["bash", str(app_sh), "cerrar"], env=env, capture_output=True, timeout=30)
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("app")
    ap.add_argument("--max-mb", type=float, default=MAX_MB)
    a = ap.parse_args(argv)
    found = problems_static(a.app, a.max_mb)
    problem = cover(a.app)
    if problem:
        found.append(problem)
    for line in found:
        print(line, file=sys.stderr)
    if not found:
        print(f"{a.app}: {size_mb(a.app):.1f} MB, firmado y con portada.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
