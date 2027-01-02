"""«Llenar en Hunter» in the real window program: a real WKWebView form window (tests/ventana_harness) placed off every
display, against the real server on synthetic data and the synthetic pages of tests/fixtures/prellenado.

Intent (the approved plan for the form window): the window fills a role's application page on load with form.js only
with a pass, once per page load; Submit and every field prefill leaves stay the person's (no submit, no click outside
`press()`); the page cannot reach the bridge; linkedin.com, other schemes and downloads open nothing, and «Abrir en
Chrome» hands the page on screen to the default browser. The employer's page is a loopback fixture: the harness maps it
onto the employer address the server knows the role by, and nothing reaches the internet or the person's WebKit store.
"""
import base64
import hashlib
import http.server
import json
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from email.parser import BytesParser
from email.policy import default as email_policy
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.support_formulario_ui import PDF, credential
from tests.support_prefill import FIXTURES, FORM_URL
from tests.support_privacidad import assert_files_clean, assert_no_leak, leaks
from tests.support_ventana import _remove_harness_plist, run_harness, write_vive
from tooling import app_core, documents, envio_auto, envio_ui, formulario_ui, portales, portales_ui, prefill, prefill_ui

pytestmark = pytest.mark.skipif(not (sys.platform == "darwin" and shutil.which("swiftc")), reason="needs macOS and swiftc")

LINKS = """<!doctype html><meta charset=utf-8><title>Enlaces</title>
<a id=linkedin href="https://www.linkedin.com/jobs/view/1/">LinkedIn</a>
<a id=http href="http://example.org/vacante">http</a>
<a id=mailto href="mailto:alguien@example.com">correo</a>
<a id=archivo href="file:///etc/hosts">archivo</a>
<a id=descarga href="/cv.pdf">descarga</a>
<a id=salto href="/salto">redirige a LinkedIn</a>
<a id=otraVentana href="https://www.linkedin.com/jobs/view/2/" target=_blank>otra ventana</a>
<a id=bien href="/bien.html">bien</a>"""

UNLISTED = "https://careers.fictional.example/jobs/program-lead"
FIELDS = ('<label for=first_name>First Name</label><input id=first_name type=text>'
          '<label for=email>Email</label><input id=email type=email>')


def frames_page(own_form):
    """An employer page outside the known systems: its own form (or none), then a third party's chat widget after two
    seconds and the role's own Greenhouse form after four, so the widget always asks first."""
    return ("<!doctype html><meta charset=utf-8><title>Careers</title><h1>Program Lead</h1>" + (FIELDS if own_form else "") +
            "<script>for (const [s, ms] of [['/widget.html', 2000], ['/greenhouse.html', 4000]]) setTimeout(() => {"
            " const f = document.createElement('iframe'); f.src = s; document.body.append(f); }, ms)</script>")


WIDGET = "<!doctype html><meta charset=utf-8><title>Chat</title>" + FIELDS.replace("First Name", "Your name")
# A page that never stops changing, whose form appears 2.5 seconds after load.
LATE = ("<!doctype html><meta charset=utf-8><title>Late</title><h1>Senior Program Manager</h1><span id=tick>0</span>"
        "<script>let n = 0; setInterval(() => { document.getElementById('tick').textContent = ++n; }, 100);"
        " setTimeout(() => { document.body.insertAdjacentHTML('beforeend', '" + FIELDS + "'); }, 2500);</script>")
CONFIRMATION_PATH = urlsplit(FORM_URL).path + "/confirmacion"
# The browser submits these named controls itself. Keep the page's click counters out of the application body.
QUIET = """<!doctype html><meta charset=utf-8><title>Senior Program Manager, Operations</title>
<form method="post" enctype="multipart/form-data" action="@RECEIVER@">
<label>First Name<input name="first_name" required></label>
<label>Email<input name="email" type="email" required></label>
<label>Resume/CV<input name="resume" type="file" required></label>
<button type="submit">Submit application</button></form>
<script>
window.submitted = 0; window.clickLog = []; window.uploads = []; window.clicked = 0;
addEventListener('click', e => { window.clicked++; window.clickLog.push(e.target.textContent.trim()); }, true);
addEventListener('change', e => { if (e.target.type === 'file') window.uploads.push(e.target.files.length); });
addEventListener('submit', () => { sessionStorage.observed = JSON.stringify([++window.submitted, window.clickLog, typeof HunterEnviar]); });
</script>"""
# A Greenhouse form whose CV field is the browser's own control, wide enough that WebKit shortens no name, as an employer
# page may show it (the known Greenhouse page hides it behind its own Attach button).
CURRICULUM = ("<!doctype html><meta charset=utf-8><title>Apply</title><style>label, button { display: block; margin: 1.2em 0 .4em }</style>"
              "<h1>Senior Program Manager, Operations</h1>"
              "<form id=application-form><label for=first_name>First Name</label><input id=first_name type=text>"
              "<label for=email>Email</label><input id=email type=email>"
              "<label for=resume>Resume/CV</label><input id=resume type=file accept=.pdf style='width:30em'>"
              "<button type=submit>Submit application</button></form><script src=/harness.js></script>")
# The same form whose CV field the page filled itself before Hunter's fill, as a site that restores an earlier upload may.
OCCUPIED = CURRICULUM + ("<script>const t = new DataTransfer();"
                         " t.items.add(new File(['%PDF-1.4 restored by the page'], 'CV_Ana_Ficticia.pdf', {type: 'application/pdf'}));"
                         " const r = document.getElementById('resume'); r.files = t.files; r.dispatchEvent(new Event('change', {bubbles: true}));</script>")
# A form that posts into another frame keeps the original page available for resume and a real GET reload.
MANUAL = QUIET.replace('<form method=', '<iframe hidden name="answer"></iframe><form target="answer" method=')
PAGES = {"/curriculum-ocupado.html": OCCUPIED, "/manual.html": MANUAL, "/silenciosa.html": QUIET, "/enlaces.html": LINKS, "/curriculum.html": CURRICULUM, "/marcos.html": frames_page(True), "/marcos-vacia.html": frames_page(False), "/widget.html": WIDGET, "/tarde.html": LATE}


class Receiver:
    """What the employer's server would receive, kept by the test: every POST with its fields, and any other request."""

    def __init__(self):
        self.posts, self.others = [], []


@pytest.fixture
def receiver():
    """A server on loopback only that answers a send with a confirmation page and keeps what reached it. Nothing else of the
    sending scenarios can leave the Mac: the window under test is told to reach loopback and nothing more."""
    got = Receiver()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            message = BytesParser(policy=email_policy).parsebytes(
                b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw)
            fields = []
            for part in message.iter_parts():
                name = part.get_param("name", header="content-disposition")
                fields.append((name, (part.get_filename(), part.get_payload(decode=True)) if part.get_filename() else part.get_content()))
            receipt = json.loads(got.receipt.read_text()) if got.receipt.is_file() else []
            got.posts.append({"path": self.path, "fields": fields, "receipt": receipt})
            body = b"<!doctype html><meta charset=utf-8><title>Gracias</title><p>Thank you for applying</p>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            got.others.append(self.path)
            self.send_response(404)
            self.end_headers()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    got.base = f"http://127.0.0.1:{server.server_address[1]}"
    assert server.server_address[0] == "127.0.0.1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield got
    server.shutdown()
    server.server_close()


