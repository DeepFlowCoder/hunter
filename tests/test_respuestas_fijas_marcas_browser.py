"""Marks and notes of the form window's panel that the person sees (the rule's outline against the page's, who changed an answer):
real key presses and the computed style in Chrome. The saved-answer journeys are in test_respuestas_fijas_window_browser.py."""
import json

import pytest

from tests.chrome_pipe import needs_chrome
from tests.support_respuestas_ventana import (ALL, HIDE_OPTION, HIGHER_PAY, LOWER_PAY, PAIR, PAY, SHOWN, VACANCY, checked, door, left_rows, rows,
                                               run_bridge, type_choice)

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
        assert before and "la respondes tú, con honestidad" in before, "the AI question must be listed for the person with its own reason"
        page.eval("document.getElementById('ai_use').focus()")
        type_choice(page, "Yes")
        assert page.eval("document.getElementById('ai_use').selectedIndex") == 1
        assert page.eval(f"({row})('to prepare this')", context) == before
        assert "ya no es tu regla" not in before and "Lo cambiaste tú" not in before
        page.eval("document.getElementById('question_15').focus()")
        type_choice(page, HIGHER_PAY)
        assert "Lo cambiaste tú" in page.eval(f"({row})('expected salary range')", context)
        assert page.eval(f"({row})('to prepare this')", context) == before
    finally:
        page.close()


def test_an_outline_the_page_drew_before_the_fill_stays_when_the_person_changes_the_answer_with_the_keyboard(window_chrome, running, role):
    """Intent (the choice that only a mark Hunter drew is taken off): the page outlines the salary menu in the very look of the
    rule's mark before Hunter fills it; the person changes the answer with real key presses and only the rule's mark goes."""
    look = "3px dashed rgb(26, 127, 55)"
    page, context = run_bridge(window_chrome, running, role,
                               before=f"document.getElementById('question_15').style.setProperty('outline', '{look}', 'important')")
    try:
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"
        page.eval("document.getElementById('question_15').focus()")
        type_choice(page, HIGHER_PAY)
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
    the person picks another option with real key presses; when the page offers the saved one, the row says the person changed
    it but never that a rule of theirs stopped being theirs, since no rule ever answered there."""
    page, context = run_bridge(window_chrome, running, role, before=f"{HIDE_OPTION}.hidden = true")
    try:
        page.eval("document.getElementById('question_15').focus()")
        type_choice(page, LOWER_PAY)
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


def test_a_row_that_says_the_person_changed_an_answer_the_rule_never_wrote_follows_a_later_change_of_the_page(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): the saved salary is not offered at first, the person picks another option with real
    key presses and the panel drawn after the next step (the test makes the mark and panel calls from the apply results) says so; a script that selects the same option again only
    notifies, and a script that selects a different one makes the row say the page did. The pending amber and the AI-use
    row's own reason stay through all of it."""
    ai = ("document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div><label for=ai_use>Did you use AI tools "
          "to prepare this application?</label><select id=ai_use><option value=''>Select</option><option>Yes</option></select></div>`)")
    page, context = run_bridge(window_chrome, running, role, before=f"{ai}; {HIDE_OPTION}.hidden = true")
    row = "(word) => [...window.panels.at(-1).querySelectorAll('li')].find((li) => li.textContent.includes(word))?.textContent"
    salary = "document.getElementById('question_15')"
    amber = f"{salary}.getAttribute('data-mi-busqueda-regla')"
    try:
        page.eval(f"{salary}.focus()")
        type_choice(page, HIGHER_PAY)  # type-ahead picks the first option at «M», then this one: two changes by the person
        person = page.eval(f"{salary}.selectedIndex")
        assert person not in (0, 1)  # two different options: the person's, then the one the page picks
        page.eval(f"{HIDE_OPTION}.hidden = false")
        fields = door(running, role, page.eval("MiBusquedaForm.describe({windowOnly: true})", context), "page-offers-it")
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        for r in results:
            page.eval(f"MiBusquedaForm.mark({json.dumps(r['id'])}, {json.dumps(r['action'] != 'leave' and bool(r.get('done')))}, {json.dumps(r.get('origin'))}, true)", context)
        page.eval(f"MiBusquedaForm.panel({{filled: [], warnings: [], check: MiBusquedaForm.inspect, left: {json.dumps([r for r in results if not r['done']])}}})", context)
        assert "Lo cambiaste tú: revísala." in page.eval(f"({row})('expected salary range')", context)
        assert page.eval(amber) == "ambar"
        ai_before = page.eval(f"({row})('to prepare this')", context)
        assert ai_before and "la respondes tú, con honestidad" in ai_before  # the AI row is listed with the reason of its own
        page.eval(f"({salary}).dispatchEvent(new Event('change', {{bubbles: true}}))")  # the page announces the same selection
        assert "Lo cambiaste tú: revísala." in page.eval(f"({row})('expected salary range')", context)
        page.eval(f"(() => {{ const s = {salary}; s.selectedIndex = 1; s.dispatchEvent(new Event('change', {{bubbles: true}})); }})()")
        assert "La página cambió esta respuesta" in page.eval(f"({row})('expected salary range')", context)
        assert page.eval(f"{salary}.selectedIndex") == 1
        assert page.eval(amber) == "ambar"  # a pending row's note is updated; its mark is not taken off
        assert page.eval(f"({row})('to prepare this')", context) == ai_before
    finally:
        page.close()


