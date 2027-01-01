"""Hunter walked in real Chrome the way a person walks it, over the synthetic search of tests/measure_ux.py.

Intent source: the approved plan of the barandales (journeys before the structure work moves code): what a person sees
and can do must not change while the code under it does. Each journey names what it protects and fails only when the
words, buttons or state the person sees change, never the shape of the HTML. Hunter runs as its own process
(tests/recorridos_server.py: isolated private paths, no real Keychain, no model, no network), Chrome is headless with
--use-mock-keychain through tests/chrome_pipe.py. Skips without Chrome; a browser test, so it runs on main and on the
Mac and not in the pull request.
"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import pytest

from tests.chrome_pipe import Chrome, needs_chrome, settle_page

pytestmark = needs_chrome
ROOT = Path(__file__).resolve().parents[1]
STARTUP = 240  # seconds Hunter's server takes to build the synthetic search and answer


class Hunter:
    """One Hunter server over its own home: `synthetic` is the search of tests/measure_ux.py, `empty` a new Mac."""

    def __init__(self, mode, home, **env_extra):
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **env_extra}
        self.proc = subprocess.Popen([sys.executable, str(ROOT / "tests" / "recorridos_server.py"), mode, str(home)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, cwd=ROOT, env=env)
        self.info = self._read(STARTUP, "server")
        self.port = self.info["port"]

    def _read(self, timeout, what):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"Hunter's {what} stopped with {self.proc.returncode}")
            line = self.proc.stdout.readline()
            if line.startswith("{"):
                return json.loads(line)
        raise TimeoutError(f"Hunter's {what} did not answer")

    def entry(self):
        """A fresh one-time link: following it is how a person gets in."""
        self.proc.stdin.write("\n")
        self.proc.stdin.flush()
        return f"http://127.0.0.1:{self.port}/entrar?t={self._read(30, 'entry link')['entry']}"

    def stop(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    server = Hunter("synthetic", tmp_path_factory.mktemp("busqueda"))
    yield server
    server.stop()


@pytest.fixture(scope="module")
def mail_search(tmp_path_factory):
    server = Hunter("correo", tmp_path_factory.mktemp("correo"))
    yield server
    server.stop()


@pytest.fixture(scope="module")
def panorama(tmp_path_factory):
    server = Hunter("panorama", tmp_path_factory.mktemp("panorama"))
    yield server
    server.stop()


@pytest.fixture
def fresh_panorama(tmp_path_factory):
    """Its own server: a test that decides a role must not change the counts the shared one's journeys read."""
    server = Hunter("panorama", tmp_path_factory.mktemp("panorama-fresh"))
    yield server
    server.stop()


@pytest.fixture
def unpreparable_panorama(tmp_path_factory):
    """Its own server whose Postular is saved but whose folder cannot be prepared."""
    server = Hunter("panorama", tmp_path_factory.mktemp("panorama-broken"), RECORRIDOS_BROKEN_NOTE="1")
    yield server
    server.stop()


@pytest.fixture
def person(tmp_path):
    """A signed-out Chrome at 1280x800: person.go(server) signs in with a one-time link."""
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False},
                    page.session)
        yield Person(chrome, page)
    finally:
        chrome.close()


