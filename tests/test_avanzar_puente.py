"""The form window's bridge advancing Workday steps (`tooling/puente_ventana.js` with `tooling/avanzar_ventana.js`), in real headless Chrome against the invented three-step tenant: the fill, the questions each reading keeps, and where the journey ends."""

import pytest

from tests.chrome_pipe import needs_chrome
from tests.support_agente_puente import press_key
from tests.support_comprobar import nodes, panel_texts, press
from tests.support_avanzar_workday import (ADVANCE_JS, ASKED, FORM_JS, OTHER, POSTING, journey, load, load_fixture, settle, step)

pytestmark = needs_chrome


def test_from_the_fill_the_bridge_advances_two_steps_and_stops_on_review_without_pressing_submit(workday):
    page, context = journey(workday, answers=[("Are you age 18 or over?", "Yes")])
    try:
        page.wait("!document.getElementById('step3').hidden", timeout=30)
        settle(page)
        assert [c for c in page.eval("window.clickLog") if c == "Save and Continue"] == ["Save and Continue"] * 2
        assert page.eval("window.submittedByButton || 0") == 0 and page.eval("window.submitted") == 0
        assert page.eval("[first.value, linkedin.value, age.textContent]") == ["Ana", "https://www.linkedin.com/in/ana-ficticia", "Yes"]
        assert len([c for c in page.eval("window.clickLog") if c.startswith("Save")]) == 2  # Review: nothing more is pressed
    finally:
        page.close()


def test_a_menu_with_no_saved_answer_is_left_to_the_person_and_the_step_is_not_advanced(workday):
    page, context = journey(workday)
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        settle(page, 3)
        assert page.eval("age.textContent") == "Select One" and page.eval("document.getElementById('step3').hidden")
        assert [c for c in page.eval("window.clickLog") if c.startswith("Save")] == ["Save and Continue"]
    finally:
        page.close()


def test_an_answer_carrying_no_vacancy_is_filled_but_never_pressed(workday):
    page, context = journey(workday, logical=OTHER + "/apply/autofillWithResume")
    try:
        page.wait("first.value !== ''")
        settle(page)
        assert page.eval("window.clickLog") == []
        # The window still follows the page's changed questions as before; the title and single-question steps are only for a confirmed page.
        page.eval("document.getElementById('step1').hidden = true; document.getElementById('step2').hidden = false")
        page.wait("posted.filter((m) => m.type === 'fill').length === 2", timeout=20, context=context)
        settle(page)
        assert page.eval("window.clickLog") == []
    finally:
        page.close()


def test_a_lone_question_step_is_not_followed_without_a_confirmed_vacancy(workday):
    page, context = journey(workday, logical=OTHER + "/apply/autofillWithResume", before="\n" + SINGLE)
    try:
        page.wait("first.value !== ''")
        page.eval("document.getElementById('step1').remove(); document.getElementById('step2').hidden = false")
        settle(page, 3)
        assert page.eval("posted.filter((m) => m.type === 'fill').length", context) == 1 and page.eval("only.value") == ""
    finally:
        page.close()


def test_a_key_of_the_person_during_the_fill_keeps_the_step_from_advancing(workday):
    page, context = journey(workday, before="\nglobalThis.slow = true;")
    try:
        page.wait("posted.some((m) => m.type === 'fill')", timeout=20, context=context)
        press_key(page)
        settle(page, 3.5)
        assert page.eval("window.clickLog") == [] and page.eval("document.getElementById('step1').hidden") is False
    finally:
        page.close()


def test_a_page_the_real_door_does_not_identify_is_still_filled_but_never_pressed(workday):
    page, context = journey(workday, logical=OTHER + "/apply/autofillWithResume")
    try:
        page.wait("first.value === 'Ana'", timeout=20)
        settle(page)
        assert page.eval("window.clickLog") == []
    finally:
        page.close()


def test_a_question_left_for_the_person_keeps_the_step_from_advancing(workday):
    page, context = journey(workday, before="\ndocument.getElementById('first').insertAdjacentHTML('afterend', '<label for=nick>Nickname</label><input id=nick>');")
    try:
        page.wait("first.value === 'Ana'", timeout=20)
        settle(page, 3)
        assert page.eval("window.clickLog") == []
    finally:
        page.close()


EXTRA = "document.getElementById('first').insertAdjacentHTML('afterend', '<label for=email>Email *</label><input id=email required type=email>');"


def test_the_same_step_asked_again_after_a_key_is_still_the_persons_and_the_identical_step_without_one_advances(workday):
    # Both steps end fully answered (the extra field is an email the plan fills), so only the person's key can be what holds the first back.
    page, context = journey(workday, before="\nglobalThis.slow = true;")
    try:
        page.wait("posted.some((m) => m.type === 'fill')", timeout=20, context=context)
        press_key(page)
        settle(page, 3)
        page.eval(EXTRA)
        page.wait("posted.filter((m) => m.type === 'fill').length >= 2", timeout=20, context=context)
        settle(page, 3)
        assert page.eval("email.value") != "" and page.eval("window.clickLog") == []
    finally:
        page.close()
    page, context = journey(workday, before="\nglobalThis.slow = true;")
    try:
        page.wait("first.value === 'Ana'", timeout=20)
        page.eval(EXTRA)
        page.wait("posted.filter((m) => m.type === 'fill').length >= 2", timeout=20, context=context)
        page.wait("window.clickLog.length >= 1", timeout=30)
        assert page.eval("email.value") != ""
    finally:
        page.close()


