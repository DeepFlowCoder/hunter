"""Workday's own menus and prompts, run in a real headless Chrome against synthetic pages (tests/fixtures/prellenado/workday-menus.html).

A Chrome resolves a Workday tenant's host to a local server of the fixtures, so the page reads as a tenant's own; nothing reaches the
internet, the person's Chrome profile or a real credential."""
import http.server
import json
import threading

import pytest

from tooling import prefill, respuestas_datos
from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_form_scripts import EXTENSION_JS, WINDOW_JS
from tests.support_prefill import ANA

pytestmark = needs_chrome
FORM_JS = EXTENSION_JS


# ---------- Workday's own menus: the person asked Hunter to fill the forms of an employer's Workday site ----------
MENU_ANSWERS = [{"question": q, "answer": a, "scope": "all", "kind": "choice"} for q, a in (
    ("Country/Territory", "Mexico"), ("Phone Device Type", "Mobile"), ("State", "Nuevo Leon"),
    ("How Did You Hear About Us?", "LinkedIn"), ("Are you age 18 or over?", "Yes"))]


WORKDAY_HOST = "example.wd1.myworkdayjobs.com"  # the scripts read Workday's menus only on a Workday tenant's page


@pytest.fixture(scope="module")
def workday(tmp_path_factory):
    """A Chrome that resolves a Workday tenant's host to a local server of the fixtures, so the page reads as a tenant's own."""
    handler = type("Quiet", (http.server.SimpleHTTPRequestHandler,), {
        "log_message": lambda *a: None, "__init__": lambda self, *a, **k: http.server.SimpleHTTPRequestHandler.__init__(self, *a, directory=str(FIXTURES), **k)})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = Chrome(tmp_path_factory.mktemp("chrome-workday"), extra=("--host-resolver-rules=MAP *.myworkdayjobs.com 127.0.0.1",))
    yield browser, server.server_address[1]
    browser.close()
    server.shutdown()


def load_workday(workday, name="workday-menus", script=FORM_JS):
    browser, port = workday
    page = browser.open(f"http://{WORKDAY_HOST}:{port}/{name}.html")
    context = page.isolated()
    page.eval(script, context)
    return page, context


def workday_menus(workday, script=FORM_JS):
    page, context = load_workday(workday, script=script)
    found = page.eval("MiBusquedaForm.describe()", context)
    return page, context, found


def apply_plan(page, context, found, answers):
    decisions = prefill.plan(prefill.descriptors(found), {**ANA, "answers": answers}, "k", "workday")
    return decisions, page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, null)", context, wait=True)


def test_workday_menus_and_prompts_are_read_as_labelled_questions_and_the_robots_field_is_not(workday):
    page, context, found = workday_menus(workday)
    try:
        by_label = {f["label"]: f for f in found}
        assert [f["kind"] for f in found if f["label"].rstrip("*") in {q["question"] for q in MENU_ANSWERS}] == ["menu"] * 5
        assert by_label["Phone Device Type"]["options"] == []  # a Workday list exists only while open: nothing is offered from outside
        assert not [f for f in found if "robots" in f["label"].lower()]
        # The buttons' own names carry the answer («State Jalisco Required»): the question is the label beside or above them, so no
        # button borrows the label of the one next to it, and an answered menu is the only one that leaves the reading.
        done = page.eval("MiBusquedaForm.apply([{id: %s, action: 'fill', value: 'Mexico', label: 'Country/Territory'}], null)" % json.dumps(by_label["Country/Territory"]["id"]), context, wait=True)
        assert done[0]["done"] is True and page.eval("document.getElementById('country').textContent") == "Mexico"
        assert [f["label"] for f in page.eval("MiBusquedaForm.describe()", context)] == [f["label"] for f in found if f["label"] != "Country/Territory"]  # answered: no longer a question left
        assert prefill.descriptors([{"id": "f9", "kind": "text", "label": "This input is for robots only", "options": []}]) == []
    finally:
        page.close()


def test_workday_menus_take_only_the_exact_saved_option_and_press_nothing_else(workday):
    page, context, found = workday_menus(workday)
    try:
        decisions, results = apply_plan(page, context, found, MENU_ANSWERS)
        done = {r["label"]: r["done"] for r in results if r["action"] != "leave"}
        assert done == {"Country/Territory": True, "Phone Device Type": True, "State": True, "How Did You Hear About Us?": True,
                        "Are you age 18 or over?*": True, "First Name": True}
        shown = page.eval("Object.fromEntries([...document.querySelectorAll('button[aria-haspopup]')].map((b) => [b.id, b.textContent]))")
        assert shown == {"country": "Mexico", "device": "Mobile", "state": "Nuevo Leon", "age": "Yes", "month": "Select One"}  # the date button is untouched; "Mexicano Land" and "Nuevo Leon Norte" are other options
        assert page.eval("document.querySelector('#hear [data-automation-id=selectedItem]').textContent") == "LinkedIn"
        assert page.eval("document.getElementById('hear-search').value") == ""
        assert page.eval("document.getElementById('trap').value") == ""
        assert page.eval("document.querySelector('[role=listbox]') === null") is True  # no list left open
        clicks = [c for c in page.eval("window.clickLog") if c]
        assert sorted(clicks) == sorted(["Select One"] * 4 + ["Mexico", "Mobile", "Nuevo Leon", "Yes", "LinkedIn"])  # openers and options, never Save and Continue
        assert page.eval("window.submitted") == 0
        assert [d["label"] for d in decisions if d["action"] == "leave"] == ["Country Phone Code"]  # no saved answer: the person's
    finally:
        page.close()


def test_a_prompt_gets_only_the_exact_text_and_a_miss_is_taken_back_out_of_its_search_box(workday):
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        for wanted in ("Linked", "Job"):  # a part of an option is not the option
            results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(hear['id'])}, action: 'fill', value: {json.dumps(wanted)}, label: 'How Did You Hear About Us?'}}], null)",
                                context, wait=True)
            assert results[0]["done"] is False
            assert page.eval("document.getElementById('hear-search').value") == ""
            assert page.eval("document.querySelector('[data-automation-id=selectedItem]') === null") is True
        assert [c for c in page.eval("window.clickLog") if c] == []  # no option was pressed
    finally:
        page.close()


