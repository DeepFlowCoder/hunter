"""«Save and Continue» pressed once per Workday step by `tooling/avanzar_ventana.js`, in real headless Chrome against the two-step
fixture (tests/fixtures/prellenado/workday-avanza.html: no form element, as Workday's own steps) served as a Workday tenant's own host.

Intent (approved plan for advancing steps): after a step's fill Hunter presses the system's advance button, chosen by its exact visible text,
only when the step reads complete and the person has not touched the page; never on Review, never a submit; a step that does not change after
the press stops with one line and is never pressed again; a page of no listed system never advances."""
import http.server
import json
import threading

import pytest

from tooling import paso_workday, prefill
from tests.support_prefill import ANA
from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_agente_puente import press_key

pytestmark = needs_chrome
from tests.support_form_scripts import WINDOW_JS as FORM_JS
ADVANCE_JS = (EXTENSION.parent / "tooling" / "avanzar_ventana.js").read_text(encoding="utf-8")
HOST = "example.wd1.myworkdayjobs.com"
# The bridge's side, replaced: whether the person touched the page, and the one line the window would show.
BRIDGE = "globalThis.lines = []; globalThis.HunterPuente = Object.freeze({touched: () => false, touches: () => globalThis.person | 0, fresh: () => { globalThis.person = 0; }, note: (t) => lines.push(t)});"


ASKED = {"answers": [], "logical": "", "row": {"url": "", "key": "k"}}


def decide(fields, own):
    """What Hunter's side says of one fill message: prefill.plan over the real field ids, and the identity the real door gives the logical address."""
    plan = {d["id"]: d for d in prefill.plan(prefill.descriptors(fields), {**ANA, "answers": ASKED["answers"]}, "k", "workday", pdf=True)}
    shown = paso_workday.page(ASKED["row"], ASKED["logical"])
    return {"fields": [plan.get(f["id"], {"action": "leave", "id": f["id"]}) for f in fields], "vacancy": {"page": own} if shown else None}


@pytest.fixture(scope="module")
def workday(tmp_path_factory):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(FIXTURES), **k)

        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            data = json.dumps(decide(body["fields"], body["own"])).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = Chrome(tmp_path_factory.mktemp("chrome-avanzar"), extra=("--host-resolver-rules=MAP *.myworkdayjobs.com 127.0.0.1",))
    yield browser, server.server_address[1]
    browser.close()
    server.shutdown()


def load(workday, host=HOST, before=""):
    browser, port = workday
    page = browser.open(f"http://{host}:{port}/workday-avanza.html")
    context = page.isolated()
    page.eval(FORM_JS, context)
    page.eval(BRIDGE + ADVANCE_JS, context)
    if before:
        page.eval(before)
    return page, context


def step(page, context, vacancy=True, pending=0, address=None):
    """What the bridge does after a fill: the fill marks the step by the address the server confirmed (`apply`), reads its questions, and
    passes the step on screen, that address, the page and the pending count."""
    found = "{page: own}" if vacancy else "null"
    return page.eval(f"""(async () => {{
      const own = location.origin + location.pathname + location.search;
      await MiBusquedaForm.apply([], {{}}, {{track: true, windowOnly: true, vacancy: {found}, page: location.href}});
      return HunterAvanzar.step({{id: HunterAvanzar.id(), vacancy: {found}, page: {json.dumps(address) if address else 'location.href'},
        read: HunterAvanzar.shape(), pending: () => {pending}}});
    }})()""", context, wait=True)


def visible_step(page):
    return page.eval("document.getElementById('step1').hidden ? 2 : 1")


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
POSTING = "https://exampleco.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Process-Analyst_JR-9"
OTHER = "https://exampleco.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Other-Role_JR-77"
WINDOW_JS = (EXTENSION.parent / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")
NATIVE = """globalThis.posted = [];
globalThis.webkit = {messageHandlers: {hunter: {postMessage: async (m) => {
  posted.push(m);
  if (m.type === 'fill') {
    if (globalThis.slow) await new Promise((r) => setTimeout(r, 1500));
    if (globalThis.refuse) return {quiet: true};  // the door turned this fill down
    const answer = await (await fetch('/decide', {method: 'POST', body: JSON.stringify({fields: m.fields, own: location.origin + location.pathname + location.search})})).json();
    return {ok: true, company: 'Example Co', title: 'Synthetic', warnings: [], ...answer, file: globalThis.cv};
  }
  if (m.type === 'attach') { await new Promise((r) => setTimeout(r, 1500)); return globalThis.attachAnswer || {handed: false}; }  // the window's own picker is not there: form.js would make the file itself
  return {quiet: true};
}}}};"""


def load_fixture(workday, name):
    browser, port = workday
    page = browser.open(f"http://{HOST}:{port}/{name}.html")
    context = page.isolated()
    page.eval(FORM_JS, context)
    return page, context


def journey(workday, answers=(), before="", logical=POSTING + "/apply/autofillWithResume", fixture="workday-pasos.html"):
    ASKED.update(answers=[{"question": q, "answer": a, "scope": "all", "kind": "choice"} for q, a in answers], logical=logical, row={"url": POSTING, "key": "k"})
    browser, port = workday
    page = browser.open(f"http://{HOST}:{port}/{fixture}")
    context = page.isolated()
    page.eval(NATIVE + before, context)
    page.eval(FORM_JS, context)
    page.eval(ADVANCE_JS, context)  # the window serves the advance script before the bridge, whose first fill reads the step from it
    page.eval(WINDOW_JS, context)
    return page, context


def settle(page, seconds=2):
    page.eval(f"new Promise((r) => setTimeout(r, {seconds * 1000}))", wait=True)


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
        assert pending >= 2 and page.eval("MiBusquedaForm.pending()", context) == pending and [c for c in page.eval("window.clickLog") if c.startswith("Save")] == ["Save and Continue"]  # the reused field's row outlasts the reading the other field caused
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
        got = page.eval("""(() => { const all = () => MiBusquedaForm.describe({windowOnly: true}).filter((e) => e.name);
          const first = all();
          const text = first.find((e) => e.kind === 'text');
          MiBusquedaForm.targetOf(text.id).labels[0].firstChild.data = 'Last Name';
          return [first.map((e) => [e.name, e.label, e.kind === 'text']), [all(), all()].map((r) => r.map((e) => [e.name, e.label, e.reworded === true]))]; })()""", context)
        first, reads = got
        renamed = next(name for name, _, text in first if text)
        assert len(first) >= 2
        for read in reads:  # the name stays (salary and demographic questions are recognised by it), on the second reading too
            assert sorted(name for name, *_ in read) == sorted(name for name, *_ in first)
            assert [(name, label) for name, label, flag in read if flag] == [(renamed, "Last Name")]
            assert {name for name, label, flag in read if not flag} == {name for name, *_ in first} - {renamed}  # every untouched field, by its own name, is not flagged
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
