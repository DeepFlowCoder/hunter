"""tooling/ventana: Hunter's own window.

Link decisions run in a Swift program compiled from Destino.swift alone; printing runs the real
window binary in its headless `--pdf` mode (a borderless off-screen WebKit view, no Dock icon).
The in-process harness (tests/ventana_harness) opens the real `Ventana` window, placed off every display
while a scenario runs (accessory policy: no Dock icon) and never made the active app, with the browser
opener, panels and alerts replaced by recorders. No test opens a browser or asks for a click.
"""
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys

import pytest

import tooling.documents as documents
from tooling.app import PORT
from tooling import bank, cv_profile, datos_zip, ui_base

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENTANA = os.path.join(ROOT, "tooling", "ventana")
NEEDS_SWIFT = pytest.mark.skipif(not (sys.platform == "darwin" and shutil.which("swiftc")),
                                 reason="needs macOS and swiftc")

# "los enlaces externos abren en el navegador"; Hunter's own pages stay in the window.
DESTINOS = [
    # (link, expected)
    (f"http://127.0.0.1:{PORT}/decidir", "dentro"),
    (f"http://127.0.0.1:{PORT}/documentos/archivo?k=a&ruta=CV%2Fcv.pdf", "dentro"),
    (f"http://localhost:{PORT}/decidir", "navegador"),   # not the host the server handed out
    ("http://127.0.0.1:9999/decidir", "navegador"),   # another program on loopback
    (f"https://127.0.0.1:{PORT}/decidir", "navegador"),
    ("https://boards.greenhouse.io/acme/jobs/1", "navegador"),
    ("http://127.0.0.1.evil.example/entrar", "navegador"),
    ("mailto:alguien@example.com", "navegador"),
    ("javascript:alert(1)", "ignorar"),
    ("file:///etc/passwd", "ignorar"),
    ("x-apple.systempreferences:com.apple.preference.security", "ignorar"),
    ("about:blank", "dentro"),
]
MICROFONO = [  # (scheme, host, port, audio only, expected): Hunter's own origin, audio alone
    ("http", "127.0.0.1", PORT, True, "true"),
    ("http", "127.0.0.1", PORT, False, "false"),   # a camera request
    ("http", "localhost", PORT, True, "false"),
    ("http", "127.0.0.1", 9999, True, "false"),
    ("https", "127.0.0.1", PORT, True, "false"),
    ("https", "boards.greenhouse.io", 443, True, "false"),
]
ADJUNTOS = [("attachment; filename=\"CV.pdf\"", "true"), ("Attachment", "true"),
            ("inline; filename*=UTF-8''CV.pdf", "false"), (None, "false")]