class Person:
    def __init__(self, chrome, page):
        self.chrome, self.page = chrome, page

    def go(self, server, path=None):
        """Signs in through a one-time link, then opens `path` if given."""
        self.server = server
        self.page.navigate(server.entry())
        if path:
            self.visit(path)
        return self

    def visit(self, path):
        self.page.navigate(f"http://127.0.0.1:{self.server.port}{path}")
        settle_page(self.page)

    def sees(self):
        return self.page.eval("document.body.innerText")

    def wait_to_see(self, text, timeout=20):
        """Waits for the words on a page that reloads itself («Redactando...» refreshes until the job ends): a question
        asked while the page is moving to its next document gets an error, not an answer, so it is asked again."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                if text in self.sees():
                    return
            except (RuntimeError, AssertionError):
                pass
            if time.monotonic() > deadline:
                raise TimeoutError(f"never saw {text!r}")
            time.sleep(0.1)

    def press(self, label):
        """Clicks the visible button or link with exactly this text, as a person would."""
        found = self.page.eval(
            "(() => { const b = [...document.querySelectorAll('button, a.btn, a, label.btn, summary')].find(x => "
            f"x.textContent.trim() === {json.dumps(label)} && x.offsetParent !== null); if (!b) return false; b.click(); return true; }})()")
        assert found, f"nothing to press named {label!r}"

    def press_starting(self, start):
        found = self.page.eval(
            "(() => { const b = [...document.querySelectorAll('button')].find(x => "
            f"x.textContent.trim().startsWith({json.dumps(start)}) && x.offsetParent !== null); if (!b) return false; b.click(); return true; }})()")
        assert found, f"nothing to press starting {start!r}"

    def navigated(self, action):
        """Runs action and waits for the document it sends the person to."""
        self.page.goes(action)
        settle_page(self.page)

    def where(self):
        return self.page.eval("location.pathname + location.search")


def quoted(key):
    return urllib.parse.quote(key, safe="")


def test_a_one_time_link_signs_a_person_in_and_a_second_use_is_refused(synthetic, person):
    """Protects: the entry link opens Hunter once (AGENTS.md: the entry link always lands on `/`, single use)."""
    link = synthetic.entry()
    person.server = synthetic
    person.page.navigate(link)
    assert person.where() == "/"
    assert "Por decidir" in person.sees() and "En curso" in person.sees()
    person.visit("/ajustes")
    assert "Tus datos" in person.sees()
    person.page.navigate(link)
    assert "Ese enlace ya se usó o venció" in person.sees()


def test_a_decision_in_the_deck_can_be_undone_and_is_then_saved(synthetic, person):
    """Protects: Por decidir is a deck: a decision waits, Deshacer brings the card back, and an answered one reaches Historial."""
    person.go(synthetic, "/?carril=decidir")
    person.page.wait("document.getElementById('deck') && document.getElementById('deck').classList.contains('live')")
    top = lambda: person.page.eval("(document.querySelector('.deck-card[data-depth=\"0\"]:not([data-leaving]) .deck-title') || {}).textContent")
    first = top()
    assert first
    person.page.eval("document.getElementById('deck').dataset.wait = 8000")
    person.page.eval("document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true}))")
    person.page.wait("document.querySelector('.deck-say') && document.querySelector('.deck-say').textContent.startsWith('Descartada: ')")
    assert top() != first
    person.press("Deshacer")
    person.page.wait(f"document.querySelector('.deck-card[data-depth=\"0\"] .deck-title').textContent === {json.dumps(first)}")
    person.page.eval("document.getElementById('deck').dataset.wait = 600")  # the wait is 8 s; the test sends sooner
    person.page.eval("document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true}))")
    person.page.wait(f"document.querySelector('.deck-card[data-depth=\"0\"] .deck-title').textContent !== {json.dumps(first)}")
    title = first.split(" — ")[-1]
    deadline = time.monotonic() + 10  # the decision goes out once its wait is over
    while True:
        person.visit("/historial?filtro=desc")
        if title in person.sees() or time.monotonic() > deadline:
            break
    assert title in person.sees()


def test_a_role_in_progress_changes_stage_from_its_case(synthetic, person):
    """Protects: En curso keeps one case per role and its stage button moves the role on (AGENTS.md: the lane's case)."""
    key = synthetic.info["keys"][1]
    person.go(synthetic, f"/?carril=curso&k={quoted(key)}")
    person.press("Otros pasos")
    assert "Pasé a técnica" in person.sees() and "Pasé a final" not in person.sees()
    person.navigated(lambda: person.press("Pasé a técnica"))
    person.press("Otros pasos")
    assert "Pasé a final" in person.sees() and "Pasé a técnica" not in person.sees()
    person.visit(f"/vacante?k={quoted(key)}")
    assert "Técnica" in person.sees()


def test_a_draft_goes_through_its_review_with_a_recorded_reply_and_every_claim_traced(synthetic, person):
    """Protects: a draft is asked only after the person reviews the exact text that leaves (docs/drafting.md); the answer is
    traced to the master CV before it is shown. The reply is recorded: no model, no key."""
    key = synthetic.info["keys"][0]
    person.go(synthetic, f"/borrador?k={quoted(key)}")
    assert "Revisar lo que se enviará" in person.sees()
    person.navigated(lambda: person.press("Revisar lo que se enviará"))
    assert "Revisar antes de redactar" in person.sees() and "Solo este texto saldrá a Anthropic" in person.sees()
    person.page.eval("document.querySelector('input[name=confirmo]').click()")
    person.navigated(lambda: person.press_starting("Enviar a"))
    person.wait_to_see("Qué cambió · 1")
    seen = person.sees()
    assert "1 de 1 afirmaciones salen de tu CV maestro o tu banco" in seen
    assert "Built a capacity model in SQL that cut waiting times by 12%." in seen
    assert "⚠" not in seen


def test_a_marked_cover_note_is_cleared_from_step_two_and_then_saved(synthetic, person):
    """Protects: a cover note marked «2 frases sin respaldo» on step 2 can still be approved (docs/drafting.md «Cómo se
    rastrea cada afirmación»). Intent: the person who checked the marked sentences saw the marks stay and no way to save
    the note, and did not know what step 2 was for. Step 2 says it, Verificar de nuevo says the marks remain, a true
    figure goes into the master CV on the person's own save, an unwanted sentence leaves in one click, and the note saves."""
    key = synthetic.info["marked"]
    person.go(synthetic, f"/borrador?k={quoted(key)}")
    person.navigated(lambda: person.press("Revisar lo que se enviará"))
    person.page.eval("document.querySelector('input[name=confirmo]').click()")
    person.navigated(lambda: person.press_starting("Enviar a"))
    person.wait_to_see("Nota de presentación")
    person.visit(f"/vacante?k={quoted(key)}&paso=2")
    seen = person.sees()
    assert "Aquí mandas tu postulación desde la página de la empresa" in seen
    assert "2 frases sin respaldo: quítalas o agrégalas a tu CV maestro para aprobarla" in seen
    person.navigated(lambda: person.press("Revisar y aprobar la nota"))
    person.navigated(lambda: person.press("Verificar de nuevo"))
    seen = person.sees()
    assert "2 frases siguen sin respaldo" in seen and "Verificado de nuevo" not in seen and "Guardar nota" not in seen
    person.navigated(lambda: person.press("Quitar esta frase"))  # the first marked one: the reworded team size
    seen = person.sees()
    assert "I coordinated 6 analysts" not in seen and "I have trained 20 analysts in forecasting." in seen
    person.navigated(lambda: person.press("Es cierta: agregarla a mi CV maestro"))
    assert "Agregué al final: «I have trained 20 analysts in forecasting.»" in person.sees()
    assert person.page.eval("document.getElementById('texto').value").endswith("\n- I have trained 20 analysts in forecasting.\n")
    person.navigated(lambda: person.press("Guardar CV maestro"))
    seen = person.sees()
    assert person.where() == f"/borrador?k={quoted(key)}"
    assert "2 de 2 afirmaciones salen de tu CV maestro o tu banco" in seen and "Quitar esta frase" not in seen
    person.navigated(lambda: person.press("Guardar nota"))
    assert "Guardado en CoverLetter_" in person.sees()
    person.visit(f"/vacante?k={quoted(key)}&paso=2")
    assert "Aprobada por ti" in person.sees() and "sin respaldo" not in person.sees()


def _day_of(seen):
    """The day the home names above its sentence («Oportunidades · martes 1 dic»): the day the Hunter that drew it lives on."""
    return next(line for line in seen.splitlines() if line.casefold().startswith("oportunidades ·"))


def test_tus_datos_leave_one_mac_and_arrive_whole_on_a_new_one(synthetic, person, tmp_path_factory):
    """Protects: «Exportar mis datos» gives a .zip and «Importar» on a new Mac shows the same roles
    (docs/compartir.md: Tus datos). Both Macs show the same day: every visit closes an application after 30 silent days
    (workflow.auto_close), so on another day the roles that arrive are not the roles that left."""
    person.go(synthetic, "/?carril=curso")
    day = _day_of(person.sees())
    person.visit("/ajustes")
    zipped = person.page.eval(
        "(async () => { const csrf = document.querySelector('form[action=\"/ajustes/exportar\"] input[name=csrf]').value;"
        " const r = await fetch('/ajustes/exportar', {method: 'POST', headers: {'Content-Type': 'application/x-www-form-urlencoded'},"
        " body: 'csrf=' + encodeURIComponent(csrf)}); if (!r.ok || r.headers.get('Content-Type') !== 'application/zip') return null;"
        " const bytes = new Uint8Array(await r.arrayBuffer()); let s = ''; for (let i = 0; i < bytes.length; i += 32768)"
        " s += String.fromCharCode(...bytes.subarray(i, i + 32768)); return btoa(s); })()", wait=True)
    assert zipped, "Exportar mis datos did not answer a .zip"
    package = tmp_path_factory.mktemp("zip") / "Hunter-datos.zip"
    package.write_bytes(base64.b64decode(zipped))
    new_mac = Hunter("empty", tmp_path_factory.mktemp("mac-nueva"))
    try:
        person.go(new_mac, "/ajustes")
        chrome, page = person.chrome, person.page
        root = chrome.send("DOM.getDocument", {"depth": 1}, page.session)["root"]["nodeId"]
        node = chrome.send("DOM.querySelector", {"nodeId": root, "selector": "#f-ajustes-importar-zip"}, page.session)["nodeId"]
        person.navigated(lambda: chrome.send("DOM.setFileInputFiles", {"nodeId": node, "files": [str(package)]}, page.session))
        assert "Esto es lo que trae" in person.sees() and "vacantes" in person.sees()
        person.navigated(lambda: person.press("Importar"))
        assert "iguales al .zip" in person.sees()
        person.visit("/?carril=curso")
        seen = person.sees()
        assert _day_of(seen) == day
        assert "Chief of Staff 95" in seen  # read by the app that was already running: no restart
    finally:
        new_mac.stop()


def test_a_source_added_by_link_is_reviewed_then_listed_in_fuentes(synthetic, person):
    """Protects: Fuentes adds a company by its job-board link, shows what it will read first, and lists it afterwards."""
    person.go(synthetic, "/fuentes")
    person.page.eval("document.querySelector('input[name=url]').value = 'https://jobs.lever.co/ejemplo'")
    person.navigated(lambda: person.page.eval("document.querySelector('input[name=url]').form.querySelector('button').click()"))
    seen = person.sees()
    assert "Revisa antes de agregar" in seen and "Es un portal Lever" in seen and "Program Lead" in seen
    person.page.eval("document.querySelector('input[name=company]').value = 'Ejemplo SA'")
    person.navigated(lambda: person.press("Agregar empresa"))
    assert "Agregada: Ejemplo SA. Entra en la próxima búsqueda." in person.sees()
    person.visit("/fuentes/empresa?c=" + quoted("Ejemplo SA"))
    assert "Ejemplo SA" in person.sees() and "no está en tu lista" not in person.sees()


def test_a_link_that_cannot_be_opened_says_why_under_its_own_field_and_typing_takes_the_mark_away(synthetic, person):
    """Protects: ＋ Mandar vacante names the link's reason (here a 404) under the link, each missing field under its
    own, with no general sentence, and writing in a field with a reason removes that reason."""
    person.go(synthetic, "/capturar")
    person.page.eval("document.querySelector('textarea[name=texto]').value = 'https://jobs.example/p/9?token=abc'")
    person.press("Mandar a Hunter")
    person.wait_to_see("No pude abrir el enlace: la página respondió 404 (no existe). Pega su descripción abajo.")
    seen = person.sees()
    assert "Falta el puesto." in seen and "Falta la empresa." in seen
    assert "token=abc" not in person.page.eval("document.querySelector('[data-intake] .flash.err').textContent")
    assert "Completa el puesto y la empresa. Si no se pudo leer" not in seen
    person.page.eval("(() => { const f = document.querySelector('input[name=title]'); f.value = 'A'; "
                     "f.dispatchEvent(new Event('input', {bubbles: true})); })()")
    seen = person.sees()
    assert "Falta el puesto." not in seen and "Falta la empresa." in seen
    assert "No pude abrir el enlace" in seen
    person.page.eval("(() => { const f = document.querySelector('textarea[name=texto]'); f.value += 'x'; "
                     "f.dispatchEvent(new Event('input', {bubbles: true})); })()")
    assert "No pude abrir el enlace" not in person.sees()


def test_mail_that_shows_a_process_asks_and_yes_puts_it_in_en_curso_with_its_interview(mail_search, person):
    """Protects: a role Hunter has not in motion whose company wrote to the person asks «¿Es tu proceso?» on the home; nothing
    is applied before the tap, and «Sí, es mi proceso» moves the role to the stage the mail proves, with the interview's day.
    On Panorama the question waits in the one line of notices over the funnel, which names it and opens with a tap."""
    key = mail_search.info["keys"][2]
    person.go(mail_search, "/")
    assert "1 pregunta del correo" in person.sees() and "¿Es tu proceso?" not in person.sees()
    _tap(person, ".pano-avisos summary")
    seen = person.sees()
    assert "¿Es tu proceso?" in seen and "Primera llamada" in seen and "entrevista el lun 4 ene" in seen
    assert "postulaste fuera de Hunter el 20 nov 2026" in seen
    person.visit(f"/vacante?k={quoted(key)}")
    assert "Primera llamada" not in person.sees()  # asking applied nothing
    person.visit("/")
    _tap(person, ".pano-avisos summary")
    person.navigated(lambda: person.press("Sí, es mi proceso"))
    assert "está en «Primera llamada»" in person.sees() and "¿Es tu proceso?" not in person.sees()
    person.visit(f"/?carril=curso&k={quoted(key)}")
    assert "Primera llamada" in person.sees() and "del correo: entrevista el lun 4 ene, 14:00 America/Monterrey" in person.sees()


def _tap(person, selector, index=0):
    """Presses the middle of an element with a real mouse press at its screen coordinates, as a finger would."""
    spot = person.page.eval(
        f"(() => {{ const e = document.querySelectorAll({json.dumps(selector)})[{index}]; e.scrollIntoView({{block: 'center'}});"
        " const r = e.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()")
    for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
        person.chrome.send("Input.dispatchMouseEvent", {"type": kind, "x": spot["x"], "y": spot["y"], "button": "left",
                                                         "buttons": 0 if kind == "mouseReleased" else 1, "clickCount": 1}, person.page.session)


def _positions(person):
    return person.page.eval("Object.fromEntries([...document.querySelectorAll('.pn-pt[data-m]')]"
                            ".map(e => [e.dataset.k, [e.getAttribute('transform'), [...document.querySelectorAll('.bands>li')].findIndex(li => li.contains(e))]]))")


def test_panorama_with_140_roles_finds_both_lumbre_jobs_opens_each_case_and_takes_the_right_step(panorama, person):
    """Protects: the plan of Panorama (public issue «Panorama: show every opportunity as a point on a seven-stage
    funnel»): 140 invented roles turn inside their own stage and rest on pause; a person taps the stage by its screen
    position, searches the whole stage for Lumbre, opens each of the two jobs from its row to its own case, comes back to
    the same search and takes the step on the right one."""
    person.chrome.send("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 900, "deviceScaleFactor": 1, "mobile": False},
                       person.page.session)
    person.go(panorama, "/")
    assert "Panorama" in person.sees() and person.page.eval("document.querySelectorAll('.pn-pt').length") == 140
    before = _positions(person)
    time.sleep(1.5)
    after = _positions(person)
    assert before.keys() == after.keys() and sum(before[k][0] != after[k][0] for k in before) == 140
    assert all(before[k][1] == after[k][1] for k in before)  # turning never moves a role to another stage
    assert person.page.eval("new Set([...document.querySelectorAll('.pn-pt[data-m]')].map(e => e.style.getPropertyValue('--d'))).size") > 5  # depth dims the far side
    _tap(person, ".pano-vista summary")  # «Pausar giro» lives in the Vista menu over the funnel
    _tap(person, "[data-pause]")
    time.sleep(0.3)
    held = _positions(person)
    time.sleep(1.0)
    assert _positions(person) == held
    _tap(person, ".pano-vista summary")  # closing the menu leaves the points at rest
    assert _positions(person) == held and not person.page.eval("document.querySelector('.pano-vista').open")
    _tap(person, ".band")
    person.page.wait("location.search.includes('etapa=0')")
    settle_page(person.page)
    person.page.eval("document.querySelector('.pano-search input[name=q]').focus()")
    person.chrome.send("Input.insertText", {"text": "Lumbre"}, person.page.session)
    person.navigated(lambda: [person.chrome.send("Input.dispatchKeyEvent", {"type": kind, "key": "Enter", "code": "Enter", "text": "\r", "windowsVirtualKeyCode": 13}, person.page.session) for kind in ("keyDown", "keyUp")])
    rows = person.page.eval("[...document.querySelectorAll('.pn-row')].map(a => a.textContent)")
    assert len(rows) == 2 and all("Lumbre" in r for r in rows) and "Group Program Manager" in rows[0] + rows[1]
    assert person.page.eval("document.querySelectorAll('.pn-pt.is-hit').length") == 4  # two points, drawn in the funnel and in the zoom
    cases = []
    for number in range(2):
        person.navigated(lambda: _tap(person, ".pn-row", number))
        cases.append((person.where(), person.page.eval("document.querySelector('.deck-card[data-depth=\"0\"] .deck-title').textContent")))
        assert "‹ Panorama" in person.sees()
        # the opened role's strip and title are in view on arrival, without the page being scrolled by the test
        assert person.page.eval("(() => { const r = document.querySelector('.pano-back').getBoundingClientRect(); return r.top >= -1 && r.bottom <= innerHeight; })()")
        # a stage name in focus is not the deck: its arrow keys decide nothing for the open role
        person.page.eval("document.querySelector('.band').focus()")
        _press(person, "ArrowLeft", "ArrowLeft", 37)
        time.sleep(0.4)  # longer than a card's flight (250 ms): a decided card would be gone by now
        assert person.page.eval("document.querySelector('.deck-card[data-depth=\"0\"] .deck-title').textContent") == cases[-1][1]
        assert person.page.eval("document.querySelectorAll('.deck-card[data-leaving]').length") == 0
        assert person.page.eval("document.querySelector('.deck-say').textContent.trim()") == ""  # nothing was decided
        person.navigated(lambda: _tap(person, ".pano-back a"))
        assert "q=Lumbre" in person.where() and "etapa=0" in person.where() and person.page.eval("Boolean(document.querySelector('.pn-row.on'))")
        # coming back leaves the keyboard on the row that was opened, in view
        assert person.page.eval("document.activeElement === document.querySelector('.pn-row.on')")
        assert person.page.eval("(() => { const r = document.activeElement.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()")
    assert cases[0][0] != cases[1][0] and "Group Program Manager" in cases[0][1] and "Strategy Program Manager" in cases[1][1]
    second = cases[1][0]
    person.visit(second)
    person.navigated(lambda: person.page.eval("document.querySelector('button[name=d][value=despues]').click()"))
    person.visit("/?carril=despues")
    assert "Strategy Program Manager" in person.sees() and "Group Program Manager" not in person.sees()
    person.visit("/?carril=panorama&etapa=0&q=Lumbre")
    assert person.page.eval("document.querySelectorAll('.pn-row').length") == 2  # the paused one still waits in Por decidir's stage, as En pausa
    person.visit("/?carril=panorama&etapa=0")
    wanted = person.page.eval("(() => { const d = document.querySelector('.plist details'); d.open = true; return document.querySelectorAll('.pn-row')[10].dataset.k; })()")
    person.navigated(lambda: _tap(person, ".pn-row", 10))  # the eleventh row sits in the fold and opens its own case
    assert wanted in person.page.eval("decodeURIComponent(location.search)")
    assert person.page.eval("document.querySelectorAll('.pano .bands>li').length") == 7  # a role to decide also opens inside Panorama
    person.navigated(lambda: _tap(person, ".pano-back a"))
    assert person.page.eval("document.activeElement.dataset.k") == wanted and person.page.eval("document.querySelector('.plist details').open")
    # the paused Lumbre role waits in Por decidir's stage as «En pausa» and opens its own Después sheet
    person.visit("/?carril=panorama&etapa=0&q=Lumbre")
    held = person.page.eval("[...document.querySelectorAll('.pn-row')].findIndex(a => a.textContent.includes('En pausa'))")
    assert held >= 0
    person.navigated(lambda: _tap(person, ".pn-row", held))
    assert "carril=despues" in person.where() and "Strategy Program Manager" in person.page.eval("document.querySelector('.case').textContent")
    assert person.page.eval(FUNNEL_IN_VIEW)  # the case sits where the list was, with the funnel and its points around it
    assert person.page.eval(REACHABLE_BACK)
    person.navigated(lambda: _tap(person, ".case [data-close-case]"))
    assert "etapa=0" in person.where() and "q=Lumbre" in person.where()
    person.visit("/?carril=panorama")  # the legend's «En pausa» figure, in Vista, shows its mark, drawn and not only named
    _tap(person, ".pano-vista summary")
    assert person.page.eval("getComputedStyle(document.querySelector('.pano-legend .glyph')).stroke") != "none"


FUNNEL_IN_VIEW = ("document.querySelectorAll('.pano .bands>li').length === 7 && document.querySelectorAll('.pano .pn-pt').length > 100"
                  " && document.querySelectorAll('.pano-side .case').length === 1 && document.querySelectorAll('.pano .pn-row').length === 0"
                  " && document.querySelectorAll('.pn-pt.is-focus').length > 0")
REACHABLE_BACK = ("(() => { const a = document.querySelector('.case .pano-back a'); a.scrollIntoView({block: 'center'});"
                  " const r = a.getBoundingClientRect(); const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);"
                  " return Boolean(top && a.contains(top)); })()")


def _press(person, key, code, vk):
    """One real key press at the page's focus."""
    for kind in ("keyDown", "keyUp"):
        person.chrome.send("Input.dispatchKeyEvent", {"type": kind, "key": key, "code": code, "windowsVirtualKeyCode": vk}, person.page.session)


def _active(person):
    return person.page.eval("document.activeElement.dataset.k || document.activeElement.className")


def _on_a_phone(person):
    person.chrome.send("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 900, "deviceScaleFactor": 1, "mobile": False},
                       person.page.session)


def test_panorama_cases_in_motion_and_paused_keep_their_way_back_in_view_and_a_gone_key_shows_no_actions(panorama, person):
    """Protects: the plan of Panorama («Choosing by name»): a role in motion or paused opens its own sheet from its row,
    the way back sits in the sheet where a finger reaches it, and a key that left the list shows no role's actions."""
    _on_a_phone(person)
    person.go(panorama, "/?carril=panorama&etapa=1")
    assert person.page.eval("document.querySelectorAll('.pn-row').length") > 0
    wanted = person.page.eval("document.querySelector('.pn-row').dataset.k")
    person.navigated(lambda: _tap(person, ".pn-row", 0))
    assert "carril=curso" in person.where() and wanted in person.page.eval("decodeURIComponent(location.search)")
    assert person.page.eval(REACHABLE_BACK)  # the strip is not under the sheet's own fixed background
    person.navigated(lambda: _tap(person, ".case .pano-back a"))
    assert _active(person) == wanted
    stale = person.page.eval("document.querySelector('.pn-row').dataset.k")  # a role of this stage, asked for in another lane
    person.visit(f"/?carril=despues&k={quoted(stale)}&desde=panorama&etapa=1")
    assert "ya salió de esta lista" in person.sees() and person.page.eval("document.querySelectorAll('section.case').length") == 0


def test_panorama_keyboard_focus_reduced_motion_without_a_script_and_a_saved_view(panorama, person):
    """Protects: the plan of Panorama (keyboard, reduced motion, works without a script, Ver kept after a reload): the
    arrows, Intro and Escape move between rows and open the fold, focus stops the turning and leaving it resumes, reduced
    motion draws one still picture, the lists open without a script, and a choice saved in Vista changes what is drawn
    and said."""
    _on_a_phone(person)
    person.go(panorama, "/?carril=panorama&etapa=1")
    person.page.eval("document.querySelectorAll('.pn-row')[0].focus()")
    _press(person, "ArrowDown", "ArrowDown", 40)
    second = person.page.eval("document.querySelectorAll('.pn-row')[1].dataset.k")
    assert _active(person) == second
    _press(person, "ArrowUp", "ArrowUp", 38)
    assert _active(person) == person.page.eval("document.querySelectorAll('.pn-row')[0].dataset.k")
    _press(person, "Escape", "Escape", 27)
    assert person.page.eval("document.activeElement.classList.contains('band') && document.activeElement.classList.contains('on')")
    person.page.eval("document.querySelectorAll('.pn-row')[0].focus()")
    person.navigated(lambda: _press(person, "Enter", "Enter", 13))
    assert "carril=curso" in person.where()
    person.visit("/?carril=panorama&etapa=0")
    person.page.eval("document.querySelectorAll('.pn-row')[9].focus()")
    _press(person, "ArrowDown", "ArrowDown", 40)  # the eleventh row waits in the closed fold and opens with the arrow
    assert person.page.eval("document.querySelector('.plist details').open && document.activeElement === document.querySelectorAll('.pn-row')[10]")
    # focus on a stage stops the turning; leaving it lets it turn again
    person.visit("/?carril=panorama")
    person.page.eval("document.querySelector('.band').focus()")
    time.sleep(0.6)
    held = _positions(person)
    time.sleep(0.8)
    assert _positions(person) == held
    person.page.eval("document.activeElement.blur()")
    time.sleep(1.2)
    assert _positions(person) != held
    # paused, the pointer on a point other than the band's example writes that point's own label in the band, and moving
    # to another band gives the first its resting label back
    counts = person.page.eval("[...document.querySelectorAll('.band-n')].map(e => +e.textContent)")
    assert counts == [96, 12, 14, 8, 5, 3, 2]  # the sample's seven stages, not only its 140 total
    assert person.page.eval("new Set([...document.querySelectorAll('.bands .pn-pt')].map(e => e.dataset.k)).size") == 140
    _tap(person, ".pano-vista summary")
    _tap(person, "[data-pause]")
    assert person.page.eval("document.querySelector('[data-pause]').getAttribute('aria-pressed')") == "true"
    _press(person, "Escape", "Escape", 27)  # Escape closes Vista and gives the keyboard back to its summary
    assert person.page.eval("!document.querySelector('.pano-vista').open && document.activeElement === document.querySelector('.pano-vista summary')")
    time.sleep(0.4)
    stopped = _positions(person)
    time.sleep(0.6)
    assert _positions(person) == stopped
    aim = ("(() => { const li = document.querySelectorAll('.bands>li')[%d]; const rest = li.querySelector('.band-tag').dataset.rest;"
           " const e = [...li.querySelectorAll('.pn-pt')].reverse().find(x => x.dataset.tag !== rest); e.scrollIntoView({block: 'center'});"
           " const r = e.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2, tag: e.dataset.tag, rest}; })()")
    first = person.page.eval(aim % 1)
    assert first["tag"] != first["rest"]
    person.chrome.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": first["x"], "y": first["y"]}, person.page.session)
    tag = "document.querySelectorAll('.bands>li')[1].querySelector('.band-tag').textContent"
    assert person.page.eval(tag) == first["tag"]
    other = person.page.eval(aim % 3)
    person.chrome.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": other["x"], "y": other["y"]}, person.page.session)
    assert person.page.eval(tag) == first["rest"]
    assert person.page.eval("document.querySelectorAll('.bands>li')[3].querySelector('.band-tag').textContent") == other["tag"]
    person.chrome.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 2, "y": 2}, person.page.session)
    _tap(person, ".pano-vista summary")
    _tap(person, "[data-pause]")  # the same visit: Reanudar giro lets the points turn again
    assert person.page.eval("document.querySelector('[data-pause]').getAttribute('aria-pressed')") == "false"
    person.chrome.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 2, "y": 2}, person.page.session)
    time.sleep(1.2)
    assert _positions(person) != stopped
    # reduced motion: one still picture and no pause button
    person.chrome.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]}, person.page.session)
    person.visit("/?carril=panorama")
    still = _positions(person)
    time.sleep(1.0)
    assert _positions(person) == still and person.page.eval("document.querySelector('[data-pause]').hidden")
    person.chrome.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "no-preference"}]}, person.page.session)
    # without a script the stage lists are still links to each role's case: the whole walk runs with scripts off, by
    # the row's own coordinates, and scripts come back only once the case has arrived
    person.visit("/?carril=panorama&etapa=1")
    first_row = person.page.eval("document.querySelectorAll('.pn-row')[0].dataset.k")
    first_title = person.page.eval("document.querySelectorAll('.pn-row')[0].querySelector('.pn-row-t').childNodes[1].textContent.replace(/^ · /, '')")
    origin = person.page.eval("location.origin")
    send = lambda method, params=None: person.chrome.send(method, params or {}, person.page.session)  # noqa: E731
    send("Emulation.setScriptExecutionDisabled", {"value": True})
    person.page.goes(lambda: send("Page.navigate", {"url": f"{origin}/?carril=panorama&etapa=1"}))
    root = send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
    row = send("DOM.querySelector", {"nodeId": root, "selector": ".pn-row"})["nodeId"]
    send("DOM.scrollIntoViewIfNeeded", {"nodeId": row})
    box = send("DOM.getBoxModel", {"nodeId": row})["model"]["content"]
    x, y = (box[0] + box[4]) / 2, (box[1] + box[5]) / 2

    def press():
        for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
            send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left",
                                              "buttons": 0 if kind == "mouseReleased" else 1, "clickCount": 1})
    person.page.goes(press)
    send("Emulation.setScriptExecutionDisabled", {"value": False})
    assert "carril=curso" in person.where() and urllib.parse.quote(first_row, safe="") in person.where()
    assert first_title in person.page.eval("document.querySelector('#caso-t').textContent")  # the case's own heading, not the strip's
    sent = person.page.eval("[...document.querySelectorAll('.case form input[name=k]')].map(i => i.value)")
    assert sent and set(sent) == {first_row}  # every action of the received case is for the chosen role
    # a choice saved in Vista survives a reload and changes the drawing's explanation, its legend, the shapes and the labels
    person.visit("/?carril=panorama")
    shapes = ("Object.fromEntries([...document.querySelectorAll('.bands .pn-pt')].map(e => [e.dataset.k, (() => {"
              " const c = [...e.children].find(x => ['path', 'rect', 'circle'].includes(x.tagName) && !x.classList.contains('pn-ring') && !x.classList.contains('glyph'));"
              " return c ? c.tagName + (c.getAttribute('d') || '').replace(/[0-9.]+/g, '#') : ''; })()]))")
    order = "[...document.querySelectorAll('.bands>li')[1].querySelectorAll('.pn-pt')].map(e => e.dataset.k)"
    ordered = person.page.eval(order)
    drawn = person.page.eval(shapes)
    by_origin = {o: {drawn[k] for k in keys} for o, keys in panorama.info["origins"].items()}
    ordinary = {drawn[k] for k in drawn if k not in sum(panorama.info["origins"].values(), [])}
    assert all(len(v) == 1 for v in by_origin.values()) and len(ordinary) == 1  # one figure per origin
    assert len({*ordinary, *by_origin["r"], *by_origin["k"]}) == 3  # and the three origins are three figures
    before = person.page.eval("[...document.querySelectorAll('.band-tag')].map(e => e.dataset.rest)")
    person.page.eval("document.querySelector('.pano-vista').open = true; for (const [n, v] of [['color', 'encaje'], ['forma', 'tipo'], ['agrupar', 'tipo'], ['etiqueta', 'puntaje']])"
                     " document.querySelector(`.pano-vista input[name=${n}][value=${v}]`).checked = true")
    person.navigated(lambda: _tap(person, ".pano-vista form button"))
    assert not person.page.eval("document.querySelector('.pano-vista').open")  # a saved choice comes back with the menu closed
    person.visit("/?carril=panorama")
    _tap(person, ".pano-vista summary")  # the drawing's explanation and both legends are in Vista
    legend = person.page.eval("document.querySelector('.pano-legend').textContent")
    assert "su encaje con tu búsqueda" in person.sees() and "Te toca" not in legend and ("Considerar" in legend or "Postular" in legend)
    assert "la forma el tipo de puesto" in person.sees()
    after = person.page.eval("[...document.querySelectorAll('.band-tag')].map(e => e.dataset.rest)")
    assert after != before and all("punto" in t or t == "Sin puntaje" for t in after if t)
    follows = person.page.eval(shapes)
    assert follows != drawn and len(set(follows.values())) > 1 and "" not in follows.values()  # shape now follows the type of role
    grouped = person.page.eval(order)
    assert grouped != ordered and len({follows[k] for k in grouped}) > 1  # Agrupar moved the points of the stage
    runs = sum(follows[a] != follows[b] for a, b in zip(grouped, grouped[1:]))
    assert runs <= len({follows[k] for k in grouped}) - 1  # and each type sits together