SINGLE = """document.getElementById('step2').innerHTML = '<h2>Application Questions</h2><label for=only>LinkedIn Profile *</label><input id=only required data-automation-id=linkedinQuestion><button type=button data-automation-id=pageFooterNextButton id=last>Save and Continue</button>';
window.lastPresses = 0;
document.getElementById('last').addEventListener('click', () => { window.lastPresses += 1; document.getElementById('step2').hidden = true; document.getElementById('step3').hidden = false; });
document.querySelector('#step1 button').addEventListener('click', () => setTimeout(() => document.getElementById('step1').remove(), 0));"""


def test_a_step_replaced_outright_by_one_with_a_single_question_is_filled_and_pressed_once(workday):
    page, context = journey(workday, before="\n" + SINGLE)
    try:
        page.wait("!document.getElementById('step3').hidden", timeout=40)
        settle(page, 2)
        assert page.eval("document.getElementById('step1') === null")  # the old controls are gone, not hidden
        assert page.eval("document.getElementById('only').value") == "https://www.linkedin.com/in/ana-ficticia"
        assert page.eval("window.lastPresses", context) == 1 and page.eval("window.submittedByButton || 0") == 0
    finally:
        page.close()


def test_the_line_left_when_a_step_did_not_change_stays_on_the_panel_after_the_page_asks_again(workday):
    stuck = "document.querySelector('#step1 button').addEventListener('click', (e) => e.stopImmediatePropagation(), true);"
    # The panel's shadow root is closed: the test opens it so it can read what the person reads.
    opened = "const real = Element.prototype.attachShadow; Element.prototype.attachShadow = function (o) { return real.call(this, {...o, mode: 'open'}); };"
    shown = "((document.getElementById('mi-busqueda-panel') || {}).shadowRoot || {textContent: ''}).textContent"
    page, context = journey(workday, before="\n" + opened + stuck)
    try:
        page.wait(shown + ".includes('no cambió')", timeout=30)
        page.eval(EXTRA)
        page.wait("posted.filter((m) => m.type === 'fill').length >= 2", timeout=20, context=context)
        settle(page)
        text = page.eval(shown)
        assert "no cambió" in text and "Comprobar ahora" in text
    finally:
        page.close()


def test_a_key_pressed_under_a_blank_title_still_counts_for_the_step_that_then_gets_one(workday):
    page, context = journey(workday, before="\nglobalThis.slow = true;")
    try:
        page.wait("posted.some((m) => m.type === 'fill')", timeout=20, context=context)
        page.eval("document.querySelector('#step1 h2').hidden = true")  # the page is between two titles
        press_key(page)
        page.eval("document.querySelector('#step1 h2').hidden = false")
        settle(page, 3.5)
        assert page.eval("window.clickLog") == [] and page.eval("document.getElementById('step1').hidden") is False
    finally:
        page.close()


def test_losing_the_confirmed_page_is_no_reason_to_fill_again(workday):
    page, context = journey(workday, answers=[])  # the menu has no saved answer: the second step stays for the person
    try:
        page.wait("posted.filter((m) => m.type === 'fill').length === 2", timeout=40, context=context)
        settle(page)
        page.eval("history.pushState({}, '', location.pathname + '?elsewhere=1'); document.body.insertAdjacentHTML('beforeend', '<p>changed</p>')")
        settle(page, 3)
        assert page.eval("posted.filter((m) => m.type === 'fill').length", context) == 2
    finally:
        page.close()


def test_an_optional_search_box_that_appears_while_the_press_waits_is_not_pressed(workday):
    page, context = load(workday)
    try:
        page.eval("setTimeout(() => document.getElementById('input-5').insertAdjacentHTML('afterend', '<div data-automation-id=multiSelectContainer><input data-automation-id=searchBox aria-label=Skills></div>'), 200)")
        assert step(page, context) == "waiting" and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_a_subtitle_added_by_the_press_does_not_let_the_next_fill_press_again(workday):
    # The step keeps its h1 and gains an h2, so its id changes without the step changing: the press is still being confirmed and nothing else is pressed.
    page, context = load(workday, before="document.querySelector('h2').outerHTML = '<h1>My Information</h1>';"
                         "document.getElementById('save-continue').addEventListener('click', (e) => { e.stopImmediatePropagation(); document.querySelector('h1').insertAdjacentHTML('afterend', '<h2>Check the fields</h2>'); }, true)")
    try:
        page.eval("""window.first = (async () => { const own = location.origin + location.pathname + location.search;
          await MiBusquedaForm.apply([], {}, {track: true, windowOnly: true, vacancy: {page: own}, page: location.href});
          return HunterAvanzar.step({id: HunterAvanzar.id(), vacancy: {page: own}, page: location.href, read: HunterAvanzar.shape(), pending: () => 0}); })()""", context)
        page.eval("new Promise((r) => setTimeout(r, 3200))", wait=True)  # the bridge's next fill of the «new» step arrives while the first is still confirming
        assert page.eval("window.clickLog") == ["Save and Continue"] and page.eval("[...document.querySelectorAll('h2')].filter((h) => h.offsetParent).length") == 1  # the first press happened and the subtitle is there
        assert step(page, context) == "stopped"
        assert page.eval("window.clickLog") == ["Save and Continue"]
    finally:
        page.close()


def test_editing_from_review_is_not_filled_again_by_the_window(workday):
    page, context = journey(workday, answers=[("Are you age 18 or over?", "Yes")])
    try:
        page.wait("!document.getElementById('step3').hidden", timeout=40)
        before = page.eval("posted.filter((m) => m.type === 'fill').length", context)
        page.eval("document.getElementById('step3').hidden = true; document.getElementById('step1').hidden = false; document.getElementById('first').value = ''")
        settle(page, 3)
        assert page.eval("posted.filter((m) => m.type === 'fill').length", context) == before
        assert page.eval("document.getElementById('first').value") == ""
    finally:
        page.close()


