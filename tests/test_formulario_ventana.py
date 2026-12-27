"""«Llenar en Hunter» in the real window program: a real WKWebView form window (tests/ventana_harness) placed off every
display, against the real server on synthetic data and the synthetic pages of tests/fixtures/prellenado.

Intent (the approved plan for the form window): the window fills a role's application page on load with form.js only
with a pass, once per page load; Submit and every field prefill leaves stay the person's (no submit, no click outside
`press()`); the page cannot reach the bridge; linkedin.com, other schemes and downloads open nothing, and «Abrir en
Chrome» hands the page on screen to the default browser. The employer's page is a loopback fixture: the harness maps it
onto the employer address the server knows the role by, and nothing reaches the internet or the person's WebKit store.
"""
import http.server
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from tests.support_formulario_ui import credential
from tests.support_prefill import FIXTURES, FORM_URL
from tests.support_ventana import _remove_harness_plist, run_harness, write_vive
from tooling import app_core, prefill, prefill_ui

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
PAGES = {"/enlaces.html": LINKS, "/curriculum.html": CURRICULUM, "/curriculum-ocupado.html": OCCUPIED, "/marcos.html": frames_page(True), "/marcos-vacia.html": frames_page(False), "/widget.html": WIDGET, "/tarde.html": LATE}


@pytest.fixture
def employer(tmp_path):
    """The employer's site: the fixture pages, plus the links page, an attachment and a redirect to LinkedIn."""
    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(FIXTURES), **k)

        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path in PAGES:
                body = PAGES[self.path].encode()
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
           confirm="si"):
    """Run one scenario of the form window; -> (the harness record, the server's fill calls). `confirm` is the person's
    answer when the window asks whether to fill a page off the role's site."""
    calls = []
    real = prefill_ui.Views.fill_plan

    def counted(self, path, row, system, url, body, version="", **kept):
        calls.append((row["key"], system, url))
        return real(self, path, row, system, url, body, version, **kept)
    monkeypatch.setattr(prefill_ui.Views, "fill_plan", counted)
    monkeypatch.setenv("HUNTER_FORM_BASE", employer)
    monkeypatch.setenv("HUNTER_FORM_KEY", role)
    monkeypatch.setenv("HUNTER_FORM_PAGE", page)
    monkeypatch.setenv("HUNTER_FORM_LOGICAL", logical)
    monkeypatch.setenv("HUNTER_FORM_EMBEDDED", FORM_URL)
    monkeypatch.setenv("HUNTER_FORM_CONFIRM", confirm)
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
    assert got["credencial"] and got["abierta"], got  # the `&v=` of the launcher line reached the window, which opened the form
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


def test_the_pass_is_spent_by_one_page_load_and_a_reload_fills_nothing(harness, running, role, employer, tmp_path, monkeypatch):
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-recarga")
    assert got["alCargarPanel"] and got["cargaNueva"], got
    values, _ = page_state(got, "trasRecargar")
    assert not got["trasRecargarPanel"] and all(v == "" for v in values.values()), got  # the reloaded page is as the employer sent it
    assert len(calls) == 1 and len(prefill.receipts(app_core.find_row(role, running.targets))) == 1
    assert running.app.passes.expires(role) is None


def test_the_page_cannot_reach_the_bridge_or_the_fill_scripts(harness, running, role, employer, tmp_path, monkeypatch):
    got, calls = window(harness, running, role, employer, tmp_path, monkeypatch, "formulario-mundos")
    assert got["mundoDeLaPagina"] == "undefined|undefined|undefined|undefined"  # no handler in the page's world: not even WebKit's `webkit` object
    assert got["mundoPropio"] == "object|boolean|object"  # the named world has all three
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
