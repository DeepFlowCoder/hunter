"""tooling/empaquetar.sh, run for real against a fake runtime tarball.

The download is a file:// URL into tmp, the bundled python3 is a symlink to
the test interpreter and BUSQUEDA_PIP is a stub: nothing reaches the network
or a real credential store, and the bundle's data lands in a tmp HOME.

Intent source for the sum tests: the approved request to pin the bundled Python's hash in the repository, as
tooling/sparkle/SHA256SUMS pins Sparkle's, instead of trusting the sums published beside the download. Here
BUSQUEDA_PAQUETE_SUMAS names a sums file of the test's own, kept outside the download folder in place of
tooling/python/SHA256SUMS, and the download folder holds a SHA256SUMS with a wrong sum: a packager that read the
download site's sums again would refuse every build.
"""
import hashlib
import http.client
import os
import plistlib
import shutil
import subprocess
import sys
import tarfile
import urllib.parse

import pytest

from tests.test_launcher import (NEEDS_MAC, INSTALL_TOOLS, MACH_O, _free_port, read_entry_link,
                                 start_servidor)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EMPAQUETAR = os.path.join(ROOT, "tooling", "empaquetar.sh")


def _kept_sums(tmp_path):
    return tmp_path / "sumas guardadas" / "SHA256SUMS"


def _write_sums(tmp_path, sums=None):
    sha = hashlib.sha256((tmp_path / "con espacios" / "python.tar.gz").read_bytes()).hexdigest()
    # One file of sums for every runtime, like tooling/python/SHA256SUMS: the packager picks its file's line by name.
    lines = sums(sha) if sums else [f"{'0' * 64}  cpython-other.tar.gz", f"{sha}  python.tar.gz"]
    _kept_sums(tmp_path).parent.mkdir(exist_ok=True)
    _kept_sums(tmp_path).write_text("\n".join(lines) + "\n")