def test_a_key_under_the_steps_title_still_counts_when_a_subtitle_is_added_and_the_step_is_filled_again(workday):
    page, context = journey(workday, before="\nglobalThis.slow = true; document.querySelector('#step1 h2').outerHTML = '<h1>My Information</h1>';")
    try:
        page.wait("Boolean(document.getElementById('mi-busqueda-panel'))", timeout=20)  # the fill is done and the window watches for another step
        press_key(page)
        page.eval("document.getElementById('step1').insertAdjacentHTML('afterbegin', '<h2>Check the fields</h2>')")
        page.wait("posted.filter((m) => m.type === 'fill').length === 2", timeout=20, context=context)  # the subtitle made the window read the step again
        settle(page, 4)
        assert page.eval("window.clickLog") == [] and page.eval("document.getElementById('step1').hidden") is False
    finally:
        page.close()


def test_a_cv_being_handed_over_when_review_appears_is_not_written_into_the_field(workday):
    cv = "globalThis.cv = {name: 'CV_Ana.pdf', data: btoa('%PDF-1.4 x')}; document.getElementById('step1').insertAdjacentHTML('beforeend', '<div><label for=cvfile>Resume/CV</label><input id=cvfile type=file data-automation-id=file-upload-input-ref></div>');"
    page, context = journey(workday, before="\n" + cv)
    try:
        page.wait("posted.some((m) => m.type === 'attach')", timeout=30, context=context)
        page.eval("document.getElementById('step3').hidden = false")  # Review appears while the hand-over waits
        settle(page, 3)
        assert page.eval("document.getElementById('cvfile').files.length") == 0
    finally:
        page.close()


def test_a_cv_the_window_confirmed_is_not_written_by_the_form_script_when_review_appears_while_it_waits_for_the_file_event(workday):
    cv = "globalThis.cv = {name: 'CV_Ana.pdf', data: btoa('%PDF-1.4 x')}; globalThis.attachAnswer = {handed: true}; document.getElementById('step1').insertAdjacentHTML('beforeend', '<div><label for=cvfile>Resume/CV</label><input id=cvfile type=file data-automation-id=file-upload-input-ref></div>');"
    page, context = journey(workday, before="\n" + cv)
    try:
        page.wait("posted.some((m) => m.type === 'attach')", timeout=30, context=context)
        settle(page, 1.8)  # the window answered (no file event follows) and the bridge waits for it
        page.eval("document.getElementById('step3').hidden = false; document.getElementById('step1').hidden = true")
        settle(page, 3)
        assert page.eval("document.getElementById('cvfile').files.length") == 0
    finally:
        page.close()


@pytest.mark.parametrize("change", [
    "history.pushState(null, '', location.pathname + '?other=1')",                    # the address moves on inside the document
    "document.querySelector('label[for=cvfile]').textContent = 'Portfolio upload'",   # the field is reused for another question
], ids=["address", "question"])


def test_a_cv_being_handed_over_is_not_written_once_the_page_or_the_question_moved_on(workday, change):
    cv = "globalThis.cv = {name: 'CV_Ana.pdf', data: btoa('%PDF-1.4 x')}; document.getElementById('step1').insertAdjacentHTML('beforeend', '<div><label for=cvfile>Resume/CV</label><input id=cvfile type=file data-automation-id=file-upload-input-ref></div>');"
    page, context = journey(workday, before="\n" + cv)
    try:
        page.wait("posted.some((m) => m.type === 'attach')", timeout=30, context=context)
        page.eval(change)
        settle(page, 3)
        assert page.eval("document.getElementById('cvfile').files.length") == 0
    finally:
        page.close()


@pytest.mark.parametrize("change, opens", [
    ("", True),
    ("document.querySelector('label[for=cvfile]').textContent = 'Portfolio upload'", False),
], ids=["same-question", "reworded"])


def test_the_native_picker_opens_only_while_the_field_still_asks_for_the_cv(workday, change, opens):
    cv = "globalThis.cv = {name: 'CV_Ana.pdf', data: btoa('%PDF-1.4 x')}; globalThis.attachAnswer = {handed: true}; document.getElementById('step1').insertAdjacentHTML('beforeend', '<div><label for=cvfile>Resume/CV</label><input id=cvfile type=file data-automation-id=file-upload-input-ref></div>');"
    page, context = journey(workday, before="\n" + cv)
    try:
        page.wait("posted.some((m) => m.type === 'attach')", timeout=30, context=context)
        page.eval("globalThis.picked = 0; document.getElementById('cvfile').showPicker = () => { globalThis.picked += 1; };", context)  # the window's own world holds the field it is handed
        page.eval(change or "0")
        token = page.eval("posted.find((m) => m.type === 'attach').token", context)
        assert page.eval(f"globalThis.HunterEntrega({token!r})", context) is opens  # what the window's own call gets
        assert page.eval("globalThis.picked", context) == int(opens)
    finally:
        page.close()


