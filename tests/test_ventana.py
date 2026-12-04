"""tooling/ventana: Hunter's own window.

Link decisions run in a Swift program compiled from Destino.swift alone; printing runs the real
window binary in its headless `--pdf` mode (a borderless off-screen WebKit view, no Dock icon).
The in-process harness (tests/ventana_harness) opens the real `Ventana` window, which is centered
and shown on screen while a scenario runs (accessory policy: no Dock icon), with the browser
opener, panels and alerts replaced by recorders. No test opens a browser or asks for a click.
"""
import os
import re
import shutil
import subprocess
import sys

import pytest

import tooling.documents as documents

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENTANA = os.path.join(ROOT, "tooling", "ventana")
NEEDS_SWIFT = pytest.mark.skipif(not (sys.platform == "darwin" and shutil.which("swiftc")),
                                 reason="needs macOS and swiftc")

# "los enlaces externos abren en el navegador"; Hunter's own pages stay in the window.
DESTINOS = [
    # (link, expected)
    ("http://127.0.0.1:8094/decidir", "dentro"),
    ("http://127.0.0.1:8094/documentos/archivo?k=a&ruta=CV%2Fcv.pdf", "dentro"),
    ("http://localhost:8094/decidir", "navegador"),   # not the host the server handed out
    ("http://127.0.0.1:9999/decidir", "navegador"),   # another program on loopback
    ("https://127.0.0.1:8094/decidir", "navegador"),
    ("https://boards.greenhouse.io/acme/jobs/1", "navegador"),
    ("http://127.0.0.1.evil.example/entrar", "navegador"),
    ("mailto:alguien@example.com", "navegador"),
    ("javascript:alert(1)", "ignorar"),
    ("file:///etc/passwd", "ignorar"),
    ("x-apple.systempreferences:com.apple.preference.security", "ignorar"),
    ("about:blank", "dentro"),
]
ADJUNTOS = [("attachment; filename=\"CV.pdf\"", "true"), ("Attachment", "true"),
            ("inline; filename*=UTF-8''CV.pdf", "false"), (None, "false")]


@pytest.fixture(scope="module")
def decidir(tmp_path_factory):
    work = tmp_path_factory.mktemp("destino")
    cases = "\n".join(f'print("{url}", Destino.para(URL(string: "{url}")!, inicio: inicio))' for url, _ in DESTINOS)
    cabeceras = "\n".join(f'print(Destino.esAdjunto({"nil" if c is None else "#" + chr(34) + c + chr(34) + "#"}))'
                          for c, _ in ADJUNTOS)
    (work / "main.swift").write_text(
        f'import Foundation\nlet inicio = URL(string: "http://127.0.0.1:8094/entrar?t=x")!\n{cases}\n{cabeceras}\n')
    binary = work / "destino"
    built = subprocess.run(["swiftc", "-swift-version", "5", os.path.join(VENTANA, "Destino.swift"),
                            str(work / "main.swift"), "-o", str(binary)], capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    out = subprocess.run([str(binary)], capture_output=True, text=True, check=True).stdout.splitlines()
    return out[:len(DESTINOS)], out[len(DESTINOS):]


@NEEDS_SWIFT
def test_each_link_goes_where_the_person_expects(decidir):
    got, _ = decidir
    assert [line.rsplit(" ", 1)[1] for line in got] == [expected for _, expected in DESTINOS]


@NEEDS_SWIFT
def test_content_disposition_classifies_attachments_for_download(decidir):
    _, got = decidir
    assert got == [expected for _, expected in ADJUNTOS]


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
<a id=adj href="/cv.pdf">cv</a><a id=lento href="/lento.pdf">lento</a>
<input type=file id=f><div id=out></div>
<script>document.getElementById('f').onchange=async e=>{const f=e.target.files[0];
document.getElementById('out').textContent=f.name+':'+(await f.text()).trim()}</script>"""


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    work = tmp_path_factory.mktemp("harness")
    binary = work / "harness"
    built = subprocess.run(["swiftc", "-O", "-swift-version", "5", os.path.join(VENTANA, "Destino.swift"),
                            os.path.join(VENTANA, "Ventana.swift"), HARNESS, "-o", str(binary)],
                           capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    return binary


@pytest.fixture
def site(tmp_path):
    """A loopback site standing in for Hunter's server, and a fake `servidor` that points the window at it."""
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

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
            routes = {"/": ("text/html", PAGE, {}), "/segunda": ("text/html", "<title>Segunda</title>", {}),
                      "/cv.pdf": ("application/pdf", "%PDF-nuevo", {"Content-Disposition": 'attachment; filename="CV.pdf"'})}
            ctype, body, extra = routes.get(self.path.split("?")[0], ("text/html", "<title>Entrada</title>", {}))
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body.encode())

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    (tmp_path / "importar.csv").write_text("a,b\n")

    def servidor(body):
        path = tmp_path / "servidor"
        (tmp_path / "vive.py").write_text(VIVE_PY)
        path.write_text("#!/bin/sh\n" f'LINK="http://127.0.0.1:{port}/entrar?t=secreto123"\n'
                        f'export HUNTER_LOCK="{tmp_path / "vive.lock"}" HUNTER_STOP="{tmp_path / "parar"}"\n'
                        f'VIVE="{sys.executable} {tmp_path / "vive.py"}"\n' + body)
        path.chmod(0o755)
        return path

    yield type("S", (), {"port": port, "tmp": tmp_path, "servidor": staticmethod(servidor)})
    server.shutdown()



