"""«Save and Continue» pressed once per Workday step by `tooling/avanzar_ventana.js`, in real headless Chrome against the two-step
fixture (tests/fixtures/prellenado/workday-avanza.html: no form element, as Workday's own steps) served as a Workday tenant's own host.

Intent (approved plan for advancing steps): after a step's fill Hunter presses the system's advance button, chosen by its exact visible text,
only when the step reads complete and the person has not touched the page; never on Review, never a submit; a step that does not change after
the press stops with one line and is never pressed again; a page of no listed system never advances."""

import pytest

from tests.chrome_pipe import needs_chrome
from tests.support_avanzar_workday import (load, step, visible_step)

pytestmark = needs_chrome


def test_a_ready_step_is_pressed_once_and_the_next_step_is_not_pressed_on_its_review_button(workday):
    page, context = load(workday)
    try:
        assert step(page, context) == "pressed" and visible_step(page) == 2
        assert page.eval("window.clickLog") == ["Save and Continue"]
        assert step(page, context) == "waiting"  # «Review and Submit» is no advance text
        assert page.eval("window.clickLog") == ["Save and Continue"] and page.eval("window.submitted") == 0
    finally:
        page.close()


@pytest.mark.parametrize("prepare", [
    "document.getElementById('input-1').required = true",                                          # a required control left empty
    "document.getElementById('input-1').setAttribute('aria-invalid', 'true')",                      # flagged by the page
    "document.getElementById('input-1').type = 'password'",                                         # a password
    "document.body.insertAdjacentHTML('beforeend', '<div class=\"g-recaptcha captcha\">x</div>')",  # a captcha
    "document.getElementById('input-5').insertAdjacentHTML('afterend', '<input aria-label=\"Verification code\">')",  # a code
    "document.body.insertAdjacentHTML('beforeend', '<div role=alert>Error</div>')",               # a page error
    "document.body.insertAdjacentHTML('beforeend', '<button type=button>Submit</button>')",        # a submit control
    "document.body.insertAdjacentHTML('beforeend', '<button type=button>Create Account</button>')",
], ids=["empty", "invalid", "password", "captcha", "code", "error", "submit", "create-account"])


def test_a_step_that_is_not_ready_or_is_a_review_or_holds_a_submit_is_never_pressed(workday, prepare):
    page, context = load(workday, before=prepare)
    try:
        assert step(page, context) == "waiting"
        assert page.eval("window.clickLog") == [] and visible_step(page) == 1
    finally:
        page.close()


def test_reaching_review_ends_the_journey_even_if_an_editable_step_opens_again(workday):
    page, context = load(workday)
    page.eval("document.querySelector('h2').textContent = 'Review'")
    try:
        page.eval("document.querySelector('h2').textContent = 'My Experience'", context)  # Review was on screen only for a moment, and nothing asked for a press then
        page.eval("new Promise((r) => setTimeout(r, 100))", wait=True)
        assert step(page, context) == "stopped" and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_a_step_changing_shape_while_the_press_waits_is_not_pressed(workday):
    page, context = load(workday)
    try:
        page.eval("setTimeout(() => document.getElementById('input-5').insertAdjacentHTML('afterend', '<label for=late>Optional</label><input id=late>'), 200)")
        assert step(page, context) == "waiting" and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_the_newest_fill_that_ends_while_the_previous_one_waits_is_still_heard(workday):
    page, context = load(workday)
    try:
        page.eval("""(async () => {
          await MiBusquedaForm.apply([], {}, {track: true, windowOnly: true, vacancy: {page: location.origin + location.pathname + location.search}, page: location.href});
          let older = true;
          const call = (live) => ({id: HunterAvanzar.id(), vacancy: {page: location.origin + location.pathname + location.search}, page: location.href, read: HunterAvanzar.shape(), pending: () => 0, live});
          const first = HunterAvanzar.step(call(() => older));
          await new Promise((r) => setTimeout(r, 100));
          const second = HunterAvanzar.step(call(() => true));  // the newer fill ends while the first still waits
          older = false;
          globalThis.outcome = [await first, await second];
        })()""", context, wait=True)
        assert page.eval("window.clickLog") == ["Save and Continue"]
    finally:
        page.close()