@pytest.fixture
def employer(tmp_path, receiver):
    """The employer's site: the fixture pages, plus the links page, an attachment and a redirect to LinkedIn."""
    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(FIXTURES), **k)

        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path in PAGES:
                body = PAGES[self.path].replace("@RECEIVER@", receiver.base + CONFIRMATION_PATH).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/bien.html":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"<title>Bien</title>")
            elif self.path == "/cv.pdf":
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", 'attachment; filename="CV.pdf"')
                self.end_headers()
                self.wfile.write(b"%PDF-1.4 x")
            elif self.path == "/salto":
                self.send_response(302)
                self.send_header("Location", "https://www.linkedin.com/jobs/view/3/")
                self.end_headers()
            else:
                super().do_GET()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def window(harness, running, role, employer, tmp_path, monkeypatch, scenario, page="greenhouse.html", logical=FORM_URL,
           confirm="si", receiver=None, grant_path=None, rename=False, main_window=False):
    """Run one scenario of the form window; -> (the harness record, the server's fill calls). `confirm` is the person's
    answer when the window asks whether to fill a page off the role's site."""
    calls = []
    real = prefill_ui.Views.fill_plan

    def counted(self, path, row, system, url, body, version="", **kept):
        calls.append((row["key"], system, url))
        plan = real(self, path, row, system, url, body, version, **kept)
        # Translate just the recognized vacancy destination at the fixture boundary, never the form at submit time.
        if receiver and plan.get("vacancy") == {"destinations": [FORM_URL]}:
            plan["vacancy"] = {"destinations": [receiver.base + CONFIRMATION_PATH]}
        return plan
    monkeypatch.setattr(prefill_ui.Views, "fill_plan", counted)
    if receiver:
        receiver.receipt = documents.role_root(app_core.find_row(role, running.targets)) / ".envio.json"
    if grant_path:
        monkeypatch.setenv("HUNTER_FORM_GRANT_PATH", grant_path)
    if rename:
        monkeypatch.setenv("HUNTER_FORM_RENAME", "1")
    monkeypatch.setenv("HUNTER_FORM_BASE", employer)
    monkeypatch.setenv("HUNTER_FORM_KEY", role)
    monkeypatch.setenv("HUNTER_FORM_PAGE", page)
    monkeypatch.setenv("HUNTER_FORM_LOGICAL", logical)
    monkeypatch.setenv("HUNTER_FORM_EMBEDDED", FORM_URL)
    monkeypatch.setenv("HUNTER_FORM_CONFIRM", confirm)
    (tmp_path / "senal").mkdir(exist_ok=True)
    monkeypatch.setenv("HUNTER_FORM_SENAL", str(tmp_path / "senal"))
    link = f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}&v={credential(running)}"
    servidor = tmp_path / "servidor"
    servidor.write_text(f'#!/bin/sh\n[ "$1" = "--log" ] && {{ echo "{tmp_path / "app.log"}"; exit 0; }}\n'
                        f'[ "$1" = "--canal" ] && exit 0\n'
                        f'export HUNTER_LOCK="{tmp_path / "vive.lock"}" HUNTER_STOP="{tmp_path / "parar"}"\n'
                        f'VIVE="{write_vive(tmp_path)}"\necho "{link}"\nexec "$VIVE"\n')
    servidor.chmod(0o755)
    try:
        got, _ = run_harness(harness, scenario, servidor, tmp_path, timeout=120)
    finally:
        subprocess.run(["defaults", "delete", "hunter-harness-" + tmp_path.name], capture_output=True)
        _remove_harness_plist("hunter-harness-" + tmp_path.name)
    opened = bool(got["credencial"] and (main_window or got["abierta"]))  # the `&v=` of the launcher line reached the window, which opened the form
    assert opened
    return got, calls


def page_state(got, key):
    values, counters = got[key]
    return json.loads(values), counters.split("|")


@pytest.mark.parametrize("page", ["greenhouse.html", "greenhouse-menus.html"])
def test_the_window_fills_the_page_on_load_with_the_pass_and_submits_nothing(harness, running, role, employer, tmp_path, monkeypatch, page):
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-llena", page)
    assert got["lleno"] and got["alCargarPanel"], got
    assert got["titulo"] == "Hunter · Example Co · Senior Program Manager, Operations"
    values, (submitted, clicked, click_log, uploads) = page_state(got, "alCargar")
    assert values["first_name"] == "Ana" and values["last_name"] == "Ficticia" and values["email"] == "ana@example.com"
    assert values["candidate-location"] == "Ciudad de México, México" or page == "greenhouse-menus.html"
    assert submitted == "0"  # nothing submitted, by the page's own submit counter
    clicks = json.loads(click_log)
    assert "Submit application" not in clicks and "Attach" not in clicks  # no button outside press()'s labelled questions
    if page == "greenhouse.html":
        assert clicked == "0" and clicks == [] and uploads == "1"  # the one CV, attached without any click
    assert calls == [(role, "greenhouse", FORM_URL)]
    row = app_core.find_row(role, running.targets)
    receipt, = prefill.receipts(row)
    assert receipt["url"] == FORM_URL and receipt["file"]["name"] == "CV_Ana_Ficticia.pdf"
    assert row["status"] == "To Apply"  # filling says nothing about sending


def test_the_cv_field_shows_the_pdfs_own_name_and_its_copy_leaves_with_the_window(harness, running, role, employer, tmp_path, monkeypatch):
    """Intent: a person reviewing the filled form before Submit sees the CV's own name in a CV field the page shows, never
    com.apple.WebKit.WebContent.xpc, which an older WebKit (macOS 15's) paints for a file a page script made. The PDF goes
    in through WebKit's own file chooser, answered by the window with a private copy and no panel; the copy goes when the
    window closes, and one a crashed Hunter left goes with the first copy made. The pictures stay in the test's folder."""
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-cv", "curriculum.html")
    assert got["lleno"], got
    assert got["paneles"] == ["CV_Ana_Ficticia.pdf"] and "pidioArchivo" not in got, got  # the copy answered; no panel was shown
    text = got["textoDelCampo"]  # what WebKit painted beside the button, read from a picture of the field
    assert "Ficticia" in text and "xpc" not in text.lower() and "webcontent" not in text.lower().replace(" ", ""), text
    uploads = json.loads(got["subidas"])  # what the page's own change handler read: the PDF, once
    assert [(u["field"], u["name"], u["type"], u["head"]) for u in uploads] == [("resume", "CV_Ana_Ficticia.pdf", "application/pdf", "%PDF-")]
    assert got["copias"] == [". 700", "* 700", "*/CV_Ana_Ficticia.pdf 600"], got
    assert got["otrasCarpetas"] == [False, True, True], got  # a crashed Hunter's copy went; a running one's and another app's stay
    assert got["copiasDespues"] == [] and got["carpetaDespues"] is False, got
    values, (submitted, clicked, click_log, _) = page_state(got, "alCargar")
    assert values["first_name"] == "Ana" and values["email"] == "ana@example.com"
    assert (submitted, clicked, json.loads(click_log)) == ("0", "0", [])  # the chooser opened without a click; nothing sent
    assert len(calls) == 1