def _fake_runtime(tmp_path):
    tree = tmp_path / "runtime" / "python" / "bin"
    tree.mkdir(parents=True)
    # A script, not a symlink to the test interpreter: a symlink leaving the bundle fails the strict signature check.
    (tree / "python3").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    (tree / "python3").chmod(0o755)
    # What the slimming removes, as the real runtime ships it.
    lib = tmp_path / "runtime" / "python" / "lib" / "python3.12"
    for rel in ("idlelib/__init__.py", "ensurepip/__init__.py", "lib2to3/__init__.py", "tkinter/__init__.py",
                "site-packages/pip/__init__.py", "site-packages/pytest/__init__.py", "test/__init__.py"):
        (lib / rel).parent.mkdir(parents=True, exist_ok=True)
        (lib / rel).write_text("")
    (lib / "json").mkdir()
    (lib / "json" / "__init__.py").write_text("")
    for rel in ("lib/tcl9.0/init.tcl", "lib/tk9.0/tk.tcl", "include/python3.12/Python.h"):
        (tmp_path / "runtime" / "python" / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "runtime" / "python" / rel).write_text("")
    (tree / "pip3").write_text("#!/bin/sh\n")
    # A folder with a space, like ~/Library/Application Support: the URL must be encoded.
    (tmp_path / "con espacios").mkdir()
    tar = tmp_path / "con espacios" / "python.tar.gz"
    with tarfile.open(tar, "w:gz") as t:
        t.add(tmp_path / "runtime" / "python", arcname="python")
    # A wrong sum where the download site keeps its own: a packager that trusted it would refuse every build.
    (tar.parent / "SHA256SUMS").write_text(f"{'0' * 64}  python.tar.gz\n")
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
    env.update(BUSQUEDA_PAQUETE_URL=url, BUSQUEDA_PAQUETE_SUMAS=str(_kept_sums(tmp_path)),
               BUSQUEDA_PAQUETE_SALIDA=str(tmp_path / "dist"), BUSQUEDA_PIP=_pip_stub(tmp_path), BUSQUEDA_SIN_ACTUALIZADOR="1", BUSQUEDA_PUERTO=str(_free_port()), HOME=str(home),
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
    plist = plistlib.loads((cont / "Info.plist").read_bytes())
    assert plist["CFBundleIdentifier"] == "local.job-search-as-a-process.busqueda-portatil"
    from tooling.version import VERSION
    assert plist["CFBundleShortVersionString"] == VERSION  # one source for the version
    assert plist["LSMinimumSystemVersion"] == "12.0" and plist["CFBundleDevelopmentLocalizations"] == ["es"]
    assert (cont / "Resources" / "es.lproj" / "InfoPlist.strings").is_file()
    window = cont / "MacOS" / "busqueda"
    assert plist["CFBundleExecutable"] == "busqueda"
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
def test_refuses_to_build_without_a_matching_kept_sum(benv, sums, complaint):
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
    _kept_sums(benv.tmp).unlink()
    out = benv.sh(EMPAQUETAR, timeout=180)
    assert out.returncode == 1 and "SHA256SUMS" in out.stderr and not benv.app.exists()


@NEEDS_MAC
@INSTALL_TOOLS
def test_refuses_a_foreign_bundle(benv):
    (benv.app / "Contents").mkdir(parents=True)
    (benv.app / "Contents" / "Info.plist").write_text("<string>com.someone.else</string>")
    assert benv.sh(EMPAQUETAR).returncode == 1
    assert (benv.app / "Contents" / "Info.plist").read_text() == "<string>com.someone.else</string>"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """One bundle built once for the tests that only read it (a build takes over a minute); a test that
    changes the bundle works on a `ditto` copy."""
    tmp = tmp_path_factory.mktemp("paquete")
    url = _fake_runtime(tmp)
    home = tmp / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "BUSQUEDA_PAQUETE_SHA256"}
    env.pop("BUSQUEDA_ABRIR", None)
    env.update(BUSQUEDA_PAQUETE_URL=url, BUSQUEDA_PAQUETE_SUMAS=str(_kept_sums(tmp)),
               BUSQUEDA_PAQUETE_SALIDA=str(tmp / "dist"), BUSQUEDA_PIP=_pip_stub(tmp), BUSQUEDA_SIN_ACTUALIZADOR="1",
               BUSQUEDA_PUERTO=str(_free_port()), HOME=str(home),
               PYTHONPATH=os.path.dirname(os.path.dirname(__import__("yaml").__file__)))
    done = subprocess.run(["bash", EMPAQUETAR], env=env, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stderr
    return type("B", (), {"app": tmp / "dist" / "Hunter.app", "env": env, "tmp": tmp})


def _copy(built, name):
    target = built.tmp / name / "Hunter.app"
    target.parent.mkdir(parents=True)
    subprocess.run(["ditto", str(built.app), str(target)], check=True)
    return target


def _stop(app, env):
    subprocess.run(["bash", str(app / "Contents" / "Resources" / "app" / "tooling" / "app.sh"), "cerrar"],
                   env=env, capture_output=True)


@NEEDS_MAC
@INSTALL_TOOLS
def test_the_bundle_drops_tests_pip_the_editor_tcl_tk_and_lib2to3_and_keeps_the_rest(built):
    py = built.app / "Contents" / "Resources" / "python"
    for gone in ("lib/python3.12/idlelib", "lib/python3.12/ensurepip", "lib/python3.12/lib2to3", "lib/python3.12/tkinter",
                 "lib/python3.12/site-packages", "lib/python3.12/test", "lib/tcl9.0", "lib/tk9.0", "include", "bin/pip3"):
        assert not (py / gone).exists(), gone
    assert (py / "lib" / "python3.12" / "json" / "__init__.py").is_file() and (py / "bin" / "python3").is_file()
    assert not list(built.app.rglob("pytest")) and not list(built.app.rglob("__pycache__"))
    assert not (built.app / "Contents" / "Resources" / "app" / "tooling" / "ventana").exists()  # compiled into MacOS/
    assert (built.app / "Contents" / "Resources" / "app" / "tooling" / "app.py").is_file()


@NEEDS_MAC
@INSTALL_TOOLS
def test_the_whole_bundle_is_signed_ad_hoc_with_sealed_resources_and_passes_the_strict_check(built):
    strict = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(built.app)], capture_output=True, text=True)
    assert strict.returncode == 0, strict.stderr
    shown = subprocess.run(["codesign", "-dv", "--verbose=2", str(built.app)], capture_output=True, text=True).stderr
    assert "Signature=adhoc" in shown and "Sealed Resources" in shown
    copy = _copy(built, "alterado")
    (copy / "Contents" / "Resources" / "app" / "tooling" / "app.py").write_text("# tampered\n")
    assert subprocess.run(["codesign", "--verify", "--deep", "--strict", str(copy)], capture_output=True).returncode != 0