def test_a_reading_that_ends_after_the_newest_one_never_takes_its_place(workday):
    page, context = load(workday)
    try:
        page.eval("""(async () => {
          await MiBusquedaForm.apply([], {}, {track: true, windowOnly: true, vacancy: {page: location.origin + location.pathname + location.search}, page: location.href});
          let older = true;
          const call = (live) => ({id: HunterAvanzar.id(), vacancy: {page: location.origin + location.pathname + location.search}, page: location.href, read: HunterAvanzar.shape(), pending: () => 0, live});
          const first = HunterAvanzar.step(call(() => older));
          await new Promise((r) => setTimeout(r, 100));
          const newest = HunterAvanzar.step(call(() => true));
          const stale = HunterAvanzar.step(call(() => false));  // an old answer that only now arrives
          older = false;
          await Promise.all([first, newest, stale]);
        })()""", context, wait=True)
        assert page.eval("window.clickLog") == ["Save and Continue"]
    finally:
        page.close()


def test_an_answered_question_swapped_for_another_while_the_press_waits_is_not_pressed(workday):
    page, context = load(workday)
    try:
        page.eval("setTimeout(() => { const old = document.getElementById('input-5'); const fresh = old.cloneNode(); fresh.id = 'input-5'; old.replaceWith(fresh); }, 200)")
        assert step(page, context) == "waiting" and page.eval("window.clickLog") == []  # the same number of controls, not the same ones
    finally:
        page.close()


def test_a_person_who_touched_the_page_in_a_step_stops_that_step(workday):
    page, context = load(workday)
    try:
        page.eval("globalThis.person = 1", context)  # the bridge counted a touch after the fill began
        assert step(page, context) == "stopped" and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_returning_to_a_step_already_pressed_never_presses_it_again(workday):
    page, context = load(workday)
    try:
        assert step(page, context) == "pressed"
        page.eval("document.getElementById('step1').hidden = false; document.getElementById('step2').hidden = true")
        assert step(page, context) == "waiting" and page.eval("window.clickLog") == ["Save and Continue"]
    finally:
        page.close()


@pytest.mark.parametrize("prepare", [
    "document.body.insertAdjacentHTML('beforeend', '<span id=n>Submit</span>'); document.getElementById('save-continue').setAttribute('aria-labelledby', 'n')",
    "document.getElementById('save-continue').setAttribute('aria-labelledby', 'missing')",
    "document.body.insertAdjacentHTML('beforeend', '<button type=button id=other>Other</button><label for=other><img alt=\"Submit\" src=\"data:image/gif;base64,R0lGODlhAQABAAAAACw=\"></label>')",
    "document.body.insertAdjacentHTML('beforeend', '<button type=button><svg aria-labelledby=hid2></svg></button><span id=hid2 hidden>Submit</span>')",
    "document.body.insertAdjacentHTML('beforeend', '<button type=button><svg aria-labelledby=hid3></svg><span aria-hidden=true>&rarr;</span></button><span id=hid3 hidden>Submit</span>')",
    "document.querySelector('h2').insertAdjacentHTML('afterend', '<h2>Fix the errors</h2>')",
    "document.getElementById('input-3').value = 'apply@example.com'; document.getElementById('input-3').required = true; document.getElementById('input-3').type = 'text'; document.getElementById('input-4').value = 'x'",
], ids=["labelled-submit", "unresolved-name", "other-action-image-label", "icon-named-by-outside-reference", "icon-with-decorative-arrow", "two-titles", "answers-are-not-buttons"])


def test_an_accessible_name_an_ambiguous_step_title_or_an_answer_that_looks_like_a_send(workday, prepare):
    page, context = load(workday, before=prepare)
    try:
        want = "pressed" if prepare.startswith("document.getElementById('input-3')") else "waiting"
        assert step(page, context) == want
        assert page.eval("window.clickLog") == (["Save and Continue"] if want == "pressed" else [])
    finally:
        page.close()