def test_a_cv_field_the_page_already_filled_keeps_its_file_and_no_copy_of_the_cv_is_written(harness, running, role, employer, tmp_path, monkeypatch):
    """Intent: the window writes its private copy of the CV only when it hands the CV to a field. A field that already holds a
    file gets no picker from the bridge, so no copy of the CV reaches the Mac's disk and the page's own file stays."""
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-cv-ocupado", "curriculum-ocupado.html")
    assert got["lleno"], got
    assert "paneles" not in got and "pidioArchivo" not in got, got  # no file panel was asked for, Hunter's or the person's
    assert got["carpeta"] is False and got["copias"] == [], got
    uploads = json.loads(got["subidas"])  # what the page's own change handler read: its own file, once
    assert [(u["field"], u["name"], u["size"]) for u in uploads] == [("resume", "CV_Ana_Ficticia.pdf", 29)], uploads
    assert got["enElCampo"] == "1|CV_Ana_Ficticia.pdf|29", got


def test_quitting_hunter_with_a_form_window_open_removes_the_copy_of_the_cv(harness, running, role, employer, tmp_path, monkeypatch):
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-cv-salir", "curriculum.html")
    assert got["paneles"] == ["CV_Ana_Ficticia.pdf"] and got["copias"][-1] == "*/CV_Ana_Ficticia.pdf 600", got
    assert got["copiasDespues"] == [] and got["carpetaDespues"] is False, got


def test_a_second_press_for_the_same_role_brings_the_open_window_forward_and_fills_nothing_again(harness, running, role, employer, tmp_path, monkeypatch):
    """SCR-1162: two presses made 2 windows and one fill receipt each. A fresh form window also starts with both arrows dim."""
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-dos-veces")
    assert got["lleno"], got
    assert got["flechasAlAbrir"] == [False, False], got  # no history yet: Atrás and Adelante are dimmed
    assert got["ventanasTrasPulsar"] == 1 and got["mismaVentana"] and got["alFrente"], got
    assert len(calls) == 1 and len(prefill.receipts(app_core.find_row(role, running.targets))) == 1


def test_without_a_pass_the_page_stays_empty_and_nothing_is_recorded(harness, running, role, employer, tmp_path, monkeypatch):
    monkeypatch.setattr(running.app.passes, "grant", lambda key: None)  # the person never pressed the button
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-sin-pase")
    values, (submitted, clicked, _, uploads) = page_state(got, "alCargar")
    assert not got["alCargarPanel"] and all(v == "" for v in values.values()), got
    assert (submitted, clicked, uploads) == ("0", "0", "0")
    assert calls == []  # the bridge asked, and the server refused before planning
    assert not prefill.receipts(app_core.find_row(role, running.targets))


def test_a_frame_of_someone_else_gets_nothing_and_the_roles_own_framed_form_fills_after_the_page(harness, running, role, employer, tmp_path, monkeypatch):
    """On an employer page outside the known systems the page's own form fills from the top frame, a widget framed from
    another host gets nothing, and the role's own Greenhouse form framed in still fills once after the page."""
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-marcos", "marcos.html", UNLISTED)
    assert got["lleno"] and got["marcos"] == "2", got
    # The page's own form fills (top frame) after the yes to its host, which is off the role's Greenhouse posting; the
    # widget's frame is refused before planning and asks nothing; the role's Greenhouse form fills through the second fill.
    assert got["preguntoPor"] == ["careers.fictional.example"]
    assert calls == [(role, prefill.ANY_SYSTEM, UNLISTED), (role, "greenhouse", FORM_URL)]


def test_a_no_to_an_off_site_page_fills_nothing_there_and_the_roles_own_framed_form_still_fills(harness, running, role, employer, tmp_path, monkeypatch):
    """Intent: the security review's finding that a page off the posting's site took the pass. The window names the host
    in its own dialog; after a no the page gets nothing and the unspent pass still serves the role's own form."""
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-marcos", "marcos.html", UNLISTED,
                        confirm="no")
    assert got["preguntoPor"] == ["careers.fictional.example"] and got["marcos"] == "2", got
    assert calls == [(role, "greenhouse", FORM_URL)]


def test_a_widget_frame_never_takes_the_pass_even_when_the_page_has_no_form_of_its_own(harness, running, role, employer, tmp_path, monkeypatch):
    """Without a form in the top frame nothing else spends the pass first: a widget marked as the main frame would take it."""
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-marcos", "marcos-vacia.html", UNLISTED)
    assert got["marcos"] == "2", got
    assert calls == [(role, "greenhouse", FORM_URL)]


def test_a_form_that_appears_late_on_a_page_that_keeps_changing_still_fills(harness, running, role, employer, tmp_path, monkeypatch):
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-tarde", "tarde.html")
    assert got["lleno"], got
    values, _ = page_state(got, "alCargar")
    assert values["first_name"] == "Ana" and values["email"] == "ana@example.com"
    assert len(calls) == 1


def test_an_employer_page_in_the_window_is_refused_the_microphone(harness, running, role, employer, tmp_path, monkeypatch):
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-microfono")
    assert got["microfono"] == "NotAllowedError: Hunter no deja que una página de una empresa use el micrófono ni la cámara.", got
    assert got["delegado"] is True, got  # the delegate's .deny stays as the second guard


def test_closing_the_window_asks_whether_you_sent_it_and_changes_no_stage(harness, running, role, employer, tmp_path, monkeypatch):
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-cierra")
    assert got["ventanas"] == 0 and got["despues"][0] == "/vacante", got
    assert f"k={role}" in got["despues"][1].replace("%3A", ":") and "paso=3" in got["despues"][1]
    assert app_core.find_row(role, running.targets)["status"] == "To Apply"


def test_closing_the_window_never_drops_text_typed_and_not_saved_in_the_main_window(harness, running, role, employer, tmp_path, monkeypatch):
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-cierra-con-texto")
    assert got["ventanas"] == 0 and got["despues"][0] == got["antes"], got  # the page stayed where it was


def test_reload_neither_refills_before_a_click_nor_retries_after_manual_submit(harness, running, role, employer, receiver, tmp_path, monkeypatch):
    with monkeypatch.context() as local:
        got, calls = window(harness, running, role, employer, tmp_path, local, "formulario-recarga")
    assert got["alCargarPanel"] and got["cargaNueva"], got
    values, _ = page_state(got, "trasRecargar")
    assert not got["trasRecargarPanel"] and all(v == "" for v in values.values()), got  # the reloaded page is as the employer sent it
    assert len(calls) == 1 and len(prefill.receipts(app_core.find_row(role, running.targets))) == 1
    assert running.app.passes.expires(role) is None

    monkeypatch.setattr(envio_auto, "DIR", tmp_path / "envio")
    assert not envio_auto.WITHDRAWAL_PROVEN and envio_auto.live(role, time.time()) is None
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "envio-manual", "manual.html", receiver=receiver)
    assert got.get("newLoad") and calls == [(role, "greenhouse", FORM_URL)], got
    assert json.loads(got["manualSubmit"]) == [1, ["Submit application"], "undefined"], got
    for stage, words in (("afterClick", "Resultado desconocido"), ("afterResume", "Ya pulsaste Enviar"), ("afterReload", "Ya pulsaste Enviar")):
        text = got[stage]
        assert words in text and "No lo repitas" in text, text
        assert all(invite not in text for invite in ("No se envió nada", "pulsa Enviar", "lista para tu clic")), text
    received_fields(got, receiver)  # the one POST reached the employer; Hunter keeps no copy of it
    assert not receiver.others and not envio_auto.attempts() and envio_auto.live(role, time.time()) is None
    entry, = envio_auto.registro()
    assert entry["key"] == role and entry["by"] == "persona"
    assert "sent" not in entry and "sent_click" not in entry
    assert entry["unknown"] and not entry["confirmed"] and envio_auto.unlock_progress("greenhouse") == (0, 0)
    assert entry["changed"] == 0  # a complete measure: no field of the person's was corrected
    status, _, page = running.browser.get(f"/envio?k={role}")
    assert status == 200 and "No pude saber si llegó" in page and "/envio/permitir" not in page
    assert "Lo que el formulario tenía al preparar tu envío" not in page and "First Name: Ana" not in page
    assert app_core.find_row(role, running.targets)["status"] == "To Apply"


