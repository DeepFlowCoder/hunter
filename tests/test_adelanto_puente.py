"""A window working ahead telling how far it got (`tooling/adelanto_ventana.js`), in real headless Chrome with the real bridge and
advance script, over the invented three-step tenant and over the single-page forms of `adelanto.SINGLE_PAGE`: one word when Review shows, when the person touches the window and
when a step stays waiting for them, and nothing pressed or written by it."""
import base64
import http.server
import json
import threading
import urllib.parse

import pytest

from tests.chrome_pipe import FIXTURES, Chrome, needs_chrome
from tests.support_prefill import ANA
from tests.support_agente_puente import press_key
from tests.support_avanzar_workday import ADVANCE_JS, NATIVE, WINDOW_JS, journey, settle
from tests.support_form_scripts import WINDOW_JS as FORM_JS
from tooling import formulario_ui, prefill

pytestmark = needs_chrome
SOURCE = formulario_ui.AHEAD.read_text(encoding="utf-8")
AGE = [("Are you age 18 or over?", "Yes")]


def ahead(page, context, idle=None):
    """The script as the window serves it, reading every 200 ms and, with `idle`, calling a page still after that many ms."""
    text = SOURCE.replace("const EVERY = 2000;", "const EVERY = 200;")
    if idle:
        text = text.replace("const IDLE = 90000;", f"const IDLE = {idle};")
    assert text.count("= 200;") == 1 and (not idle or f"= {idle};" in text)
    page.eval(text, context)


def words(page, context):
    return page.eval("posted.filter((m) => m.type === 'adelanto').map((m) => [m.estado, m.n])", context)


def test_on_review_the_window_says_so_once_and_submit_stays_unpressed(workday):
    page, context = journey(workday, answers=AGE)
    try:
        ahead(page, context)
        page.wait("!document.getElementById('step3').hidden", timeout=30)
        settle(page, 1)
        assert words(page, context) == [["revision", 0]]
        assert page.eval("window.submitted") == 0 and "Submit" not in page.eval("window.clickLog")
    finally:
        page.close()


def test_a_step_left_to_the_person_is_told_with_its_questions_and_a_sign_in_after_it(workday):
    page, context = journey(workday)  # no saved answer for the step's menu
    try:
        ahead(page, context, idle=5000)
        page.wait("posted.some((m) => m.type === 'adelanto')", timeout=30, context=context)
        (word, n), = words(page, context)
        assert word == "preguntas" and n >= 1 and not page.eval("document.getElementById('step2').hidden")
        page.eval("document.getElementById('step2').insertAdjacentHTML('beforeend', '<input type=password aria-label=Password>')")
        page.wait("posted.filter((m) => m.type === 'adelanto').length === 2", timeout=20, context=context)
        assert words(page, context)[-1] == ["entrar", 0]
    finally:
        page.close()


def test_the_persons_key_makes_the_window_theirs(workday):
    page, context = journey(workday, answers=AGE, before="\nglobalThis.slow = true;")
    try:
        ahead(page, context)
        page.wait("posted.some((m) => m.type === 'fill')", timeout=20, context=context)
        press_key(page)
        page.wait("posted.some((m) => m.type === 'adelanto')", timeout=10, context=context)
        settle(page, 3)
        assert words(page, context) == [["tuya", 0]] and page.eval("window.clickLog") == []
    finally:
        page.close()


# ---------- single-page systems: the fill behind says «lista» or the questions left ----------
SINGLE = ("greenhouse", "lever", "ashby")


@pytest.fixture(scope="module")
def single(tmp_path_factory):
    """The invented single-page forms served over http, with the fill's own decisions for each system (`prefill.plan`) and the real
    bridge in front: what a window of Hunter runs, minus the native side."""
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(FIXTURES), **k)

        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            system = urllib.parse.urlsplit(self.path).path.strip("/")
            plan = {d["id"]: d for d in prefill.plan(prefill.descriptors(body["fields"]), {**ANA, "answers": []}, "k", system, pdf=True)}
            data = json.dumps({"fields": [plan.get(f["id"], {"action": "leave", "id": f["id"]}) for f in body["fields"]],
                               "vacancy": {"page": body["own"]}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = Chrome(tmp_path_factory.mktemp("chrome-una-pagina"))
    yield browser, server.server_address[1]
    browser.close()
    server.shutdown()


CV = json.dumps({"name": "CV_Ana_Ficticia.pdf", "data": base64.b64encode(b"%PDF-1.4 synthetic cv for tests\n").decode()})


def single_page(single, system, fixture):
    browser, port = single
    page = browser.open(f"http://127.0.0.1:{port}/{fixture}.html")
    context = page.isolated()
    page.eval(NATIVE.replace("fetch('/decide'", f"fetch('/{system}'") + f"\nglobalThis.cv = {CV};", context)
    page.eval(FORM_JS, context)
    page.eval(ADVANCE_JS, context)  # the window serves it before the bridge, and the script asks it first whether Review showed
    page.eval(WINDOW_JS, context)
    return page, context


@pytest.mark.parametrize("system", SINGLE)
def test_a_single_page_form_says_lista_once_filled_or_its_questions_at_once_and_presses_nothing(single, system):
    for fixture, expected in ((f"{system}-lista", ["lista", 0]), (system, ["preguntas", None])):
        page, context = single_page(single, system, fixture)
        try:
            ahead(page, context, idle=600000)  # the words come from the fill, not from a page left still
            page.wait("posted.some((m) => m.type === 'adelanto')", timeout=30, context=context)
            settle(page, 1)
            (word, n), = words(page, context)
            assert [word, n if expected[1] is not None else None] == expected and (n > 0 or word == "lista"), (fixture, word, n)
            assert page.eval("window.submitted") == 0 and page.eval("window.clickLog") == []
        finally:
            page.close()


def test_a_changed_count_of_questions_is_told_again_and_the_same_one_only_once(single):
    browser, port = single
    page = browser.open(f"http://127.0.0.1:{port}/greenhouse.html")
    context = page.isolated()
    try:
        page.eval(NATIVE + "\nglobalThis.left = 3; globalThis.MiBusquedaForm = {pending: () => left, check: () => ({state: 'missing'})};", context)
        ahead(page, context)
        page.wait("posted.some((m) => m.type === 'adelanto')", timeout=10, context=context)
        for left in (1, 1, 0):
            page.eval(f"left = {left}", context)
            settle(page, 1)
        assert words(page, context) == [["preguntas", 3], ["preguntas", 1], ["lista", 0]]
    finally:
        page.close()