def test_a_workday_menu_never_replaces_an_answer_or_picks_between_twins_or_a_second_open_list(workday):
    page, context, found = workday_menus(workday)
    try:
        by_label = {f["label"]: f["id"] for f in found}
        def results(label, value):
            return page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(by_label[label])}, action: 'fill', value: {json.dumps(value)}, label: {json.dumps(label)}}}], null)",
                             context, wait=True)
        def one(label, value):
            return results(label, value)[0]["done"]
        page.eval("document.getElementById('device').textContent = 'Landline'")  # the person's own answer
        assert results("Phone Device Type", "Mobile") == []  # neither written nor listed as left undone
        assert page.eval("document.getElementById('device').textContent") == "Landline"
        page.eval("document.getElementById('country').textContent = 'Select a country'")  # an answer that merely starts like the placeholder
        assert results("Country/Territory", "Mexico") == [] and page.eval("document.getElementById('country').textContent") == "Select a country"
        page.eval("document.getElementById('state').dataset.options = 'Jalisco|Jalisco'")  # two options that read the same
        assert one("State", "Jalisco") is False
        # A list of another question is open before this menu is pressed and holds the wanted text; this menu's own list does not.
        page.eval("""document.getElementById('state').dataset.options = 'Zacatecas';
          const other = window.stray = document.createElement('ul'); other.setAttribute('role', 'listbox');
          const o = document.createElement('li'); o.setAttribute('role', 'option'); o.textContent = 'Jalisco'; other.append(o); document.body.append(other);
          o.addEventListener('click', () => { window.strayChosen = true; });""")
        page.eval("document.getElementById('state').addEventListener('click', () => document.body.append(window.stray))")  # the page's own draw removed it
        assert one("State", "Jalisco") is False and page.eval("window.strayChosen") is None
        # Two lists appear on the press: which one is this menu's is unknown, so none is chosen.
        page.eval("""document.getElementById('state').dataset.options = 'Jalisco';
          document.getElementById('state').addEventListener('click', () => {
            const twin = document.createElement('ul'); twin.setAttribute('role', 'listbox');
            const t = document.createElement('li'); t.setAttribute('role', 'option'); t.textContent = 'Jalisco'; twin.append(t); document.body.append(twin); });""")
        assert one("State", "Jalisco") is False
        assert "state" not in page.eval("window.reactState")
    finally:
        page.close()


def test_the_click_helper_opens_a_workday_menu_but_refuses_a_button_that_sends_or_moves(workday):
    page, context, found = workday_menus(workday)
    try:
        setup = ("const q = document.getElementById('country').parentElement; const make = (text, attrs = {}) => {"
                 "const b = document.createElement('button'); b.textContent = text; b.setAttribute('aria-haspopup', 'listbox');"
                 "for (const [k, v] of Object.entries(attrs)) b.setAttribute(k, v); q.append(b); return b; };")
        def press(expression):
            return page.eval(f"(() => {{ {setup} return {expression}; }})()", context)
        ask = "{kind: 'open', owner: q, label: 'Country/Territory'}"
        assert press(f"MiBusquedaForm.press(make('Select One', {{type: 'button'}}), {ask})") is True
        assert press(f"MiBusquedaForm.press(make('Select One'), {ask})") is False  # typeless: a submit button in a form
        assert press(f"MiBusquedaForm.press(make('Select One', {{type: 'submit'}}), {ask})") is False
        for text in ("Save and Continue", "Next", "Continue", "Review", "Add", "Submit", "Apply", "Siguiente"):
            assert press(f"MiBusquedaForm.press(make({json.dumps(text)}, {{type: 'button'}}), {ask})") is False, text
        assert press(f"MiBusquedaForm.press(document.getElementById('save-continue'), {ask})") is False  # not a listbox button
        assert press(f"MiBusquedaForm.press(document.getElementById('device'), {ask})") is False  # another question's menu
        assert press("MiBusquedaForm.press(document.getElementById('country'), {kind: 'open', owner: q, label: ''})") is False
    finally:
        page.close()


def test_the_windows_reading_fills_workday_menus_the_same_way(workday):
    page, context = load_workday(workday, script=WINDOW_JS)
    try:
        found = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        assert [(f["label"], f["kind"]) for f in found if f["kind"] == "menu"] == [
            ("How Did You Hear About Us?", "menu"), ("Country Phone Code", "menu"), ("Country/Territory", "menu"), ("Phone Device Type", "menu"), ("State", "menu"),
            ("Are you age 18 or over?*", "menu")]
        decisions = prefill.plan(prefill.descriptors(found), {**ANA, "answers": MENU_ANSWERS}, "k", "workday")
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(decisions)}, null, {{windowOnly: true, strict: true}})", context, wait=True)
        assert {r["label"]: r["done"] for r in results if r["action"] == "fill"}["State"] is True
        assert page.eval("document.getElementById('state').textContent") == "Nuevo Leon"
        assert page.eval("document.getElementById('trap').value") == ""
        assert page.eval("window.submitted") == 0 and "Save and Continue" not in page.eval("window.clickLog")
    finally:
        page.close()


def test_a_search_that_needs_enter_is_typed_into_and_taken_back_and_no_key_is_ever_sent(workday):
    # Intent: a prompt that lists options only after Enter stays the person's; Hunter types the exact text, sees no option, takes the
    # text back out, and never simulates a key press.
    page, context, found = workday_menus(workday)
    try:
        code = next(f for f in found if f["label"] == "Country Phone Code")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(code['id'])}, action: 'fill', value: 'Mexico (+52)', label: 'Country Phone Code'}}], null)", context, wait=True)
        assert results[0]["done"] is False
        assert page.eval("window.codeLog") == ["Mexico (+52)", ""]  # the box received the exact text, then was emptied
        assert page.eval("window.keyEvents") == 0
        assert page.eval("document.querySelector('#code [data-automation-id=selectedItem]') === null && document.querySelector('[role=listbox]') === null") is True
        assert page.eval("window.reactState.code === undefined") is True
    finally:
        page.close()