def _open_undecided(person, server, index=None, key=None, phone=True):
    """A phone taps the `index`th row of Por decidir's stage, or follows the link of the role `key` as it stands there,
    and gets that role's deck card inside the funnel; returns the role's key."""
    if phone:
        _on_a_phone(person)
    else:
        person.chrome.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False},
                           person.page.session)
    if key is not None:
        person.go(server, f"/?carril=decidir&k={quoted(key)}&desde=panorama&etapa=0&foco={quoted(key)}")
        return key
    person.go(server, "/?carril=panorama&etapa=0")
    person.navigated(lambda: _tap(person, ".pn-row", index))
    return urllib.parse.unquote(person.where().split("k=")[1].split("&")[0])


def _postular_with_reason(person):
    """Presses Postular on a role whose gate asks for a reason: writes one and confirms the question."""
    person.page.eval("document.getElementById('deck').dataset.wait = '100'; document.querySelector('[data-act=aplicar]').click()")
    person.page.wait("document.querySelector('.deck-gate:not([hidden])')")
    person.page.eval("""(() => { const g = document.querySelector('.deck-gate');
        g.querySelectorAll('input:not([type=checkbox])').forEach(i => { i.value = 'Conozco al equipo'; });
        g.querySelectorAll('input[type=checkbox]').forEach(i => { i.checked = true; });
        g.querySelector('.deck-gate-actions button.t').click(); })()""")