@NEEDS_MAC
@INSTALL_TOOLS
def test_a_translocated_bundle_asks_to_be_dragged_to_applications_and_does_not_start(built):
    copy = built.tmp / "AppTranslocation" / "ABC123" / "d" / "Hunter.app"
    copy.parent.mkdir(parents=True)
    subprocess.run(["ditto", str(built.app), str(copy)], check=True)
    out = subprocess.run([str(copy / "Contents" / "MacOS" / "servidor")], env=built.env, capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 1 and "Arrastra Hunter a la carpeta Aplicaciones" in out.stdout
    assert "entrar?t=" not in out.stdout


@NEEDS_MAC
@INSTALL_TOOLS
def test_a_bundle_opened_from_the_disk_image_asks_to_be_dragged_and_does_not_start(built):
    dmg = built.tmp / "Hunter.dmg"
    made = subprocess.run(["bash", os.path.join(ROOT, "tooling", "imagen.sh"), str(built.app), str(dmg)],
                          capture_output=True, text=True, timeout=300)
    assert made.returncode == 0, made.stderr
    # the real image, mounted where macOS mounts it: a read-only volume under /Volumes
    attach = subprocess.run(["hdiutil", "attach", str(dmg), "-nobrowse", "-plist"], capture_output=True, text=True, timeout=120)
    assert attach.returncode == 0, attach.stderr
    volume = [e["mount-point"] for e in plistlib.loads(attach.stdout.encode())["system-entities"] if e.get("mount-point")][0]
    try:
        assert volume.startswith("/Volumes/")
        assert os.path.islink(os.path.join(volume, "Aplicaciones")) and os.path.isdir(os.path.join(volume, "Hunter.app"))
        out = subprocess.run([os.path.join(volume, "Hunter.app", "Contents", "MacOS", "servidor")], env=built.env,
                             capture_output=True, text=True, timeout=60)
        assert out.returncode == 1 and "Arrastra Hunter a la carpeta Aplicaciones" in out.stdout
        assert "entrar?t=" not in out.stdout
    finally:
        subprocess.run(["hdiutil", "detach", volume, "-force"], capture_output=True)


@NEEDS_MAC
@INSTALL_TOOLS
def test_a_bundle_in_an_ordinary_folder_starts(built):
    copy = _copy(built, "normal")
    proc, env = start_servidor(built.env, copy / "Contents" / "MacOS" / "servidor")
    try:
        link, seen = read_entry_link(proc)
        assert link, seen
        assert not any("Arrastra Hunter" in line for line in seen)
    finally:
        _stop(copy, env)
        if proc.poll() is None:
            proc.wait(15)


@NEEDS_MAC
@INSTALL_TOOLS
def test_the_release_check_passes_a_good_bundle_and_names_each_thing_that_is_wrong(built):
    from tooling import probar_paquete
    assert probar_paquete.problems_static(built.app) == []
    assert probar_paquete.cover(built.app, {"PYTHONPATH": built.env["PYTHONPATH"]}) is None
    assert any("mide" in p for p in probar_paquete.problems_static(built.app, max_mb=0.01))
    copy = _copy(built, "con-pytest")
    (copy / "Contents" / "Resources" / "pkgs" / "pytest").mkdir()
    (copy / "Contents" / "Resources" / "pkgs" / "pytest" / "__init__.py").write_text("")
    found = probar_paquete.problems_static(copy)
    assert any("no debe llevar" in p and "pytest" in p for p in found)
    assert any("firma" in p for p in found)  # adding a file also breaks the seal


ARMED_KEYS = ("HUNTER_DATOS", "CV_DIR", "BANK_DIR", "SURVEY_PATH", "MEMORIA_PATH", "CONTACTOS_PATH", "TARGETING_PROFILE",
              "INTERVIEW_DATA_DIR", "PYTHONPYCACHEPREFIX", "PYTHONPATH", "PYTHON")


def _probe_env(benv, extra_files=None):
    """Builds the bundle, swaps app.sh for a probe that prints the environment `servidor` armed, runs it.

    Returns only the variables under test.
    """
    assert benv.sh(EMPAQUETAR, timeout=180).returncode == 0
    raiz = benv.app / "Contents" / "Resources" / "app"
    for rel, text in (extra_files or {}).items():
        (raiz / rel).parent.mkdir(parents=True, exist_ok=True)
        (raiz / rel).write_text(text)
    # The probe itself prints only the variables under test: the session's environment is never captured.
    (raiz / "tooling" / "app.sh").write_text(
        "#!/bin/sh\nfor k in " + " ".join(ARMED_KEYS) + "; do\n"
        '  eval "v=\\${$k:-}"; [ -n "$v" ] && printf \'%s=%s\\n\' "$k" "$v"\n'
        "done\nexit 0\n")
    out = subprocess.run([str(benv.app / "Contents" / "MacOS" / "servidor")], env=benv.env,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)


@NEEDS_MAC
@INSTALL_TOOLS
def test_the_bundle_arms_every_private_path_under_the_persons_data_folder(benv):
    # CV, bank, survey, manual contacts and the transcription model used to resolve inside Hunter.app.
    armed = _probe_env(benv)
    datos = benv.tmp / "home" / "Library" / "Application Support" / "Mi búsqueda"
    # synthetic model and executables: only where dependencies() looks for the model matters here
    (datos / "data" / "models").mkdir(parents=True, exist_ok=True)
    (datos / "data" / "models" / "cohere-transcribe-2.0-8bit").mkdir(parents=True, exist_ok=True)
    (datos / "data" / "models" / "cohere-transcribe-2.0-8bit" / "config.json").write_text("{}")
    fake = benv.tmp / "fake-bin"
    fake.mkdir()
    for name in ("python", "ffmpeg"):
        (fake / name).write_text("#!/bin/sh\n")
        (fake / name).chmod(0o755)
    paths = subprocess.run(
        [sys.executable, "-c",
         "from tooling import documents, bank, survey, referrals, recordings;"
         "print(documents.CV_ROOT, bank.ROOT, survey.PATH, referrals.MANUAL_PATH, recordings.dependencies()[1], sep='\\n')"],
        cwd=ROOT, env={**os.environ, **armed, "INTERVIEW_TRANSCRIBE_PYTHON": str(fake / "python"),
                       "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True, text=True, timeout=60)
    assert paths.returncode == 0, paths.stderr
    cv, banco, encuesta, contactos, modelo = paths.stdout.splitlines()
    for p in (cv, banco, encuesta, contactos, modelo):
        assert os.path.realpath(p).startswith(os.path.realpath(datos / "data") + os.sep), p
    assert armed["PYTHONPYCACHEPREFIX"] == str(datos / "pycache")
    assert armed["HUNTER_DATOS"] == str(datos)


@NEEDS_MAC
@INSTALL_TOOLS
def test_opening_the_bundle_moves_its_own_data_without_overwriting(benv):
    datos = benv.tmp / "home" / "Library" / "Application Support" / "Mi búsqueda" / "data"
    (datos / "cv").mkdir(parents=True)
    (datos / "cv" / "maestro.md").write_text("# el que ya tenía\n")
    _probe_env(benv, {"data/cv/maestro.md": "# el del paquete\n", "data/encuesta.json": "{}"})
    assert (datos / "cv" / "maestro.md").read_text() == "# el que ya tenía\n"
    assert (datos / "cv" / "maestro.md.del-paquete").read_text() == "# el del paquete\n"
    assert (datos / "encuesta.json").read_text() == "{}"
    assert not (benv.app / "Contents" / "Resources" / "app" / "data" / "encuesta.json").exists()


@NEEDS_MAC
@INSTALL_TOOLS
def test_running_the_bundle_saves_a_bank_story_in_the_data_folder_and_never_writes_the_bundle(benv):
    import re
    import time
    assert benv.sh(EMPAQUETAR, timeout=180).returncode == 0
    marca = benv.tmp / "marca"
    marca.write_text("")
    time.sleep(1.1)
    os.utime(marca, None)
    servidor = benv.app / "Contents" / "MacOS" / "servidor"
    proc, env = start_servidor(benv.env, servidor)
    host = {"Host": f"127.0.0.1:{benv.port}"}
    try:
        link, seen = read_entry_link(proc)
        assert link, seen
        c = http.client.HTTPConnection("127.0.0.1", benv.port, timeout=10)
        c.request("GET", link.split(str(benv.port), 1)[1], headers=host)
        r = c.getresponse(); r.read()
        cookie = r.getheader("Set-Cookie").split(";", 1)[0]
        heads = {**host, "Cookie": cookie}
        for path in ("/", "/decidir", "/banco", "/ajustes", "/bienvenida"):
            c.request("GET", path, headers=heads)
            r = c.getresponse(); page = r.read().decode()
            assert r.status in (200, 303), path
            if path == "/banco":
                csrf = re.search(r'name="?csrf"? value="([^"]+)"', page).group(1)
        body = urllib.parse.urlencode({"csrf": csrf, "tipo": "story", "titulo": "Migré el tablero",
                                       "texto": "Situación sin dueño. Acción: lo migré. Resultado: 3 equipos lo usan.",
                                       "temas": "datos"})
        c.request("POST", "/banco/agregar", body=body, headers={
            **heads, "Content-Type": "application/x-www-form-urlencoded", "Origin": f"http://127.0.0.1:{benv.port}"})
        r = c.getresponse(); r.read()
        assert r.status == 303
        c.close()
    finally:
        app_sh = benv.app / "Contents" / "Resources" / "app" / "tooling" / "app.sh"
        subprocess.run(["bash", str(app_sh), "cerrar"], env=env, capture_output=True, text=True, timeout=30)
        if proc.poll() is None:
            proc.wait(15)
    datos = benv.tmp / "home" / "Library" / "Application Support" / "Mi búsqueda"
    saved = [p for p in (datos / "data" / "banco").rglob("*") if p.is_file()]
    assert saved and any("Migré el tablero" in p.read_text() for p in saved)
    assert not (benv.app / "Contents" / "Resources" / "app" / "data").exists()
    newer = [str(p) for p in benv.app.rglob("*") if p.is_file() and p.stat().st_mtime > marca.stat().st_mtime]
    assert newer == []