def test_a_button_below_the_visible_area_is_brought_into_view_and_pressed(workday):
    page, context = load(workday, before="document.getElementById('save-continue').style.marginTop = '4000px'")
    try:
        assert step(page, context) == "pressed" and page.eval("window.clickLog") == ["Save and Continue"]
    finally:
        page.close()


def test_a_press_that_changes_nothing_stops_with_one_line_and_is_never_retried(workday):
    page, context = load(workday, before="document.getElementById('save-continue').replaceWith(document.getElementById('save-continue').cloneNode(true))")
    try:
        assert step(page, context) == "stopped"
        assert page.eval("lines", context) == ["Hunter pulsó «Save and Continue» y la página no cambió: sigue tú en este paso."]
        assert step(page, context) == "stopped" and page.eval("window.clickLog") == ["Save and Continue"]
    finally:
        page.close()


def test_a_button_is_chosen_by_its_exact_text_never_by_its_automation_id(workday):
    page, context = load(workday, before="document.getElementById('save-continue').textContent = 'Next'")
    try:
        assert step(page, context) == "waiting" and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_no_confirmed_vacancy_another_page_or_pending_questions_never_press(workday):
    page, context = load(workday)
    try:
        assert step(page, context, vacancy=False) == "waiting"
        assert step(page, context, pending=1) == "waiting"
        # Only the address differs: the step and the vacancy are valid, so the address is what stops it.
        assert step(page, context, address="http://elsewhere/") == "waiting"
        assert page.eval("window.clickLog") == []
    finally:
        page.close()


@pytest.mark.parametrize("prepare", [
    "document.getElementById('save-continue').type = 'submit'",                                    # it would send the form
    "document.getElementById('save-continue').setAttribute('aria-label', 'Submit application')",    # named as a send
    "document.body.insertAdjacentHTML('beforeend', '<input type=image alt=Go>')",                  # a send by image
    "document.getElementById('input-1').setAttribute('aria-invalid', 'true')",
    "document.body.insertAdjacentHTML('beforeend', '<div aria-live=assertive>Fix</div>')",
    "document.getElementById('input-5').insertAdjacentHTML('afterend', '<div><input type=checkbox name=t aria-required=true><input type=checkbox name=t checked></div>')",
    "document.getElementById('input-5').insertAdjacentHTML('afterend', '<div data-automation-id=multiSelectContainer><input data-automation-id=searchBox value=Mex></div>')",
    "document.getElementById('save-continue').style.opacity = 0",
], ids=["submit-type", "accessible-send", "image-send", "invalid-group", "assertive", "required-box", "typed-search", "transparent"])


def test_a_button_that_sends_or_cannot_be_pressed_or_a_step_the_page_flags_never_advances(workday, prepare):
    page, context = load(workday, before=prepare)
    try:
        assert step(page, context) == "waiting" and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_a_secondary_add_button_does_not_hold_back_a_ready_step(workday):
    page, context = load(workday, before="document.body.insertAdjacentHTML('beforeend', '<button type=button>Add Another</button>')")
    try:
        assert step(page, context) == "pressed" and page.eval("window.clickLog") == ["Save and Continue"]
    finally:
        page.close()


def test_a_question_that_appears_in_the_step_after_the_press_never_brings_a_second_press(workday):
    page, context = load(workday, before="document.getElementById('save-continue').addEventListener('click', (e) => { document.getElementById('input-5').insertAdjacentHTML('afterend', '<input id=extra>'); e.stopImmediatePropagation(); }, true)")
    try:
        assert step(page, context) == "stopped"  # the same step, a changed form: stopped with its line, not read as the next step
        assert step(page, context) == "stopped" and page.eval("window.clickLog") == ["Save and Continue"]
    finally:
        page.close()