def test_a_refusal_that_arrives_after_review_does_not_give_the_step_back_to_the_window(workday):
    page, context = journey(workday)
    try:
        page.wait("Boolean(document.getElementById('mi-busqueda-panel'))", timeout=20)
        press_key(page)  # the person has this step: nothing is pressed
        page.eval("""globalThis.slow = true; globalThis.refuse = true;
          document.getElementById('step1').insertAdjacentHTML('beforeend', '<div><label for=extra>Preferred Name</label><input id=extra type=text></div>');
          setTimeout(() => { document.getElementById('step1').hidden = true; document.getElementById('step3').hidden = false; }, 1300);
          setTimeout(() => { document.getElementById('step3').hidden = true; document.getElementById('step1').hidden = false; }, 1500);  // back before the watcher's next look
          setTimeout(() => { globalThis.slow = false; globalThis.refuse = false; }, 2600);""", context)
        page.wait("posted.filter((m) => m.type === 'fill').length === 2", timeout=20, context=context)
        settle(page, 4)  # the refusal came after Review had been on screen; the step is open again
        page.eval("document.getElementById('step1').insertAdjacentHTML('beforeend', '<div><label for=late>LinkedIn Profile</label><input id=late type=text></div>')")
        settle(page, 3)
        assert page.eval("posted.filter((m) => m.type === 'fill').length", context) == 2 and page.eval("document.getElementById('late').value") == ""
    finally:
        page.close()


def test_a_fill_that_is_no_longer_the_newest_does_not_let_the_advance_press(workday):
    page, context = load(workday)
    try:
        answer = page.eval("""(async () => {
          const own = location.origin + location.pathname + location.search;
          await MiBusquedaForm.apply([], {}, {track: true, windowOnly: true, vacancy: {page: own}, page: location.href});
          return HunterAvanzar.step({id: HunterAvanzar.id(), vacancy: {page: own}, page: location.href, read: HunterAvanzar.shape(), pending: () => 0, live: () => false});
        })()""", context, wait=True)
        assert answer == "waiting" and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_a_page_that_keeps_updating_other_text_does_not_keep_a_reworded_question_from_being_read(workday):
    page, context = journey(workday)
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        page.wait("Boolean(document.getElementById('mi-busqueda-panel'))", timeout=20)
        settle(page, 1)
        count = page.eval("posted.filter((m) => m.type === 'fill').length", context)
        page.eval("""document.body.insertAdjacentHTML('beforeend', '<p id=tick></p>');
          setInterval(() => { document.getElementById('tick').firstChild ? document.getElementById('tick').firstChild.data = String(Date.now()) : document.getElementById('tick').append(String(Date.now())); }, 100);
          document.querySelector('label[for=linkedin]').firstChild.data = 'Portfolio Site *';""")
        page.wait(f"posted.filter((m) => m.type === 'fill').length === {count + 1}", timeout=10, context=context)
    finally:
        page.close()


def test_a_menu_option_renamed_by_its_label_attribute_is_read_again(workday):
    page, context = journey(workday)
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        page.wait("posted.filter((m) => m.type === 'fill').length === 2", timeout=20, context=context)
        settle(page, 2)
        page.eval("document.getElementById('step2').insertAdjacentHTML('beforeend', '<div><label for=region>Region</label><select id=region><option value=\"\">Select</option><option value=n label=Norte>Norte</option></select></div>')")
        page.wait("posted.filter((m) => m.type === 'fill').length === 3", timeout=20, context=context)
        settle(page, 2)
        count = page.eval("posted.filter((m) => m.type === 'fill').length", context)
        page.eval("document.querySelector('#region option[value=n]').setAttribute('label', 'Sur')")
        page.wait(f"posted.filter((m) => m.type === 'fill').length === {count + 1}", timeout=10, context=context)
    finally:
        page.close()


def test_a_request_that_already_shows_review_when_it_opens_is_not_filled(workday):
    page, context = journey(workday, before="\ndocument.getElementById('step3').hidden = false;")  # Review is on screen beside an editable field
    try:
        settle(page, 3)
        assert page.eval("document.getElementById('first').value") == "" and page.eval("window.clickLog") == []
        assert page.eval("MiBusquedaForm.panelOpen()", context) is True  # the panel, with its manual check, is drawn though nothing is written
        read = page.eval("MiBusquedaForm.check()", context)  # and the check the button runs knows the confirmed page
        assert read["reason"] != "forms", read  # the page is identified: the answer is about its Review, not about an unknown form
    finally:
        page.close()


def test_a_request_that_opens_on_a_review_with_no_field_still_offers_the_manual_check(workday):
    bare = "\ndocument.body.innerHTML = '<h1>Review</h1><p>Your answers</p><button type=button>Edit</button><button type=button>Submit</button>';"
    page, context = journey(workday, before=bare)
    try:
        settle(page, 3)
        assert page.eval("MiBusquedaForm.panelOpen()", context) is True
        assert page.eval("MiBusquedaForm.check()", context)["reason"] != "forms"
        assert [m["type"] for m in page.eval("posted", context)].count("attach") == 0
        asks = [m for m in page.eval("posted", context) if m["type"] == "fill"]
        assert [(m.get("only"), m["fields"]) for m in asks] == [(True, [])]  # read for whose page it is, asking for no answer
    finally:
        page.close()