def test_a_question_the_site_renamed_reaches_hunter_through_the_window_as_an_unmeasured_click(harness, running, role, employer, receiver, tmp_path, monkeypatch):
    """Intent: «zero fields the person changed»: a question the page renamed is no correction and no clean sample, also through the window program."""
    monkeypatch.setattr(envio_auto, "DIR", tmp_path / "envio")
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "envio-manual", "manual.html", receiver=receiver, rename=True)
    assert got.get("newLoad"), got
    entry, = envio_auto.registro()
    assert entry["by"] == "persona" and entry["unknown"] and entry["changed"] is None
    assert envio_auto.unlock_progress("greenhouse") == (0, 0)


def test_the_page_cannot_reach_the_bridge_or_the_fill_scripts(harness, running, role, employer, tmp_path, monkeypatch):
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-mundos")
    assert got["mundoDeLaPagina"] == "undefined|undefined|undefined|undefined|undefined"  # no handler in the page's world: not even WebKit's `webkit` object
    assert got["mundoPropio"] == "object|object|undefined|object"  # the named world has the fill script, the bridge (an interface) and the native handler; the advance script installs only on a Workday tenant's host, which this page's is not
    assert got["intentoDeLaPagina"] == "sin-puente"
    assert len(calls) == 1  # the page's own attempt asked the server for nothing: only the bridge's one fill happened


def test_linkedin_other_schemes_downloads_and_redirects_open_nothing_and_chrome_gets_the_current_page(harness, running, role, employer, tmp_path, monkeypatch):
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-enlaces")
    assert got["controlPositivo"][1] == f"{employer}/bien.html", got  # a click that is allowed does navigate
    for link, now, title in got["tras"]:
        assert now == "igual" and title == "Enlaces", (link, now, title)  # every refused click left the page where it was
    assert got["ventanas"] == 1 and calls == []
    assert got["externos"] == [f"{employer}/bien.html"]  # nothing opened itself; only «Abrir en Chrome» handed the page on
    assert got["avisos"] == []  # the window told the person nothing: a refused link is silent


RULE = [
    ("https://job-boards.greenhouse.io/exampleco/jobs/4001001", True), ("https://jobs.lever.co/samplecorp/abc/apply", True),
    ("https://www.linkedin.com/jobs/view/1/", False), ("https://LINKEDIN.com./jobs", False), ("https://uk.linkedin.com/x", False),
    ("https://notlinkedin.com/x", True), ("http://jobs.lever.co/samplecorp/abc", False), ("mailto:a@b.co", False),
    ("javascript:alert(1)", False), ("file:///etc/hosts", False), ("https://user:pw@jobs.lever.co/x", False)]


QUESTION_DRIVER = """import AppKit
_ = NSApplication.shared
let a = PreguntaDeSitio.alerta(sitio: "careers.fictional.example", texto: "")
print(a.messageText)
for b in a.buttons { print(b.title + "|" + (b.keyEquivalent == "\\r" ? "return" : b.keyEquivalent.isEmpty ? "no key" : "other key")) }
print(PreguntaDeSitio.llena(.alertFirstButtonReturn), PreguntaDeSitio.llena(.alertSecondButtonReturn))
"""


def test_return_in_the_off_site_question_answers_no_and_only_a_click_fills(tmp_path):
    # Intent: the decision that a stray Return, or a page reloading to ask again while the pass lasts, never says yes to
    # sending the person's data to a host off the posting; only a click on «Llenar aquí» fills.
    (tmp_path / "main.swift").write_text(QUESTION_DRIVER)
    question = Path(__file__).resolve().parent.parent / "tooling" / "ventana" / "PreguntaDeSitio.swift"
    binary = tmp_path / "question"
    built = subprocess.run(["swiftc", "-swift-version", "5", str(question), str(tmp_path / "main.swift"), "-o", str(binary)],
                           capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    shown = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60).stdout.splitlines()
    assert shown == ["¿Llenar tus datos en careers.fictional.example?", "No llenar|return", "Llenar aquí|no key", "false true"]


def test_the_window_rule_is_https_only_and_never_linkedin(tmp_path):
    cases = "\n".join(f'print(DestinoFormulario.permite(URL(string: "{url}")!))' for url, _ in RULE)
    (tmp_path / "main.swift").write_text("import Foundation\n" + cases + "\n")
    destino = Path(__file__).resolve().parent.parent / "tooling" / "ventana" / "Destino.swift"
    binary = tmp_path / "check"
    built = subprocess.run(["swiftc", "-swift-version", "5", str(destino), str(tmp_path / "main.swift"), "-o", str(binary)],
                           capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    answers = subprocess.run([str(binary)], capture_output=True, text=True).stdout.split()
    assert answers == [str(allowed).lower() for _, allowed in RULE]


def earn_sending(monkeypatch, tmp_path):
    """A private permit store, and a system that already earned the right to send (20 applications of the person's own)."""
    monkeypatch.setattr(envio_auto, "DIR", tmp_path / "envio")
    monkeypatch.setattr(envio_auto, "WITHDRAWAL_PROVEN", True)  # exercise only the isolated press mechanics
    for i in range(20):
        key = f"https://example.test/greenhouse/{i}"
        envio_auto.record_application(key, "greenhouse", "persona", 0, 1000.0 + i, load="form")
        assert envio_auto.confirm_application(key, "thanks", 1001.0 + i)


def grant(running, role):
    """The person's own click on «Dar permiso» of the role's page, through the real door."""
    b = running.browser
    vista = re.search(r'name="vista" value="([0-9a-f]{64})"', b.get(f"/envio?k={role}")[2]).group(1)
    status, headers, _ = b.post("/envio/permitir", {"csrf": b.csrf(), "k": role, "vista": vista})
    location = urlsplit(headers["Location"])
    assert status == 303 and location.path == "/envio" and parse_qs(location.query) == {"k": [role], "abrir": ["1"]}
    return headers["Location"]


def received_fields(got, receiver):
    assert len(receiver.posts) == 1, json.dumps(got, default=str)
    post, = receiver.posts
    assert post["path"] == CONFIRMATION_PATH
    assert post["fields"] == [("first_name", "Ana"), ("email", "ana@example.com"), ("resume", ("CV_Ana_Ficticia.pdf", PDF))]
    name, raw = post["fields"][-1][1]
    return [*post["fields"][:-1], ("resume", f"{name}|{len(raw)}|{hashlib.sha256(raw).hexdigest()}")]


def assert_sent_once(got, receiver, role):
    """One POST reached the receiver, from the press of the one final button alone, with the answers of the form."""
    travelled = received_fields(got, receiver)
    receipt, = receiver.posts[0]["receipt"]
    assert [(field["name"], field["value"]) for field in receipt["sent"]] == travelled
    assert json.loads(got["observed"]) == [1, ["Submit application"], "undefined"], got
    assert receiver.others == [], receiver.others  # the page's own confirmation is the only thing the window asked of it
    attempt, = envio_auto.attempts()
    assert attempt["key"] == role and attempt["outcome"] == "desconocida", attempt  # the answer page is a later load: nothing ties it to the press
    assert envio_auto.live(role, time.time()) is None  # single use
    assert got["presiono"] and got["trasEnviar"] == [CONFIRMATION_PATH, "1"], got
    # Reload and Back on the answer to a send never send it again, and the answer is still what the window shows.
    assert got["trasRecargar"] == [CONFIRMATION_PATH, "1"] and got["cargaIgual"], got
    assert got["trasVolver"] == [CONFIRMATION_PATH, "1"] and got["trasAdelante"][0] == "/bien.html", got  # Back shows the answer, never posts it again
    assert got["avisos"] == ["Esta página es la respuesta a un envío. Hunter no repite la solicitud."], got


def test_with_a_live_permit_the_window_asks_runs_the_script_and_presses_the_one_final_button_once(harness, running, role, employer, receiver, tmp_path, monkeypatch):
    """Intent (the permit's whole path in the real window): the bridge asks once after the fill, the server answers with the
    press script for this load, the window runs it in its own world, and exactly one click reaches the page's final button."""
    earn_sending(monkeypatch, tmp_path)
    redirect = grant(running, role)
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "envio-permiso", "silenciosa.html", receiver=receiver, grant_path=redirect)
    assert got["lleno"], got
    assert_sent_once(got, receiver, role)


