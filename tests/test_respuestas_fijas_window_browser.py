"""The form window's later steps, recreated and hidden questions, the screens' buttons and the person's corrections, run by the
shipped form.js and puente_ventana.js in headless Chrome against the real door (stub of the native handler: support_respuestas_ventana).

Intent (the approved form-window plan, part «Respuestas de una vez»): a rule is written and marked only on the question the door
answered, and any change the page or the person makes before the mark takes the rule's mark off.
"""
import functools
import http.server
import json
import sqlite3
import threading

import pytest

from tests.chrome_pipe import FIXTURES, Chrome, needs_chrome
from tests.support_formulario_ui import credential, win
from tests.support_prefill import FORM_URL
from tooling import prefill

from tests.support_respuestas_ventana import (
    APPLICATION_FORM, BASE, BRIDGE_JS, HIDE_OPTION, SHOWN, door, press_arrow_down, FORM_JS, LOADS, OPEN_PANEL, ORIGINAL, PAY, VACANCY, checked, left_rows, rows, run_bridge,
)

pytestmark = needs_chrome



class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def workday_chrome(tmp_path_factory):
    """Chrome with a Workday tenant's name mapped to a loopback server of the fixtures: the bridge wires its step watcher by
    the page's host name, which a file page cannot have."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(FIXTURES)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    browser = Chrome(tmp_path_factory.mktemp("workday-profile"), extra=(
        f"--host-resolver-rules=MAP example.wd1.myworkdayjobs.com 127.0.0.1:{port}",))
    yield browser, port
    browser.close()
    server.shutdown()


WORKDAY = "https://example.wd1.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Engineer_JR0001"


def answer_next(page, context, running, role, seen):
    """Answers the bridge's next native message through the real door with the one load the window opened, as the macOS
    window program would."""
    page.wait(f"window.sent.length > {seen}", context=context)
    sent = page.eval(f"window.sent[{seen}].fields", context)
    status, answer = win(running.app, "/llenar/ventana/llenar",
                         {"key": role, "load": "wd-load", "url": WORKDAY, "main": True, "fields": sent}, cred=credential(running))
    assert status == 200
    page.eval(f"window.sent[{seen}].resolve({json.dumps({'ok': True, **answer})})", context)
    return answer


def test_a_correction_survives_the_next_workday_step_the_person_opens_with_their_own_click(workday_chrome, running, role):
    """Intent (the approved plan, «a person's own untick is never undone by a later step»): on a real Workday vacancy, with
    one «Llenar en Hunter» and one page load, the person unticks a consent and presses Save and Continue; the page shows its
    next question, the bridge's own step watcher asks the door again and the correction stands. Nothing is sent."""
    window_chrome, port = workday_chrome
    b = running.browser
    assert b.post(BASE, {"csrf": b.csrf(), "consent_consent_required": "yes", "consent_certify_truth": "yes", "consent_marketing": "no"})[0] == 303
    sqlite3.connect(running.db).execute("UPDATE opportunities SET url=? WHERE key=?", (WORKDAY, role)).connection.commit()
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200  # the only opening
    page = window_chrome.open(f"http://example.wd1.myworkdayjobs.com:{port}/workday-reglas.html")
    context = page.isolated()
    try:
        page.eval(APPLICATION_FORM.format(url=json.dumps(WORKDAY)))
        page.eval(OPEN_PANEL, context)
        page.eval(FORM_JS, context)
        page.eval("""globalThis.webkit = {messageHandlers: {hunter: {postMessage: (m) => new Promise((resolve) => {
          (window.sent = window.sent || []).push({fields: m.fields, resolve}); })}}};""", context)
        page.eval(BRIDGE_JS, context)
        first = answer_next(page, context, running, role, 0)
        assert any(d["action"] == "tick" and d["label"].startswith("I agree to the Terms") for d in first["fields"])
        page.wait("window.panels && window.panels.length", context=context)
        assert checked(page, "terms") is True  # the saved yes was written at the first step
        page.eval("document.getElementById('terms').click()")  # the person unticks it, as with any consent they changed their mind on
        assert checked(page, "terms") is False
        drawn = page.eval("window.panels.length", context)  # the correction already redraws the panel: only a later one is the next step's
        page.eval("""(() => { const old = document.getElementById('terms'); old.replaceWith(old.cloneNode(true)); })()""")  # the page redraws the box
        page.eval("document.body.insertAdjacentHTML('afterbegin', '<form id=empty></form>')")  # and puts a form ahead of the application's
        page.eval("document.getElementById('save-continue').click()")  # the person's own press: the page shows its next question
        answer = answer_next(page, context, running, role, 1)
        assert any(d["action"] == "tick" and d["label"].startswith("I agree to the Terms") for d in answer["fields"])  # the door asks again
        page.wait(f"window.panels.length > {drawn} && [...window.panels.at(-1).querySelectorAll('li b')].some((b) => b.textContent === 'Referral name')", context=context)
        assert checked(page, "terms") is False  # the correction stands after the second pass
        assert checked(page, "truth") is True and checked(page, "newsletter") is False and page.eval("window.sent.length", context) == 2
        # the rule that still stands stays in the panel of the new step; the one the person corrected is theirs now
        assert "I certify that the information in this application is true and complete" in rows(page, context)
        assert not any(row.startswith("I agree to the Terms") for row in rows(page, context))
        assert any(row.startswith("I agree to the Terms") for row in left_rows(page, context))  # still unticked, so still listed for the person
        assert page.eval("window.submitted") == 0
        assert page.eval("window.clicked") == 1  # Hunter pressed no button: the one is the person's Save and Continue
    finally:
        page.close()


def test_a_salary_menu_the_page_replaces_before_the_next_workday_step_is_not_listed_as_the_rule(workday_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): on the Workday step walk, the first pass fills the saved salary; the page then
    replaces the menu with another selection, and the panel the bridge draws after Save and Continue keeps the page's option,
    pending in amber with no green rule mark and no «Con tu regla» row for it, and says the page changed it, not the person."""
    window_chrome, port = workday_chrome
    b = running.browser
    assert b.post(BASE, {"csrf": b.csrf(), "consent_consent_required": "yes", "consent_marketing": "no", "salary": PAY, "salary_scope": role})[0] == 303
    sqlite3.connect(running.db).execute("UPDATE opportunities SET url=? WHERE key=?", (WORKDAY, role)).connection.commit()
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    page = window_chrome.open(f"http://example.wd1.myworkdayjobs.com:{port}/workday-reglas.html")
    context = page.isolated()
    try:
        page.eval(APPLICATION_FORM.format(url=json.dumps(WORKDAY)))
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('afterbegin', `<div class="field">
          <label for="question_15">What is your expected salary range?</label><select id="question_15"><option value="">Select...</option>
          <option value="1">MXN 80,000 per month</option><option value="2">MXN 90,000 per month</option><option value="3">MXN 100,000 per month</option></select></div>`)""")
        page.eval(OPEN_PANEL, context)
        page.eval(FORM_JS, context)
        page.eval("""globalThis.webkit = {messageHandlers: {hunter: {postMessage: (m) => new Promise((resolve) => {
          (window.sent = window.sent || []).push({fields: m.fields, resolve}); })}}};""", context)
        page.eval(BRIDGE_JS, context)
        answer_next(page, context, running, role, 0)
        page.wait("window.panels && window.panels.length", context=context)
        assert page.eval("document.getElementById('question_15').selectedOptions[0].text") == PAY
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"
        assert page.eval(SHOWN) == "dashed rgb(26, 127, 55) 3px"  # what the page draws, not only the attribute
        assert any("expected salary range" in row for row in rows(page, context))
        page.eval("""(() => { const old = document.getElementById('question_15'); const fresh = old.cloneNode(true);
          fresh.selectedIndex = 1; old.replaceWith(fresh); })()""")  # the page redraws the menu with another selection
        page.eval("document.getElementById('save-continue').click()")
        answer_next(page, context, running, role, 1)
        page.wait("[...window.panels.at(-1).querySelectorAll('li b')].some((b) => b.textContent === 'Referral name')", context=context)
        assert page.eval("document.getElementById('question_15').selectedOptions[0].text") == "MXN 80,000 per month"
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "ambar"  # pending in amber, not the rule's green
        assert page.eval(SHOWN) == "solid rgb(196, 127, 0) 3px"
        assert not any("expected salary range" in row for row in rows(page, context))
        assert "What is your expected salary range?" in left_rows(page, context)
        assert page.eval("[...window.panels.at(-1).querySelectorAll('li')].find((li) => li.textContent.includes('expected salary range')).textContent", context).endswith(
            "La página cambió esta respuesta: revísala tú.")  # nobody edited it: the page did
        assert page.eval("window.submitted") == 0
    finally:
        page.close()