def test_a_discard_hunter_confirms_inside_the_funnel_takes_the_role_out_of_it_and_says_what_was_answered(fresh_panorama, person):
    """Protects: the review's finding that a confirmed Descartar left its point, count and strip in the funnel."""
    gone = _open_undecided(person, fresh_panorama, 5)
    before = person.page.eval("+document.querySelector('.bands>li .band-n').textContent")
    assert person.page.eval(f"document.querySelectorAll('.pn-pt[data-k=\"{gone}\"]').length") > 0
    name = person.page.eval("document.querySelector('.deck-card[data-depth=\"0\"]').dataset.name")
    person.page.eval("document.getElementById('deck').dataset.wait = '100'")
    person.page.eval("document.querySelector('[data-act=descartar]').click()")
    person.page.wait("document.querySelector('.pano-side .flash')", timeout=20)
    assert person.page.eval("+document.querySelector('.bands>li .band-n').textContent") == before - 1
    assert person.page.eval(f"document.querySelectorAll('.pn-pt[data-k=\"{gone}\"]').length") == 0
    assert "ya salió de esta lista" in person.sees()
    flash = person.page.eval("document.querySelector('.pano-side .flash').textContent")
    assert flash.strip() == f"Descartar: {name}"  # Hunter's own sentence, naming the role it saved