def test_a_prompt_answered_by_the_person_while_it_waits_is_left_alone(workday):
    # Intent: an option the person chooses in a search box while Hunter waits for its list is never replaced by another.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("""window.person = true;
          document.getElementById('hear-search').addEventListener('input', () => {
            if (window.person && document.getElementById('hear-search').value === 'LinkedIn') {
              window.person = false;
              document.getElementById('hear-search').dispatchEvent(new Event('input', {bubbles: true}));  // an untrusted echo is not a key of the person's
              const chip = document.createElement('span'); chip.setAttribute('data-automation-id', 'selectedItem'); chip.textContent = 'Referral';
              document.querySelector('#hear [data-automation-id=selected]').append(chip);  // the person chose another option meanwhile
            }
          }, true)""")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(hear['id'])}, action: 'fill', value: 'LinkedIn', label: 'How Did You Hear About Us?'}}], null)", context, wait=True)
        assert results[0]["done"] is False
        assert page.eval("[...document.querySelectorAll('#hear [data-automation-id=selectedItem]')].map((n) => n.textContent)") == ["Referral"]
        assert [c for c in page.eval("window.clickLog") if c] == []  # no option was pressed over their choice
    finally:
        page.close()


def test_a_list_drawn_away_from_its_question_is_never_chosen(workday):
    # Intent: «that question's own list»: a new list that is tied to nothing of this question is not its list, and no option is pressed.
    page, context, found = workday_menus(workday)
    try:
        state = next(f for f in found if f["label"] == "State")
        page.eval("""document.getElementById('state').dataset.options = 'Jalisco';
          document.getElementById('state').addEventListener('click', () => { document.querySelectorAll('ul[role=listbox]').forEach((n) => document.body.append(n)); });""")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(state['id'])}, action: 'fill', value: 'Jalisco', label: 'State'}}], null)", context, wait=True)
        assert results[0]["done"] is False and page.eval("'state' in window.reactState") is False
    finally:
        page.close()


def test_a_date_button_a_shared_group_name_and_a_page_outside_workday_read_as_nothing_wrong(workday):
    # Intent: Month, Day and Year buttons are dates, which are never filled; a group name shared by several menus is not their
    # question; and the same markup on a page that is not a Workday tenant's gives no menu at all.
    page, context, found = workday_menus(workday)
    try:
        assert "Month" not in [f["label"] for f in found] and "Address" not in [f["label"] for f in found]
        assert {f["label"] for f in found if f["name"] in {"countryDropdown", "phone-device-type", "addressSection_countryRegion"}} == {
            "Country/Territory", "Phone Device Type", "State"}
    finally:
        page.close()
    other = workday[0].open((FIXTURES / "workday-menus.html").resolve().as_uri())
    try:
        other.eval(FORM_JS)
        assert [f["label"] for f in other.eval("MiBusquedaForm.describe()") if f["kind"] == "menu"] == []
    finally:
        other.close()


def test_a_step_of_only_menus_counts_as_a_form_and_an_answered_menu_is_not_left_pending(workday):
    # Intent: a Workday step made only of menus is a form the window watches; a menu the person already answered is no
    # result at all, so the panel never says it is theirs to do.
    page, context, found = workday_menus(workday)
    try:
        page.eval("document.querySelectorAll('input').forEach((n) => n.remove())", context)
        assert page.eval("MiBusquedaForm.hasForm()", context) is True
        page.eval("document.getElementById('state').textContent = 'Jalisco'")
        state = next(f for f in found if f["label"] == "State")
        assert page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(state['id'])}, action: 'fill', value: 'Nuevo Leon', label: 'State'}}], null)", context, wait=True) == []
    finally:
        page.close()


def test_a_robots_trap_is_dropped_in_every_kind_but_a_question_about_robots_is_kept(workday):
    # Intent: a trap field is never listed whatever it is drawn as; a real question that merely mentions robots stays.
    page, context, found = workday_menus(workday)
    try:
        page.eval("""const host = document.getElementById('application-form');
          host.insertAdjacentHTML('beforeend', `
            <label><input type="checkbox" name="trap_box"> If you're human, leave this box empty</label>
            <fieldset><legend>This field is for robots only</legend><label><input type="radio" name="trap_radio" value="a"> A</label>
              <label><input type="radio" name="trap_radio" value="b"> B</label></fieldset>
            <div role="group" aria-labelledby="trap-q"><div id="trap-q">This input is for robots only</div>
              <button type="button" id="trap-button" aria-haspopup="listbox" aria-label="Select One Required" data-options="Yes|No">Select One</button></div>
            <div class="field"><label for="real">Have you developed software for robots?</label><input id="real" type="text"></div>`)""", context)
        labels = [f["label"] for f in page.eval("MiBusquedaForm.describe()", context)]
        assert "Have you developed software for robots?" in labels
        assert not [x for x in labels if "robots only" in x.lower() or "human" in x.lower()]
        assert prefill.descriptors([{"id": "f9", "kind": "radio", "label": "This field is for robots only", "options": ["A", "B"]},
                                    {"id": "f8", "kind": "text", "label": "Have you developed software for robots?", "options": []}]) == [
            {"id": "f8", "kind": "text", "type": "", "name": "", "label": "Have you developed software for robots?", "options": []}]
    finally:
        page.close()


def test_a_date_part_is_manual_by_its_words_and_an_ordinary_menu_under_a_similar_id_is_not(workday):
    # Intent: «Dates ... stay the person's»; the words of a date are read whole, so «Month*» is a date and «candidate» is not.
    page, context, found = workday_menus(workday)
    try:
        page.eval("""document.querySelector('#month').parentElement.querySelector('label').textContent = 'Month*';
          document.getElementById('state').closest('.field').setAttribute('data-automation-id', 'candidateSection');
          document.getElementById('device').closest('.field').setAttribute('data-automation-id', 'dateSectionMonth');""", context)
        labels = [f["label"] for f in page.eval("MiBusquedaForm.describe()", context)]
        assert "State" in labels and "Phone Device Type" not in labels and not [x for x in labels if x.startswith("Month")]
    finally:
        page.close()


def test_a_menu_the_page_reuses_for_another_question_while_it_opens_is_not_chosen(workday):
    # Intent: the option is pressed only while the button still asks the question that was decided.
    page, context, found = workday_menus(workday)
    try:
        country = next(f for f in found if f["label"] == "Country/Territory")
        page.eval("document.getElementById('country').addEventListener('click', () => { document.querySelector('label.label').textContent = 'Citizenship'; })")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(country['id'])}, action: 'fill', value: 'Mexico', label: 'Country/Territory'}}], null)", context, wait=True)
        assert results[0]["done"] is False and page.eval("document.getElementById('country').textContent") == "Select One"
    finally:
        page.close()


def test_a_step_with_one_search_box_and_no_menu_is_a_form_and_is_told_from_the_next_by_its_question(workday):
    # Intent: a Workday step made of a single prompt is a form the window watches, and two prompts are two questions.
    page, context, found = workday_menus(workday)
    try:
        page.eval("document.querySelectorAll('button[aria-haspopup]').forEach((n) => n.remove()); document.querySelectorAll('input:not([data-automation-id=searchBox])').forEach((n) => n.remove()); document.getElementById('code').remove()", context)
        assert page.eval("MiBusquedaForm.hasForm()", context) is True
        page.eval("window.steps = 0; MiBusquedaForm.watchSteps(() => { window.steps += 1; })", context)
        page.eval("document.querySelector('label[for=hear-search]').textContent = 'Which school?'", context)
        assert page.eval("new Promise((done) => setTimeout(() => done(window.steps), 1500))", context, wait=True) == 1
    finally:
        page.close()


def test_a_list_opened_by_the_neighbour_under_a_shared_parent_is_not_this_questions_list(workday):
    # Intent: «that question's own list»: two questions in one container have no container of their own, so only an explicit tie counts.
    page, context, found = workday_menus(workday)
    try:
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div id="pair">
            <label for="alpha">Alpha question</label><button type="button" id="alpha" aria-haspopup="listbox">Select One</button>
            <label for="beta">Beta question</label><button type="button" id="beta" aria-haspopup="listbox">Select One</button></div>`);
          document.getElementById('beta').addEventListener('click', () => {
            const list = document.createElement('ul'); list.setAttribute('role', 'listbox');
            const o = document.createElement('li'); o.setAttribute('role', 'option'); o.textContent = 'Yes'; list.append(o);
                        document.getElementById('pair').append(list); });
          document.getElementById('alpha').addEventListener('click', () => { setTimeout(() => document.getElementById('beta').click(), 30); });  // the page opens the neighbour's list""", context)
        alpha = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["label"] == "Alpha question")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(alpha['id'])}, action: 'fill', value: 'Yes', label: 'Alpha question'}}], null)", context, wait=True)
        assert results[0]["done"] is False
        assert "Yes" not in page.eval("window.clickLog")  # the neighbour's option was never pressed
    finally:
        page.close()