# What the launcher doubles keep running instead of `sleep`: it holds a shared lock for as long as it lives
# and ends by itself when the stop file appears. The cleanup then needs no pid and signals nothing: it
# asks the doubles to end, and what is still running is read from the lock the kernel releases on exit.
VIVE_PY = """import fcntl, os, time
lock = open(os.environ["HUNTER_LOCK"], "a")
fcntl.flock(lock, fcntl.LOCK_SH)
end = time.time() + 120
while not os.path.exists(os.environ["HUNTER_STOP"]) and time.time() < end:
    time.sleep(0.05)
"""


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


def run_harness(harness, scenario, servidor, folder, plazo=None, timeout=60):
    """Runs one scenario and returns its JSON and the process; `run.left` is whether a launcher double the
    scenario started was still running when the window program ended (the window never stops the server
    it started). The doubles are then ended by their own stop file; no process is signalled by number."""
    import json
    proc = subprocess.Popen([str(harness), scenario, str(servidor), str(folder), *([str(plazo)] if plazo else [])],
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
    return json.loads(lines[0]), done




STAYS_ALIVE = 'echo "$LINK"\nexec $VIVE\n'  # prints the entry link, then keeps "serving"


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
def test_a_download_replaces_an_existing_file_only_once_it_finished(harness, site):
    (site.tmp / "guardado.pdf").write_text("viejo")
    got, _ = run_harness(harness, "descarga", site.servidor(STAYS_ALIVE), site.tmp)
    assert got["pidioGuardar"] == ["CV.pdf"] and got["guardo"] and got["contenido"] == "%PDF-nuevo"
    assert got["avisos"] == [] and got["siguePagina"] == "Inicio"  # the page stayed; nothing failed silently
    assert got["restos"] == []  # the replaced file was dropped only after it checked out; no hidden copy stays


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
    got, _ = run_harness(harness, "sin-enlace", site.servidor("exec $VIVE\n"),
                         site.tmp, plazo=2)
    assert len(got["fallos"]) == 1 and "tardó demasiado" in got["fallos"][0]


@NEEDS_SWIFT
def test_a_launcher_that_reuses_a_running_server_and_exits_at_once_still_opens_the_page(harness, site):
    got, _ = run_harness(harness, "reuso", site.servidor('echo "$LINK"\nexit 0\n'), site.tmp)
    assert got["cargo"] and got["tituloDespues"] == "Inicio" and got["fallos"] == []


def test_the_cleanup_sees_an_orphan_of_a_scenario_ends_it_and_signals_nothing_else(tmp_path):
    """Owner of the harness cleanup: a double that outlives its parent is reported as left running, ends by
    its stop file, and a neighbouring process is never touched (nothing is signalled)."""
    (tmp_path / "vive.py").write_text(VIVE_PY)
    env = {**os.environ, "HUNTER_LOCK": str(tmp_path / "vive.lock"), "HUNTER_STOP": str(tmp_path / "parar")}
    neighbour = subprocess.Popen(["sleep", "30"])
    try:
        assert not vive_held(tmp_path)
        subprocess.run(["sh", "-c", f"{sys.executable} {tmp_path / 'vive.py'} & sleep 0.5"], env=env, timeout=10)  # the parent is gone
        assert stop_vive(tmp_path) is True
        assert not vive_held(tmp_path) and neighbour.poll() is None
    finally:
        neighbour.kill()
        neighbour.wait()


def test_a_double_that_starts_after_the_cleanup_began_still_ends(tmp_path):
    """The stop order outlives the cleanup, so a double not yet holding its lock cannot slip past it."""
    import time
    (tmp_path / "vive.py").write_text(VIVE_PY)
    env = {**os.environ, "HUNTER_LOCK": str(tmp_path / "vive.lock"), "HUNTER_STOP": str(tmp_path / "parar")}
    late = subprocess.Popen(["sh", "-c", f"sleep 1; exec {sys.executable} {tmp_path / 'vive.py'}"], env=env)
    assert stop_vive(tmp_path) is False  # nothing holds the lock yet
    assert late.wait(timeout=15) == 0  # it starts, sees the stop order and ends by itself
    assert not vive_held(tmp_path)