def test_a_postular_hunter_confirms_inside_the_funnel_keeps_its_sentence_and_opens_the_role(fresh_panorama, person):
    """Protects: the review's finding that the funnel's refresh kept only the sentence of a Postular: after a normal one
    the notice names the role and keeps «Abrir ahora» to it."""
    key = _open_undecided(person, fresh_panorama, key=fresh_panorama.info["origins"]["k"][0])
    name = person.page.eval("document.querySelector('.deck-card[data-depth=\"0\"]').dataset.name")
    _postular_with_reason(person)
    person.page.wait("document.querySelector('.pano-side .flash')", timeout=20)
    flash = person.page.eval("document.querySelector('.pano-side .flash').textContent")
    assert flash.strip() == f"Postular: {name} Abrir ahora"
    assert person.page.eval("document.querySelector('.pano-side .flash a').getAttribute('href')") == f"/vacante?k={quoted(key)}"


def test_a_postular_saved_but_not_prepared_says_its_answer_once_where_the_person_chose_to_go_also_without_tab_storage(unpreparable_panorama, person):
    """Protects: the review's findings that a Postular Hunter saved but could not prepare lost «Retomar la preparación»,
    and that a notice carried by the browser could reach an unrelated visit. The tab denies its storage from the first
    byte of every document: the answer is Hunter's own receipt, named in the address of the page the person chose
    (staying or «‹ Panorama»), said once there with the link of that role, and never in Ajustes or a later case."""
    first, second, third, fourth = unpreparable_panorama.info["origins"]["k"][:4]
    person.chrome.send("Page.addScriptToEvaluateOnNewDocument", {"source":
        "Object.defineProperty(window, 'sessionStorage', {get() { throw new DOMException('denied', 'SecurityError'); }});"
        "Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('denied', 'SecurityError'); }});"}, person.page.session)

    def notice():
        return person.page.eval("[...document.querySelectorAll('.flash')].map(f => [f.textContent.trim(), (f.querySelector('a') || {}).href])")

    stage = "[...document.querySelectorAll('.bands>li')].findIndex(li => li.querySelector('.pn-pt[data-k=\"%s\"]'))"
    # staying: the page opens again with Hunter's answer; the funnel and the strip over the case say where the role stands
    _open_undecided(person, unpreparable_panorama, key=first)
    name = person.page.eval("document.querySelector('.deck-card[data-depth=\"0\"]').dataset.name")
    assert person.page.eval(stage % first) == 0
    person.navigated(lambda: _postular_with_reason(person))
    said = notice()
    assert len(said) == 1 and said[0][0].startswith(f"Postulación guardada: {name}. No pude preparar la carpeta")
    assert said[0][0].endswith("Retomar la preparación") and said[0][1].endswith(f"/vacante?k={quoted(first)}")
    assert person.page.eval(stage % first) == 1  # the point moved to Preparando
    facts = person.page.eval("document.querySelector('.pano-back .pn-row-s').textContent")
    assert "Preparando" in facts and "Sin decidir" not in facts
    # leaving: the held link carries the receipt (Deshacer keeps its normal wait: the link sends what waits), the
    # destination says it once with the role's link
    person.visit(f"/?carril=decidir&k={quoted(second)}&desde=panorama&etapa=0&foco={quoted(second)}")
    person.page.eval("document.querySelector('[data-act=aplicar]').click()")
    person.page.wait("document.querySelector('.deck-gate:not([hidden])')")
    person.page.eval("""(() => { const g = document.querySelector('.deck-gate');
        g.querySelectorAll('input:not([type=checkbox])').forEach(i => { i.value = 'Conozco al equipo'; });
        g.querySelectorAll('input[type=checkbox]').forEach(i => { i.checked = true; });
        g.querySelector('.deck-gate-actions button.t').click(); })()""")
    person.navigated(lambda: person.page.eval("document.querySelector('.pano-back a').click()"))
    assert "carril=panorama" in person.where()
    said = notice()
    assert len(said) == 1 and said[0][0].endswith("Retomar la preparación") and said[0][1].endswith(f"/vacante?k={quoted(second)}")
    person.navigated(lambda: person.page.eval("location.reload()"))
    assert notice() == []  # a receipt is said once
    # leaving for Ajustes while a decision waits: the link sends it, and the answer is not carried anywhere else
    person.visit(f"/?carril=decidir&k={quoted(third)}&desde=panorama&etapa=0&foco={quoted(third)}")
    person.page.eval("document.querySelector('[data-act=descartar]').click()")
    person.page.wait("!document.querySelector('[data-undo]').hidden")  # waiting, not sent
    person.navigated(lambda: person.page.eval("document.querySelector('a[href=\"/ajustes\"]').click()"))
    assert person.where().startswith("/ajustes") and notice() == []
    person.visit(f"/?carril=decidir&k={quoted(fourth)}&desde=panorama&etapa=0&foco={quoted(fourth)}")
    assert notice() == []  # nor in a later case of Panorama
    person.visit("/?carril=panorama&etapa=0")
    assert person.page.eval(f"document.querySelectorAll('.pn-pt[data-k=\"{third}\"]').length") == 0  # the discard was saved on leaving