def test_a_review_that_shows_only_its_summary_is_read_without_filling_even_when_the_steps_before_it_keep_their_inputs_hidden(workday):
    review = "\nfor (const id of ['step1', 'step2']) document.getElementById(id).hidden = true; document.getElementById('step3').hidden = false; document.querySelector('#step3').innerHTML = '<h1>Review</h1><button type=button>Edit</button><button type=button>Submit</button>';"
    page, context = journey(workday, before=review)
    try:
        settle(page, 3)
        asks = [m for m in page.eval("posted", context) if m["type"] == "fill"]
        assert [(m.get("only"), m["fields"]) for m in asks] == [(True, [])]  # hidden inputs of earlier steps do not make it a form to fill
        assert page.eval("MiBusquedaForm.panelOpen()", context) is True and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_a_control_redrawn_with_the_same_words_before_the_press_is_read_again_and_pressed_once(workday):
    page, context = journey(workday, answers=[("Are you age 18 or over?", "Yes")])
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        page.wait("posted.filter((m) => m.type === 'fill').length === 2", timeout=20, context=context)
        page.eval("""(() => { const old = document.getElementById('linkedin'); const fresh = old.cloneNode(true); fresh.value = '';
          old.replaceWith(fresh); })()""")  # the page draws the same question again between the fill and the press
        settle(page, 10)
        assert page.eval("posted.filter((m) => m.type === 'fill').length", context) >= 3  # it is read again, not left unfilled
        assert page.eval("document.getElementById('linkedin').value") == "https://www.linkedin.com/in/ana-ficticia"
        assert [c for c in page.eval("window.clickLog") if c.startswith("Save")] == ["Save and Continue"] * 2  # one press per step, never a repeated one
    finally:
        page.close()


def test_a_cv_copy_stops_announcing_itself_when_the_question_changes_under_the_first_event(workday):
    page, context = load_fixture(workday, "workday-pasos")
    try:
        seen = page.eval("""(async () => {
          document.body.insertAdjacentHTML('beforeend', '<div><label for=cvx>Resume/CV</label><input id=cvx type=file></div>');
          const file = document.getElementById('cvx'); const seen = [];
          file.addEventListener('input', () => { seen.push('input'); document.querySelector('label[for=cvx]').textContent = 'Portfolio upload'; });
          for (const type of ['change', 'focusout']) file.addEventListener(type, () => seen.push(type));
          const fields = MiBusquedaForm.describe({windowOnly: true, reword: true});
          const asks = fields.find((e) => e.kind === 'file');
          const results = await MiBusquedaForm.apply([{id: asks.id, action: 'file', which: 'resume'}], {resume: {name: 'cv.pdf', data: btoa('%PDF-1.4 x')}},
            {windowOnly: true, track: true, vacancy: {page: location.href}, page: location.href, handOff: async () => false});
          return [seen, results.map((r) => r.done)];
        })()""", context, wait=True)
        assert seen == [["input"], [False]]  # the page heard of no answer to the question it no longer asks, and the result is not kept
    finally:
        page.close()


def test_a_workday_menu_keeping_exactly_the_saved_answer_of_its_new_question_is_no_longer_owed(workday):
    page, context = journey(workday, answers=[("Are you age 21 or over?", "Yes")])
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        page.wait("Boolean(document.getElementById('mi-busqueda-panel'))", timeout=20)
        page.eval("document.getElementById('age').textContent = 'Yes'")  # the person's own answer
        settle(page, 1)
        count = page.eval("posted.filter((m) => m.type === 'fill').length", context)
        page.eval("document.getElementById('age-question').textContent = 'Are you age 21 or over?*'")
        page.wait(f"posted.filter((m) => m.type === 'fill').length === {count + 1}", timeout=10, context=context)
        settle(page, 1)
        assert page.eval("MiBusquedaForm.owedCount()", context) == 0  # the saved answer to the new question is the very selection it holds
    finally:
        page.close()


def test_two_distinct_controls_reworded_to_the_same_question_are_two_pending_questions(workday):
    page, context = journey(workday)
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        page.wait("posted.filter((m) => m.type === 'fill').length === 2", timeout=20, context=context)
        page.eval("""document.getElementById('step2').insertAdjacentHTML('beforeend', '<div><label for=na>Nick A</label><input id=na value=aa></div><div><label for=nb>Nick B</label><input id=nb value=bb></div>')""")
        page.wait("posted.filter((m) => m.type === 'fill').length === 3", timeout=20, context=context)
        settle(page, 1)
        base = page.eval("MiBusquedaForm.pending()", context)
        page.eval("document.querySelector('label[for=na]').textContent = 'Hobby'; document.querySelector('label[for=nb]').textContent = 'Hobby'")
        page.wait("posted.filter((m) => m.type === 'fill').length === 4", timeout=20, context=context)
        settle(page, 1)
        assert page.eval("MiBusquedaForm.owedCount()", context) == 2 and page.eval("MiBusquedaForm.pending()", context) == base + 2
    finally:
        page.close()


def test_a_late_answer_the_door_no_longer_identifies_does_not_write_into_a_step_reopened_from_review(workday):
    page, context = journey(workday, answers=[("Are you age 18 or over?", "Yes")])
    try:
        page.wait("Boolean(document.getElementById('mi-busqueda-panel'))", timeout=20)
        press_key(page)  # the person has this step: nothing is pressed
        ASKED["logical"] = OTHER + "/apply/autofillWithResume"  # the door will not identify the next answer
        page.eval("""globalThis.slow = true; document.getElementById('first').value = '';
          document.getElementById('step1').insertAdjacentHTML('beforeend', '<div><label for=extra>Preferred Name</label><input id=extra type=text></div>');
          setTimeout(() => { document.getElementById('step1').hidden = true; document.getElementById('step3').hidden = false; }, 900);
          setTimeout(() => { document.getElementById('step3').hidden = true; document.getElementById('step1').hidden = false; }, 1300);""", context)
        page.wait("posted.filter((m) => m.type === 'fill').length === 2", timeout=20, context=context)
        settle(page, 4)
        assert page.eval("document.getElementById('first').value") == ""
    finally:
        ASKED["logical"] = POSTING + "/apply/autofillWithResume"
        page.close()