def test_with_no_permit_the_server_stays_silent_and_the_window_clicks_nothing(harness, running, role, employer, receiver, tmp_path, monkeypatch):
    earn_sending(monkeypatch, tmp_path)
    with monkeypatch.context() as local:
        got, _ = window(harness, running, role, employer, tmp_path, local, "envio-sin-permiso", "silenciosa.html", receiver=receiver)
    assert got["lleno"], got
    values, (submitted, clicked, click_log, _) = page_state(got, "alFinal")
    assert values["first_name"] == "Ana" and (submitted, clicked) == ("0", "0") and json.loads(click_log) == [], got
    assert got["envioNativo"] == "undefined" and got["envioEnLaPagina"] == "undefined", got  # no script ever came back
    assert envio_auto.attempts() == [] and receiver.posts == [] and receiver.others == []

    # Now grant the permit but lose the response after the server has armed the attempt.
    respond = formulario_ui.Views._json

    def disconnect(self, h, status, **data):
        if h.path == "/llenar/ventana/clic" and data.get("ok"):
            h.close_connection = True
            h.connection.shutdown(socket.SHUT_RDWR)
            return
        return respond(self, h, status, **data)

    monkeypatch.setattr(formulario_ui.Views, "_json", disconnect)
    redirect = grant(running, role)
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "envio-rechazo", "silenciosa.html", receiver=receiver, grant_path=redirect)
    assert_unknown(got["panelTexto"])
    attempt, = envio_auto.attempts()
    assert attempt["armed"] and attempt["outcome"] == "desconocida" and not receiver.posts and not receiver.others


def test_a_permit_given_while_the_window_is_open_is_found_when_the_window_comes_forward_without_any_timer(harness, running, role, employer, receiver, tmp_path, monkeypatch):
    earn_sending(monkeypatch, tmp_path)
    asked = []
    real = envio_ui.Views.enviar

    def counted(self, body):
        asked.append(body.get("reading") is not None)
        return real(self, body)
    monkeypatch.setattr(envio_ui.Views, "enviar", counted)
    quiet_asks = []

    def give_it_after_a_quiet_while():
        marker = tmp_path / "senal" / "lleno"
        for _ in range(600):
            if marker.exists():
                break
            time.sleep(0.1)
        time.sleep(12)  # long enough for any timer of the bridge to have asked again
        quiet_asks.extend(asked)
        grant(running, role)
        (tmp_path / "senal" / "permiso").write_bytes(b"")
    giver = threading.Thread(target=give_it_after_a_quiet_while, daemon=True)
    giver.start()
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "envio-reanuda", "silenciosa.html", receiver=receiver)
    giver.join(timeout=30)
    assert quiet_asks == [False, False], quiet_asks  # the early ask that leaves with the fill, then the one after it; no permit, so silence and no timer asks again
    assert got["lleno"] and got["permisoDado"], got
    assert_sent_once(got, receiver, role)


def assert_unknown(text):
    assert "No pude saber si el envío llegó. No lo repitas" in text, text
    assert all(line not in text for line in ("Hunter no envió", "No se envió nada", "Queda lista para tu clic", "pulsa Enviar")), text


def test_a_refused_send_says_why_in_the_window_and_clicks_nothing(harness, running, role, employer, receiver, tmp_path, monkeypatch):
    def panel(redirect=None):
        with monkeypatch.context() as local:
            got, _ = window(harness, running, role, employer, tmp_path, local, "envio-rechazo", "silenciosa.html", receiver=receiver, grant_path=redirect)
        assert not receiver.posts and not receiver.others
        return got["panelTexto"]

    monkeypatch.setattr(envio_auto, "DIR", tmp_path / "envio")
    redirect = grant(running, role)  # the shipped switch stays off: the window follows the real grant and still presses nothing
    assert envio_auto.VERDICTS["retirada"] in panel(redirect)
    assert envio_auto.live(role, time.time()) and not envio_auto.attempts()
    monkeypatch.setattr(envio_auto, "WITHDRAWAL_PROVEN", True)
    assert envio_auto.VERDICTS["sin_ganar"].format(mine=0, need=envio_auto.UNLOCK_SYSTEM) in panel()
    earn_sending(monkeypatch, tmp_path)

    def cannot_write(*args):
        raise OSError("No space left")

    with monkeypatch.context() as local:
        local.setattr(envio_auto, "write_receipt", cannot_write)
        text = panel()
        assert "Hunter no envió: No pude guardar el recibo del envío." in text and text.count("Queda lista para tu clic.") == 1, text
    grant(running, role)
    script = tmp_path / "invalid.js"
    script.write_text("throw new Error('test');")
    monkeypatch.setattr(envio_ui, "ENVIAR_JS", script)
    assert_unknown(panel())


POSTING = "https://exampleco.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Process-Analyst_JR-9"
OTHER_POSTING = "https://exampleco.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Other-Role_JR-77"