def test_escape_from_the_embedded_deck_closes_a_question_then_waits_for_pending_answers_and_goes_back_to_the_row(fresh_panorama, person):
    """Protects: the plan's «Intro para abrir y Escape para volver» for a role to decide: Escape in the deck closes an
    open question first, then presses the strip's own link, which waits for Hunter's answer to a decision still being
    saved (and then reloads nothing else); Deshacer takes a decision back without loading the page; the focus lands on
    the row at a phone's width and at a desktop's."""
    asking = fresh_panorama.info["origins"]["k"][0]
    for phone in (True, False):
        key = _open_undecided(person, fresh_panorama, index=0, phone=phone)
        assert person.page.eval("document.activeElement.id") == "deck"  # arriving by the row's link leaves the keys with the deck
        person.visit(f"/?carril=decidir&k={quoted(asking)}&desde=panorama&etapa=0&foco={quoted(asking)}")
        person.page.eval("document.querySelector('[data-act=aplicar]').click()")
        person.page.wait("document.querySelector('.deck-gate:not([hidden])')")
        person.page.eval("document.querySelector('.deck-gate input').focus()")
        _press(person, "Escape", "Escape", 27)
        person.page.wait("document.querySelector('.deck-gate').hidden")
        assert "desde=panorama" in person.where() and person.page.eval("document.activeElement.id") == "deck"  # only the question closed
        person.navigated(lambda: _press(person, "Escape", "Escape", 27))
        assert "carril=panorama" in person.where() and "etapa=0" in person.where()
        assert person.page.eval("document.activeElement === document.querySelector('.pn-row.on')")
        assert person.page.eval("document.activeElement.dataset.k") == asking and key != asking
    # a decision that has not been answered yet: Deshacer takes it back without loading the page, and Escape waits
    key = _open_undecided(person, fresh_panorama, index=1)
    named = person.page.eval("document.querySelector('.deck-card[data-depth=\"0\"]').dataset.name")
    before = person.page.eval("+document.querySelector('.bands>li .band-n').textContent")
    person.page.eval("window.alive = true; document.querySelector('[data-act=descartar]').click()")
    person.page.wait("!document.querySelector('[data-undo]').hidden")
    person.page.eval("document.querySelector('[data-undo]').click()")
    person.page.wait("document.querySelectorAll('.deck-card').length === 1")
    assert person.page.eval("window.alive") is True and person.page.eval("document.querySelectorAll('.pano-side .flash').length") == 0
    person.page.eval("document.querySelector('[data-act=descartar]').click()")
    person.page.wait("document.querySelectorAll('.deck-card[data-leaving]').length === 1")
    person.navigated(lambda: _press(person, "Escape", "Escape", 27))  # the answer comes first; Hunter keeps what was decided
    assert "carril=panorama" in person.where() and "etapa=0" in person.where()
    assert person.page.eval("+document.querySelector('.bands>li .band-n').textContent") == before - 1
    assert person.page.eval(f"document.querySelectorAll('.pn-pt[data-k=\"{key}\"]').length") == 0
    said = person.page.eval("[...document.querySelectorAll('.flash')].map(f => f.textContent.trim())")
    assert said == [f"Descartar: {named}"]  # the answer is said once, at the destination