@pytest.mark.parametrize("answers, presses", [([("Are you age 18 or over?", "Yes"), ("Are you age 21 or over?", "Yes")], 2), ([("Are you age 18 or over?", "Yes")], 1)])
def test_a_question_reworded_while_the_step_is_filled_is_read_again_and_pressed_only_with_its_own_answer(workday, answers, presses):
    reword = """
{const post = webkit.messageHandlers.hunter.postMessage; let fills = 0;
 webkit.messageHandlers.hunter.postMessage = async (m) => { const r = await post(m); if (m.type === 'fill' && ++fills === 2) document.getElementById('age-question').textContent = 'Are you age 21 or over?*'; return r; };}"""
    page, context = journey(workday, answers=answers, before=reword)
    try:
        settle(page, 12)
        assert len([c for c in page.eval("window.clickLog") if c.startswith("Save")]) == presses
        assert page.eval("age.textContent") == ("Yes" if presses == 2 else "Select One")
    finally:
        page.close()


def test_a_text_field_the_page_reuses_for_another_question_keeps_the_step_from_being_pressed(workday):
    reword = """
{const post = webkit.messageHandlers.hunter.postMessage; let fills = 0;
 webkit.messageHandlers.hunter.postMessage = async (m) => { const r = await post(m); if (m.type === 'fill' && ++fills === 2) document.querySelector('label[for=linkedin]').textContent = 'Portfolio Site *'; return r; };}"""
    page, context = journey(workday, answers=[("Are you age 18 or over?", "Yes")], before=reword)
    try:
        page.eval("document.getElementById('linkedin').addEventListener('input', () => { window.wrote = (window.wrote || 0) + 1; })")
        settle(page, 10)
        assert [c for c in page.eval("window.clickLog") if c.startswith("Save")] == ["Save and Continue"]  # step 1 only
        # The answer the plan gave was for «LinkedIn Profile»: the field now asks something else, so nothing was written or announced to the page.
        assert page.eval("document.getElementById('linkedin').value") == "" and page.eval("window.wrote | 0") == 0
        assert page.eval("MiBusquedaForm.pending()", context) > 0
    finally:
        page.close()


def test_an_answer_an_earlier_question_left_in_a_reused_field_stays_pending_through_the_readings_that_follow(workday):
    page, context = journey(workday)  # no saved menu answer: step 2 stays for the person and keeps being read
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        page.wait("document.getElementById('linkedin').value !== ''", timeout=20)
        settle(page, 2)
        count = page.eval("posted.filter((m) => m.type === 'fill').length", context)
        page.eval("document.querySelector('label[for=linkedin]').firstChild.data = 'Portfolio Site *'")  # the same node, another question
        page.wait(f"posted.filter((m) => m.type === 'fill').length === {count + 1}", timeout=10, context=context)
        settle(page, 1)
        pending = page.eval("MiBusquedaForm.pending()", context)
        page.eval("document.getElementById('step2').insertAdjacentHTML('beforeend', '<div><label for=extra>Preferred Name</label><input id=extra type=text></div>')")  # another field makes the next reading
        page.wait(f"posted.filter((m) => m.type === 'fill').length === {count + 2}", timeout=10, context=context)
        settle(page, 1)
        assert page.eval("document.getElementById('linkedin').value") == "https://www.linkedin.com/in/ana-ficticia"  # never overwritten
        assert page.eval("MiBusquedaForm.owedCount()", context) == 1
        assert pending == 2 and page.eval("MiBusquedaForm.pending()", context) == pending  # the menu and the reused field, each once, outlasting the reading the other field caused
        assert [c for c in page.eval("window.clickLog") if c.startswith("Save")] == ["Save and Continue"]  # only step 1 was pressed
    finally:
        page.close()


def test_a_workday_menu_that_keeps_its_selection_under_another_question_is_owed_to_the_person(workday):
    page, context = journey(workday)
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        page.wait("Boolean(document.getElementById('mi-busqueda-panel'))", timeout=20)
        page.eval("document.getElementById('age').textContent = 'Yes'")  # the person's own answer to the menu
        settle(page, 1)
        assert page.eval("MiBusquedaForm.owedCount()", context) == 0
        count = page.eval("posted.filter((m) => m.type === 'fill').length", context)
        listed = page.eval("MiBusquedaForm.pending()", context)
        page.eval("document.getElementById('age-question').textContent = 'Are you age 21 or over?*'")
        page.wait(f"posted.filter((m) => m.type === 'fill').length === {count + 1}", timeout=10, context=context)
        settle(page, 1)
        assert page.eval("MiBusquedaForm.owedCount()", context) == 1  # not described (it holds an answer), yet the answer is the earlier question's
        assert page.eval("MiBusquedaForm.pending()", context) == listed + 1  # and «Te tocan» lists it, so what blocks the press is visible
    finally:
        page.close()


def test_a_search_that_keeps_its_chosen_option_under_another_question_is_owed_to_the_person(workday):
    page, context = load_fixture(workday, "workday-menus")
    try:
        page.eval("document.querySelector('#hear [data-automation-id=selected]').innerHTML = '<div data-automation-id=selectedItem>LinkedIn</div>'")
        page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        assert page.eval("MiBusquedaForm.owedCount()", context) == 0
        page.eval("document.querySelector('label[for=hear-search]').textContent = 'Which event did you attend?'; MiBusquedaForm.describe({windowOnly: true})", context)
        assert page.eval("MiBusquedaForm.owedCount()", context) == 1
    finally:
        page.close()