def test_two_options_that_the_approved_equality_reads_as_one_are_never_chosen(workday):
    # Intent: option equality is the one of the standing answers (Straße is Strasse), so two such options are twins and none is chosen.
    page, context, found = workday_menus(workday)
    try:
        page.eval("document.getElementById('state').dataset.options = 'Straße|Strasse'")
        state = next(f for f in found if f["label"] == "State")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(state['id'])}, action: 'fill', value: 'Strasse', label: 'State'}}], null)", context, wait=True)
        assert results[0]["done"] is False and page.eval("'state' in window.reactState") is False
    finally:
        page.close()


def test_a_search_box_that_is_no_question_does_not_make_a_step_a_form(workday):
    # Intent: a vacancy search box outside any multiselect container is not a Workday question, so it starts no fill.
    page, context, found = workday_menus(workday)
    try:
        page.eval("document.body.innerHTML = '<input data-automation-id=\"searchBox\" type=\"text\" aria-label=\"Search jobs\">'", context)
        assert page.eval("MiBusquedaForm.hasForm()", context) is False
    finally:
        page.close()


def test_a_person_who_types_in_the_search_box_while_hunter_waits_keeps_the_box_and_the_focus(workday):
    # Intent: keys of the person's own (real browser input, not a script) end Hunter's attempt: nothing is chosen, their text is not
    # cleared and the box keeps the focus they are typing in.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("window.slow = true")
        page.eval(f"window.job = MiBusquedaForm.apply([{{id: {json.dumps(hear['id'])}, action: 'fill', value: 'LinkedIn', label: 'How Did You Hear About Us?'}}], null)", context)
        page.wait("document.getElementById('hear-search').value === 'LinkedIn'")
        page.eval("document.getElementById('hear-search').select()")
        page.chrome.send("Input.insertText", {"text": "LinkedIn"}, page.session)  # the person types the very same text over it
        results = page.eval("window.job", context, wait=True)
        assert results[0]["done"] is False
        assert page.eval("document.getElementById('hear-search').value") == "LinkedIn"
        assert page.eval("document.activeElement.id") == "hear-search"
        assert page.eval("document.querySelector('[data-automation-id=selectedItem]') === null") is True
    finally:
        page.close()


def test_a_list_that_closes_when_the_search_box_loses_focus_is_still_open_when_hunter_chooses(workday):
    # Intent: Hunter never makes the box lose focus while it searches, so a list that closes on blur is still there to choose from.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("window.closeOnBlur = true")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(hear['id'])}, action: 'fill', value: 'LinkedIn', label: 'How Did You Hear About Us?'}}], null)", context, wait=True)
        assert results[0]["done"] is True
    finally:
        page.close()


def fill_one(page, context, entry, value, label):
    return page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(entry['id'])}, action: 'fill', value: {json.dumps(value)}, label: {json.dumps(label)}}}], null)", context, wait=True)


def test_a_search_box_the_page_turns_into_a_plain_text_field_is_never_written(workday):
    # Intent: «answer only the same question»: a decision made for a Workday prompt never reaches the control once the page reuses it as text.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("document.getElementById('hear-search').removeAttribute('data-automation-id')")
        assert fill_one(page, context, hear, "LinkedIn", "How Did You Hear About Us?")[0]["done"] is False
        assert page.eval("document.getElementById('hear-search').value") == ""
    finally:
        page.close()


def test_a_search_box_the_page_reuses_when_it_gets_focus_or_while_waiting_is_neither_written_nor_cleared(workday):
    # Intent: the question is asked again right before each write, the taking-back included, so a reused box never gets or loses text from Hunter.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("document.getElementById('hear-search').addEventListener('focus', () => { document.querySelector('label[for=hear-search]').textContent = 'Citizenship'; })")
        assert fill_one(page, context, hear, "LinkedIn", "How Did You Hear About Us?")[0]["done"] is False
        assert page.eval("document.getElementById('hear-search').value") == ""
    finally:
        page.close()
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("window.slow = true; document.getElementById('hear-search').addEventListener('input', () => { document.querySelector('label[for=hear-search]').textContent = 'Citizenship'; })")
        assert fill_one(page, context, hear, "LinkedIn", "How Did You Hear About Us?")[0]["done"] is False
        assert page.eval("document.getElementById('hear-search').value") == "LinkedIn"  # no longer Hunter's to take back
    finally:
        page.close()