def test_a_radio_group_whose_options_sit_in_two_forms_gets_no_rule(window_chrome, running, role):
    split = """document.getElementById('application-form').insertAdjacentHTML('beforeend', `<fieldset><legend>Do you accept the data processing terms?*</legend>
        <label><input type=radio name=dp value=y> Yes</label><label><input type=radio name=dp value=n form=other> No</label></fieldset>`);
      document.body.insertAdjacentHTML('beforeend', '<form id=other></form>')"""
    page, context = run_bridge(window_chrome, running, role, before=split)
    try:
        assert page.eval("[...document.getElementsByName('dp')].some((r) => r.checked)") is False
        assert checked(page, "terms") is False  # with a control of the question in another form, no form is certain to be the application
    finally:
        page.close()


def test_an_ordinary_chrome_fill_still_accepts_a_menu_the_form_rebuilds_but_a_rule_does_not(window_chrome, running, role):
    page, context = run_bridge(window_chrome, running, role, saved={"consent_marketing": "no"})
    try:
        page.eval("""(() => { const s = document.getElementById('question_15'); s.value = '';
          s.addEventListener('change', () => { const v = s.value; s.innerHTML = s.innerHTML; s.value = v; }); })()""")  # the form rebuilds its options on change
        menu = next(f for f in page.eval("MiBusquedaForm.describe({windowOnly: true})", context) if f["label"] == "What is your expected salary range?")
        decision = {"id": menu["id"], "label": menu["label"], "action": "fill", "value": "MXN 90,000 per month"}
        assert page.eval(f"MiBusquedaForm.apply([{json.dumps(decision)}], {{}})", context, wait=True)[0]["done"] is True  # as it always was
        page.eval("document.getElementById('question_15').value = ''")
        rule = json.dumps({**decision, "origin": "regla", "category": "sueldo"})
        assert page.eval(f"MiBusquedaForm.apply([{rule}], {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)[0]["done"] is False
    finally:
        page.close()


REGLAS = json.loads((FIXTURES / "greenhouse-reglas.fields.json").read_text(encoding="utf-8"))
GREENHOUSE = json.loads((FIXTURES / "greenhouse.fields.json").read_text(encoding="utf-8"))
SALARY = "What is your expected salary range?"
SPONSORSHIP = "Will you now or in the future require visa sponsorship to work in the United States?*"
PRESS = """((label, typed) => {
  const button = [...document.querySelectorAll('button')].filter((b) => b.textContent.trim() === label);
  if (button.length !== 1) throw new Error(`${button.length} buttons say ${label}`);
  const form = button[0].form;
  if (!form) throw new Error(`${label} belongs to no form`);
  for (const [name, value] of Object.entries(typed)) {
    const field = form.elements[name];
    if (!field || field.disabled) throw new Error(`no field ${name} beside ${label}`);
    field.value = value;
    field.dispatchEvent(new Event('change', {bubbles: true}));  // as choosing it in the menu would
  }
  let sent;
  document.addEventListener('submit', (event) => { event.preventDefault(); sent = {action: event.target.getAttribute('action'),
    fields: [...new FormData(event.target, event.submitter)]}; }, true);
  button[0].click();
  return sent;
})"""


def press_button(window_chrome, tmp_path, html, label, **typed):
    """Opens the screen in Chrome, fills what the person typed into the fields beside the button and presses the real
    button: the form data is what the browser itself would send (a form the page's markup nested is not one of them)."""
    path = tmp_path / f"screen-{next(LOADS)}.html"
    path.write_text(html, encoding="utf-8")
    page = window_chrome.open(path.as_uri())
    try:
        sent = page.eval(f"{PRESS}({json.dumps(label)}, {json.dumps(typed)})")
    finally:
        page.close()
    assert sent, f"pressing {label} sent nothing"
    return sent["action"], dict(sent["fields"])


def test_save_edit_and_delete_a_salary_and_an_eligibility_rule_with_the_real_buttons_and_see_the_window_follow(window_chrome, running, role, tmp_path):
    """Intent (the approved plan: the person can save, change and undo a rule): each step presses the screen's own button in
    Chrome and the next fill at the real door follows it."""
    b = running.browser

    def press(html, label, **typed):
        action, fields = press_button(window_chrome, tmp_path, html, label, **typed)
        assert b.post(action, fields)[0] == 303

    press(b.get(BASE)[2], "Guardar mis respuestas", salary=PAY, salary_scope=role)
    assert PAY in b.get(BASE)[2]
    got = door(running, role, REGLAS, "l2")
    assert (got[SALARY]["action"], got[SALARY]["value"]) == ("fill", PAY)
    press(b.get(BASE)[2], "Guardar mis respuestas", salary="MXN 100,000 per month", salary_scope=role)  # the edit
    assert door(running, role, REGLAS, "l3")[SALARY]["value"] == "MXN 100,000 per month"
    press(b.get(BASE)[2], "Borrar")  # the saved salary's own button
    assert "MXN 100,000" not in b.get(BASE)[2]
    got = door(running, role, REGLAS, "l4")
    assert got[SALARY]["action"] == "leave" and "value" not in got[SALARY]  # revoked: the window leaves it to the person
    press(b.get(BASE)[2], "Guardar respuesta", pregunta=SPONSORSHIP.rstrip("*"), respuesta="No")
    got = door(running, role, GREENHOUSE, "l5")
    assert (got[SPONSORSHIP]["action"], got[SPONSORSHIP]["value"], got[SPONSORSHIP]["origin"]) == ("fill", "No", "regla")
    press(b.get("/prellenado")[2], "Borrar")
    assert door(running, role, GREENHOUSE, "l6")[SPONSORSHIP]["action"] == "leave"  # revoked from Mis datos, and the window stops applying it


def test_the_demographic_text_is_sent_only_with_its_own_choice_and_both_transitions_save(window_chrome, running, tmp_path):
    """Intent (decided design: one answer per question, nothing dropped silently): each transition presses the screen's own
    Guardar with the fields the browser really sends; a written answer moves to «Prefiero no decir» and to «Sin decidir»,
    and the saved preference (or its absence) is what the screen shows when it is loaded again."""
    b = running.browser
    assert b.post(BASE, {"csrf": b.csrf(), "demo_race": "text", "demo_race_text": "Mestizo"})[0] == 303
    for typed, saved in (({"demo_race": "prefer_not"}, {"race": "prefer_not"}), ({"demo_race": ""}, {}),
                         ({"demo_race": "text", "demo_race_text": "Mestizo"}, {"race": "Mestizo"})):
        action, fields = press_button(window_chrome, tmp_path, b.get(BASE)[2], "Guardar mis respuestas", **typed)
        assert fields["demo_race"] == typed["demo_race"] and ("demo_race_text" in fields) == (typed["demo_race"] == "text")
        assert b.post(action, fields)[0] == 303
        assert prefill.load_data()["standing"]["demographic"] == saved
        page = window_chrome.open(_screen(tmp_path, b.get(BASE)[2]))
        try:
            assert page.eval("document.querySelector('select[name=demo_race]').value") == typed["demo_race"]
        finally:
            page.close()


def _screen(tmp_path, html):
    path = tmp_path / f"reload-{next(LOADS)}.html"
    path.write_text(html, encoding="utf-8")
    return path.as_uri()


def test_a_lone_form_that_posts_somewhere_else_gets_no_rule(window_chrome, running, role):
    """Intent (the approved plan: rules apply to the vacancy's own application form): an alerts form alone on the right page
    still has no saved answer written, whatever its address was from the start."""
    page, context = run_bridge(window_chrome, running, role, action="https://alerts.example.test/subscribe")
    try:
        assert checked(page, "terms") is False and checked(page, "truth") is False and checked(page, "newsletter") is False
        assert page.eval("document.getElementById('question_15').value") == ""
    finally:
        page.close()


@pytest.mark.parametrize("late, ticked", [("", True), ("""document.getElementById('application-form').insertAdjacentHTML('beforeend',
    '<label><input type=radio name=dp value=again> Yes</label>')""", False)])
def test_a_radio_added_to_the_group_after_it_was_read_leaves_the_question_to_the_person(window_chrome, running, role, late, ticked):
    """Intent (plan: a rule needs exactly one equivalent option): a third option equal to the planned one, added to the same
    group in the same form outside its container before the answer arrives, makes the saved answer ambiguous; without it the
    same question is answered, which shows the question is a real rule."""
    page, context = run_bridge(window_chrome, running, role, before="""document.getElementById('application-form').insertAdjacentHTML('beforeend',
      `<div id=dpbox><fieldset><legend>I accept the data processing terms*</legend>
       <label><input type=radio name=dp value=y> Yes</label><label><input type=radio name=dp value=n> No</label></fieldset></div>`)""",
                               at_answer=late)
    try:
        assert page.eval("[...document.getElementsByName('dp')].some((r) => r.checked)") is ticked
        assert checked(page, "truth") is True  # an unrelated question still gets its saved yes
    finally:
        page.close()


def test_an_edit_before_the_next_reading_is_kept_even_if_the_page_replaced_the_control(window_chrome, running, role):
    """Intent (plan: a person's correction is never undone): the person ticks a consent no rule covered yet and the page swaps
    the node; a rule saved afterwards, read at the next step, finds a new node, yet the question is still the person's."""
    page, context = run_bridge(window_chrome, running, role, saved={"consent_marketing": "no"})
    try:
        page.eval("""(() => { const old = document.getElementById('terms'); old.click(); old.click(); const fresh = old.cloneNode(true);
          old.replaceWith(fresh); })()""")
        b = running.browser
        assert b.post(BASE, {"csrf": b.csrf(), "consent_consent_required": "yes", "consent_marketing": "no"})[0] == 303
        raw = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        fields = door(running, role, raw, "again")
        assert fields["I agree to the Terms of Use and the Privacy Policy*"]["action"] == "tick"  # the door asks for it now
        page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert checked(page, "terms") is False
    finally:
        page.close()


@pytest.mark.parametrize("pressed", [None, 1])
def test_a_yes_no_pair_that_shows_its_choice_only_by_a_class_is_left_to_the_person(window_chrome, running, role, pressed):
    """Intent (plan: «resaltado para revisar»; a person's correction is never undone): such a pair has no answer to read back, so
    Hunter neither presses it nor calls it the rule, whether or not the person already picked No (a click is their edit)."""
    page, context = run_bridge(window_chrome, running, role)
    try:
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div id=ash><label>Are you a veteran?</label>
          <button type=button class=opt>Yes</button><button type=button class=opt>No</button></div>`);
          for (const b of document.querySelectorAll('#ash button')) b.addEventListener('click', () => { for (const o of document.querySelectorAll('#ash button')) o.classList.toggle('on', o === b); });""")
        question = next(f for f in page.eval("MiBusquedaForm.describe({windowOnly: true})", context) if f["kind"] == "buttons")
        if pressed is not None:
            page.eval(f"document.querySelectorAll('#ash button')[{pressed}].click()")  # the person picks No
        rule = {"id": question["id"], "label": question["label"], "action": "fill", "value": "Yes", "origin": "regla", "category": "demografica"}
        assert page.eval(f"MiBusquedaForm.apply([{json.dumps(rule)}], {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)[0]["done"] is False
        assert page.eval("[...document.querySelectorAll('#ash button.on')].map((b) => b.textContent)") == ([] if pressed is None else ["No"])
        assert page.eval("document.getElementById('ash').getAttribute('data-mi-busqueda-regla')") is None
    finally:
        page.close()


def test_the_extensions_reading_keeps_a_legend_over_a_field_that_is_not_a_choice_and_never_marks_required(window_chrome):
    """Intent (plan: the extension's path is unchanged): only the window's reading is strict about what a legend names."""
    page = window_chrome.open((FIXTURES / "greenhouse-reglas.html").as_uri())
    context = page.isolated()
    try:
        page.eval(FORM_JS, context)
        page.eval("""document.body.insertAdjacentHTML('beforeend', `<fieldset><legend>Work authorization</legend>
          <label><input type=radio name=wa value=y required> Yes</label><label><input type=radio name=wa value=n required> No</label>
          <label>Details <input type=text name=wa_details></label></fieldset>`)""")
        ordinary = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["name"] == "wa")
        assert ordinary["label"] == "Work authorization" and "required" not in ordinary
        strict = next(f for f in page.eval("MiBusquedaForm.describe({windowOnly: true})", context) if f["name"] == "wa")
        assert strict["label"] != "Work authorization" and strict["required"] is True
    finally:
        page.close()


@pytest.mark.parametrize("fixture, url", [("greenhouse-reglas", FORM_URL), ("workday-reglas", FORM_URL)])
def test_a_synthetic_sample_left_as_stored_gets_no_rule(window_chrome, running, role, fixture, url):
    """Intent (plan: rules need a positive sign of the vacancy's form): the repository's synthetic samples, modelled on each
    vendor's form and left as stored (no method or address of their own), get no rule, so the abstention does not depend on the
    test's rewriting. It shows abstention without a configured destination, not compatibility with a real vendor's form."""
    page, context = run_bridge(window_chrome, running, role, fixture=fixture, action=ORIGINAL)
    try:
        assert page.eval("document.querySelector('form').getAttribute('action')") is None
        assert checked(page, "terms") is False and checked(page, "newsletter") is False
        assert rows(page, context) == []
    finally:
        page.close()


@pytest.mark.parametrize("enable, ticked", [("", True), ("document.getElementById('late').disabled = false", False)])
def test_a_radio_that_was_disabled_when_read_and_is_enabled_before_the_write_makes_the_answer_ambiguous(window_chrome, running, role, enable, ticked):
    """Intent (decided design: one reading of the question, checked again before every write): the same nodes, but a usable
    option equal to the planned one now exists, so the saved answer no longer names exactly one option."""
    group = """document.getElementById('application-form').insertAdjacentHTML('beforeend',
      `<fieldset><legend>I accept the data processing terms*</legend><label><input type=radio name=dp value=y> Yes</label>
       <label><input type=radio name=dp value=n> No</label></fieldset>
       <label><input id=late type=radio name=dp value=z disabled> Yes</label>`)"""
    page, context = run_bridge(window_chrome, running, role, before=group, at_answer=enable)
    try:
        assert page.eval("[...document.getElementsByName('dp')].some((r) => r.checked)") is ticked
        assert checked(page, "truth") is True
    finally:
        page.close()


def test_a_question_keeps_its_identity_when_the_page_inserts_a_form_before_it(window_chrome, running, role):
    """Intent (decided design: a question's memory is the question, not its place on the page): the person's untick stays
    theirs when the page replaces the box and inserts an empty form ahead of the application form."""
    page, context = run_bridge(window_chrome, running, role, saved={"consent_marketing": "no"})
    try:
        page.eval("""(() => { const old = document.getElementById('terms'); old.click(); old.click(); const fresh = old.cloneNode(true);
          old.replaceWith(fresh); })()""")
        page.eval("document.body.insertAdjacentHTML('afterbegin', '<form id=empty></form>')")
        b = running.browser
        assert b.post(BASE, {"csrf": b.csrf(), "consent_consent_required": "yes", "consent_marketing": "no"})[0] == 303
        fields = door(running, role, page.eval("MiBusquedaForm.describe({windowOnly: true})", context), "after-insert")
        decision = fields["I agree to the Terms of Use and the Privacy Policy*"]
        assert decision["action"] == "tick"
        page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert checked(page, "terms") is False  # apply draws no panel: the Workday walk reads the redrawn one
    finally:
        page.close()


def test_a_menu_the_page_recreates_with_another_selection_is_no_longer_called_the_persons_rule(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): after the page puts another option in the salary menu, the next step neither
    lists it under «Con tu regla» nor leaves the rule's outline on it."""
    page, context = run_bridge(window_chrome, running, role)
    try:
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"  # the rule's mark before the page changes it
        page.eval("""(() => { const old = document.getElementById('question_15'); const fresh = old.cloneNode(true);
          for (const o of fresh.options) o.selected = false; fresh.selectedIndex = 1; old.replaceWith(fresh); })()""")
        other = page.eval("document.getElementById('question_15').selectedOptions[0].text")
        assert page.eval("document.getElementById('question_15').value") != "2"
        fields = door(running, role, page.eval("MiBusquedaForm.describe({windowOnly: true})", context), "after-recreate")
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert not any(r["label"] == "What is your expected salary range?" and r.get("done") for r in results)  # nothing for the panel to list
        assert page.eval("document.getElementById('question_15').selectedOptions[0].text") == other  # the page's option, not the rule's
        assert page.eval("[document.getElementById('question_15').parentElement, document.getElementById('question_15')].map((n) => n.getAttribute('data-mi-busqueda-regla') || '').join('')") == ""
    finally:
        page.close()


def test_a_saved_eligibility_answer_is_chosen_and_marked_in_the_page_and_stops_after_its_delete_button(window_chrome, running, role, tmp_path):
    """Intent (the approved plan: what the rule marked returns to the person when it is revoked): the visible option, the
    dashed outline and the «Con tu regla» row are read in the page after Guardar respuesta; in a new form after Borrar the
    question is empty, no longer outlined as the rule's and no longer listed, whatever the door answered."""
    b = running.browser
    action, fields = press_button(window_chrome, tmp_path, b.get(BASE)[2], "Guardar respuesta", pregunta=SPONSORSHIP.rstrip("*"), respuesta="No")
    assert b.post(action, fields)[0] == 303
    page, context = run_bridge(window_chrome, running, role, fixture="greenhouse", saved={"consent_marketing": "no"})
    try:
        assert page.eval("document.getElementById('question_3').selectedOptions[0].text") == "No"
        assert page.eval("document.getElementById('question_3').getAttribute('data-mi-busqueda-regla')") == "verde"
        assert page.eval("(() => { const s = getComputedStyle(document.getElementById('question_3')); return [s.outlineStyle, s.outlineColor].join(' '); })()") == "dashed rgb(26, 127, 55)"
        assert any(SPONSORSHIP.rstrip("*").split(" to work")[0] in row for row in rows(page, context))
    finally:
        page.close()
    action, fields = press_button(window_chrome, tmp_path, b.get(BASE)[2], "Guardar respuesta", pregunta=SPONSORSHIP.rstrip("*"), respuesta="Yes")
    assert b.post(action, fields)[0] == 303  # edited: the same question now saved as Yes
    page, context = run_bridge(window_chrome, running, role, fixture="greenhouse", saved={"consent_marketing": "no"})
    try:
        assert page.eval("document.getElementById('question_3').selectedOptions[0].text") == "Yes"
        assert page.eval("(() => { const s = getComputedStyle(document.getElementById('question_3')); return [s.outlineStyle, s.outlineColor].join(' '); })()") == "dashed rgb(26, 127, 55)"
    finally:
        page.close()
    action, fields = press_button(window_chrome, tmp_path, b.get("/prellenado")[2], "Borrar")
    assert b.post(action, fields)[0] == 303
    page, context = run_bridge(window_chrome, running, role, fixture="greenhouse", saved={"consent_marketing": "no"})
    try:
        assert page.eval("document.getElementById('question_3').value") == ""
        assert page.eval("document.getElementById('question_3').getAttribute('data-mi-busqueda-regla')") == "ambar"  # pending again, not the rule's
        assert page.eval("(() => { const s = getComputedStyle(document.getElementById('question_3')); return [s.outlineStyle, s.outlineColor].join(' '); })()") == "solid rgb(196, 127, 0)"
        assert not any("visa sponsorship" in row for row in rows(page, context))
        assert any("visa sponsorship" in row for row in left_rows(page, context))  # back in the person's pending list
    finally:
        page.close()


DP_GROUP = """document.getElementById('application-form').insertAdjacentHTML('beforeend',
  `<fieldset><legend>I accept the data processing terms*</legend><label><input type=radio name=dp value=y> Yes</label>
   <label><input id=dpno type=radio name=dp value=n> No</label></fieldset>`)"""


def test_a_radio_of_the_group_given_to_another_form_before_the_write_leaves_the_question_to_the_person(window_chrome, running, role):
    """Intent (decided design: every member of the question is checked before a rule writes): the second radio is reassigned to
    another form without moving, so the browser would send the choice there."""
    page, context = run_bridge(window_chrome, running, role, before=DP_GROUP, at_answer="""document.body.insertAdjacentHTML('beforeend', '<form id=other></form>');
      document.getElementById('dpno').setAttribute('form', 'other')""")
    try:
        assert not page.eval("[...document.getElementsByName('dp')].some((r) => r.checked)")
        assert checked(page, "truth") is True
    finally:
        page.close()


@pytest.mark.parametrize("button, ticked", [
    (f"<button type=submit formaction={json.dumps(FORM_URL)}>Send</button>", True),
    ("<button type=submit formaction=\"https://elsewhere.example/send\">Send</button>", False)])
def test_a_submit_button_is_judged_against_the_vacancy_of_this_answer_at_the_first_reading(window_chrome, running, role, button, ticked):
    """Intent (decided design: the effective destination is judged with this answer's authorization, not a remembered one):
    a button posting to the vacancy's own route does not stop the rule on a first reading, one posting elsewhere does."""
    page, context = run_bridge(window_chrome, running, role, at_answer=f"document.getElementById('application-form').insertAdjacentHTML('beforeend', {json.dumps(button)})")
    try:
        assert checked(page, "terms") is ticked
    finally:
        page.close()


def test_a_member_of_the_group_that_is_enabled_but_hidden_counts_as_a_second_equal_option(window_chrome, running, role):
    """Intent (decided design: the options sent and the options checked come from one reading): a hidden radio of the same
    named group labelled Yes makes the saved Yes ambiguous at the door already, so nothing is chosen."""
    page, context = run_bridge(window_chrome, running, role, before=DP_GROUP + """;
      document.getElementById('application-form').insertAdjacentHTML('beforeend', '<label style=\"display:none\"><input type=radio name=dp value=h> Yes</label>')""")
    try:
        assert not page.eval("[...document.getElementsByName('dp')].some((r) => r.checked)")
    finally:
        page.close()


@pytest.mark.parametrize("order", [("No", "Yes"), ("Yes", "No")])
def test_a_pressed_state_that_is_not_the_saved_option_is_not_called_the_rule(window_chrome, running, role, order):
    """Intent (plan: «resaltado para revisar»): a Yes/No pair whose page presses both buttons beside the clicked Yes does not
    show the rule's Yes as the answer, whichever button comes first, so it is not reported as done."""
    page, context = run_bridge(window_chrome, running, role)
    try:
        buttons = "".join(f"<button type=button aria-pressed=false>{name}</button>" for name in order)
        page.eval(f"""document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div id=ash><label>Are you a veteran?</label>{buttons}</div>`);
          [...document.querySelectorAll('#ash button')].find((b) => b.textContent === 'Yes').addEventListener('click',
            () => document.querySelectorAll('#ash button').forEach((o) => o.setAttribute('aria-pressed', 'true')));""")
        question = next(f for f in page.eval("MiBusquedaForm.describe({windowOnly: true})", context) if f["kind"] == "buttons")
        rule = {"id": question["id"], "label": question["label"], "action": "fill", "value": "Yes", "origin": "regla", "category": "demografica"}
        assert page.eval(f"MiBusquedaForm.apply([{json.dumps(rule)}], {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)[0]["done"] is False
    finally:
        page.close()


def test_a_no_for_a_subscription_box_is_not_reported_when_a_later_write_of_the_pass_ticks_the_box(window_chrome, running, role):
    """Intent (plan: a saved No stays No): the box was off when the rule looked, but the page ticks it while the pass writes the
    next answer, so the pass does not report the No as done."""
    page, context = run_bridge(window_chrome, running, role, saved={"consent_marketing": "no", "salary": PAY})
    try:
        page.eval("""document.getElementById('question_15').addEventListener('change', () => { document.getElementById('newsletter').checked = true; });
          document.getElementById('newsletter').checked = false; document.getElementById('question_15').value = ''""")
        raw = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
        status, answer = win(running.app, "/llenar/ventana/llenar",
                             {"key": role, "load": "later-write", "url": FORM_URL, "main": True, "fields": raw}, cred=credential(running))
        assert status == 200
        off = [d for d in answer["fields"] if d["action"] == "off" and d["label"] == "Send me the marketing newsletter"]
        write = [d for d in answer["fields"] if d["label"] == "What is your expected salary range?" and d["action"] == "fill"]
        assert off and write
        ordered = off + write  # the box is judged before the write that ticks it
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(ordered)}, {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert checked(page, "newsletter") is True
        assert [r["done"] for r in results if r["action"] == "off"] == [False]
    finally:
        page.close()


def test_a_question_the_door_stops_answering_as_the_rule_loses_its_outline_at_the_next_step(window_chrome, running, role):
    """Intent (the approved plan: what the rule marked returns to the person when it is revoked): the salary menu the rule
    chose and outlined is left by the door at the next step, and the outline goes though the person's choice stays."""
    page, context = run_bridge(window_chrome, running, role)
    try:
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"
        raw = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        question = next(d for d in raw if d["label"] == "What is your expected salary range?")
        left = {"id": question["id"], "label": question["label"], "action": "leave", "reason": "sueldo"}
        page.eval(f"MiBusquedaForm.apply([{json.dumps(left)}], {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") is None
        assert page.eval("document.getElementById('question_15').value") == "2"
    finally:
        page.close()


