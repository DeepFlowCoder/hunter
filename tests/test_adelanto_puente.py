"""A window working ahead telling how far it got (`tooling/adelanto_ventana.js`), in real headless Chrome over the invented
three-step tenant with the real bridge and advance script: one word when Review shows, when the person touches the window and
when a step stays waiting for them, and nothing pressed or written by it."""
from tests.chrome_pipe import needs_chrome
from tests.support_agente_puente import press_key
from tests.support_avanzar_workday import journey, settle
from tooling import formulario_ui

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