def test_a_list_already_open_for_the_neighbour_is_not_taken_for_the_one_this_menu_names(workday):
    # Intent: «that question's own list»: two menus naming one listbox by aria-controls do not make the list this one's when the neighbour opened it.
    page, context, found = workday_menus(workday)
    try:
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div id="pair">
            <label for="alpha">Alpha question</label><button type="button" id="alpha" aria-haspopup="listbox" aria-controls="shared">Select One</button>
            <label for="beta">Beta question</label><button type="button" id="beta" aria-haspopup="listbox" aria-controls="shared">Select One</button></div>`);
          document.getElementById('beta').addEventListener('click', () => {
            if (document.getElementById('shared')) return;
            const list = document.createElement('ul'); list.id = 'shared'; list.setAttribute('role', 'listbox');
            const o = document.createElement('li'); o.setAttribute('role', 'option'); o.textContent = 'Yes'; list.append(o);
            o.addEventListener('click', () => { window.reactState.shared = 'Yes'; }); document.getElementById('pair').append(list); });""", context)
        page.eval("document.getElementById('beta').click()")  # the neighbour opens the list before Hunter acts
        alpha = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["label"] == "Alpha question")
        assert fill_one(page, context, alpha, "Yes", "Alpha question")[0]["done"] is False
        assert "shared" not in page.eval("window.reactState") and "Yes" not in page.eval("window.clickLog")
    finally:
        page.close()


@pytest.mark.parametrize("option, value", [("Straẞe", "Strasse"), ("Diyarbakır", "Diyarbakir"), ("ᾳ", "αι"), ("İstanbul", "istanbul"), ("ς", "σ"), ("Ａ", "A"), ("Nuevo León", "Nuevo Leon"), ("A\u20dd", "A")])
def test_an_option_is_chosen_exactly_when_the_standing_answers_judge_it_equal(workday, option, value):
    # Intent: «exact normalized equality, as respuestas_fijas does»: the script's comparison agrees with respuestas_datos.N, the one that owns it.
    page, context, found = workday_menus(workday)
    try:
        page.eval(f"document.getElementById('state').dataset.options = {json.dumps(option + '|Other')}")
        state = next(f for f in found if f["label"] == "State")
        assert fill_one(page, context, state, value, "State")[0]["done"] is (respuestas_datos.N(option) == respuestas_datos.N(value))
    finally:
        page.close()


@pytest.mark.parametrize("options, value", [("ᾳ|αι", "αι"), ("Straße|Straẞe", "Strasse"), ("Kapı-tipi|Kapı tipi", "Kapı tipi"), ("United\u0085States|United States", "United States")])
def test_options_the_standing_answers_read_as_one_are_twins_and_none_is_chosen(workday, options, value):
    # Intent: «a single option»: two options that respuestas_datos.N reads as one leave the question to the person.
    page, context, found = workday_menus(workday)
    try:
        page.eval(f"document.getElementById('state').dataset.options = {json.dumps(options)}")
        state = next(f for f in found if f["label"] == "State")
        assert fill_one(page, context, state, value, "State")[0]["done"] is False
    finally:
        page.close()


def test_a_menu_or_prompt_the_person_already_answered_is_not_described_at_all(workday):
    # Intent: an answered menu is the person's: it is no question left to them, so it never reaches the plan or «Preguntas que te tocan».
    page, context, _ = workday_menus(workday)
    try:
        page.eval("""document.getElementById('state').textContent = 'Jalisco';
          const chip = document.createElement('span'); chip.setAttribute('data-automation-id', 'selectedItem'); chip.textContent = 'Referral';
          document.querySelector('#hear [data-automation-id=selected]').append(chip);""")
        labels = [f["label"] for f in page.eval("MiBusquedaForm.describe()", context)]
        assert "State" not in labels and not [x for x in labels if x.startswith("How Did")] and "Phone Device Type" in labels
    finally:
        page.close()


def test_a_search_box_inside_a_date_section_is_manual_like_the_date_buttons(workday):
    # Intent: «Dates ... stay the person's»: a prompt in a date section is neither listed nor typed into, even from a decision made earlier.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("document.getElementById('hear').closest('.field').setAttribute('data-automation-id', 'dateSectionMonth')")
        assert fill_one(page, context, hear, "LinkedIn", "How Did You Hear About Us?")[0]["done"] is False  # a decision made before the page said it was a date
        assert page.eval("document.getElementById('hear-search').value") == "" and page.eval("window.reactState.hear") is None
        assert not [f for f in page.eval("MiBusquedaForm.describe()", context) if f["label"].startswith("How Did")]
    finally:
        page.close()


def test_a_decision_from_an_earlier_reading_is_not_written_into_the_control_that_took_its_number(workday):
    # Intent: «that same question»: after another reading renumbered the controls, a decision for «How Did You Hear» is not typed into the field that took its number.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        at = page.eval("MiBusquedaForm.reading()", context)
        page.eval("""const chip = document.createElement('span'); chip.setAttribute('data-automation-id', 'selectedItem'); chip.textContent = 'Referral';
          document.querySelector('#hear [data-automation-id=selected]').append(chip);""")
        page.eval("""document.getElementById('phone-code').removeAttribute('data-automation-id');  // a plain text field, which is no prompt
          document.querySelector('label[for=phone-code]').textContent = 'How Did You Hear About Us?'""")  # asking the very same words
        page.eval("MiBusquedaForm.describe()", context)  # the answered prompt leaves, and its number now belongs to that text field
        decision = {"id": hear["id"], "action": "fill", "value": "LinkedIn", "label": "How Did You Hear About Us?"}
        assert page.eval(f"MiBusquedaForm.apply([{json.dumps(decision)}], null, {{reading: {at}}})", context, wait=True) == []  # the plan is over
        assert page.eval("document.getElementById('phone-code').value") == ""
    finally:
        page.close()


def test_a_list_both_menus_name_is_nobodys_when_the_neighbour_opens_it_during_the_wait(workday):
    # Intent: «that question's own list»: with two controls naming one listbox by aria-controls, no one in particular opened it.
    page, context, found = workday_menus(workday)
    try:
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div id="pair">
            <label for="alpha">Alpha question</label><button type="button" id="alpha" aria-haspopup="listbox" aria-controls="shared">Select One</button>
            <label for="beta">Beta question</label><button type="button" id="beta" aria-haspopup="listbox" aria-controls="shared">Select One</button></div>`);
          document.getElementById('beta').addEventListener('click', () => {
            const list = document.createElement('ul'); list.id = 'shared'; list.setAttribute('role', 'listbox');
            const o = document.createElement('li'); o.setAttribute('role', 'option'); o.textContent = 'Yes'; list.append(o);
            o.addEventListener('click', () => { window.reactState.shared = 'Yes'; }); document.getElementById('pair').append(list); });
          document.getElementById('alpha').addEventListener('click', () => { setTimeout(() => document.getElementById('beta').click(), 30); });""", context)
        alpha = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["label"] == "Alpha question")
        assert fill_one(page, context, alpha, "Yes", "Alpha question")[0]["done"] is False
        assert "shared" not in page.eval("window.reactState") and "Yes" not in page.eval("window.clickLog")
    finally:
        page.close()


def test_a_menu_the_page_moves_into_a_date_section_is_not_opened(workday):
    # Intent: «Dates ... stay the person's»: the button is checked as a menu outside any date again before it is opened.
    page, context, found = workday_menus(workday)
    try:
        state = next(f for f in found if f["label"] == "State")
        page.eval("document.getElementById('state').closest('.field').setAttribute('data-automation-id', 'dateSectionMonth')")
        assert fill_one(page, context, state, "Nuevo Leon", "State")[0]["done"] is False
        assert page.eval("document.querySelectorAll('ul[role=listbox]').length") == 0 and page.eval("'state' in window.reactState") is False
    finally:
        page.close()


def test_a_menu_the_person_answered_never_becomes_a_pending_question_in_mis_datos(workday, tmp_path):
    # Intent: «Preguntas que te tocan» lists only what is still the person's: a menu answered on the page, with no saved answer, is not one.
    page, context, _ = workday_menus(workday)
    try:
        page.eval("document.getElementById('state').textContent = 'Jalisco'")
        found = page.eval("MiBusquedaForm.describe()", context)
        fields = prefill.descriptors(found)
        decisions = prefill.plan(fields, {**ANA, "answers": []}, "k", "workday")
        pend = tmp_path / "preguntas.json"
        prefill.remember(fields, decisions, {"key": "k", "company": "Example"}, "2026-01-01", pend)
        asked = [x["question"] for x in prefill.pending(pend)]
        assert "State" not in asked and "Phone Device Type" in asked
    finally:
        page.close()


def test_once_the_person_takes_a_search_box_over_hunter_leaves_the_next_one_and_the_focus_alone(workday):
    # Intent: the control left to the person stays theirs for the rest of the pass: the second search is neither focused nor typed into.
    page, context, found = workday_menus(workday)
    try:
        hear, code = (next(f for f in found if f["label"].startswith(start)) for start in ("How Did", "Country Phone"))
        page.eval("window.slow = true")
        decisions = [{"id": hear["id"], "action": "fill", "value": "LinkedIn", "label": hear["label"]}, {"id": code["id"], "action": "fill", "value": "Mexico (+52)", "label": code["label"]}]
        page.eval(f"window.job = MiBusquedaForm.apply({json.dumps(decisions)}, null)", context)
        page.wait("document.getElementById('hear-search').value === 'LinkedIn'")
        page.eval("document.getElementById('hear-search').select()")
        page.chrome.send("Input.insertText", {"text": "LinkedIn"}, page.session)
        results = page.eval("window.job", context, wait=True)
        assert [r["done"] for r in results] == [False, False]
        assert page.eval("document.activeElement.id") == "hear-search" and page.eval("window.codeLog") == []
    finally:
        page.close()


def test_a_menu_the_page_answered_meanwhile_is_not_listed_when_the_person_takes_a_search_box_over(workday):
    # Intent: «Te tocan» lists only what is still open: handing the focus back does not turn a question the page filled into a task.
    page, context, found = workday_menus(workday)
    try:
        hear, state = (next(f for f in found if f["label"].startswith(start)) for start in ("How Did", "State"))
        page.eval("window.slow = true")
        decisions = [{"id": hear["id"], "action": "fill", "value": "LinkedIn", "label": hear["label"]}, {"id": state["id"], "action": "fill", "value": "Jalisco", "label": state["label"]}]
        page.eval(f"window.job = MiBusquedaForm.apply({json.dumps(decisions)}, null)", context)
        page.wait("document.getElementById('hear-search').value === 'LinkedIn'")
        page.eval("document.getElementById('state').textContent = 'Jalisco'; document.getElementById('hear-search').select()")
        page.chrome.send("Input.insertText", {"text": "LinkedIn"}, page.session)
        assert [(r["id"], r["done"]) for r in page.eval("window.job", context, wait=True)] == [(hear["id"], False)]
    finally:
        page.close()


def test_a_plan_is_over_when_another_reading_replaces_its_numbers_during_a_wait(workday):
    # Intent: «that same question»: a plan belongs to the reading that asked for it, also while Hunter waits for a list.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        at = page.eval("MiBusquedaForm.reading()", context)
        page.eval("window.slow = true")
        decision = {"id": hear["id"], "action": "fill", "value": "LinkedIn", "label": hear["label"]}
        page.eval(f"window.job = MiBusquedaForm.apply([{json.dumps(decision)}], null, {{reading: {at}}})", context)
        page.wait("document.getElementById('hear-search').value === 'LinkedIn'")
        page.eval("MiBusquedaForm.describe()", context)
        assert page.eval("window.job", context, wait=True)[0]["done"] is False
        assert page.eval("document.querySelector('[data-automation-id=selectedItem]') === null") is True
    finally:
        page.close()


def test_a_list_that_names_two_menus_by_aria_labelledby_is_nobodys(workday):
    # Intent: «that question's own list» in both directions: a list labelled by two menus is tied to neither, so nothing is pressed in it.
    page, context, found = workday_menus(workday)
    try:
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div id="pair">
            <label for="alpha">Alpha question</label><button type="button" id="alpha" aria-haspopup="listbox">Select One</button>
            <label for="beta">Beta question</label><button type="button" id="beta" aria-haspopup="listbox">Select One</button></div>`);
          document.getElementById('alpha').addEventListener('click', () => {
            const list = document.createElement('ul'); list.setAttribute('role', 'listbox'); list.setAttribute('aria-labelledby', 'alpha beta');
            const o = document.createElement('li'); o.setAttribute('role', 'option'); o.textContent = 'Yes'; list.append(o);
            document.getElementById('pair').append(list); });""", context)
        alpha = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["label"] == "Alpha question")
        assert fill_one(page, context, alpha, "Yes", "Alpha question")[0]["done"] is False
        assert "Yes" not in page.eval("window.clickLog")
    finally:
        page.close()