def advance_window(harness, running, role, employer, tmp_path, monkeypatch, case, address=POSTING + "/apply/autofillWithResume",
                   scenario="formulario-cv-avanza"):
    """The form window on a replica of a Workday application that answers `address` (WebKit's own simulated load: no network, no
    account), the role saved with the link POSTING and a saved answer to the menu. -> the harness record."""
    import sqlite3
    from tests.support_respuestas_ventana import BASE
    b = running.browser
    if case != "sin-menu":  # that case leaves the menu with no saved answer
        assert b.post(BASE, {"csrf": b.csrf(), "demo_gender": "prefer_not"})[0] == 303
    sqlite3.connect(running.db).execute("UPDATE opportunities SET url=? WHERE key=?", (POSTING, role)).connection.commit()
    if scenario == "formulario-adelanta":  # the person pressed «Adelantar» on the walk with this role next
        running.app.adelanto.start([role], "")
    html = tmp_path / "workday-nativo.html"
    source = (FIXTURES / "workday-nativo.html").read_text(encoding="utf-8")
    html.write_text(source.replace("@CASO@", case).replace("@HARNESS@", (FIXTURES / "harness.js").read_text(encoding="utf-8")), encoding="utf-8")
    monkeypatch.setenv("HUNTER_AVANZA_HTML", str(html))
    monkeypatch.setenv("HUNTER_AVANZA_URL", address)
    monkeypatch.setenv("HUNTER_AVANZA_CASO", case)
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, scenario, logical=address)
    assert got["replica"], got  # the replica was read: the window never loads the tenant's real address
    return got


def test_the_window_fills_a_workday_replica_and_presses_save_and_continue_twice_up_to_review(harness, running, role, employer, tmp_path, monkeypatch):
    """From «Llenar en Hunter» on the chosen vacancy's Workday step, Hunter hands over the
    CV, fills the step, answers the menu from the saved answer and presses «Save and Continue» once per step; on Review it presses
    nothing, Submit is never pressed and editing from Review is never filled again. The replica is the window's own WebKit answering the
    Workday address; what this does not show is the real portal."""
    got = advance_window(harness, running, role, employer, tmp_path, monkeypatch, "dos-avances")
    assert got["lleno"] and got["llegoARevision"], got
    state = json.loads(got["enRevision"])
    assert state["paso"] == 3 and state["enviado"] == 0 and state["primero"] == "Ana" and state["genero"] == "I don't wish to answer", state
    assert [c for c in state["clicks"] if c == "Save and Continue"] == ["Save and Continue"] * 2 and "Submit" not in state["clicks"], state
    # The file the replica itself received through the page's own change handler, not inferred from the clicks.
    assert [(u["field"], u["name"], u["type"], u["head"]) for u in state["subidas"]] == [("file-upload-input-ref", "CV_Ana_Ficticia.pdf", "application/pdf", "%PDF-")], state
    after = json.loads(got["trasEditar"])
    # Editing from Review is the person's: a field the journey proved filled (LinkedIn), emptied after Edit, is not filled again, and nothing is pressed.
    assert after["paso"] == 2 and after["enviado"] == 0 and len(after["clicks"]) == len(state["clicks"]), after
    assert got["linkedinAntes"] == "https://www.linkedin.com/in/ana-ficticia" and got["linkedinTrasEditar"] == "" and got["apodoTrasEditar"] == "", got


def test_working_ahead_opens_the_role_behind_the_persons_windows_and_leaves_it_on_review(harness, running, role, employer, tmp_path, monkeypatch):
    """Intent (the approved plan, «Adelanta varias sin ti hasta Revisión»): with a role in the run, Hunter's window asks its server
    which role is next and opens that role's own Workday first step behind the person's windows, never taking the keyboard or
    bringing Hunter forward; it fills and presses «Save and Continue» up to Review, never Submit, and tells the server it is on
    Review. Closing a window the person never had in front asks nothing of the main window."""
    told = []
    report = running.app.adelanto.report
    monkeypatch.setattr(running.app.adelanto, "report", lambda key, word, n=0: told.append((key, word)) or report(key, word, n))
    got = advance_window(harness, running, role, employer, tmp_path, monkeypatch, "dos-avances", POSTING + "/apply/applyManually",
                         scenario="formulario-adelanta")
    assert got["direccion"] == POSTING + "/apply/applyManually" and got["adelantada"], got
    assert got["llegoARevision"] and got["informo"], got
    state = json.loads(got["enRevision"])
    assert state["paso"] == 3 and state["enviado"] == 0 and state["clicks"].count("Save and Continue") == 2 and "Submit" not in state["clicks"], state
    assert got["detras"] and not got["teclado"] and not got["mostrada"] and got["pidioFoco"] == 0, got
    assert told == [(role, "revision"), (role, "cerrada")] and got["paginaPrincipal"] == "/", (told, got)


def test_working_ahead_fills_a_single_page_form_behind_and_tells_lista_without_pressing_anything(harness, running, role, employer, tmp_path, monkeypatch):
    """Intent (the approved plan, «Los formularios de una página también se llenan detrás»): with a Greenhouse role in the run, the
    window, asked by Preparando's own page (never by native code), opens the role's form page behind the person's windows without
    taking the keyboard, fills it, tells the server «lista» and asks for the next role; nothing is pressed or sent. The replica is WebKit answering the form's address with the invented
    page: what this does not show is a real company page, which the person's own check covers."""
    import sqlite3
    sqlite3.connect(running.db).execute("UPDATE opportunities SET url=? WHERE key=?", (FORM_URL, role)).connection.commit()
    running.app.adelanto.start([role], "")
    told = []
    report = running.app.adelanto.report
    monkeypatch.setattr(running.app.adelanto, "report", lambda key, word, n=0: told.append((key, word)) or report(key, word, n))
    html = tmp_path / "greenhouse-lista.html"
    source = (FIXTURES / "greenhouse-lista.html").read_text(encoding="utf-8")
    html.write_text(source.replace('<script src="harness.js"></script>', "<script>" + (FIXTURES / "harness.js").read_text(encoding="utf-8") + "</script>"), encoding="utf-8")
    monkeypatch.setenv("HUNTER_AVANZA_HTML", str(html))
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-adelanta-pagina", logical=FORM_URL,
                    grant_path="/?carril=panorama&etapa=1")  # the press leaves the role queued; Preparando's page asks the window for it
    assert got["desdeLaPagina"] and got["replica"] and got["direccion"] == FORM_URL and got["adelantada"] and got["informo"], got
    values, counters = got["alFinal"]
    assert json.loads(values)["first_name"] == "Ana" and counters.split("|")[:2] == ["0", "0"] and json.loads(counters.split("|")[2]) == [], got
    assert got["detras"] and not got["teclado"] and not got["mostrada"], got
    assert told == [(role, "lista"), (role, "cerrada")] and got["paginaPrincipal"] == "/", (told, got)