def _second_step(page, context, running, role):
    """The step that offers the saved option, drawn as the bridge draws it: apply, then the mark of each result."""
    page.eval(f"{HIDE_OPTION}.hidden = false")
    fields = door(running, role, page.eval("MiBusquedaForm.describe({windowOnly: true})", context), "offered")
    results = page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
    for r in results:
        page.eval(f"MiBusquedaForm.mark({json.dumps(r['id'])}, {json.dumps(r['action'] != 'leave' and bool(r.get('done')))}, {json.dumps(r.get('origin'))}, true)", context)
    return [r for r in results if r["label"] == "What is your expected salary range?"][0]


def test_a_warning_the_company_adds_while_the_menu_is_pending_survives_the_rules_green_and_its_removal(window_chrome, running, role):
    """Intent (the choice that only a mark Hunter drew is taken off): the menu is pending in amber, the company outlines it in red
    with its own offset, and when a later step offers the saved option and the person then changes it, the company's outline
    and offset are still the ones it set."""
    page, context = run_bridge(window_chrome, running, role, before=f"{HIDE_OPTION}.hidden = true")
    try:
        assert page.eval(SHOWN) == "solid rgb(196, 127, 0) 3px"  # the pending amber is on screen however the mark is drawn
        page.eval("(() => { const s = document.getElementById('question_15').style; s.setProperty('outline', '2px solid red', 'important'); s.setProperty('outline-offset', '5px', 'important'); })()")
        assert _second_step(page, context, running, role)["done"]
        assert page.eval("document.getElementById('question_15').selectedOptions[0].text") == "MXN 90,000 per month"  # the saved option, not any answer
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"
        page.eval("document.getElementById('question_15').focus()")
        type_choice(page, HIGHER_PAY)
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") is None
        assert page.eval("(() => { const s = document.getElementById('question_15').style; return [s.outline, s.outlineOffset].join('|'); })()") == "2px solid red|5px"
    finally:
        page.close()


def test_a_copy_of_a_menu_still_in_amber_shows_the_rules_green_after_the_step_that_offers_the_option(window_chrome, running, role):
    """Intent (plan: the three visual states): the page rebuilds the amber menu, so the copy carries the amber attribute; when the
    step offers the saved option the copy is filled and what the person sees around it is the rule's dashed green."""
    page, context = run_bridge(window_chrome, running, role, before=f"{HIDE_OPTION}.hidden = true")
    try:
        page.eval("""(() => { const old = document.getElementById('question_15'); const fresh = old.cloneNode(true);
          old.replaceWith(fresh); })()""")
        assert page.eval(SHOWN) == "solid rgb(196, 127, 0) 3px"  # the copy shows the amber it was rebuilt with
        assert _second_step(page, context, running, role)["done"]
        assert page.eval("document.getElementById('question_15').selectedOptions[0].text") == "MXN 90,000 per month"  # the saved option, not any answer
        assert page.eval(SHOWN) == "dashed rgb(26, 127, 55) 3px"
    finally:
        page.close()


def _pair_view(page, context):
    """What the person sees for the veteran pair: the pressed button, its outline mark and the panel's rows (listed under «Con tu regla», or left)."""
    return (page.eval("[...document.querySelectorAll('#ash button')].filter((b) => b.getAttribute('aria-pressed') === 'true').map((b) => b.textContent)"),
            page.eval("document.getElementById('ash').getAttribute('data-mi-busqueda-regla')"),
            any("veteran" in row for row in rows(page, context)), any("veteran" in row for row in left_rows(page, context)))


STYLE_ONLY = PAIR.replace("o.setAttribute('aria-pressed', String(o === b))", "o.classList.toggle('on', o === b)").replace("aria-pressed=false", "")