def test_a_lapsed_plan_marks_nothing_and_leaves_the_panel_of_the_reading_that_replaced_it(workday):
    # Intent: «that same question»: when another reading replaces a pass while it waits for a list, the older pass neither outlines the field
    # nor replaces the newer reading's panel, and tells the popup what happened rather than asking to repeat.
    page, context, found = workday_menus(workday)
    try:
        hear = next(f for f in found if f["label"].startswith("How Did"))
        page.eval("""window.listener = null; window.release = null;
          globalThis.chrome = {runtime: {id: 'x', getURL: () => 'chrome-extension://x/', onMessage: {addListener: (fn) => { window.listener = fn; }},
            sendMessage: () => new Promise((resolve) => { window.release = resolve; })}};""", context)
        page.eval((EXTENSION / "content.js").read_text(encoding="utf-8"), context)
        page.eval("window.slow = true")
        page.eval("window.replies = []; window.listener({type: 'fill'}, {id: 'x', url: 'chrome-extension://x/popup.html'}, (r) => window.replies.push(r))", context)
        decision = {"id": hear["id"], "action": "fill", "value": "LinkedIn", "label": hear["label"]}
        page.eval(f"window.release({{ok: true, fields: [{json.dumps(decision)}], file: null, note_file: null}})", context)
        page.wait("document.getElementById('hear-search').value === 'LinkedIn'")  # the pass is waiting for the list
        page.eval("MiBusquedaForm.describe(); MiBusquedaForm.panel({company: 'Example', title: 'Role', filled: [], left: [], warnings: []}); document.getElementById('mi-busqueda-panel').dataset.reading = 'newer'", context)
        page.eval("new Promise((done) => { const t = setInterval(() => { if (window.replies.length) { clearInterval(t); done(true); } }, 20); })", context, wait=True)
        assert page.eval("window.replies[0].ok", context) is False and page.eval("window.replies[0].quiet", context) is True
        assert "Otro llenado" in page.eval("window.replies[0].error", context)
        assert page.eval("document.querySelector('#mi-busqueda-panel').dataset.reading === 'newer'") is True
        assert page.eval("document.querySelectorAll('[style*=outline]').length === 0") is True
    finally:
        page.close()