@pytest.mark.parametrize("case, address", [
    ("otra-vacante", OTHER_POSTING + "/apply/autofillWithResume"),
    ("error", POSTING + "/apply/autofillWithResume"),
    ("sin-cambio", POSTING + "/apply/autofillWithResume"),
    ("ambiguo", POSTING + "/apply/autofillWithResume"),
    ("pregunta-nueva", POSTING + "/apply/autofillWithResume"),
    ("toca", POSTING + "/apply/autofillWithResume"),
    ("sin-menu", POSTING + "/apply/autofillWithResume"),
])
def test_on_the_workday_replica_hunter_keeps_its_hands_off_another_vacancy_an_error_a_second_action_a_new_question_or_your_key(
        harness, running, role, employer, tmp_path, monkeypatch, case, address):
    got = advance_window(harness, running, role, employer, tmp_path, monkeypatch, case, address)
    state = json.loads(got["final"])
    assert state["enviado"] == 0 and "Submit" not in state["clicks"], state
    assert got["lleno"], got  # the fill ran and the abstention was observed, not merely no click
    if case == "toca":  # the key reached the page before anything of Hunter's was written in the step
        assert state["tecla"] == {"trusted": True, "primero": ""}, state
        assert state["orden"] == ["tecla", "llena"] and state["primero"] == "Ana", state  # the key first, then the fill's own write
        # Every request the window made that carried the step's First Name was made after the key, observed in the window's own world.
        asked = [p for p in json.loads(got["peticiones"]) if p["primero"]]
        assert asked and all(p["t"] > state["tiempos"]["tecla"] for p in asked), got["peticiones"]
    if case == "sin-cambio":
        assert got["avisoImagen"] is True, got  # the picture of the notice was left for the visual check
    if case == "sin-menu":
        assert state["paso"] == 2 and [c for c in state["clicks"] if c == "Save and Continue"] == ["Save and Continue"], state  # step 2's menu has no saved answer: left to the person
        assert state["subidas"] and state["genero"] == "Select One", state
    elif case == "sin-cambio":
        assert [c for c in state["clicks"] if c == "Save and Continue"] == ["Save and Continue"] and state["paso"] == 1, state  # one press, never retried
        assert "la página no cambió" in got["panelFinal"] and "Comprobar ahora" in got["panelFinal"], got["panelFinal"]
    else:
        assert state["paso"] == 1 and "Save and Continue" not in state["clicks"], state
        if case != "toca":
            assert state["primero"] == "Ana", state  # the page was filled, yet nothing was pressed
# «Mis portales» and the sign-in (docs/prellenado.md): `security` is the suite's stub over a JSON file, never the real Keychain.
HOST = "acme.wd1.myworkdayjobs.com"
LOGIN = f"https://{HOST}/en-US/Acme/login"
SECRET = "Correct Horse 9 Battery!"
TYPED = 'Correct Horse "9" Battery!'  # what the scenarios type into Mis portales: quotes included


def workday_role(monkeypatch, stub, tmp_path, saved=True):
    """The fixture role applies at a fictional Workday company; the password is in the stub Keychain, as the window's native
    code keeps it (service of Hunter's own, the base64 of the value), and the host is saved on Hunter's side."""
    monkeypatch.setattr(prefill, "apply_url", lambda row: LOGIN)
    monkeypatch.setenv("HUNTER_SEGURIDAD", str(stub.bindir / "security"))
    if saved:
        portales.remember(HOST, "ana@example.com")
        (tmp_path / "stub-keychain.json").write_text(json.dumps({f"hunter.portal.{HOST}|ana@example.com": base64.b64encode(SECRET.encode()).decode()}))


def keychain_arguments(stub):
    """The arguments each `security` process was started with (what `ps` shows), as the stub logged them: the value, whatever its
    form, must never sit there. Its standard input (`calls()`) and the store are another channel and not observed by this."""
    return stub.argv()


def test_the_window_types_the_saved_password_after_touch_id_and_presses_sign_in_once(harness, running, role, employer, tmp_path, monkeypatch, stub_credential_store):
    workday_role(monkeypatch, stub_credential_store, tmp_path)
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "entrar-guardada", "entrar-harness.html", logical=LOGIN)
    # Every assertion below is over a plain fact: a failing one must not print the page's fields, the bodies or the store.
    asked = bool(got["touchId"])  # the person was asked once, before the value was read
    typed = json.loads(got["enviado"]) == [SECRET] and got["contadores"] == "1|0"  # what the page's own submit saw
    isolated = got["claveEnLaPagina"] == "undefined" and got["claveEnElMundoDelLlenado"] == "undefined"  # no other world sees the script
    observed = bool(keychain_arguments(stub_credential_store))  # the Keychain tool was started, and its arguments were seen
    quiet = observed and not leaks(keychain_arguments(stub_credential_store), SECRET)
    assert asked and typed and isolated and quiet
    assert portales.load()[HOST]["pausado"] is True  # the host was paused before the press: no second try without Reanudar
    assert [u["host"] for u in portales.uses()] == [HOST]


def test_a_refused_touch_id_and_another_company_type_nothing(harness, running, role, employer, tmp_path, monkeypatch, stub_credential_store):
    workday_role(monkeypatch, stub_credential_store, tmp_path)
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "entrar-cancela", "entrar-harness.html", logical=LOGIN)
    nothing = json.loads(got["campos"])["password"] == "" and got["contadores"] == "0|0"
    assert nothing
    assert "pausado" not in portales.load()[HOST]
    assert not any("find-generic-password" in call and "-w" in call for call in stub_credential_store.argv())  # no read
    other = tmp_path / "otro"
    other.mkdir()
    got, _ = window(harness, running, role, employer, other, monkeypatch, "entrar-otro-host", "entrar-harness.html",
                    logical="https://other.wd1.myworkdayjobs.com/en-US/Acme/login")
    nothing = json.loads(got["campos"])["password"] == "" and got["contadores"] == "0|0"  # the page's host is not the role's own
    assert nothing


REPLACED_KEY = f"hunter.portal.{HOST}|ana@example.com"
NEW_KEY = f"hunter.portal.{HOST}|bob@example.com"


def test_replacing_the_email_asks_touch_id_first_and_leaves_one_item_and_one_entry(harness, running, role, employer, tmp_path, monkeypatch, stub_credential_store):
    workday_role(monkeypatch, stub_credential_store, tmp_path)
    received = observe_server(monkeypatch)
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "portales-reemplaza", main_window=True)
    assert_no_leak(received, TYPED)  # the replacement's request never carries the password
    assert got["toques"] == 2 and "Guardada" in got["estado"]  # once before reading the old item, once before the read-back of the new one
    names = list(stub_credential_store.items())
    only_new = names == [NEW_KEY]  # the old email's item is gone, verified (names only: the store's values are never compared in an assert)
    assert only_new
    assert portales.load()[HOST]["cuenta"] == "bob@example.com"
    assert_no_leak(keychain_arguments(stub_credential_store), TYPED)


def test_replacing_for_the_same_email_is_never_announced_when_the_keychain_kept_the_old_value(harness, running, role, employer, tmp_path, monkeypatch, stub_credential_store):
    workday_role(monkeypatch, stub_credential_store, tmp_path)
    monkeypatch.setenv("STUB_KEYCHAIN_KEEP_OLD", "1")  # the write is accepted, the value does not change
    before = dict(stub_credential_store.items())
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "portales-reemplaza-igual", main_window=True)
    announced = "Guardada" in got["estado"]
    refused = "No pude guardarla" in got["estado"] and "sigue como estaba" in got["estado"]  # the save's own refusal, not the waiting line
    assert not announced and refused
    # The window did try the update and read the item back to verify it: the line is the outcome of that attempt, not of an earlier refusal.
    commands = [call[0] for call in stub_credential_store.calls() if call]
    update = next((i for i, call in enumerate(stub_credential_store.calls()) if call and call[0] == "add-generic-password" and "-U" in call), None)
    verified = update is not None and any(call and call[0] == "find-generic-password" and "-w" in call for call in stub_credential_store.calls()[update + 1:])
    assert commands and verified
    unchanged = stub_credential_store.items() == before  # the previous pair stays (value compared, never printed)
    assert unchanged and portales.load()[HOST]["cuenta"] == "ana@example.com"