def test_a_refusal_while_leaving_keeps_the_page_and_its_message_and_the_first_decision(fresh_panorama, person):
    """Protects: the way back waits for Hunter and, if it refuses, keeps the person in the case with Hunter's reason. The
    same role is open in two tabs; one pauses it («En 7 días»), then the other, still showing it, asks to go back with its own
    discard pending: Hunter refuses it, the message stays and the first answer is the one that stands."""
    key = _open_undecided(person, fresh_panorama, index=2)
    other = person.chrome.open(f"http://127.0.0.1:{fresh_panorama.port}/?carril=decidir&k={quoted(key)}&desde=panorama&etapa=0")
    other.wait("document.getElementById('deck') && document.readyState === 'complete'")
    other.eval("document.getElementById('deck').dataset.wait = '100'; document.querySelector('[data-act=despues]').click()")  # En 7 días
    other.wait("document.querySelector('.pano-side .flash')", timeout=20)
    person.chrome.send("Page.bringToFront", {}, person.page.session)
    person.page.eval("window.alive = true; document.querySelector('[data-act=descartar]').click()")
    person.page.wait("document.querySelectorAll('.deck-card[data-leaving]').length === 1")  # its discard is pending
    _press(person, "Escape", "Escape", 27)
    person.page.wait("document.querySelector('.deck-say').textContent.includes('Esa vacante ya no aparece')", timeout=20)
    assert person.page.eval("window.alive") is True and "desde=panorama" in person.where()  # still in the case
    person.visit("/?carril=panorama&etapa=0")
    # the other tab's «En 7 días» is the decision that stands: the role is still a point, now paused, not discarded
    row = person.page.eval(f"(() => {{ const r = document.querySelector('.pn-row[data-k=\"{key}\"]'); return r ? r.textContent : null; }})()")
    assert row is not None and "En pausa" in row
    other.close()