def test_an_old_error_answer_does_not_replace_the_panel_of_the_reading_that_replaced_its_pass(workday):
    # Intent: «that same question»: an app error that arrives for a pass another reading already replaced is not drawn over the newer panel.
    page, context, _ = workday_menus(workday)
    try:
        page.eval("""window.listener = null; window.release = null;
          globalThis.chrome = {runtime: {id: 'x', getURL: () => 'chrome-extension://x/', onMessage: {addListener: (fn) => { window.listener = fn; }},
            sendMessage: () => new Promise((resolve) => { window.release = resolve; })}};""", context)
        page.eval((EXTENSION / "content.js").read_text(encoding="utf-8"), context)
        page.eval("window.replies = []; window.listener({type: 'fill'}, {id: 'x', url: 'chrome-extension://x/popup.html'}, (r) => window.replies.push(r))", context)
        page.eval("MiBusquedaForm.describe(); MiBusquedaForm.panel({company: 'Example', title: 'Role', filled: [], left: [], warnings: []}); document.getElementById('mi-busqueda-panel').dataset.reading = 'newer'", context)
        page.eval("window.release({ok: false, error: 'Sin conexión con Hunter.'})", context)
        page.eval("new Promise((done) => { const t = setInterval(() => { if (window.replies.length) { clearInterval(t); done(true); } }, 20); })", context, wait=True)
        assert page.eval("window.replies[0].quiet", context) is True
        assert page.eval("document.querySelector('#mi-busqueda-panel').dataset.reading === 'newer'") is True
    finally:
        page.close()