def test_a_refused_touch_id_on_a_replacement_reads_and_changes_nothing(harness, running, role, employer, tmp_path, monkeypatch, stub_credential_store):
    workday_role(monkeypatch, stub_credential_store, tmp_path)
    before = dict(stub_credential_store.items())
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "portales-niega", main_window=True)
    assert got["toques"] == 1 and "Cancelaste" in got["estado"]
    unchanged = stub_credential_store.items() == before
    assert unchanged and portales.load()[HOST]["cuenta"] == "ana@example.com"
    assert not any("find-generic-password" in call and "-w" in call for call in stub_credential_store.argv())


def test_mis_portales_saves_lists_and_forgets_through_the_window_and_the_password_never_reaches_python(harness, running, role, employer, tmp_path, monkeypatch, stub_credential_store):
    workday_role(monkeypatch, stub_credential_store, tmp_path, saved=False)
    received = observe_server(monkeypatch)
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "portales-guardar", main_window=True)
    assert_no_leak(received, TYPED)  # the save's request never carries the password
    cleared = got["claveTrasGuardar"] == "" and "Guardada" in got["estado"] and HOST in got["lista"]  # the field is empty again, a fact and not its value
    assert cleared
    assert HOST not in got["listaTrasOlvidar"]  # Olvidar deleted the Keychain item, then the entry
    emptied = stub_credential_store.items() == {}
    assert emptied
    assert portales.load() == {}
    assert_no_leak(keychain_arguments(stub_credential_store), TYPED)
    assert_files_clean([p for p in tmp_path.rglob("*") if p.is_file() and p.name != "stub-keychain.log"], TYPED)


def test_a_portal_forgotten_while_touch_id_is_answered_is_never_typed(harness, running, role, employer, tmp_path, monkeypatch, stub_credential_store):
    workday_role(monkeypatch, stub_credential_store, tmp_path)
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "entrar-revoca", "entrar-harness.html", logical=LOGIN)
    nothing = json.loads(got["campos"])["password"] == "" and got["contadores"] == "0|0"  # the reservation was refused: nothing typed or pressed
    assert nothing
    assert HOST not in portales.load()
    assert [u["outcome"] for u in portales.uses()] == ["retirada"]  # the person is told, nothing was typed
    # The portal then goes on to another page: the line waits there, visible, and no click was made on either page.
    assert got["segundoDocumento"] == "siguiente", "the second document of the portal never loaded"
    assert "dejó de estar vigente" in got["avisoSiguiente"] and got["clicsSiguiente"] == "0" and got["contadores"] == "0|0"


def saved_before_typed(saved_ns, typed_ms):
    """The Keychain write landed strictly before the page saw its first character; a missing signal is never a yes."""
    return bool(saved_ns) and bool(typed_ms) and saved_ns < typed_ms * 1_000_000


def observe_server(monkeypatch):
    """Record, in memory, every body the window sends to the sign-in and portal doors."""
    received = []
    for name in ("entrar", "portal"):
        original = getattr(portales_ui.Views, name)
        monkeypatch.setattr(portales_ui.Views, name, lambda self, body, original=original: (received.append(json.loads(json.dumps(body))), original(self, body))[1])
    return received


def test_a_sign_up_is_saved_first_and_both_fields_get_the_generated_password(harness, running, role, employer, tmp_path, monkeypatch, stub_credential_store):
    workday_role(monkeypatch, stub_credential_store, tmp_path, saved=False)
    received = observe_server(monkeypatch)
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "entrar-crear", "entrar-crear.html", logical=LOGIN)
    fields = json.loads(got["campos"])
    filled = bool(fields["password"]) and fields["password"] == fields["verifyPassword"] and got["contadores"] == "0|0"  # Create Account stays the person's
    assert filled
    names = list(stub_credential_store.items())
    one_item = names == [f"hunter.portal.{HOST}|ana@example.com"] and HOST in portales.load()
    assert one_item
    assert_no_leak(keychain_arguments(stub_credential_store), fields["password"])
    # What the Keychain holds is the very value the fields received (the item stores its base64), and the save was attempted.
    stored = base64.b64decode(stub_credential_store.items()[f"hunter.portal.{HOST}|ana@example.com"]).decode() == fields["password"]
    assert stored
    assert [u["outcome"] for u in portales.uses()] == ["creada"]
    assert_no_leak(received, fields["password"])  # the server learns hosts and outcome words only
    # The Keychain write landed before the first character reached the page (timestamps only, no value); a missing signal is no yes.
    saved = int((tmp_path / "stub-keychain.log.add").read_text().split()[0])
    typed = float(got["primeraEscritura"])
    assert saved_before_typed(saved, typed) and not saved_before_typed(0, typed) and not saved_before_typed(saved, 0)


def test_a_sign_up_whose_save_fails_types_nothing_and_leaves_no_entry(harness, running, role, employer, tmp_path, monkeypatch, stub_credential_store):
    workday_role(monkeypatch, stub_credential_store, tmp_path, saved=False)
    monkeypatch.setenv("STUB_KEYCHAIN_FAIL_ADD", "1")
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "entrar-crear", "entrar-crear.html", logical=LOGIN)
    fields = json.loads(got["campos"])
    nothing = fields["password"] == "" and fields["verifyPassword"] == "" and stub_credential_store.items() == {} and portales.load() == {}
    assert nothing
    # The window tried to save (so an offer was made) and the person's line says the save failed, not that nothing was offered.
    # The add goes over the tool's standard input (its process starts with `-i` only), so it shows in the commands, never its value.
    assert any(call[0] == "add-generic-password" for call in stub_credential_store.calls())  # names only, never the value in a message
    assert [u["outcome"] for u in portales.uses()] == ["no_guardada"]


def test_a_sign_up_that_cannot_be_noted_or_cleaned_up_keeps_its_item_and_the_portal_forget_clears_it(harness, running, role, employer, tmp_path, monkeypatch, stub_credential_store):
    workday_role(monkeypatch, stub_credential_store, tmp_path, saved=False)

    def cannot_note(*args):
        raise OSError("No space left")

    monkeypatch.setattr(portales, "remember", cannot_note)
    monkeypatch.setenv("STUB_KEYCHAIN_FAIL_DELETE", "1")
    got, _ = window(harness, running, role, employer, tmp_path, monkeypatch, "entrar-crear", "entrar-crear.html", logical=LOGIN)
    # The write landed, the list could not note it and the Keychain refused the clean-up: the item stays, and the line says to forget the portal.
    assert [u["outcome"] for u in portales.uses()] == ["no_deshecha"]
    names = list(stub_credential_store.items())
    kept = names == [f"hunter.portal.{HOST}|ana@example.com"] and portales.load() == {}  # names only
    assert kept
    monkeypatch.delenv("STUB_KEYCHAIN_FAIL_DELETE")
    other = tmp_path / "olvida"
    other.mkdir()
    got, _ = window(harness, running, role, employer, other, monkeypatch, "portales-olvida", main_window=True)
    cleared = stub_credential_store.items() == {} and "Olvidé ese portal" in got["estado"]  # by the host alone, though the list has no entry
    assert cleared