def test_two_different_saved_answers_to_one_question_are_announced_in_the_page_panel_and_the_ordinary_one_stays(window_chrome, running, role, tmp_path):
    """Intent (approved plan: the person is told when an ordinary answer and a window rule disagree): the warning reaches the
    panel the bridge draws, and the menu keeps the ordinary answer without the rule's outline."""
    b = running.browser
    prefill.save_answer(SPONSORSHIP.rstrip("*"), "Yes", "all", "choice")
    action, fields = press_button(window_chrome, tmp_path, b.get(BASE)[2], "Guardar respuesta", pregunta=SPONSORSHIP.rstrip("*"), respuesta="No")
    assert b.post(action, fields)[0] == 303
    page, context = run_bridge(window_chrome, running, role, fixture="greenhouse", saved={"consent_marketing": "no"})
    try:
        assert "dos respuestas distintas" in page.eval("window.panels.at(-1).textContent", context)
        assert page.eval("document.getElementById('question_3').selectedOptions[0].text") == "Yes"
        assert page.eval("document.getElementById('question_3').getAttribute('data-mi-busqueda-regla')") != "verde"
    finally:
        page.close()


AFTER_TERMS = {
    "disabled": "document.getElementById('question_15').disabled = true",
    "disabled-group": """(() => { const s = document.getElementById('question_15'); const g = document.createElement('optgroup');
      const at = s.selectedIndex; g.label = 'closed'; while (s.firstChild) g.append(s.firstChild); s.append(g); s.selectedIndex = at; g.disabled = true; })()""",
    "moved-form-same-address": """(() => { const f = document.createElement('form'); f.id = 'twin'; f.method = 'post';
      f.setAttribute('action', document.getElementById('application-form').getAttribute('action'));
      document.body.append(f); f.append(document.getElementById('question_15')); })()""",
    "hidden": "document.getElementById('question_15').style.display = 'none'",
    "moved-form": """(() => { document.body.insertAdjacentHTML('beforeend', '<form id=elsewhere action="/elsewhere" method=post></form>');
      document.getElementById('elsewhere').append(document.getElementById('question_15')); })()""",
}