def test_a_reworded_field_is_flagged_on_every_reading_and_keeps_its_name_for_the_reserved_question_checks(workday):
    page, context = journey(workday)
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        got = page.eval("""(() => { const all = () => MiBusquedaForm.describe({windowOnly: true, reword: true}).filter((e) => e.name);
          const first = all();
          const text = first.find((e) => e.kind === 'text');
          MiBusquedaForm.targetOf(text.id).labels[0].firstChild.data = 'Last Name';
          const reads = [all(), all()].map((r) => r.map((e) => [e.name, e.label, e.reworded === true]));
          const plain = MiBusquedaForm.describe({windowOnly: true}).some((e) => e.reworded);  // a reading the server has not confirmed as the chosen step's
          return [first.map((e) => [e.name, e.label, e.kind === 'text']), reads, plain]; })()""", context)
        first, reads, plain = got
        assert plain is False  # the flag is the confirmed window reading's alone
        renamed = next(name for name, _, text in first if text)
        assert renamed == "linkedinQuestion" and {name for name, *_ in first} == {"age", "linkedinQuestion"}  # the replica's own identifiers, pinned
        assert len(first) >= 2
        for read in reads:  # the name stays (salary and demographic questions are recognised by it), on the second reading too
            assert sorted(name for name, *_ in read) == sorted(name for name, *_ in first)
            assert [(name, label) for name, label, flag in read if flag] == [(renamed, "Last Name")]
            assert {name for name, label, flag in read if not flag} == {"age"}  # the untouched field keeps its own name and is not flagged
    finally:
        page.close()


def test_a_group_whose_first_member_goes_away_with_its_question_is_owed_to_the_person(workday):
    page, context = journey(workday)
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        page.eval("""document.getElementById('step2').insertAdjacentHTML('beforeend', '<fieldset id=contact><legend>Preferred contact</legend><label><input type=radio name=contact value=a>Mail</label><label><input type=radio name=contact value=b checked>Phone</label><label><input type=radio name=contact value=c>Text</label></fieldset>')""")
        page.wait("posted.filter((m) => m.type === 'fill').length >= 2", timeout=20, context=context)
        settle(page, 1)
        assert page.eval("MiBusquedaForm.owedCount()", context) == 0
        count = page.eval("posted.filter((m) => m.type === 'fill').length", context)
        page.eval("document.querySelector('#contact legend').textContent = 'Preferred language'; document.querySelector('#contact input[value=a]').closest('label').remove()")
        page.wait(f"posted.filter((m) => m.type === 'fill').length > {count}", timeout=10, context=context)
        settle(page, 1)
        assert page.eval("MiBusquedaForm.owedCount()", context) == 1
    finally:
        page.close()


@pytest.mark.parametrize("setup, change", [
    ("", "document.querySelector('label[for=linkedin]').firstChild.data = 'Portfolio Site *'"),
    ("document.getElementById('step2').insertAdjacentHTML('beforeend', '<input id=anon aria-label=Nickname>');", "document.getElementById('anon').setAttribute('aria-label', 'Hobby')"),
])


def test_a_question_renamed_without_replacing_any_node_is_read_again(workday, setup, change):
    page, context = journey(workday)  # no saved menu answer: the step stays unpressed and watched
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        page.wait("posted.filter((m) => m.type === 'fill').length === 2", timeout=20, context=context)
        page.wait("Boolean(document.getElementById('mi-busqueda-panel'))", timeout=20)
        if setup:
            page.eval(setup)
            page.wait("posted.filter((m) => m.type === 'fill').length === 3", timeout=10, context=context)
        settle(page, 2)
        count = page.eval("posted.filter((m) => m.type === 'fill').length", context)
        page.eval(change)
        page.wait(f"posted.filter((m) => m.type === 'fill').length === {count + 1}", timeout=10, context=context)
    finally:
        page.close()


def test_a_fill_the_door_turns_down_takes_back_the_permission_to_read_a_new_title(workday):
    page, context = journey(workday)
    try:
        page.wait("Boolean(document.getElementById('mi-busqueda-panel'))", timeout=20)
        press_key(page)
        page.eval("globalThis.refuse = true; document.getElementById('step1').insertAdjacentHTML('beforeend', '<div><label for=extra>Preferred Name</label><input id=extra type=text></div>');", context)
        page.wait("posted.filter((m) => m.type === 'fill').length === 2", timeout=20, context=context)
        settle(page, 1)
        page.eval("document.querySelector('#step1 h2').textContent = 'About you'")  # only the title changes
        settle(page, 3)
        assert page.eval("posted.filter((m) => m.type === 'fill').length", context) == 2
    finally:
        page.close()


def test_a_radio_group_is_the_same_question_only_while_its_options_mean_the_same(workday):
    page, context = load(workday)
    try:
        page.eval("""document.body.insertAdjacentHTML('beforeend', '<fieldset id=g><legend>Work authorization</legend><label><input type=radio name=wa value=1>Yes, I am</label><label><input type=radio name=wa value=2>No</label></fieldset>')""")
        first = page.eval("MiBusquedaForm.questionOf(document.querySelector('#g input'))", context)
        page.eval("document.querySelector('#g label').lastChild.textContent = 'Yes, with sponsorship'")
        assert page.eval("MiBusquedaForm.questionOf(document.querySelector('#g input'))", context) != first
    finally:
        page.close()


def test_the_advance_is_installed_in_the_main_frame_of_a_workday_page_and_never_in_a_frame_inside_it(workday):
    page, context = load(workday)
    try:
        page.eval("document.body.insertAdjacentHTML('beforeend', '<iframe id=inner src=\"/workday-pasos.html\"></iframe>')")
        page.wait("document.getElementById('inner').contentDocument && document.getElementById('inner').contentDocument.readyState === 'complete' && document.getElementById('inner').contentDocument.body.children.length > 0")
        tree = page.chrome.send("Page.getFrameTree", session=page.session)["frameTree"]
        child = page.chrome.send("Page.createIsolatedWorld", {"frameId": tree["childFrames"][0]["frame"]["id"], "worldName": "mi-busqueda-child"}, page.session)["executionContextId"]
        page.eval(FORM_JS, child)
        page.eval(ADVANCE_JS, child)
        assert page.eval("typeof globalThis.HunterAvanzar", child) == "undefined"  # the same Workday host, one frame down: no press is possible there
        assert page.eval("typeof globalThis.HunterAvanzar", context) == "object"
    finally:
        page.close()


