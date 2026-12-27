"""Marks and notes of the form window's panel that the person sees (the rule's outline against the page's, who changed an answer):
real key presses and the computed style in Chrome. The saved-answer journeys are in test_respuestas_fijas_window_browser.py."""
import json

from tests.chrome_pipe import needs_chrome
from tests.support_respuestas_ventana import HIDE_OPTION, PAY, SHOWN, VACANCY, checked, door, left_rows, press_arrow_down, run_bridge

pytestmark = needs_chrome


def test_a_menu_pending_in_amber_shows_the_rules_green_when_a_later_step_offers_the_saved_option(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»; the three visual states): the salary option is not offered in the first step, so
    the menu is outlined amber and left to the person; when the page offers it, the rule's dashed green is what the page shows."""
    page, context = run_bridge(window_chrome, running, role, before=f"{HIDE_OPTION}.hidden = true")
    try:
        assert page.eval("document.getElementById('question_15').selectedIndex") == 0
        assert page.eval(SHOWN) == "solid rgb(196, 127, 0) 3px"
        page.eval(f"{HIDE_OPTION}.hidden = false")
        fields = door(running, role, page.eval("MiBusquedaForm.describe({windowOnly: true})", context), "later-step")
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        done = [r for r in results if r["label"] == "What is your expected salary range?" and r.get("done")]
        assert done and page.eval("document.getElementById('question_15').selectedOptions[0].text") == PAY
        page.eval(f"MiBusquedaForm.mark({json.dumps(done[0]['id'])}, true, {json.dumps(done[0]['origin'])}, true)", context)
        assert page.eval(SHOWN) == "dashed rgb(26, 127, 55) 3px"
    finally:
        page.close()


def test_changing_a_question_no_rule_answered_keeps_its_own_note_while_the_salary_row_names_the_person(window_chrome, running, role):
    """Intent (plan: AI use is never filled; «resaltado para revisar»): the person answers the AI-use question, which stays for
    them, and then the salary the rule filled; only the salary row says the person changed it, never «ya no es tu regla» for AI."""
    ai = ("document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div><label for=ai_use>Did you use AI tools "
          "to prepare this application?</label><select id=ai_use><option value=''>Select</option><option>Yes</option><option>No</option></select></div>`)")
    page, context = run_bridge(window_chrome, running, role, before=ai)
    row = "(word) => [...window.panels.at(-1).querySelectorAll('li')].find((li) => li.textContent.includes(word))?.textContent"
    try:
        before = page.eval(f"({row})('to prepare this')", context)
        assert before, "the AI question must be listed for the person"
        page.eval("document.getElementById('ai_use').focus()")
        press_arrow_down(page)
        assert page.eval("document.getElementById('ai_use').selectedIndex") == 1
        assert page.eval(f"({row})('to prepare this')", context) == before
        assert "ya no es tu regla" not in before and "Lo cambiaste tú" not in before
        page.eval("document.getElementById('question_15').focus()")
        press_arrow_down(page)
        assert "Lo cambiaste tú" in page.eval(f"({row})('expected salary range')", context)
        assert page.eval(f"({row})('to prepare this')", context) == before
    finally:
        page.close()


def test_an_outline_the_page_drew_before_the_fill_stays_when_the_person_changes_the_answer_with_the_keyboard(window_chrome, running, role):
    """Intent (the choice that only a mark Hunter drew is taken off): the page outlines the salary menu in the very look of the
    rule's mark before Hunter fills it; the person changes the answer with a real key press and only the rule's mark goes."""
    look = "3px dashed rgb(26, 127, 55)"
    page, context = run_bridge(window_chrome, running, role,
                               before=f"document.getElementById('question_15').style.setProperty('outline', '{look}', 'important')")
    try:
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"
        page.eval("document.getElementById('question_15').focus()")
        press_arrow_down(page)
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") is None
        assert page.eval("document.getElementById('question_15').style.outline") == look
    finally:
        page.close()


def test_unticking_a_box_hunter_could_not_resolve_does_not_call_it_a_rule_the_person_changed(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): the page ticked the newsletter box and the saved answer is No, so Hunter leaves it
    to the person; when they untick it, its row keeps its own text and never says a rule of theirs stopped being theirs."""
    page, context = run_bridge(window_chrome, running, role, saved={"consent_marketing": "no"},
                               before="document.getElementById('newsletter').checked = true")
    row = "[...window.panels.at(-1).querySelectorAll('li')].find((li) => li.textContent.includes('marketing newsletter')).textContent"
    try:
        before = page.eval(row, context)
        assert "Send me the marketing newsletter" in left_rows(page, context)
        page.eval("document.getElementById('newsletter').click()")
        assert checked(page, "newsletter") is False
        assert page.eval(row, context) == before and "ya no es tu regla" not in before
    finally:
        page.close()


def test_a_salary_the_person_chose_before_hunter_could_offer_it_is_not_called_a_rule_they_changed(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): the saved salary is not offered in the first step, so Hunter writes nothing and
    the person picks another option with a real key press; when the page offers the saved one, the row says the person changed
    it but never that a rule of theirs stopped being theirs, since no rule ever answered there."""
    page, context = run_bridge(window_chrome, running, role, before=f"{HIDE_OPTION}.hidden = true")
    try:
        page.eval("document.getElementById('question_15').focus()")
        press_arrow_down(page)
        chosen = page.eval("document.getElementById('question_15').selectedIndex")
        assert chosen != 0
        page.eval(f"{HIDE_OPTION}.hidden = false")
        fields = door(running, role, page.eval("MiBusquedaForm.describe({windowOnly: true})", context), "page-offers-it")
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        salary = [r for r in results if r["label"] == "What is your expected salary range?"]
        assert len(salary) == 1 and not salary[0]["done"]
        assert salary[0]["note"] == "Lo cambiaste tú: revísala."
        assert page.eval("document.getElementById('question_15').selectedIndex") == chosen
    finally:
        page.close()