@pytest.mark.parametrize("change", AFTER_TERMS)
def test_a_menu_the_page_stops_sending_while_the_pass_fills_the_next_question_is_not_called_the_rule(window_chrome, running, role, change):
    """Intent (plan: «resaltado para revisar»): a menu the browser would not send with the vacancy's form (disabled itself,
    its chosen option in a disabled group, or moved to another form) is neither reported as done nor left outlined as the rule's."""
    page, context = run_bridge(window_chrome, running, role, saved={"consent_consent_required": "yes", "salary": PAY})
    try:
        page.eval(f"""document.getElementById('terms').addEventListener('change', () => {{ {AFTER_TERMS[change]}; }});
          document.getElementById('terms').checked = false; document.getElementById('question_15').disabled = false;
          document.getElementById('question_15').value = ''""")
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"  # the rule's mark from the first pass
        raw = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
        status, answer = win(running.app, "/llenar/ventana/llenar",
                             {"key": role, "load": f"stops-{change}", "url": FORM_URL, "main": True, "fields": raw}, cred=credential(running))
        assert status == 200
        salary = [d for d in answer["fields"] if d["label"] == "What is your expected salary range?" and d["action"] == "fill"]
        terms = [d for d in answer["fields"] if d["action"] == "tick" and d["label"].startswith("I agree to the Terms")]
        assert salary and terms
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(salary + terms)}, {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert [r["done"] for r in results if r["action"] == "fill"] == [False]
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") is None  # the pass took the rule's mark off
    finally:
        page.close()


def test_a_salary_menu_the_form_hides_while_hunter_waits_is_never_answered_for_the_person(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): the form hides the menu while the door answers; the bridge's own pass leaves the
    question pending, writes nothing and outlines no ancestor that holds other questions."""
    page, context = run_bridge(window_chrome, running, role, saved={"salary": PAY}, at_answer="document.getElementById('question_15').style.display = 'none'")
    try:
        assert page.eval("document.getElementById('question_15').value") == ""
        assert page.eval("[document.getElementById('question_15'), document.getElementById('question_15').parentElement, document.getElementById('application-form')]"
                         ".map((n) => n.getAttribute('data-mi-busqueda-regla') || '').join('')") == ""  # neither the menu nor an ancestor that holds other questions
        assert "What is your expected salary range?" in left_rows(page, context)
    finally:
        page.close()


def test_a_radio_the_form_hides_while_hunter_waits_is_not_chosen(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): hiding only the Yes option leaves its fieldset on screen, but the rule never
    chooses an option the person cannot see."""
    page, context = run_bridge(window_chrome, running, role, before=DP_GROUP, saved={"consent_consent_required": "yes"},
                               at_answer="document.querySelector('input[name=dp][value=y]').closest('label').style.display = 'none'")
    try:
        assert page.eval("document.querySelector('input[name=dp][value=y]').checked") is False
        assert "I accept the data processing terms*" in left_rows(page, context)
    finally:
        page.close()


PAIR = """document.getElementById('application-form').insertAdjacentHTML('beforeend', `<div id=ash><label>Are you a veteran?</label>
  <button type=button aria-pressed=false>Yes</button><button type=button aria-pressed=false>No</button></div>`);
  for (const b of document.querySelectorAll('#ash button')) b.addEventListener('click', () => { for (const o of document.querySelectorAll('#ash button')) o.setAttribute('aria-pressed', String(o === b)); })"""


@pytest.mark.parametrize("change, clicks", [("document.querySelector('#ash button').style.display = 'none'", 0),
                                    ("for (const b of document.querySelectorAll('#ash button')) b.addEventListener('click', () => b.parentElement.querySelectorAll('button').forEach((o) => o.removeAttribute('aria-pressed')))", 1)],
                         ids=["yes-button-hidden", "pair-loses-its-state-after-the-press"])
def test_a_yes_no_pair_that_hides_its_yes_or_loses_its_pressed_state_is_not_called_the_rule(window_chrome, running, role, change, clicks):
    """Intent (plan: «resaltado para revisar»): a button the person cannot see is not pressed, and a pair whose choice can no
    longer be read after the press is reported as not applied."""
    page, context = run_bridge(window_chrome, running, role)
    try:
        page.eval(PAIR)
        question = next(f for f in page.eval("MiBusquedaForm.describe({windowOnly: true})", context) if f["kind"] == "buttons")
        page.eval(change)
        page.eval("window.clicks = 0; document.querySelectorAll('#ash button').forEach((b) => b.addEventListener('click', () => window.clicks += 1, true))")
        rule = {"id": question["id"], "label": question["label"], "action": "fill", "value": "Yes", "origin": "regla", "category": "demografica"}
        assert page.eval(f"MiBusquedaForm.apply([{json.dumps(rule)}], {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)[0]["done"] is False
        assert page.eval("document.getElementById('ash').getAttribute('data-mi-busqueda-regla')") is None
        assert page.eval("window.clicks") == clicks  # a hidden button is never pressed; the pair that lost its state was pressed, then refused
    finally:
        page.close()


def test_a_second_label_that_adds_a_consent_keeps_the_box_with_the_person(window_chrome, running, role):
    """Intent (decided design: a rule answers only the statement the page shows): two labels name the terms box and the
    second asks for a background check, so the standing «yes» is not ticked for it."""
    page, context = run_bridge(window_chrome, running, role, before="""(() => { const box = document.getElementById('terms');
      box.checked = false; box.parentElement.insertAdjacentHTML('afterend', '<label for=terms>I consent to a background check</label>'); })()""")
    try:
        assert checked(page, "terms") is False
        assert not any("I agree to the Terms" in row for row in rows(page, context))
        assert any("I agree to the Terms" in row and "background check" in row for row in left_rows(page, context))
    finally:
        page.close()


def test_a_salary_the_person_changes_in_the_same_step_stops_being_called_the_rule(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): in a form with no later step, choosing another option in the salary menu
    takes off the rule's outline and moves its row from «Con tu regla» to what the person has left."""
    page, context = run_bridge(window_chrome, running, role)
    try:
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"
        chosen = page.eval("document.getElementById('question_15').options[1].text")
        assert chosen != page.eval("document.getElementById('question_15').selectedOptions[0].text")
        page.eval("""(() => { const menu = document.getElementById('question_15'); menu.selectedIndex = 1;
          menu.dispatchEvent(new Event('change', {bubbles: true})); })()""")
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") != "verde"
        assert not any("expected salary range" in row for row in rows(page, context))
        assert any("expected salary range" in row for row in left_rows(page, context))
        assert page.eval("document.getElementById('question_15').selectedOptions[0].text") == chosen  # the person's choice stays
    finally:
        page.close()


def test_opening_the_salary_menu_without_changing_it_keeps_the_rule(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): a click that only opens the menu is not a correction, so the outline and
    the «Con tu regla» row stay while the chosen option is the rule's."""
    page, context = run_bridge(window_chrome, running, role)
    try:
        page.eval("document.getElementById('question_15').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"
        assert any("expected salary range" in row for row in rows(page, context))
        assert not any("expected salary range" in row for row in left_rows(page, context))
    finally:
        page.close()


def test_a_second_label_on_a_radio_option_that_adds_a_consent_is_not_the_plain_yes(window_chrome, running, role):
    """Intent (decided design: a rule answers only the statement the page shows): the «Yes» option carries a second label
    that asks for a background check, so the saved answer to the data-processing question does not choose it."""
    page, context = run_bridge(window_chrome, running, role, before=DP_GROUP + """;
      document.getElementById('dpno').closest('label').insertAdjacentHTML('beforebegin', '<label for=dpyes>I also consent to a background check</label>');
      document.querySelector('input[name=dp][value=y]').id = 'dpyes'""")
    try:
        assert page.eval("document.querySelector('input[name=dp][value=y]').checked") is False
        assert page.eval("document.getElementById('dpno').checked") is False
    finally:
        page.close()


AFTER_TICK = {
    # only the asterisk of the label goes (the label text changes too)
    "asterisk": ("", "document.getElementById('terms').closest('label').querySelectorAll('.required').forEach((n) => n.remove())"),
    # the label keeps its text: only the control's own required attributes go
    "attribute": ("""(() => { const t = document.getElementById('terms'); t.closest('label').querySelectorAll('.required').forEach((n) => n.remove());
      t.required = true; t.setAttribute('aria-required', 'true'); })()""",
                  "document.getElementById('terms').removeAttribute('required'); document.getElementById('terms').removeAttribute('aria-required')"),
    # the page moves to another address between the write and the mark
    "navigated": ("", "history.pushState({}, '', '#step-2')"),
}


@pytest.mark.parametrize("change", AFTER_TICK)
def test_a_consent_that_stops_qualifying_right_after_the_tick_is_not_called_the_rule(window_chrome, running, role, change):
    """Intent (decided design: the saved «yes» goes only to a consent the page requires, on the page it was read on): right after
    the tick the page drops the required mark (its asterisk, or only its attributes) or moves to another address, so the pass
    neither lists the box as done nor leaves the rule's outline."""
    before, after = AFTER_TICK[change]
    page, context = run_bridge(window_chrome, running, role, before=before)
    try:
        page.eval(f"document.getElementById('terms').checked = false; document.getElementById('terms').addEventListener('change', () => {{ {after}; }});")
        raw = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
        status, answer = win(running.app, "/llenar/ventana/llenar",
                             {"key": role, "load": f"required-gone-{change}", "url": FORM_URL, "main": True, "fields": raw}, cred=credential(running))
        assert status == 200
        terms = [d for d in answer["fields"] if d["action"] == "tick" and d["label"].startswith("I agree to the Terms")]
        assert terms
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(terms)}, {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert [r["done"] for r in results] == [False]
        assert page.eval("[document.getElementById('terms').closest('label'), document.getElementById('terms')].every((n) => n.getAttribute('data-mi-busqueda-regla') !== 'verde')")
    finally:
        page.close()


def test_pressing_the_radio_the_rule_already_chose_again_keeps_the_rule(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): a click on the selected radio changes no value, so the group keeps its outline
    and its row; choosing the other option does take them off."""
    page, context = run_bridge(window_chrome, running, role, before=DP_GROUP, saved={"consent_consent_required": "yes"})
    try:
        assert page.eval("document.querySelector('input[name=dp][value=y]').checked") is True
        outline = "document.querySelector('input[name=dp]').closest('fieldset').getAttribute('data-mi-busqueda-regla')"
        assert page.eval(outline) == "verde"
        listed = lambda: any("data processing" in row for row in rows(page, context))  # noqa: E731
        assert listed()
        page.eval("document.querySelector('input[name=dp][value=y]').click()")
        assert page.eval(outline) == "verde" and listed()
        page.eval("document.getElementById('dpno').click()")
        assert page.eval(outline) != "verde" and not listed()
        assert "I accept the data processing terms*" in left_rows(page, context)
    finally:
        page.close()


def test_pressing_the_yes_a_button_pair_already_shows_keeps_the_rule_and_pressing_the_other_button_takes_it_off(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»; the same criterion as the selected radio): the mark follows the answer the pair
    shows, so a second press of the Yes the rule chose changes nothing, and a press of the No does."""
    page, context = run_bridge(window_chrome, running, role)
    try:
        page.eval(PAIR)
        question = next(f for f in page.eval("MiBusquedaForm.describe({windowOnly: true})", context) if f["kind"] == "buttons")
        rule = {"id": question["id"], "label": question["label"], "action": "fill", "value": "Yes", "origin": "regla", "category": "demografica"}
        done = page.eval(f"MiBusquedaForm.apply([{json.dumps(rule)}], {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert done[0]["done"] is True
        page.eval(f"MiBusquedaForm.mark({json.dumps(question['id'])}, true, 'regla', true)", context)
        mark = lambda: page.eval("document.getElementById('ash').getAttribute('data-mi-busqueda-regla')")  # noqa: E731
        settle = "new Promise((resolve) => setTimeout(resolve, 100))"
        assert mark() == "verde"
        page.eval("document.querySelectorAll('#ash button')[0].click()")
        page.eval(settle, wait=True)
        assert mark() == "verde" and page.eval("document.querySelectorAll('#ash button')[0].getAttribute('aria-pressed')") == "true"
        page.eval("document.querySelectorAll('#ash button')[1].click()")
        page.eval(settle, wait=True)
        assert mark() != "verde"
    finally:
        page.close()


IN_HIDDEN_GROUP = f"""(() => {{ const o = {HIDE_OPTION}, g = document.createElement('optgroup'); g.label = 'Old'; o.before(g); g.append(o); g.hidden = true; }})()"""
SALARY_OPTIONS = "window.sent.fields.find((f) => f.name === 'question_15').options"


@pytest.mark.parametrize("hide", [f"{HIDE_OPTION}.hidden = true", f"{HIDE_OPTION}.style.display = 'none'", IN_HIDDEN_GROUP],
                         ids=["hidden-attribute", "display-none", "hidden-optgroup"])
@pytest.mark.parametrize("when", ["before", "while-waiting"])
def test_a_salary_option_the_menu_hides_is_not_chosen_and_stays_with_the_person(window_chrome, running, role, hide, when):
    """Intent (plan: «resaltado para revisar»): a menu option the page hides, from the start or while the door answers, is not
    one the person is offered, so the rule never selects it. The message to the door carries the option only when the page still
    showed it then."""
    page, context = run_bridge(window_chrome, running, role, saved={"salary": PAY}, before=hide if when == "before" else "",
                               at_answer=hide if when == "while-waiting" else "")
    try:
        assert page.eval("document.getElementById('question_15').value") == ""
        assert "What is your expected salary range?" in left_rows(page, context)
        assert ("MXN 90,000 per month" in page.eval(SALARY_OPTIONS, context)) == (when == "while-waiting")  # proposed to the door or not
    finally:
        page.close()


def test_a_box_whose_whole_label_the_form_hides_is_not_ticked_nor_is_the_form_outlined(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): with the terms box and its label gone from the screen, nothing is ticked and no
    ancestor that holds other questions takes the rule's outline."""
    page, context = run_bridge(window_chrome, running, role, saved={"consent_consent_required": "yes"},
                               at_answer="document.getElementById('terms').closest('label').style.display = 'none'")
    try:
        assert checked(page, "terms") is False
        assert page.eval("[document.getElementById('terms').closest('label'), document.getElementById('terms').closest('label').parentElement, "
                         "document.getElementById('application-form')].map((n) => n.getAttribute('data-mi-busqueda-regla') || '').join('')") == ""
    finally:
        page.close()


def test_a_person_who_changes_an_answer_and_puts_the_saved_one_back_while_hunter_waits_keeps_it_as_theirs(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): while Hunter writes the salary, the person changes an earlier answer and
    chooses the saved option again; the answer stays pending in amber, no longer carries the rule's green mark, and keeps the option."""
    page, context = run_bridge(window_chrome, running, role, before="""(() => { const earlier = document.getElementById('question_10');
      document.addEventListener('input', (event) => { if (event.target.id !== 'question_15' || earlier.dataset.edited) return;
        earlier.dataset.edited = '1'; const saved = earlier.value; earlier.selectedIndex = 0; earlier.dispatchEvent(new Event('change', {bubbles: true}));
        earlier.value = saved; earlier.dispatchEvent(new Event('change', {bubbles: true})); }, true); })()""")
    try:
        assert page.eval("document.getElementById('question_10').dataset.edited") == "1"
        assert page.eval("document.getElementById('question_10').selectedOptions[0].text") == "Yes"  # the option chosen again, not any answer
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"  # the salary is still the rule's
        assert page.eval("document.getElementById('question_10').getAttribute('data-mi-busqueda-regla')") == "ambar"  # pending in amber, not the rule's green
        assert not any("I have read and accept the Privacy Policy" in row for row in rows(page, context))
        assert any("I have read and accept the Privacy Policy" in row for row in left_rows(page, context))
    finally:
        page.close()


def test_a_box_hunter_ticked_and_the_person_unticks_before_the_pass_ends_stays_unticked_and_pending(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»; a correction is kept): the truth certification Hunter ticked is unticked (a script
    click, as the person's would be) when the next box is written, before the pass ends; it stays unticked, its row is
    listed for the person, and the next step of the form does not tick it again."""
    page, context = run_bridge(window_chrome, running, role, before="""(() => { const truth = document.getElementById('truth');
      document.addEventListener('input', (event) => { if (event.target.id === 'newsletter' && truth.checked) { window.unticks = (window.unticks || 0) + 1; truth.click(); } }, true); })()""")
    try:
        assert page.eval("window.unticks") == 1  # Hunter did tick the box, and the listener unticked it exactly once
        assert page.eval("document.getElementById('truth').checked") is False
        assert not any("I certify that the information" in row for row in rows(page, context))
        assert any("I certify that the information" in row for row in left_rows(page, context))
        fields = door(running, role, page.eval("MiBusquedaForm.describe({windowOnly: true})", context), "next-step")
        assert any(d["action"] == "tick" and "I certify that the information" in d["label"] for d in fields.values())  # the second decision does propose the tick
        page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert page.eval("document.getElementById('truth').checked") is False
    finally:
        page.close()


def test_taking_off_the_rule_mark_gives_the_page_its_own_outline_back(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): the page already outlined the salary menu; the rule's mark replaces it while it
    stands, and when the person changes the answer the page's outline is what the menu shows again."""
    page, context = run_bridge(window_chrome, running, role, before="document.getElementById('question_15').style.outline = '2px dotted red'")
    try:
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"
        page.eval("""(() => { const s = document.getElementById('question_15'); s.selectedIndex = 1; s.dispatchEvent(new Event('change', {bubbles: true})); })()""")
        assert page.eval("document.getElementById('question_15').style.outline") == "2px dotted red"
    finally:
        page.close()


MARKETING_BOX = "<label><input type=\"checkbox\" id=\"combined\" name=\"combined\"> {}</label>"


@pytest.mark.parametrize("sentence", ["Receive marketing emails. Use my application for other jobs", "Keep my application to receive marketing emails"])
def test_a_marketing_sentence_that_also_keeps_or_reuses_the_application_is_not_answered_by_the_marketing_rule(window_chrome, running, role, sentence):
    """Intent (plan: «por tipo»; a saved marketing answer covers marketing, never keeping or reusing the application): the box
    stays unchanged and is listed for the person in the panel, while the plain marketing newsletter box beside it is ticked."""
    page, context = run_bridge(window_chrome, running, role, saved={"consent_marketing": "yes"}, before=f"""document.getElementById('terms').closest('label')
      .insertAdjacentHTML('afterend', {json.dumps(MARKETING_BOX.format(sentence))})""")
    try:
        assert checked(page, "combined") is False
        assert any(row.startswith(sentence) for row in left_rows(page, context))
        assert not any(row.startswith(sentence) for row in rows(page, context))
        assert checked(page, "newsletter") is True  # the plain marketing box beside it does take the saved yes
    finally:
        page.close()


@pytest.mark.parametrize("relabel, chosen", [
    ({"MXN 90,000 per month": "Another amount"}, False),
    ({"MXN 90,000 per month": "Another amount", "MXN 80,000 per month": "MXN 90,000 per month"}, True)],
    ids=["label-hides-the-saved-text", "label-is-the-saved-text"])
def test_a_menu_option_is_judged_by_the_label_the_menu_shows(window_chrome, running, role, relabel, chosen):
    """Intent (plan: «la opción real»): a native menu shows an option's label attribute, so that is the text the rule compares
    and the door receives: an option whose text matches but shows another label is not chosen; one that shows it is."""
    before = "".join(f"[...document.getElementById('question_15').options].find((o) => o.text === {json.dumps(text)}).setAttribute('label', {json.dumps(label)});"
                     for text, label in relabel.items())
    page, context = run_bridge(window_chrome, running, role, saved={"salary": PAY}, before=before)
    try:
        assert page.eval("document.getElementById('question_15').selectedOptions[0].label") == (PAY if chosen else "Select...")
        assert (PAY in page.eval(SALARY_OPTIONS, context)) == chosen
        assert any("expected salary range" in row for row in rows(page, context)) == chosen
    finally:
        page.close()


def test_a_page_outline_set_after_the_mark_stays_when_the_rule_mark_goes(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): only the rule's own mark is taken off; an outline the page puts on the menu
    afterwards, and its offset, stay as the page set them."""
    page, context = run_bridge(window_chrome, running, role)
    try:
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"
        page.eval("""(() => { const s = document.getElementById('question_15'); s.style.outline = '2px dotted red'; s.style.outlineOffset = '5px';
          s.selectedIndex = 1; s.dispatchEvent(new Event('change', {bubbles: true})); })()""")
        assert page.eval("document.getElementById('question_15').style.outline + '|' + document.getElementById('question_15').style.outlineOffset") == "2px dotted red|5px"
    finally:
        page.close()


SALARY_ID = "window.sent.fields.find((f) => f.name === 'question_15').id"
CHANGE = "(() => { const s = document.getElementById('question_15'); s.selectedIndex = 1; s.dispatchEvent(new Event('change', {bubbles: true})); })()"


def test_a_page_that_repaints_the_mark_over_its_own_new_outline_gets_that_outline_back(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): the rule's mark is drawn again over a menu the page outlined in red; the red is
    never rewritten, so it is what the menu shows once the mark goes."""
    page, context = run_bridge(window_chrome, running, role, before="document.getElementById('question_15').style.outline = '1px solid blue'")
    try:
        page.eval("document.getElementById('question_15').style.setProperty('outline', '2px dotted red')")
        page.eval(f"MiBusquedaForm.mark({SALARY_ID}, false, 'regla')", context)
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "ambar"
        page.eval(CHANGE)
        assert page.eval("document.getElementById('question_15').style.outline") == "2px dotted red"
    finally:
        page.close()


def test_a_change_event_the_page_itself_sends_is_not_told_as_the_persons(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): seeing an answer move does not show who moved it; a script's change event
    leaves the answer pending with the note about the page, never «Lo cambiaste tú»."""
    page, context = run_bridge(window_chrome, running, role)
    try:
        page.eval(CHANGE)
        row = page.eval("[...window.panels.at(-1).querySelectorAll('li')].find((li) => li.textContent.includes('expected salary range')).textContent", context)
        assert "La página cambió esta respuesta" in row and "Lo cambiaste tú" not in row
        assert "What is your expected salary range?" in left_rows(page, context)
    finally:
        page.close()


def test_the_note_names_who_made_the_last_change_when_the_person_and_then_the_page_change_the_answer(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): the person picks another salary with the keyboard and the panel row says they
    did; when the page then moves the selection to a different option by itself, the same row says the page did."""
    page, context = run_bridge(window_chrome, running, role)
    row = "[...window.panels.at(-1).querySelectorAll('li')].find((li) => li.textContent.includes('expected salary range')).textContent"
    try:
        start = page.eval("document.getElementById('question_15').selectedIndex")
        page.eval("document.getElementById('question_15').focus()")
        press_arrow_down(page)
        by_key = page.eval("document.getElementById('question_15').selectedIndex")
        assert by_key == start + 1
        assert "Lo cambiaste tú" in page.eval(row, context)

        page.eval("(() => { const s = document.getElementById('question_15'); s.selectedIndex = 1; s.dispatchEvent(new Event('change', {bubbles: true})); })()")
        assert page.eval("document.getElementById('question_15').selectedIndex") == 1 != by_key
        text = page.eval(row, context)
        assert "La página cambió esta respuesta" in text and "Lo cambiaste tú" not in text
        assert page.eval("[...window.panels.at(-1).querySelectorAll('li')].filter((li) => li.textContent.includes('expected salary range')).length", context) == 1
    finally:
        page.close()


def test_a_warning_the_page_adds_to_a_rebuilt_copy_of_a_marked_menu_stays_when_the_copy_of_the_mark_goes(window_chrome, running, role):
    """Intent (plan: «resaltado para revisar»; the choice that only a mark Hunter drew is taken off): the page rebuilds the
    marked salary menu, so the copy carries the rule's mark, and gives the copy an outline of its own in the very look of the
    old mark; at the next step the rule's mark is gone from the copy and the page's outline is untouched."""
    look = "3px dashed rgb(26, 127, 55)"
    page, context = run_bridge(window_chrome, running, role)
    try:
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "verde"
        page.eval(f"""(() => {{ const old = document.getElementById('question_15'); const fresh = old.cloneNode(true);
          for (const o of fresh.options) o.selected = false; fresh.selectedIndex = 1; fresh.style.cssText = ''; old.replaceWith(fresh);
          fresh.style.setProperty('outline', '{look}', 'important'); }})()""")
        fields = door(running, role, page.eval("MiBusquedaForm.describe({windowOnly: true})", context), "same-look")
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") is None
        assert page.eval("document.getElementById('question_15').style.outline") == look
        pending = [r for r in results if r["label"] == "What is your expected salary range?"]
        assert len(pending) == 1 and not pending[0]["done"] and pending[0]["origin"] == "regla"  # the row the page's change refused, with the origin the door gave it
        page.eval(f"MiBusquedaForm.mark({json.dumps(pending[0]['id'])}, false, {json.dumps(pending[0]['origin'])}, true)", context)  # the bridge's own repaint
        assert page.eval("document.getElementById('question_15').getAttribute('data-mi-busqueda-regla')") == "ambar"
        assert page.eval("document.getElementById('question_15').style.outline") == look
        assert page.eval("getComputedStyle(document.getElementById('question_15')).outlineStyle") == "dashed"  # the page's own outline still wins on the screen
    finally:
        page.close()