@pytest.mark.parametrize("fixture, answers", [
    ("workday.html", [("Are you legally authorized to work in Mexico?", "Yes")]),
    ("workday-menus.html", "menus"),
])


def test_an_application_step_with_forms_of_its_own_is_filled_but_left_to_the_person(workday, fixture, answers):
    """The first step of the original replicas keeps its questions in forms no CV certifies: the advance never presses there."""
    # No CV field: a CV handed to a form would certify its owner, and this case is about the step whose owner nothing certifies.
    # Every menu of the second replica holds a fictitious answer, so only the forms' owner can hold the step back.
    menus = ("\ndocument.querySelectorAll('button[aria-haspopup=listbox]').forEach((b) => { b.textContent = b.dataset.options.split('|')[0]; });"
             "\ndocument.querySelectorAll('[data-automation-id=multiSelectContainer]').forEach((n) => n.insertAdjacentHTML('beforeend', '<div data-automation-id=selectedItem>LinkedIn</div>'));")
    page, context = journey(workday, fixture=fixture, answers=[] if answers == "menus" else answers, before=menus if answers == "menus" else "\ndocument.querySelectorAll('input[type=file]').forEach((n) => n.remove());")
    try:
        page.wait("posted.some((m) => m.type === 'fill')", timeout=20, context=context)
        page.wait("Boolean(document.getElementById('mi-busqueda-panel'))", timeout=20)
        settle(page, 5)  # past the press's own waits: a press that was going to come has come
        assert page.eval("document.querySelector('input[name=firstName], input[id*=first i], input[data-automation-id*=firstName]').value") == "Ana"  # filled: the fictitious data went in
        read = page.eval("MiBusquedaForm.check()", context)
        assert (read["state"], read["reason"]) == ("help", "forms")  # the forms' owner is not identified
        assert page.eval("MiBusquedaForm.pending()", context) == 0  # every question of this step has its answer: the panel really lists nothing, and only the forms' owner holds the press back
        assert "Save and Continue" not in page.eval("window.clickLog")
    finally:
        page.close()


def test_a_yes_no_question_reworded_while_the_press_waits_is_not_pressed(workday):
    page, context = load(workday, before="document.getElementById('input-5').insertAdjacentHTML('afterend', '<div id=q><span class=question>Any gaps in work?</span><button type=button>Yes</button><button type=button>No</button></div>')")
    try:
        page.eval("setTimeout(() => { document.querySelector('#q span').textContent = 'Any relatives here?'; }, 200)")
        assert step(page, context) == "waiting" and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_a_real_click_on_one_member_of_an_owed_group_settles_the_whole_group_and_only_its_row(workday):
    page, context = journey(workday)
    try:
        page.wait("!document.getElementById('step2').hidden", timeout=30)
        page.eval("""document.getElementById('step2').insertAdjacentHTML('beforeend', '<fieldset id=contact><legend>Preferred contact</legend><label><input type=radio name=contact value=a>Mail</label><label><input type=radio name=contact value=b checked>Phone</label></fieldset><div><label for=nick>Nick</label><input id=nick value=aa></div>')""")
        page.wait("posted.filter((m) => m.type === 'fill').length >= 2", timeout=20, context=context)
        settle(page, 1)
        count = page.eval("posted.filter((m) => m.type === 'fill').length", context)
        page.eval("document.querySelector('#contact legend').textContent = 'Preferred language'; document.querySelector('label[for=nick]').textContent = 'Hobby'")
        page.wait(f"posted.filter((m) => m.type === 'fill').length > {count}", timeout=10, context=context)
        settle(page, 1)
        assert page.eval("MiBusquedaForm.owedCount()", context) == 2  # the group is one, the reused field another
        rows = lambda: ["".join(c.get("nodeValue", "") for c in n.get("children", [])) for n in nodes(page) if n.get("nodeName") == "B"]  # the panel's listed questions
        counted = lambda: next(t for t in panel_texts(page) if t.startswith("✓"))
        page.eval("MiBusquedaForm.panel({company: 'X', title: 'Y', filled: [], left: MiBusquedaForm.owedRows([]), warnings: [], check: MiBusquedaForm.inspect})", context)  # the panel as the bridge draws it
        before = counted()
        base = page.eval("MiBusquedaForm.pending()", context)
        assert {"Preferred language", "Hobby"} <= set(rows())
        backend = next(n["backendNodeId"] for n in nodes(page) if n.get("nodeName") == "INPUT" and "a" in n.get("attributes", [])[1::2] and "contact" in n.get("attributes", []))
        page.chrome.send("DOM.scrollIntoViewIfNeeded", {"backendNodeId": backend}, page.session)
        press(page, backend)  # the person's own click on the member that was not chosen
        settle(page, 1)
        assert page.eval("MiBusquedaForm.owedCount()", context) == 1 and page.eval("MiBusquedaForm.pending()", context) == base - 1
        assert "Preferred language" not in rows() and "Hobby" in rows()  # the drawn panel drops only the settled group's row
        assert counted() != before and counted().endswith("Te tocan 1")
    finally:
        page.close()