def test_the_person_taking_a_search_box_over_also_keeps_a_generic_menu_unfocused(workday):
    # Intent: once the person has a Workday box, no other control opens or takes the focus in that pass, whatever kind it is.
    page, context, _ = workday_menus(workday)
    try:
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div><label for="combo">Skill level</label>
          <input id="combo" role="combobox" aria-haspopup="listbox" aria-autocomplete="list" type="text"></div>`);""", context)
        found = page.eval("MiBusquedaForm.describe()", context)
        hear, combo = (next(f for f in found if f["label"].startswith(start)) for start in ("How Did", "Skill level"))
        page.eval("window.slow = true")
        decisions = [{"id": hear["id"], "action": "fill", "value": "LinkedIn", "label": hear["label"]}, {"id": combo["id"], "action": "fill", "value": "Expert", "label": combo["label"]}]
        page.eval(f"window.job = MiBusquedaForm.apply({json.dumps(decisions)}, null)", context)
        page.wait("document.getElementById('hear-search').value === 'LinkedIn'")
        page.eval("document.getElementById('hear-search').select()")
        page.chrome.send("Input.insertText", {"text": "LinkedIn"}, page.session)
        assert [r["done"] for r in page.eval("window.job", context, wait=True)] == [False, False]
        assert page.eval("document.activeElement.id") == "hear-search" and page.eval("document.getElementById('combo').value") == ""
    finally:
        page.close()


def test_a_list_another_control_claims_by_any_explicit_relation_is_not_this_ones(workday):
    # Intent: «that question's own list»: when two signals disagree (the list sits under this question's container, or this question's
    # aria-controls names it, while another control names it by aria-controls or aria-labelledby) nothing is pressed in it.
    page, context, _ = workday_menus(workday)
    try:
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('beforeend',
          `<div id="boxa"><label for="alpha">Alpha question</label><button type="button" id="alpha" aria-haspopup="listbox">Select One</button></div>
           <div id="boxc"><label for="gamma">Gamma question</label><button type="button" id="gamma" aria-haspopup="listbox" aria-controls="lst3">Select One</button></div>
           <div><label for="beta">Beta question</label><button type="button" id="beta" aria-haspopup="listbox" aria-controls="lst2">Select One</button></div>`);
          const open = (button, box, id, labelled) => button.addEventListener('click', () => {
            const list = document.createElement('ul'); list.id = id; list.setAttribute('role', 'listbox'); if (labelled) list.setAttribute('aria-labelledby', labelled);
            const o = document.createElement('li'); o.setAttribute('role', 'option'); o.textContent = 'Yes'; list.append(o); box.append(list); });
          open(document.getElementById('alpha'), document.getElementById('boxa'), 'lst2');
          open(document.getElementById('gamma'), document.getElementById('boxc'), 'lst3', 'beta');""", context)
        found = page.eval("MiBusquedaForm.describe()", context)
        for label in ("Alpha question", "Gamma question"):
            entry = next(f for f in found if f["label"] == label)
            assert fill_one(page, context, entry, "Yes", label)[0]["done"] is False
        assert "Yes" not in page.eval("window.clickLog")
    finally:
        page.close()


def test_a_menu_the_person_answers_while_hunter_waits_for_its_list_is_not_listed_as_left(workday):
    # Intent: «Te tocan» lists only what is still open: a menu the person chose before Hunter pressed any option is theirs, not «No pude llenarlo».
    page, context, found = workday_menus(workday)
    try:
        state = next(f for f in found if f["label"].startswith("State"))
        page.eval("window.slow = true")
        # The page itself answers the instant the list is drawn, so the order never depends on the test's own timing.
        page.eval("""new MutationObserver((_, o) => { if (document.querySelector('[role=listbox]')) { document.getElementById('state').textContent = 'Jalisco'; document.getElementById('state').focus(); o.disconnect(); } })
          .observe(document.body, {childList: true, subtree: true})""")
        assert page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(state['id'])}, action: 'fill', value: 'Nuevo Leon', label: 'State'}}], null)", context, wait=True) == []
        assert page.eval("document.getElementById('state').textContent") == "Jalisco" and page.eval("document.activeElement.id") == "state"  # their focus stays
        assert "Nuevo Leon" not in page.eval("window.clickLog")  # no option was pressed over their choice
    finally:
        page.close()


def test_a_menu_that_shows_another_answer_after_hunter_pressed_its_option_stays_listed_as_left(workday):
    # Intent: the exact check after the click stays visible: an answer the page shows that is not the one asked for is a task, never hidden.
    page, context, found = workday_menus(workday)
    try:
        state = next(f for f in found if f["label"].startswith("State"))
        page.eval("""document.addEventListener('click', (e) => { if (e.target.textContent === 'Nuevo Leon' && e.target.getAttribute('role') === 'option')
          setTimeout(() => { document.getElementById('state').textContent = 'Jalisco'; }, 0); }, true)""")
        results = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(state['id'])}, action: 'fill', value: 'Nuevo Leon', label: 'State'}}], null)", context, wait=True)
        assert [r["done"] for r in results] == [False]
        assert "Nuevo Leon" in page.eval("window.clickLog")
    finally:
        page.close()


def test_a_page_with_no_form_at_all_is_detected_as_a_form_and_a_menu_is_filled_from_its_saved_answer(workday):
    # Intent: describe, hasForm and apply (called directly here; the window's own start belongs to the real-window run) take a Workday step of
    # menus only, the page of that run: no form, input, textarea or select, so detection cannot lean on a native field.
    page, context = load_workday(workday, name="workday-menus-only")
    try:
        found = page.eval("MiBusquedaForm.describe()", context)
        assert page.eval("document.querySelectorAll('form, input, textarea, select').length", context) == 0
        assert page.eval("MiBusquedaForm.hasForm()", context) is True and {f["type"] for f in found} == {"listbox"}
        _, results = apply_plan(page, context, found, MENU_ANSWERS)
        assert page.eval("document.getElementById('state').textContent") == "Nuevo Leon" and [r["done"] for r in results] == [True] * 4
    finally:
        page.close()


def test_a_menu_the_person_answered_and_the_page_then_disabled_is_not_listed_as_left(workday):
    # Intent: «Te tocan» lists only what is open: the person's answer stays theirs even if the page then disables the button.
    page, context, found = workday_menus(workday)
    try:
        state = next(f for f in found if f["label"].startswith("State"))
        page.eval("window.slow = true")
        page.eval("""new MutationObserver((_, o) => { if (document.querySelector('[role=listbox]')) {
          const b = document.getElementById('state'); b.textContent = 'Jalisco'; b.disabled = true; o.disconnect(); } })
          .observe(document.body, {childList: true, subtree: true})""")
        assert page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(state['id'])}, action: 'fill', value: 'Nuevo Leon', label: 'State'}}], null)", context, wait=True) == []
        assert "Nuevo Leon" not in page.eval("window.clickLog")
    finally:
        page.close()


@pytest.mark.parametrize("hide", ["block.replaceWith(fresh)", "block.style.display = 'none'; block.after(fresh)"], ids=["removed", "hidden"])
def test_a_menu_the_portal_replaced_with_an_empty_one_of_the_same_question_stays_listed_as_left(workday, hide):
    # Intent: only the person's current, visible answer hides a question; the old block's button still reading «Jalisco», removed or hidden, is not the menu in front of them.
    page, context, found = workday_menus(workday)
    try:
        state = next(f for f in found if f["label"].startswith("State"))
        page.eval("window.slow = true")
        page.eval("""new MutationObserver((_, o) => { if (document.querySelector('[role=listbox]')) {
          const old = document.getElementById('state'); const block = old.parentElement; const fresh = block.cloneNode(true);
          old.textContent = 'Jalisco'; fresh.querySelector('button').id = 'state-new'; fresh.querySelector('button').textContent = 'Select One';
          %s; o.disconnect(); } })
          .observe(document.body, {childList: true, subtree: true})""" % hide)
        rows = page.eval(f"MiBusquedaForm.apply([{{id: {json.dumps(state['id'])}, action: 'fill', value: 'Nuevo Leon', label: 'State'}}], null)", context, wait=True)
        assert [(r["label"], r["done"]) for r in rows] == [("State", False)]
        assert page.eval("document.getElementById('state-new').textContent") == "Select One"
        assert "Nuevo Leon" not in page.eval("window.clickLog")
    finally:
        page.close()