@pytest.fixture(scope="module")
def decidir(tmp_path_factory):
    work = tmp_path_factory.mktemp("destino")
    cases = "\n".join(f'print("{url}", Destino.para(URL(string: "{url}")!, inicio: inicio))' for url, _ in DESTINOS)
    cabeceras = "\n".join(f'print(Destino.esAdjunto({"nil" if c is None else "#" + chr(34) + c + chr(34) + "#"}))'
                          for c, _ in ADJUNTOS)
    micro = "\n".join(f'print(Destino.permiteMicrofono(esquema: "{e}", host: "{h}", puerto: {p}, soloAudio: {str(a).lower()}, inicio: inicio))'
                      for e, h, p, a, _ in MICROFONO)
    (work / "main.swift").write_text(
        f'import Foundation\nlet inicio = URL(string: "http://127.0.0.1:{PORT}/entrar?t=x")!\n{cases}\n{cabeceras}\n{micro}\n')
    binary = work / "destino"
    built = subprocess.run(["swiftc", "-swift-version", "5", os.path.join(VENTANA, "Destino.swift"),
                            str(work / "main.swift"), "-o", str(binary)], capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    out = subprocess.run([str(binary)], capture_output=True, text=True, check=True).stdout.splitlines()
    return out[:len(DESTINOS)], out[len(DESTINOS):len(DESTINOS) + len(ADJUNTOS)], out[len(DESTINOS) + len(ADJUNTOS):]


@NEEDS_SWIFT
def test_each_link_goes_where_the_person_expects(decidir):
    got, _, _ = decidir
    assert [line.rsplit(" ", 1)[1] for line in got] == [expected for _, expected in DESTINOS]


@NEEDS_SWIFT
def test_content_disposition_classifies_attachments_for_download(decidir):
    _, got, _ = decidir
    assert got == [expected for _, expected in ADJUNTOS]


@NEEDS_SWIFT
def test_only_hunters_own_origin_gets_the_microphone_and_audio_alone(decidir):
    _, _, got = decidir
    assert got == [expected for *_, expected in MICROFONO]


# `busqueda --pdf` prints the same HTML documents.py gives Chrome.
CV = "# Ana Ficticia\n\n" + "".join(
    f"## Experiencia {i}\n\n- Built **synthetic** evaluation tools number {i}.\n- Led *fictional* team {i}.\n\n"
    for i in range(1, 26))

EXTRACT = """import PDFKit
import Foundation
let d = PDFDocument(url: URL(fileURLWithPath: CommandLine.arguments[1]))!
print(d.pageCount)
print(d.string ?? "")
"""


@pytest.fixture(scope="module")
def window_binary(tmp_path_factory):
    work = tmp_path_factory.mktemp("ventana")
    binary = work / "busqueda"
    built = subprocess.run(["swiftc", "-O", "-swift-version", "5"] + sorted(
        os.path.join(VENTANA, f) for f in os.listdir(VENTANA) if f.endswith(".swift")) + ["-o", str(binary)],
        capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    (work / "extraer.swift").write_text(EXTRACT)
    extract = work / "extraer"
    built = subprocess.run(["swiftc", str(work / "extraer.swift"), "-o", str(extract)], capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    return binary, extract


@NEEDS_SWIFT
def test_the_window_program_prints_selectable_multi_page_letter_pdfs_through_documents(window_binary, tmp_path, monkeypatch):
    binary, extract = window_binary
    monkeypatch.setattr(documents, "CHROMES", ())
    monkeypatch.setenv("BUSQUEDA_VENTANA", str(binary))
    target = tmp_path / "CV_Synthetic.pdf"
    documents.render_pdf(CV, target)
    data = target.read_bytes()
    assert data.startswith(b"%PDF-") and b"file://" not in data  # no browser footer with the page URL
    assert len(re.findall(rb"/Type\s*/Page[^s]", data)) == 3  # 25 sections do not fit on one page
    assert re.search(rb"/MediaBox\s*\[\s*0\s+0\s+612\s+792\s*\]", data)  # Letter, as @page asks
    pages, text = subprocess.run([str(extract), str(target)], capture_output=True, text=True, check=True).stdout.split("\n", 1)
    assert pages == "3"
    assert "Ana Ficticia" in text and "EXPERIENCIA 25" in text and "Built synthetic evaluation tools number 25." in text


@NEEDS_SWIFT
def test_a_pdf_cv_is_read_by_the_macs_own_reader_through_the_window_program_when_pdftotext_is_missing(window_binary, tmp_path, monkeypatch):
    """First-time plan (2): the PDF's text comes from PDFKit via `--texto`, with no window and no pdftotext."""
    binary, _ = window_binary
    monkeypatch.setattr(documents, "CHROMES", ())
    monkeypatch.setenv("BUSQUEDA_VENTANA", str(binary))
    monkeypatch.setattr(bank.shutil, "which", lambda _: None)
    cv = tmp_path / "CV.pdf"
    documents.render_pdf("# Lucía Prueba\n\nGerente de Operaciones\n\n## Habilidades\n\nSQL, Python, Excel\n", cv)
    text = bank.extract(cv)
    assert "Gerente de Operaciones" in text and "SQL, Python, Excel" in text
    draft = cv_profile.draft(str(cv))
    assert draft["titles"] == "Gerente de Operaciones: 25" and draft["skills"].splitlines() == ["SQL", "Python", "Excel"]
    broken = tmp_path / "roto.pdf"
    broken.write_bytes(b"%PDF-1.4 not really")
    with pytest.raises(ValueError, match="No pude leer el PDF"):
        bank.extract(broken)


@NEEDS_SWIFT
def test_the_window_program_fails_cleanly_on_a_missing_page(window_binary, tmp_path):
    binary, _ = window_binary
    out = tmp_path / "out.pdf"
    run = subprocess.run([str(binary), "--pdf", str(tmp_path / "absent.html"), str(out)], capture_output=True, timeout=60)
    assert run.returncode == 1 and not out.exists()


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

    yield type("S", (), {"port": port, "tmp": tmp_path, "servidor": staticmethod(servidor), "posts": posts})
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
    import json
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
    assert lines, (proc.returncode, out, err)
    done = subprocess.CompletedProcess(proc.args, proc.returncode, out, err)
    done.left = left
    got = json.loads(lines[0])
    assert got["enPantalla"] == 0, got  # no test window is on the screen of whoever runs the suite
    # Nor does it take their keyboard: a key typed into their own app would reach the scenario (Delete goes back a page).
    assert got["pidioFoco"] == 0, got
    return got, done




STAYS_ALIVE = 'echo "$LINK"\nexec "$VIVE"\n'  # prints the entry link, then keeps "serving"


@NEEDS_SWIFT
def test_links_in_the_real_window_go_to_the_browser_or_stay_inside(harness, site):
    got, _ = run_harness(harness, "enlaces", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["cargo"]
    # company pages in a new tab or the same one, the page's own «open in my browser» link and mailto
    assert got["externos"] == ["https://example.org/vacante", "https://example.org/otra",
                               f"http://127.0.0.1:{site.port}/entrar?t=otro", "mailto:alguien@example.com"]
    # javascript: ran nowhere, and a target=_blank link to Hunter's own page loads inside the window
    assert got["tituloTrasInterno"] == "Segunda" and got["urlTrasInterno"] == "/segunda"


@NEEDS_SWIFT
def test_the_title_bar_has_back_and_forward_arrows_that_dim_when_there_is_nowhere_to_go(harness, site):
    # Exactly the two arrows: no address bar, no tabs.
    got, _ = run_harness(harness, "flechas", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["cargo"] and got["enBarra"] == ["atras", "adelante"]
    # The hint copies the Ver item's own key, whatever the keyboard layout makes of it.
    assert got["ayudas"] == [f"Atrás (⌘{got['menuTeclas'][0].upper()})", f"Adelante (⌘{got['menuTeclas'][1].upper()})"]
    assert got["alAbrir"] == "00"                                   # first page: both dim
    assert got["fueASegunda"] and got["trasNavegar"] == "10"        # after navigating: only Back lit
    assert got["volvio"] and got["trasAtras"] == "01"               # Back pressed: home again, Forward lit
    assert got["avanzo"] and got["trasAdelante"] == "10"


@NEEDS_SWIFT
def test_the_ver_menu_items_still_navigate_and_the_swipe_stays_on(harness, site):
    got, _ = run_harness(harness, "atajos", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["fueASegunda"] and got["menuAtras"] and got["volvio"]
    assert got["menuAdelante"] and got["avanzo"] and got["gesto"]


@NEEDS_SWIFT
def test_a_download_replaces_an_existing_file_only_once_it_finished(harness, site):
    (site.tmp / "guardado.pdf").write_text("viejo")
    got, _ = run_harness(harness, "descarga", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["pidioGuardar"] == ["CV.pdf"] and got["guardo"] and got["contenido"] == "%PDF-nuevo"
    assert got["avisos"] == [] and got["siguePagina"] == "Inicio"  # the page stayed; nothing failed silently
    assert got["restos"] == []  # the replaced file was dropped only after it checked out; no hidden copy stays


@NEEDS_SWIFT
def test_exporting_data_into_an_icloud_folder_warns_and_saves_where_the_person_then_chooses(harness, site):
    """Intent: «si la carpeta se sube a iCloud (regla de instalar-icono.sh), avisa con «Elegir otra carpeta» por defecto»."""
    got, _ = run_harness(harness, "datos-icloud", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["pidioGuardar"] == ["Hunter-datos-2026-12-10.zip"] * 2 and got["avisoICloud"] == ["icloud"]
    assert got["guardoFuera"] and not got["guardoEnICloud"] and got["avisos"] == []


@NEEDS_SWIFT
def test_exporting_data_into_a_folder_iCloud_does_not_sync_saves_without_a_warning(harness, site):
    got, _ = run_harness(harness, "datos-sin-icloud", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["pidioGuardar"] == ["Hunter-datos-2026-12-10.zip"] and "avisoICloud" not in got and got["guardoFuera"]


@NEEDS_SWIFT
def test_a_downloaded_file_that_is_not_the_data_zip_is_never_questioned_about_icloud(harness, site):
    (site.tmp / "guardado.pdf").write_text("viejo")
    got, _ = run_harness(harness, "descarga", site.servidor(STAYS_ALIVE), site.tmp)
    assert "avisoICloud" not in got


@NEEDS_SWIFT
def test_a_chosen_folder_with_a_link_in_its_data_is_refused_but_code_and_links_elsewhere_are_not_looked_at(harness, site):
    """Intent: rechaza «enlaces o archivos especiales» before anything is read from a picked folder."""
    elegida = site.tmp / "elegida"
    (elegida / "data").mkdir(parents=True)
    (elegida / "data" / "a.txt").write_text("a")
    os.symlink("/etc/hosts", elegida / "data" / "enlace")
    limpia = site.tmp / "limpia"
    (limpia / "data").mkdir(parents=True)
    (limpia / "data" / "a.txt").write_text("a")
    (limpia / ".venv" / "bin").mkdir(parents=True)
    os.symlink("/usr/bin/python3", limpia / ".venv" / "bin" / "python")
    (limpia / "tooling").mkdir()
    os.symlink("/etc/hosts", limpia / "tooling" / "enlace")
    # What the Mac rebuilds or keeps for itself is never sent, so its links (bin/python of the transcription
    # environment) are no reason to refuse: built from datos_zip's own lists Ventana.primerNoRegular repeats those lists by hand, so a list that grows here fails this test until the Swift copy follows.
    for d in datos_zip.EXCLUDED_DIRS:
        (limpia / "data" / d / "bin").mkdir(parents=True)
        os.symlink("/usr/bin/python3", limpia / "data" / d / "bin" / "python")
    for name in ([f"x{suffix}" for suffix in datos_zip.EXCLUDED_SUFFIXES] + [f"{prefix}x" for prefix in datos_zip.EXCLUDED_PREFIXES]
                 + [".DS_Store"]):
        os.symlink("/etc/hosts", limpia / "data" / name)
    (limpia / "data" / "prellenado").mkdir()
    for rel in datos_zip.MACHINE_FILES:
        os.symlink("/etc/hosts", limpia / rel)
    got, _ = run_harness(harness, "carpeta-con-enlace", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["enlaceEnElegida"] == "data/enlace" and got["enlaceEnLimpia"] == ""
    assert got["importo"] == "" and len(got["avisos"]) == 1 and "enlace" in got["avisos"][0]


@NEEDS_SWIFT
def test_icloud_detection_follows_the_file_provider_mark_on_the_folder_or_a_parent(harness, site):
    """The real `carpetaEnICloud`, not the name check the other scenarios substitute; the mark is the one iCloud Drive sets."""
    (site.tmp / "marcada" / "hijo").mkdir(parents=True)
    (site.tmp / "libre").mkdir()
    marked = subprocess.run(["xattr", "-w", "com.apple.file-provider-domain-id", "com.apple.CloudDocs.iCloudDriveFileProvider",
                             str(site.tmp / "marcada")], capture_output=True, text=True)
    if marked.returncode:
        pytest.skip("this macOS refuses to set the file-provider attribute: " + marked.stderr.strip())
    got, _ = run_harness(harness, "icloud-deteccion", site.servidor(STAYS_ALIVE), site.tmp)
    assert (got["marcada"], got["hijoDeMarcada"], got["libre"]) == (True, True, False)


@NEEDS_SWIFT
def test_icloud_drive_and_its_app_folders_count_as_icloud_by_path_without_any_attribute(harness, site):
    """The approved part (1): warn when the folder goes to iCloud. A real Mac marks neither iCloud Drive nor Pages' folder."""
    got, _ = run_harness(harness, "icloud-raiz", site.servidor(STAYS_ALIVE), site.tmp)
    assert (got["driveRaiz"], got["driveHijo"], got["appPages"], got["parecida"], got["libre"]) == (True, True, True, False, False)


@NEEDS_SWIFT
def test_a_download_never_replaces_a_file_the_person_did_not_confirm_replacing(harness, site):
    got, _ = run_harness(harness, "descarga-aparece", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["habiaParcial"] and got["avisaron"] and got["contenido"] == "ajeno" and got["restos"] == []  # kept theirs, left no partial file


@NEEDS_SWIFT
def test_a_download_never_replaces_a_different_file_put_in_place_of_the_confirmed_one(harness, site):
    (site.tmp / "guardado.pdf").write_text("viejo")
    got, _ = run_harness(harness, "descarga-sustituido", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["habiaParcial"] and got["avisaron"] and got["contenido"] == "ajeno" and got["restos"] == []


@NEEDS_SWIFT
def test_a_foreign_file_that_takes_the_temporary_name_during_recovery_is_never_deleted(harness, site):
    """A program that takes the temporary name freed by the replacement keeps its file when the recovery fails."""
    (site.tmp / "guardado.pdf").write_text("viejo")
    got, _ = run_harness(harness, "descarga-recuperacion", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["habiaParcial"] and got["avisaron"] and got["temporal"], got
    assert got["intruso"] == "intruso", got  # still there, under the name the other program gave it
    assert any(r.startswith(".guardado.pdf.hunter-previo-") for r in got["restos"]), got  # a hidden backup name exists; this does not check its bytes


@NEEDS_SWIFT
def test_a_foreign_file_that_takes_the_final_name_while_the_displaced_file_is_restored_is_never_overwritten(harness, site):
    """The displaced file is restored by a rename that fails instead of replacing whatever took its place."""
    (site.tmp / "guardado.pdf").write_text("viejo")
    got, _ = run_harness(harness, "descarga-destino-ocupado", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["habiaParcial"] and got["avisaron"], got
    assert got["contenido"] == "ocupante", got
    assert got["previos"] == ["ajeno"], got  # the displaced file is kept under its hidden backup name


@NEEDS_SWIFT
def test_a_file_that_landed_after_the_panel_confirmed_is_never_replaced(harness, site):
    got, _ = run_harness(harness, "descarga-aparece-antes", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["avisaron"] and got["contenido"] == "ajeno"


@NEEDS_SWIFT
def test_the_save_panel_vouches_only_for_the_file_its_replace_alert_covered(harness, site):
    """Confirming one replacement never covers a different file that appeared meanwhile."""
    got, _ = run_harness(harness, "confirmacion", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["estable"] and got["cambiado"] and got["sinLectura"], got
    assert got["sinIdentificador"] and got["conIdentificador"], got  # no file identifier: never a match, so never a replacement


@NEEDS_SWIFT
def test_quitting_during_a_download_leaves_no_partial_file(harness, site):
    got, _ = run_harness(harness, "descarga-en-curso", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["habiaParcial"] and got["restos"] == []


@NEEDS_SWIFT
def test_importing_a_file_through_the_real_open_panel_path(harness, site):
    got, _ = run_harness(harness, "importar", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["pidioArchivo"] == ["si"] and got["importo"]


@NEEDS_SWIFT
def test_closing_hides_the_window_dock_click_shows_it_and_cmd_q_leaves_the_server_running(harness, site):
    """Closing leaves Hunter in the Dock; the window only shows Hunter, so quitting never stops the server."""
    got, run = run_harness(harness, "cerrar", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["cargo"] and got["visibleTrasCerrar"] is False
    assert got["terminaAlCerrarUltima"] is False  # closing the last window must not quit Hunter
    assert got["visibleTrasDock"] is True and got["cmdW"] is True and got["visibleTrasCmdW"] is False
    assert run.returncode == 0 and got["cmdQ"] is True  # Cmd+Q through the real menu ended the window program
    assert run.left, "the launcher/server it started must still be running after Cmd+Q"


@NEEDS_SWIFT
def test_a_launcher_that_ends_without_a_link_shows_its_last_lines_without_the_token(harness, site):
    body = 'echo "app: GET /entrar?t=secreto123 HTTP/1.1"\necho "El detalle está en: /x/app.log"\nexit 1\n'
    got, _ = run_harness(harness, "sin-enlace", site.servidor(body), site.tmp)
    assert len(got["fallos"]) == 1 and "El detalle está en" in got["fallos"][0]
    assert "secreto123" not in got["fallos"][0] and "t=…" in got["fallos"][0]


@NEEDS_SWIFT
def test_a_launcher_that_never_answers_gets_a_deadline_not_an_empty_window(harness, site):
    got, _ = run_harness(harness, "sin-enlace", site.servidor('exec "$VIVE"\n'),
                         site.tmp, plazo=2)
    assert len(got["fallos"]) == 1 and "tardó demasiado" in got["fallos"][0]


@NEEDS_SWIFT
def test_a_launcher_that_reuses_a_running_server_and_exits_at_once_still_opens_the_page(harness, site):
    got, _ = run_harness(harness, "reuso", site.servidor('echo "$LINK"\nexit 0\n'), site.tmp)
    assert got["cargo"] and got["tituloDespues"] == "Inicio" and got["fallos"] == []


def test_the_cleanup_sees_an_orphan_of_a_scenario_ends_it_and_signals_nothing_else(tmp_path):
    """Owner of the harness cleanup: a double that outlives its parent is reported as left running, ends by
    its stop file, and a neighbouring process is never touched (nothing is signalled)."""
    vive = write_vive(tmp_path)
    env = {**os.environ, "HUNTER_LOCK": str(tmp_path / "vive.lock"), "HUNTER_STOP": str(tmp_path / "parar"),
           "HUNTER_READY": "1"}
    neighbour = subprocess.Popen(["sleep", "30"])
    try:
        assert not vive_held(tmp_path)
        parent = subprocess.Popen(["sh", "-c", f'"{vive}" &'], env=env, stdout=subprocess.PIPE, text=True)
        assert parent.wait(timeout=10) == 0  # the parent is gone
        with parent.stdout:
            assert parent.stdout.readline() == "ready\n"  # "" would mean the orphan ended before it held the lock
        assert stop_vive(tmp_path) is True
        assert not vive_held(tmp_path) and neighbour.poll() is None
    finally:
        neighbour.kill()
        neighbour.wait()


def test_a_double_that_starts_after_the_cleanup_began_still_ends(tmp_path):
    """The stop order outlives the cleanup, so a double not yet holding its lock cannot slip past it."""
    vive = write_vive(tmp_path)
    env = {**os.environ, "HUNTER_LOCK": str(tmp_path / "vive.lock"), "HUNTER_STOP": str(tmp_path / "parar")}
    late = subprocess.Popen(["sh", "-c", f'sleep 1; exec "{vive}"'], env=env)
    assert stop_vive(tmp_path) is False  # nothing holds the lock yet
    assert late.wait(timeout=15) == 0  # it starts, sees the stop order and ends by itself
    assert not vive_held(tmp_path)


# ── the complete window: opening, failure, Apagar, the 33 commands, size and the daily notice ──
CMD, SHIFT, OPT, CTRL = 1 << 20, 1 << 17, 1 << 19, 1 << 18

# "Menús en español", 33 órdenes, each with its shortcut. ⌘[ and ⌘] are read back by AppKit as ⌘{ and ⌘} on
# some keyboard layouts, so those two keys are compared as a pair.
MENUS = [
    ["Hunter", "Acerca de Hunter||0", "Buscar versión nueva…||0", f"Ajustes…|,|{CMD}", f"Ocultar Hunter|h|{CMD}",
     f"Ocultar otros|h|{CMD | OPT}", "Mostrar todo||0", "Apagar Hunter||0", f"Salir de Hunter|q|{CMD}"],
    ["Archivo", f"Mandar vacante|n|{CMD}", f"Cerrar ventana|w|{CMD}"],
    ["Edición", f"Deshacer|z|{CMD}", f"Rehacer|z|{CMD | SHIFT}", f"Cortar|x|{CMD}", f"Copiar|c|{CMD}", f"Pegar|v|{CMD}",
     f"Seleccionar todo|a|{CMD}", f"Buscar…|f|{CMD}", f"Buscar siguiente|g|{CMD}"],
    ["Ver", f"Atrás|[|{CMD}", f"Adelante|]|{CMD}", f"Recargar|r|{CMD}", f"Tamaño real|0|{CMD}", f"Acercar|+|{CMD}",
     f"Alejar|-|{CMD}", f"Pantalla completa|f|{CMD | CTRL}"],
    ["Ir", f"Oportunidades|1|{CMD}", f"Historial|2|{CMD}", f"Biblioteca|3|{CMD}"],
    ["Ventana", f"Minimizar|m|{CMD}", "Zoom||0", "Traer todo al frente||0"],
    ["Ayuda", "Guía de Hunter||0", "Ver el registro||0"],
]
LAYOUT_PAIR = {"[": "{", "]": "}"}


def _remove_harness_plist(suite):
    # `defaults delete` leaves an empty plist behind, so remove the harness's own file too.
    try:
        os.unlink(os.path.expanduser(f"~/Library/Preferences/{suite}.plist"))
    except FileNotFoundError:
        pass


@pytest.fixture(scope="module", autouse=True)
def _forget_harness_defaults():
    """The harness keeps text size and the Cmd+Q note in a defaults domain per scenario folder; none outlives the module."""
    yield
    for suite in USED_SUITES:
        subprocess.run(["defaults", "delete", suite], capture_output=True)
        _remove_harness_plist(suite)


USED_SUITES = set()
_run_harness = run_harness


def run_harness(harness, scenario, servidor, folder, plazo=None, timeout=60, nombre=None):  # noqa: F811 - records the domain to forget
    USED_SUITES.add("hunter-harness-" + folder.name)
    return _run_harness(harness, scenario, servidor, folder, plazo, timeout, nombre)


def test_harness_cleanup_removes_its_empty_plist_without_touching_other_preferences(tmp_path, monkeypatch):
    """Window-harness cleanup: `defaults delete` leaves a 42-byte plist; remove only the harness's own file."""
    preferences = tmp_path / "Library" / "Preferences"
    preferences.mkdir(parents=True)
    harness_plist = preferences / "hunter-harness-scenario.plist"
    harness_plist.write_bytes(plistlib.dumps({}))
    unrelated = preferences / "another-app.plist"
    unrelated.write_bytes(b"keep")
    monkeypatch.setenv("HOME", str(tmp_path))
    _remove_harness_plist("hunter-harness-scenario")
    _remove_harness_plist("hunter-harness-scenario")  # a domain that wrote no plist is also clean
    assert not harness_plist.exists()
    assert unrelated.read_bytes() == b"keep"


def _palettes(css):
    """A sheet's roles by name: its first :root block (light), then the one under prefers-color-scheme:dark."""
    light = re.search(r":root\{([^}]*)\}", css).group(1)
    dark = re.search(r"@media \(prefers-color-scheme:dark\)\{:root\{([^}]*)\}", css).group(1)
    return [dict(re.findall(r"(--[\w-]+):([^;]+)", block)) for block in (light, dark)]


@NEEDS_SWIFT
def test_opening_shows_hunter_is_opening_within_half_a_second_in_the_apps_colors_light_and_dark(harness, site):
    got, _ = run_harness(harness, "apertura", site.servidor('exec "$VIVE"\n'), site.tmp)
    assert got["aparecio"] and "Abriendo Hunter…" in got["cuerpo"]
    assert 0 <= got["cpu"] < 0.5, got  # wall time is recorded in got["segundos"] but depends on how busy the Mac is
    # The page's colors and the window behind it are ui_base.CSS's in both appearances, so nothing flashes or changes palette
    for sufijo, palette in zip(("Claro", "Oscuro"), _palettes(ui_base.CSS)):
        colores = json.loads(got["colores" + sufijo])
        assert {"--bg", "--apply"} <= colores.keys() and colores == {k: palette.get(k) for k in colores}, sufijo
        r, g, b = (int(palette["--bg"][i:i + 2], 16) for i in (1, 3, 5))
        assert got["fondo" + sufijo] == f"rgb({r}, {g}, {b})" and got["ventana" + sufijo] == f"{r},{g},{b}", sufijo
    assert got["ajustesActivo"] is False and got["registroActivo"] is True  # nothing to navigate yet; the log is always there


@NEEDS_SWIFT
def test_a_server_that_does_not_start_is_explained_in_the_same_window_and_retry_and_log_work(harness, site):
    log = site.tmp / "app.log"
    body = (f'if [ -f "{site.tmp}/segunda-vez" ]; then echo "$LINK"; exec "$VIVE"; fi\n'
            f'echo "app: GET /entrar?t=secreto123 HTTP/1.1"\necho "El detalle está en: {log}"\nexit 1\n')
    got, _ = run_harness(harness, "fallo", site.servidor(body), site.tmp)
    assert got["titulo"] == "No se pudo abrir Hunter" and "El detalle está en" in got["cuerpo"]
    assert "secreto123" not in got["cuerpo"] and got["botones"] == "Reintentar|Ver el registro"
    assert got["archivos"] == [str(log)]  # «Ver el registro» opens the file the launcher named
    assert got["reabrio"] is True  # «Reintentar» started it again in the same window


@NEEDS_SWIFT
def test_after_apagar_the_window_says_hunter_is_off_and_turns_it_on_again_without_owning_the_server(harness, site):
    got, run = run_harness(harness, "apagado", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["cargo"] and got["apagoPagina"] and "Hunter está apagado" in got["cuerpoApagado"]
    assert got["botonApagado"] == "Encender de nuevo" and got["menuApagarActivo"] is False
    assert got["reencendio"] is True and got["menuApagarActivoDespues"] is True
    # The page's own button and the menu command reached the same route of the server, each once.
    assert got["menu"] is True and got["apagoMenu"] and got["confirmo"] == ["si"]
    assert site.posts == ["/apagar", "/apagar"]
    assert got["intentosPorPagina"] == 0  # a Hunter page cannot press the state pages' buttons
    assert run.left, "the window must not stop the launcher it started"


@NEEDS_SWIFT
def test_back_from_hunter_is_off_never_shows_a_page_of_the_server_that_was_turned_off(harness, site):
    """Bug: Back, ⌘[ or Delete from «Hunter está apagado» showed WebKit's copy of the page before it, whose server no
    longer answered; Back from the first page after Encender de nuevo led to the off page again."""
    got, _ = run_harness(harness, "atras-apagado", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["cargo"] and got["apago"]
    nowhere = {"flecha": False, "menu": False, "puede": False}  # arrow and Ver ▸ Atrás dim; Delete and the swipe have no page
    assert got["enApagado"] == nowhere, got
    assert got["dejoApagado"] is False and got["botonTrasAtras"] == "Encender de nuevo", got
    assert got["reencendio"] and got["enInicio"] == nowhere and got["dejoInicio"] is False, got
    assert site.posts == ["/apagar"]


@NEEDS_SWIFT
def test_the_menu_bar_has_the_33_spanish_commands_with_their_shortcuts_and_every_one_has_something_to_act_on(harness, site):
    got, _ = run_harness(harness, "menus", site.servidor(STAYS_ALIVE), site.tmp)
    seen = got["menus"]
    assert sum(len(m) - 1 for m in seen) == 33

    def norm(rows):
        return [[r.replace("|{|", "|[|").replace("|}|", "|]|") for r in m] for m in rows]
    assert norm(seen) == MENUS
    assert got["menuVentana"] == "Ventana" and got["menuAyuda"] == "Ayuda"
    assert got["repetidas"] == [] and got["sinDestino"] == []


@NEEDS_SWIFT
def test_cmd_1_to_3_open_the_three_moments(harness, site):
    got, _ = run_harness(harness, "ir", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["cargo"] and [got["tecla" + c] for c in "231"] == [True] * 3
    assert got["rutas"] == ["/historial", "/biblioteca", "/"]


@NEEDS_SWIFT
def test_hunter_commands_reach_the_same_routes_as_the_pages_buttons(harness, site):
    from tooling.version import REPO
    got, _ = run_harness(harness, "acciones", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["cargo"] and got["acerca"] == ["si"] and got["externos"] == [got["guiaUrl"]]
    assert got["guiaUrl"] == f"https://github.com/{REPO}#readme"
    assert got["archivos"] == [str(site.tmp / "app.log")]  # asked of the launcher: `servidor --log`
    assert got["hoja"] and got["enAjustes"] and got["tituloVersion"]  # ⌘N opened the sheet, ⌘, Ajustes, the check
    assert site.posts == ["/ajustes/buscar-version"]


@NEEDS_SWIFT
def test_the_window_never_goes_under_480_by_600(harness, site):
    got, _ = run_harness(harness, "minimo", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["contentMinSize"] == "480x600"  # what limits the person's dragging
    ancho, alto = (int(n) for n in got["frameChico"].split("x"))
    assert ancho == 100 and alto < 600  # a restored frame comes back through setFrame, unchecked...
    assert got["trasRespetar"] == "480x600"  # ...so the window raises it to the minimum


@NEEDS_SWIFT
def test_text_size_steps_stops_at_its_limits_and_is_remembered_by_the_next_launch(harness, site):
    got, _ = run_harness(harness, "zoom", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["inicial"] == 1.0 and got["acercar"] and got["alAcercar"] == 1.25 and got["guardado"] == 1.25
    assert got["alAlejar"] == 1.1 and got["alReal"] == 1.0
    assert got["maximo"] == 3.0 and got["acercarActivoEnMaximo"] is False and got["quedo"] == 2.0
    again, _ = run_harness(harness, "zoom-guardado", site.servidor(STAYS_ALIVE), site.tmp)
    assert again["alAbrir"] == 2.0


@NEEDS_SWIFT
def test_the_first_quit_says_hunter_stays_on_and_later_ones_do_not(harness, site):
    first, _ = run_harness(harness, "salir", site.servidor(STAYS_ALIVE), site.tmp)
    assert first["primera"] and first["segunda"] and len(first["notasDeSalida"]) == 1
    assert "sigue" in first["notasDeSalida"][0] and "Apagar Hunter" in first["notasDeSalida"][0]
    again, _ = run_harness(harness, "salir-guardado", site.servidor(STAYS_ALIVE), site.tmp)
    assert again["otraVez"] and again.get("notasDeSalida", []) == []


@NEEDS_SWIFT
@pytest.mark.parametrize("scenario", ["quit-no-answer", "quit-no-answer-signal"])
def test_a_page_that_never_answers_delays_the_quit_only_until_the_deadline(harness, site, scenario):
    """Before quitting, the window waits for the decisions a page still holds (tests/test_ventana_deck.py); a page or
    server that does not answer must not keep Hunter from quitting, by Cmd+Q or by a stop signal."""
    got, run = run_harness(harness, scenario, site.servidor(STAYS_ALIVE), site.tmp)
    marks = {}
    for line in run.stdout.splitlines():
        if line.startswith(('{"asked"', '{"ended"')):
            marks.update(json.loads(line))
    assert got["cargo"] and run.returncode == 0, run.stderr[-2000:]
    assert 4.5 <= marks["ended"] - marks["asked"] < 10, marks  # the deadline is 5 s
    assert run.left, "quitting the window must leave the server running"


@NEEDS_SWIFT
def test_quitting_when_no_server_was_started_gives_no_stays_on_note(harness, site):
    got, _ = run_harness(harness, "salir-sin-servidor", site.servidor("exit 1\n"), site.tmp)
    assert got["sale"] and got.get("notasDeSalida", []) == []


@NEEDS_SWIFT
def test_a_tapped_daily_notice_opens_decidir_even_while_the_first_page_is_still_loading(harness, site):
    got, _ = run_harness(harness, "aviso", site.servidor('sleep 1\necho "$LINK"\nexec "$VIVE"\n'), site.tmp)
    assert got["cargo"] and got["ajeno"] == ""  # a notice that names another page is not followed


@NEEDS_SWIFT
def test_find_selects_the_text_goes_on_with_the_next_and_says_when_it_is_not_there(harness, site):
    got, _ = run_harness(harness, "buscar", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["buscar"] is True and got["seleccion"] == "interna" and got["otraSeleccion"]
    assert got["pedidos"] == [""]  # ⌘G reused the text instead of asking again
    assert got["sinResultado"] and "zzz-no-existe" in got["avisos"][0]