def test_the_independent_deck_leaves_for_panorama_with_no_receipt_in_the_address(fresh_panorama, person):
    """Protects: only the single role's case in Panorama hands its answer over; the independent Por decidir deck, which may
    hold several decisions, keeps its own confirmations and sends the person to Panorama's plain address."""
    person.go(fresh_panorama, "/?carril=decidir")
    person.page.wait("document.querySelector('[data-act=descartar]')")
    person.page.eval("document.querySelector('[data-act=descartar]').click()")
    person.page.wait("!document.querySelector('[data-undo]').hidden")
    person.navigated(lambda: person.page.eval("document.querySelector('a[href=\"/?carril=panorama\"]').click()"))
    assert "carril=panorama" in person.where() and "dijo" not in person.where()


def test_preparando_groups_tick_two_rows_count_them_and_reach_the_review_with_no_window_buttons_in_chrome(fresh_panorama, person):
    """Protects: Preparando's list in Panorama is drawn in groups with one control per row. In Chrome (not Hunter's window)
    a press with nothing ticked says what to tick and focuses the first box, «Elegir todas» ticks the group and the button
    counts, no window button shows, and «Preparar 2» leaves for the review (or, without a master CV, Por enviar) and never sends."""
    person.go(fresh_panorama, "/?carril=panorama&etapa=1")
    group = "document.querySelector('.pn-group[data-group=sin_preparar]')"
    person.page.wait(f"{group} && {group}.querySelectorAll('input[type=checkbox][name]').length >= 2")
    shown = lambda sel: person.page.eval(f"[...document.querySelectorAll('{sel}')].some(e => e.offsetParent !== null)")  # noqa: E731
    assert not shown("[data-llenar-hunter]") and not shown("button[value=abrir]")
    person.page.eval(f"{group}.querySelector('button[value=preparar]').click()")
    person.page.wait("document.querySelector('[data-say]').textContent.includes('Marca la casilla de las que quieres preparar.')")
    assert person.page.eval("document.activeElement.type") == "checkbox"
    person.page.eval(f"{group}.querySelector('[data-all] input').click()")
    person.page.wait(f"{group}.querySelector('button[value=preparar]').textContent.trim() === 'Preparar ' + {group}.querySelectorAll('input[type=checkbox][name]').length")
    person.page.eval(f"[...{group}.querySelectorAll('input[type=checkbox][name]')].slice(2).forEach(b => b.click())")
    person.page.wait(f"{group}.querySelector('button[value=preparar]').textContent.trim() === 'Preparar 2'")
    person.navigated(lambda: person.page.eval(f"{group}.querySelector('button[value=preparar]').click()"))
    assert "/por-enviar" in person.where()


def test_preparando_refreshes_abiertas_on_its_own_keeps_the_ticks_and_says_each_change_once(fresh_panorama, person):
    """Protects: while Hunter works the page asks for the groups every 3 s and swaps only «Abiertas» (and «Por aprobar»):
    a box ticked in another group stays ticked, a new group lands in its place and the status line says what changed."""
    person.go(fresh_panorama, "/?carril=panorama&etapa=1")
    person.page.wait("!!document.querySelector('.pn-group[data-group=sin_preparar] input[type=checkbox][name]')")
    person.page.eval("""(() => {
      const root = document.querySelector('.pn-groups');
      root.setAttribute('data-live', '');
      const box = root.querySelector('.pn-group[data-group=sin_preparar] input[type=checkbox][name]'); box.click();
      const html = '<div class="pn-groups" data-live><p data-say>Hunter terminó de llenar: 1 espera tu Submit.</p>'
        + '<section class="pn-group" data-group="abiertas"><h3>Abiertas</h3><ul><li data-k="x" data-state="revision">fila</li></ul></section></div>';
      window.fetch = async () => ({ok: true, text: async () => html});
    })()""")
    person.page.wait("!!document.querySelector('.pn-group[data-group=abiertas]')", timeout=8)
    assert person.page.eval("document.querySelector('.pn-group[data-group=sin_preparar] input[type=checkbox][name]').checked") is True
    assert person.page.eval("document.querySelector('[data-say]').textContent") == "Hunter terminó de llenar: 1 espera tu Submit."