def test_pressing_the_yes_a_button_pair_already_shows_keeps_the_rule_and_pressing_the_other_button_takes_it_off(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»; the same criterion as the selected radio): the pair is on the page at the pass,
    the bridge draws its Yes as the rule, and the selection, the outline and the panel row follow the answer shown: a second
    press of the Yes changes nothing, a press of the No moves the row to what is left."""
    page, context = run_bridge(window_chrome, running, role, saved={**ALL, "demo_veteran": "text", "demo_veteran_text": "Yes"}, before=PAIR)
    try:
        assert _pair_view(page, context) == (["Yes"], "verde", True, False)
        page.eval("document.querySelectorAll('#ash button')[0].click()")
        assert _pair_view(page, context) == (["Yes"], "verde", True, False)
        page.eval("document.querySelectorAll('#ash button')[1].click()")
        assert _pair_view(page, context) == (["No"], None, False, True)  # the rule's mark is off and the row is left, with no proposal of Hunter's to colour amber
    finally:
        page.close()


HANDLER = "for (const o of document.querySelectorAll('#ash button')) o.setAttribute('aria-pressed', String(o === b));"
TOGGLING = PAIR.replace(HANDLER, "for (const o of document.querySelectorAll('#ash button')) o.setAttribute('aria-pressed', String(o === b && o.getAttribute('aria-pressed') !== 'true'));")
IGNORING_NO = PAIR.replace(HANDLER, "if (b.textContent === 'No') return; " + HANDLER)


def test_the_mark_follows_the_answer_the_pair_shows_after_a_press_not_the_press(window_chrome, running, role):
    """Intent (Unificar: keep the rule while the Yes is really chosen, take its attribution off when it goes): a pair that
    turns its chosen Yes off when pressed again loses the rule's mark and row; a pair that ignores a press of the No keeps both."""
    saved = {**ALL, "demo_veteran": "text", "demo_veteran_text": "Yes"}
    for before, press, shown in ((TOGGLING, 0, ([], None, False, True)), (IGNORING_NO, 1, (["Yes"], "verde", True, False))):
        page, context = run_bridge(window_chrome, running, role, saved=saved, before=before)
        try:
            assert _pair_view(page, context) == (["Yes"], "verde", True, False)
            page.eval(f"document.querySelectorAll('#ash button')[{press}].click()")
            assert _pair_view(page, context) == shown
        finally:
            page.close()


SWITCHING_AND_STOPPING = PAIR.replace(HANDLER, "if (b.getAttribute('aria-pressed') === 'true') { e.stopPropagation(); for (const o of document.querySelectorAll('#ash button')) o.setAttribute('aria-pressed', String(o.textContent === 'No')); return; } " + HANDLER).replace("addEventListener('click', () => {", "addEventListener('click', (e) => {")
LATER = "setTimeout(() => document.querySelectorAll('#ash button').forEach((o, i) => o.setAttribute('aria-pressed', String(i === 1))), 20)"


@pytest.mark.parametrize(("pair", "change"), [(PAIR, LATER), (SWITCHING_AND_STOPPING, "document.querySelectorAll('#ash button')[0].click()")],
                         ids=["the page switches in a later timer", "a press whose button picks the No and stops the click"])
def test_a_pair_the_page_switches_to_the_no_after_the_pass_loses_the_rule_mark_and_row_and_hunter_answers_nothing_more(window_chrome, running, role, pair, change):
    """Intent (Unificar, the choice «Actualizar la marca sin volver a elegir»): in a one-step form the site turns the chosen Yes
    into the No, in a later timer or inside a click that never reaches the document; the pair then shows the No, the rule's
    outline is off, its row is left with the page's change as its note, and Hunter pressed no button of the pair."""
    page, context = run_bridge(window_chrome, running, role, saved={**ALL, "demo_veteran": "text", "demo_veteran_text": "Yes"}, before=pair)
    try:
        assert _pair_view(page, context) == (["Yes"], "verde", True, False)
        page.eval("window.clicks = 0; document.querySelectorAll('#ash button').forEach((b) => b.addEventListener('click', () => window.clicks += 1, true))")
        page.eval(change)
        clicks = 1 if "click()" in change else 0  # the one press is this test's own
        page.wait("!document.getElementById('ash').hasAttribute('data-mi-busqueda-regla')")
        assert _pair_view(page, context) == (["No"], None, False, True)
        assert page.eval("[...window.panels.at(-1).querySelectorAll('li')].some((li) => li.textContent.includes('veteran') && li.textContent.includes('La página cambió esta respuesta'))", context)
        assert page.eval("window.clicks") == clicks
    finally:
        page.close()


STYLE_ONLY_STOPPING = STYLE_ONLY.replace("addEventListener('click', () => {", "addEventListener('click', (e) => { e.stopPropagation();")


