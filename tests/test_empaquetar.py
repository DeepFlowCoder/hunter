"""tooling/empaquetar.sh, run for real against a fake runtime tarball.

The download is a file:// URL into tmp, the bundled python3 is a symlink to
the test interpreter and BUSQUEDA_PIP is a stub: nothing reaches the network
or a real credential store, and the bundle's data lands in a tmp HOME.
"""
import hashlib
import http.client
import os
import shutil
import subprocess
import sys
import tarfile

import pytest

from tests.test_launcher import (NEEDS_MAC, INSTALL_TOOLS, MACH_O, _free_port, read_entry_link,
                                 start_servidor)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EMPAQUETAR = os.path.join(ROOT, "tooling", "empaquetar.sh")


def _write_sums(tmp_path, sums=None):
    tar = tmp_path / "con espacios" / "python.tar.gz"
    sha = hashlib.sha256(tar.read_bytes()).hexdigest()
    # The release publishes one SHA256SUMS for all its files, not one .sha256 per file.
    lines = sums(sha) if sums else [f"{'0' * 64}  cpython-other.tar.gz", f"{sha}  python.tar.gz"]
    (tar.parent / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def _fake_runtime(tmp_path):
    tree = tmp_path / "runtime" / "python" / "bin"
    tree.mkdir(parents=True)
    os.symlink(sys.executable, tree / "python3")
    # A folder with a space, like ~/Library/Application Support: the URL must be encoded.
    (tmp_path / "con espacios").mkdir()
    tar = tmp_path / "con espacios" / "python.tar.gz"
    with tarfile.open(tar, "w:gz") as t:
        t.add(tmp_path / "runtime" / "python", arcname="python")
    _write_sums(tmp_path)
    return tar.as_uri()


def _pip_stub(tmp_path):
    stub = tmp_path / "pip-stub"
    stub.write_text("#!/bin/sh\n"
                    "out=\"\"\n"
                    "for a in \"$@\"; do\n"
                    "  if [ \"$prev\" = \"--target\" ]; then out=\"$a\"; fi; prev=\"$a\"\n"
                    "done\n"
                    "[ -n \"$out\" ] && mkdir -p \"$out\" && echo stub > \"$out/INSTALLED.txt\"\n")
    stub.chmod(0o755)
    return str(stub)


@pytest.fixture
def benv(tmp_path):
    url = _fake_runtime(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "BUSQUEDA_PAQUETE_SHA256"}
    env.pop("BUSQUEDA_ABRIR", None)  # the real default hands the entry link to stdout, as for the window
    env.update(BUSQUEDA_PAQUETE_URL=url, BUSQUEDA_PAQUETE_SALIDA=str(tmp_path / "dist"),
               BUSQUEDA_PIP=_pip_stub(tmp_path), BUSQUEDA_PUERTO=str(_free_port()), HOME=str(home),
               PYTHONPATH=os.path.dirname(os.path.dirname(__import__("yaml").__file__)))

    def sh(*args, timeout=120, **kw):
        return subprocess.run(["bash", *args], env={**env, **kw.pop("extra", {})},
                              capture_output=True, text=True, timeout=timeout)

    yield type("E", (), {"env": env, "sh": staticmethod(sh), "tmp": tmp_path,
                         "app": tmp_path / "dist" / "Hunter.app",
                         "port": int(env["BUSQUEDA_PUERTO"])})
    # leave nothing running
    app_sh = tmp_path / "dist" / "Hunter.app" / "Contents" / "Resources" / "app" / "tooling" / "app.sh"
    if app_sh.exists():
        subprocess.run(["bash", str(app_sh), "cerrar"], env=env, capture_output=True)


@NEEDS_MAC
@INSTALL_TOOLS
def test_builds_a_bundle_with_own_python_its_window_and_no_private_data(benv):
    out = benv.sh(EMPAQUETAR, timeout=180)
    assert out.returncode == 0, out.stderr
    cont = benv.app / "Contents"
    plist = (cont / "Info.plist").read_text()
    assert "<string>local.job-search-as-a-process.busqueda-portatil</string>" in plist
    from tooling.version import VERSION
    assert f"<key>CFBundleShortVersionString</key><string>{VERSION}</string>" in plist  # one source for the version
    window = cont / "MacOS" / "busqueda"
    assert "<key>CFBundleExecutable</key><string>busqueda</string>" in plist
    assert window.read_bytes()[:4] in MACH_O  # the compiled window owns the Dock icon, not a script
    assert os.access(cont / "MacOS" / "servidor", os.X_OK)
    assert (cont / "Resources" / "python" / "bin" / "python3").exists()
    assert (cont / "Resources" / "pkgs" / "INSTALLED.txt").exists()
    app_root = cont / "Resources" / "app"
    assert (app_root / "tooling" / "app.py").is_file()
    assert (app_root / "templates" / "cover-letter.md").is_file()
    assert (app_root / "extension" / "manifest.json").is_file()  # the prefill extension loads from here
    # private data is never bundled
    for forbidden in ("data", "Opportunities", "recordings", "tests", ".git"):
        assert not (app_root / forbidden).exists(), forbidden


@NEEDS_MAC
@INSTALL_TOOLS
def test_the_bundle_server_runs_with_the_persons_own_data_dir(benv):
    assert benv.sh(EMPAQUETAR, timeout=180).returncode == 0
    servidor = benv.app / "Contents" / "MacOS" / "servidor"
    proc, env = start_servidor(benv.env, servidor)
    try:
        link, seen = read_entry_link(proc)
        assert link and link.startswith(f"http://127.0.0.1:{benv.port}/entrar?t="), seen
        c = http.client.HTTPConnection("127.0.0.1", benv.port, timeout=5)
        c.request("GET", link.split(str(benv.port), 1)[1], headers={"Host": f"127.0.0.1:{benv.port}"})
        r = c.getresponse()
        assert r.status == 303
        cookie = r.getheader("Set-Cookie").split(";", 1)[0]
        c.close()

        # the data folder keeps the product's former name: existing installs need no migration
        datos = benv.tmp / "home" / "Library" / "Application Support" / "Mi búsqueda"
        assert (datos / "data").is_dir() and (datos / "Opportunities").is_dir()
        # the welcome flow is the first-run experience for a brand-new person
        c = http.client.HTTPConnection("127.0.0.1", benv.port, timeout=5)
        c.request("GET", "/bienvenida", headers={"Host": f"127.0.0.1:{benv.port}", "Cookie": cookie})
        r = c.getresponse()
        body = r.read().decode()
        c.close()
        assert r.status == 200 and "Bienvenida" in body
    finally:
        app_sh = benv.app / "Contents" / "Resources" / "app" / "tooling" / "app.sh"
        closed = subprocess.run(["bash", str(app_sh), "cerrar"], env=env, capture_output=True, text=True, timeout=30)
        if proc.poll() is None:
            proc.wait(15)
    assert closed.returncode == 0


@NEEDS_MAC
@INSTALL_TOOLS
@pytest.mark.parametrize("sums, complaint", [
    (lambda sha: [f"{'0' * 64}  python.tar.gz"], "SHA256 NO COINCIDE"),
    (lambda sha: [f"{sha}  cpython-other.tar.gz"], "SHA256SUMS no trae"),
    (lambda sha: [f"{sha}  python.tar.gz", f"{sha}  python.tar.gz"], "SHA256SUMS no trae"),
    (lambda sha: ["not a sum  python.tar.gz"], "SHA256SUMS no trae"),
])
def test_refuses_to_build_without_a_matching_published_sum(benv, sums, complaint):
    _write_sums(benv.tmp, sums)
    out = benv.sh(EMPAQUETAR, timeout=180)
    assert out.returncode == 1 and complaint in out.stderr
    assert not benv.app.exists()


@NEEDS_MAC
@INSTALL_TOOLS
def test_reads_a_binary_marked_sum_and_refuses_when_sha256sums_is_missing(benv):
    _write_sums(benv.tmp, lambda sha: [f"{sha} *python.tar.gz"])  # «*» marks a binary file in sha256sum output
    assert benv.sh(EMPAQUETAR, timeout=180).returncode == 0
    shutil.rmtree(benv.app)
    (benv.tmp / "con espacios" / "SHA256SUMS").unlink()
    out = benv.sh(EMPAQUETAR, timeout=180)
    assert out.returncode == 1 and "SHA256SUMS" in out.stderr and not benv.app.exists()


@NEEDS_MAC
@INSTALL_TOOLS
def test_refuses_a_foreign_bundle(benv):
    (benv.app / "Contents").mkdir(parents=True)
    (benv.app / "Contents" / "Info.plist").write_text("<string>com.someone.else</string>")
    assert benv.sh(EMPAQUETAR).returncode == 1
    assert (benv.app / "Contents" / "Info.plist").read_text() == "<string>com.someone.else</string>"