@pytest.mark.parametrize("prepare", [
    "document.body.insertAdjacentHTML('beforeend', '<div data-automation-id=errorMessage>Required</div>')",
    "document.getElementById('input-5').insertAdjacentHTML('afterend', '<div data-automation-id=multiSelectContainer><input data-automation-id=searchBox aria-invalid=true><div data-automation-id=selectedItem>Mexico</div></div>')",
    "document.getElementById('input-5').insertAdjacentHTML('afterend', '<button type=button aria-haspopup=listbox aria-required=true aria-label=\"Choose a date Required\">Jan 5</button>')",
    "document.getElementById('input-5').insertAdjacentHTML('afterend', '<button type=button aria-haspopup=menu aria-required=true>Anything</button>')",
    "document.getElementById('save-continue').innerHTML = '<span aria-hidden=true>Save and Continue</span><img alt=Submit src=\"data:image/gif;base64,R0lGODlhAQABAAAAACw=\">'",
    "document.getElementById('save-continue').parentElement.setAttribute('aria-disabled', 'true')",
    "document.getElementById('input-5').insertAdjacentHTML('afterend', '<fieldset><legend>Pick one *</legend><input type=radio name=pick required aria-label=A><input type=radio name=pick required aria-label=B></fieldset>'); document.body.insertAdjacentHTML('beforeend', '<form><input type=radio name=pick checked aria-label=C></form>')",
    "document.body.insertAdjacentHTML('beforeend', '<span id=n aria-label=Submit>Save and Continue</span>'); document.getElementById('save-continue').setAttribute('aria-labelledby', 'n')",
    "document.getElementById('input-5').insertAdjacentHTML('afterend', '<button type=button aria-haspopup=listbox aria-label=\"Start Date Required\">Select Date</button>')",
    "document.body.insertAdjacentHTML('beforeend', '<span id=h hidden>Submit</span><button type=button aria-labelledby=h><img alt=\"\" src=\"data:image/gif;base64,R0lGODlhAQABAAAAACw=\"></button>')",
    "document.body.insertAdjacentHTML('beforeend', '<button type=button>Review and Submit</button>')",
    "document.body.insertAdjacentHTML('beforeend', '<label for=sc>Submit</label>'); document.getElementById('save-continue').id = 'sc'",
    "document.getElementById('input-5').insertAdjacentHTML('afterend', '<div data-automation-id=dateSectionMonth><button type=button aria-haspopup=listbox aria-required=true aria-label=\"Choose Required\">MM</button></div>')",
], ids=["error-message", "invalid-prompt", "date-menu", "other-menu", "image-name", "disabled-ancestor", "form-beside-radios", "labelledby-aria-label", "date-required-at-end", "hidden-labelled-submit", "composite-final", "label-names-submit", "date-container"])


def test_signals_the_shared_reading_or_the_name_leave_unread_never_advance(workday, prepare):
    page, context = load(workday, before=prepare)
    try:
        assert step(page, context) == "waiting" and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_a_menu_the_page_marks_required_and_answered_does_not_hold_back_the_step(workday):
    page, context = load(workday, before="document.getElementById('input-5').insertAdjacentHTML('afterend', '<button type=button aria-haspopup=listbox aria-required=true aria-label=\"Country Required\">Mexico</button>')")
    try:
        assert step(page, context) == "pressed"
    finally:
        page.close()


def test_a_subtitle_or_a_blank_loading_screen_is_no_advance_and_the_step_stops_with_its_line(workday):
    page, context = load(workday, before="document.getElementById('save-continue').addEventListener('click', (e) => { e.stopImmediatePropagation(); document.querySelector('h2').insertAdjacentHTML('afterend', '<h2>Check the fields</h2>'); }, true)")
    try:
        assert step(page, context) == "stopped" and len(page.eval("lines", context)) == 1
    finally:
        page.close()
    page, context = load(workday, before="document.getElementById('save-continue').addEventListener('click', (e) => { e.stopImmediatePropagation(); const h = document.querySelector('h2'); h.hidden = true; setTimeout(() => { h.hidden = false; }, 600); }, true)")
    try:
        assert step(page, context) == "stopped" and page.eval("window.clickLog") == ["Save and Continue"]  # the title came back: the same step
    finally:
        page.close()


def test_a_page_of_no_listed_system_installs_nothing(workday):
    page, context = load(workday, host="127.0.0.1")
    try:
        assert page.eval("typeof HunterAvanzar", context) == "undefined"
    finally:
        page.close()


# The whole path through the window's real bridge. Hunter's side is the server's own: prefill.plan over each fill message's real field
# ids (with or without a saved answer to the menu), and the identity paso_workday.page gives the logical address this load stands for.