@pytest.mark.parametrize("pair", [STYLE_ONLY, STYLE_ONLY_STOPPING], ids=["bubbling", "button stops the click"])
def test_a_press_on_a_pair_that_shows_its_choice_only_by_a_class_is_kept_when_the_next_step_recreates_the_pair(window_chrome, running, role, pair):
    """Intent (plan: «resaltado para revisar»; a correction is kept): the person presses the No of a pair that shows its choice
    only by a class, so the press cannot be told from a repeated one by what is shown; the next step recreates the pair with a
    readable, unselected state, and Hunter presses nothing in it."""
    page, context = run_bridge(window_chrome, running, role, saved={**ALL, "demo_veteran": "text", "demo_veteran_text": "Yes"}, before=pair)
    try:
        page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        page.eval("document.querySelectorAll('#ash button')[1].click()")
        assert page.eval("[...document.querySelectorAll('#ash button.on')].map((b) => b.textContent)") == ["No"]  # the person's press, shown only by the class
        page.eval("document.getElementById('ash').remove()")
        page.eval(PAIR)
        page.eval("window.clicks = 0; document.querySelectorAll('#ash button').forEach((b) => b.addEventListener('click', () => window.clicks += 1, true))")
        fields = door(running, role, page.eval("MiBusquedaForm.describe({windowOnly: true})", context), "next-step")
        proposal = fields["Are you a veteran?"]
        assert (proposal["action"], proposal.get("value"), proposal.get("origin")) == ("fill", "Yes", "regla")  # the door does propose this question's Yes
        page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert page.eval("window.clicks") == 0
        assert page.eval("document.querySelectorAll('#ash button[aria-pressed=true]').length") == 0
    finally:
        page.close()


COUNT = "[...window.panels.at(-1).querySelectorAll('p')].map((p) => p.textContent).find((text) => text.startsWith('✓ Llené'))"
SALARY_LABEL = "What is your expected salary range?"


def correct_the_salary(page):
    page.eval("document.getElementById('question_15').focus()")
    type_choice(page, HIGHER_PAY)


def test_a_rule_the_person_corrects_while_the_agent_works_stays_in_te_tocan_when_its_turn_ends(window_chrome, running, role):
    """Intent (plan: «Actualizar la marca sin volver a elegir»; one rule, one state): with the form agent waiting, the person
    changes the salary the rule filled with real key presses; when the agent's turn ends the panel is drawn again from the fill's
    summary, and the salary stays under «Te tocan» saying the person changed it, never back under «Con tu regla» with the count of the fill."""
    # Only the salary menu has a rule: Chrome reports the input events of a script's own box ticks as trusted, which the bridge
    # reads as the person taking the page back; WebKit's own do not.
    page, context = run_bridge(window_chrome, running, role, saved={"salary": PAY}, agent=True)
    try:
        page.wait("window.release", context=context)
        assert any(SALARY_LABEL in row for row in rows(page, context)), "the rule filled the salary before the person changed it"
        correct_the_salary(page)
        corrected = (rows(page, context), left_rows(page, context), page.eval(COUNT, context))
        assert not any(SALARY_LABEL in row for row in corrected[0]) and SALARY_LABEL in corrected[1]
        page.eval("window.agentReply = {ok: true, fields: [], helps: [], model: 'x'}; window.release()", context)
        page.wait("window.panels.at(-1).textContent.includes('Tomaste el control')", context=context)
        assert (rows(page, context), left_rows(page, context), page.eval(COUNT, context)) == corrected
        note = page.eval(f"[...window.panels.at(-1).querySelectorAll('li')].find((li) => li.textContent.includes('{SALARY_LABEL}')).textContent", context)
        assert "Lo cambiaste tú: ya no es tu regla." in note
    finally:
        page.close()


def test_drawing_the_fills_summary_again_after_the_person_corrected_a_rule_keeps_the_correction(window_chrome, running, role):
    """Intent (same ruling, without the agent): the bridge redraws the panel from the fill's summary when the person picks a
    file in a pending field; that summary still lists the salary as filled by the rule, and the person's correction must survive it."""
    page, context = run_bridge(window_chrome, running, role, hook="""{ const real = MiBusquedaForm;
      globalThis.MiBusquedaForm = { ...real, panel: (summary) => { window.summary = summary; return real.panel(summary); } }; }""")
    try:
        correct_the_salary(page)
        corrected = (rows(page, context), left_rows(page, context), page.eval(COUNT, context))
        assert SALARY_LABEL in corrected[1]
        page.eval("MiBusquedaForm.update(window.summary)", context)
        assert (rows(page, context), left_rows(page, context), page.eval(COUNT, context)) == corrected
    finally:
        page.close()
