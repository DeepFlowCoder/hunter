"""The window's bridge ticks, fills and marks the standing answers, run by the shipped form.js and puente_ventana.js in
headless Chrome against the real door.

Intent (the approved form-window plan, part «Respuestas de una vez»): the window ticks only an unticked checkbox the plan
named, under its owner checks, presses no button and sends nothing; a box saved as «no» stays off and a ticked one is left
to the person; a person's own untick is never undone by a later step, even when the page replaces the node; nothing is
written into a question that changed while the door answered; a field filled from a standing answer is outlined apart and
listed under «Con tu regla» in the panel. The macOS WebKit window cannot run here: a stub of its native handler returns
what the real door (`/llenar/ventana/llenar`) answers for the page's live descriptors; everything after it is shipped code.
"""
import functools
import http.server
import json
import sqlite3
import threading

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_formulario_ui import credential, win
from tests.support_app import _key
from tests.support_prefill import FORM_URL

pytestmark = needs_chrome
FORM_JS = (EXTENSION / "form.js").read_text(encoding="utf-8")
BRIDGE_JS = (EXTENSION.parent / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")
BASE = "/prellenado/respuestas"
PAY = "MXN 90,000 per month"
ALL = {"consent_consent_required": "yes", "consent_certify_truth": "yes", "consent_marketing": "yes", "consent_talent_pool": "no",
       "demo_gender": "prefer_not", "salary": PAY}
OPEN_PANEL = """(() => { const real = Element.prototype.attachShadow; window.panels = [];
  Element.prototype.attachShadow = function (init) { const root = real.call(this, {...init, mode: "open"}); window.panels.push(root); return root; };
})()"""
LOADS = iter(range(1000))


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def run_bridge(chrome, running, role, fixture="greenhouse-reglas", saved=None, before="", at_answer="", url=FORM_URL):
    """Saves the rules and opens the fixture. The bridge's own native message is read, its fields go to the real door and
    the door's answer is what the bridge gets back; `at_answer` runs just before, as a page changing under the person would."""
    b = running.browser
    scope = {"salary_scope": role} if (saved or ALL).get("salary") else {}
    assert b.post(BASE, {"csrf": b.csrf(), **(saved or ALL), **scope})[0] == 303
    page = chrome.open((FIXTURES / f"{fixture}.html").as_uri())
    context = page.isolated()
    page.eval(OPEN_PANEL, context)
    page.eval(FORM_JS, context)
    if before:
        page.eval(before)
    page.eval("""globalThis.webkit = {messageHandlers: {hunter: {postMessage: (m) => new Promise((resolve) => {
      window.sent = m; window.reply = resolve; })}}};""", context)
    page.eval(BRIDGE_JS, context)
    page.wait("window.sent", context=context)
    sent = page.eval("window.sent", context)
    assert sent["type"] == "fill"
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    status, answer = win(running.app, "/llenar/ventana/llenar",
                         {"key": role, "load": f"l{next(LOADS)}", "url": url, "main": True, "fields": sent["fields"]},
                         cred=credential(running))
    assert status == 200
    page.eval(f"{at_answer}; window.reply({json.dumps({'ok': True, **answer})})", context)
    page.wait("window.panels && window.panels.length", context=context)
    return page, context


def rows(page, context):
    return page.eval("[...window.panels.at(-1).querySelectorAll('details li')].map((li) => li.textContent)", context)


def left_rows(page, context):
    return page.eval("[...window.panels.at(-1).querySelectorAll('li')].filter((li) => !li.closest('details'))"
                     ".map((li) => li.querySelector('b').textContent)", context)


def checked(page, name):
    return page.eval(f"document.getElementsByName({json.dumps(name)})[0].checked")


def test_the_bridge_applies_the_real_doors_answer_and_presses_and_sends_nothing(chrome, running, role):
    page, context = run_bridge(chrome, running, role)
    try:
        ticked = {"terms", "truth", "newsletter"}
        for name in ("terms", "notice", "truth", "talent", "newsletter", "arbitration", "bundled", "background", "noncompete",
                     "mystery", "aiassist"):
            assert checked(page, name) is (name in ticked), name
        assert page.eval("document.getElementById('question_10').value") == "1"  # «Yes» in the page's own select
        assert page.eval("document.getElementById('question_15').value") == "2"  # the page's own «MXN 90,000» option
        assert page.eval("document.getElementById('question_12').value") == ""  # a free-text salary stays the person's
        assert page.eval("document.getElementById('question_14').value") == ""  # «¿usaste IA?» stays the person's
        assert page.eval("window.submitted") == 0 and page.eval("window.clicked") == 0
        listed = rows(page, context)
        assert "I agree to the Terms of Use and the Privacy Policy*" in listed and "Send me the marketing newsletter" in listed
        assert "First Name*" not in listed and "I consent to a background check" not in listed
        assert "dashed" in page.eval("document.getElementById('terms').style.outline")
        assert "dashed" not in page.eval("document.getElementById('first_name').style.outline")
    finally:
        page.close()


def test_a_box_saved_as_no_that_the_page_already_ticked_is_left_to_the_person(chrome, running, role):
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "no"},
                               before="document.getElementById('newsletter').checked = true")
    try:
        assert checked(page, "newsletter") is True  # never unticked by Hunter
        assert "Send me the marketing newsletter" in left_rows(page, context)
    finally:
        page.close()


def test_a_box_the_person_unticks_is_not_ticked_again_by_a_later_step_even_when_the_node_is_replaced(chrome, running, role):
    page, context = run_bridge(chrome, running, role)
    try:
        page.eval("""(() => { const old = document.getElementById('terms'); const label = old.closest('label');
          const fresh = old.cloneNode(true); fresh.checked = false; old.replaceWith(fresh); })()""")
        raw = page.eval("MiBusquedaForm.describe()", context)
        assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
        status, answer = win(running.app, "/llenar/ventana/llenar",
                             {"key": role, "load": "again", "url": FORM_URL, "main": True, "fields": raw}, cred=credential(running))
        page.eval("MiBusquedaForm.describe().length", context)
        assert status == 200 and [d["label"] for d in answer["fields"] if d["action"] == "tick" and d.get("origin") == "regla"] \
            == ["I agree to the Terms of Use and the Privacy Policy*", "I certify that the information in this application is true and complete",
                "Send me the marketing newsletter"]
        page.eval(f"MiBusquedaForm.apply({json.dumps(answer['fields'])}, {{}}, {{onlyEmpty: true, windowOnly: true}})", context, wait=True)
        assert checked(page, "terms") is False  # the person's untick stands though the node was replaced
    finally:
        page.close()


def test_a_ticked_box_found_at_a_later_step_against_a_saved_no_is_reported_not_skipped(chrome, running, role):
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "no"})
    try:
        page.eval("document.getElementById('newsletter').checked = true")
        raw = page.eval("MiBusquedaForm.describe()", context)
        assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
        status, answer = win(running.app, "/llenar/ventana/llenar",
                             {"key": role, "load": "later", "url": FORM_URL, "main": True, "fields": raw}, cred=credential(running))
        page.eval("MiBusquedaForm.describe().length", context)
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(answer['fields'])}, {{}}, {{onlyEmpty: true, windowOnly: true}})",
                            context, wait=True)
        by = {r["label"]: r for r in results if r["action"] == "off"}
        assert by["Send me the marketing newsletter"]["done"] is False and checked(page, "newsletter") is True
        assert by["Keep me in your talent community for future opportunities"]["done"] is True  # the other box is still off
    finally:
        page.close()


def test_nothing_is_written_when_the_page_changes_while_the_door_answers(chrome, running, role):
    page, context = run_bridge(chrome, running, role, at_answer="""
      document.querySelector('label[for=question_10]').childNodes[0].textContent = 'I have read and accept the Privacy Policy (updated). ';
      document.getElementById('terms').closest('label').childNodes[1].textContent = ' I agree to the Terms of Use (updated)';""")
    try:
        assert page.eval("document.querySelector('label[for=question_10]').textContent").startswith("I have read and accept the Privacy Policy (updated)")
        assert page.eval("document.getElementById('question_10').value") == ""  # the question changed: no rule writes there
        assert checked(page, "terms") is False
        assert page.eval("document.getElementById('question_15').value") == "2"  # an unchanged question still fills
    finally:
        page.close()


def test_the_extension_world_never_ticks_a_box_even_when_told_to(chrome, running, role):
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "no"})
    try:
        terms = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["name"] == "terms")
        tick = json.dumps({"id": terms["id"], "label": terms["label"], "action": "tick", "origin": "regla", "category": "consent_required"})
        extension = page.eval(f"MiBusquedaForm.apply([{tick}], {{}})", context, wait=True)[0]
        assert extension["done"] is False and checked(page, "terms") is False
        pay = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["label"] == "What is your expected salary range?")
        fill = json.dumps({"id": pay["id"], "label": pay["label"], "action": "fill", "value": "MXN 90,000 per month", "origin": "regla",
                           "category": "sueldo"})
        assert page.eval(f"MiBusquedaForm.apply([{fill}], {{}})", context, wait=True)[0]["done"] is False
        assert page.eval("document.getElementById('question_15').value") == ""  # a menu is as closed to the extension as a box
        window = page.eval(f"MiBusquedaForm.apply([{tick}], {{}}, {{windowOnly: true}})", context, wait=True)[0]
        assert window["done"] is True and checked(page, "terms") is True  # the same valid decision: only windowOnly differs
    finally:
        page.close()


def test_a_box_in_a_disabled_fieldset_is_neither_ticked_nor_counted_as_done(chrome, running, role):
    page, context = run_bridge(chrome, running, role, saved={"consent_certify_truth": "yes", "consent_marketing": "no"},
                               before="""document.body.insertAdjacentHTML('beforeend', '<fieldset id=fs disabled></fieldset>');
      for (const id of ['truth', 'newsletter']) document.getElementById('fs').append(document.getElementById(id).closest('label'));""")
    try:
        assert checked(page, "truth") is False  # a click on it would do nothing; it is reported as the person's to tick
        left = left_rows(page, context)
        assert "I certify that the information in this application is true and complete" in left
        assert "Send me the marketing newsletter" in left  # a «no» is not «kept off» on a control Hunter cannot trust
    finally:
        page.close()


def test_the_lever_demographics_fill_from_the_saved_choice_through_the_same_bridge_for_a_lever_role(chrome, running, role):
    lever = _key(running, "Operations Manager")
    sqlite3.connect(running.db).execute("UPDATE opportunities SET status='To Apply' WHERE key=?", (lever,)).connection.commit()
    page, context = run_bridge(chrome, running, lever, fixture="lever", saved={"demo_gender": "prefer_not", "demo_race": "prefer_not"},
                               url=lever + "/apply")
    try:
        listed = rows(page, context)
        assert "What is your gender identity?" in listed and "Race" in listed
        chosen = page.eval("[...document.querySelectorAll('select')].map((el) => el.selectedOptions[0].text)")
        assert chosen == ["Prefer not to say", "Decline to self-identify"]  # each question's own decline option
        assert page.eval("[...document.querySelectorAll('select')].every((el) => el.style.outline.includes('dashed'))")
        assert page.eval("window.submitted") == 0
    finally:
        page.close()


def test_a_salary_the_person_clears_is_not_filled_again_at_the_next_step(chrome, running, role):
    page, context = run_bridge(chrome, running, role)
    try:
        assert page.eval("document.getElementById('question_15').value") == "2"
        page.eval("document.getElementById('question_15').value = ''")
        raw = page.eval("MiBusquedaForm.describe()", context)
        assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
        status, answer = win(running.app, "/llenar/ventana/llenar",
                             {"key": role, "load": "step2", "url": FORM_URL, "main": True, "fields": raw}, cred=credential(running))
        assert status == 200 and any(d["label"] == "What is your expected salary range?" and d["action"] == "fill" for d in answer["fields"])
        page.eval("MiBusquedaForm.describe().length", context)
        page.eval(f"MiBusquedaForm.apply({json.dumps(answer['fields'])}, {{}}, {{onlyEmpty: true, windowOnly: true}})", context, wait=True)
        assert page.eval("document.getElementById('question_15').value") == ""
    finally:
        page.close()


@pytest.mark.parametrize("change", [
    "document.body.insertAdjacentHTML('beforeend', '<form id=other></form>'); document.getElementById('other').append(document.getElementById('question_15'))",
    "document.getElementById('question_15').insertAdjacentHTML('beforeend', '<option value=9>MXN 90,000 per month</option>')",
    "document.getElementById('question_15').querySelector('option[value=\\'2\\']').disabled = true",
    "document.getElementById('question_15').insertAdjacentHTML('beforeend', '<option value=9>MXN 90,000 PER MONTH</option>')",
    "document.getElementById('question_15').insertAdjacentHTML('afterbegin', '<option value=2>MXN 95,000 per month</option>')",
    "document.getElementById('question_15').disabled = true",
    "document.body.insertAdjacentHTML('beforeend', '<fieldset id=fs disabled></fieldset>'); document.getElementById('fs').append(document.getElementById('question_15'))",
], ids=["moved to another form", "option no longer unique", "option no longer selectable", "equivalent label", "value shared by another option",
        "menu disabled", "menu in a disabled fieldset"])
def test_a_choice_that_changed_under_the_door_is_left_to_the_person(chrome, running, role, change):
    page, context = run_bridge(chrome, running, role, at_answer=change)
    try:
        assert page.eval("document.getElementById('question_15').value") == ""
        assert "What is your expected salary range?" in left_rows(page, context)
    finally:
        page.close()


def test_a_consent_that_stopped_being_required_is_not_written(chrome, running, role):
    mark_by_attribute = """document.querySelector('label[for=question_10] .required').remove();
      document.getElementById('question_10').required = true;"""  # required only by the control's own attribute
    page, context = run_bridge(chrome, running, role, before=mark_by_attribute)
    try:
        assert page.eval("document.getElementById('question_10').value") == "1"  # the attribute is enough to fill it
    finally:
        page.close()
    page, context = run_bridge(chrome, running, role, before=mark_by_attribute,
                               at_answer="document.getElementById('question_10').required = false")
    try:
        assert page.eval("document.getElementById('question_10').value") == ""
    finally:
        page.close()


def test_a_group_disabled_option_is_neither_described_nor_chosen_and_a_required_radio_group_says_so(chrome):
    page = chrome.open((FIXTURES / "greenhouse-reglas.html").as_uri())
    context = page.isolated()
    try:
        page.eval(FORM_JS, context)
        page.eval("""document.body.insertAdjacentHTML('beforeend', `
          <select id=grouped><option value=''>Select</option><optgroup label=g disabled><option value=1>Woman</option></optgroup>
            <option value=2>Man</option></select>
          <fieldset><legend>Do you accept the data processing terms?</legend>
            <label><input type=radio name=dp value=y required> Yes</label><label><input type=radio name=dp value=n required> No</label></fieldset>`)""")
        select = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["options"] == ["Man"])
        chosen = page.eval(f"MiBusquedaForm.apply([{json.dumps({'id': select['id'], 'action': 'fill', 'value': 'Woman', 'label': select['label']})}], {{}})",
                           context, wait=True)[0]
        assert chosen["done"] is False and page.eval("document.getElementById('grouped').value") == ""
        radios = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["kind"] == "radio" and f["name"] == "dp")
        assert radios.get("required") is True
    finally:
        page.close()


def test_a_page_with_more_than_one_form_or_a_form_whose_destination_changed_gets_no_rule(chrome, running, role):
    alerts = """document.body.insertAdjacentHTML('beforeend', '<form id=alerts><label><input type=checkbox name=alerts> I agree to receive marketing emails</label></form>')"""
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "yes"}, before=alerts)
    try:
        assert checked(page, "newsletter") is False and checked(page, "alerts") is False  # which form is the application is not known
        assert "Send me the marketing newsletter" in left_rows(page, context)
    finally:
        page.close()
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "yes"},
                               at_answer="document.getElementById('application-form').setAttribute('action', 'https://elsewhere.example/post')")
    try:
        assert checked(page, "newsletter") is False  # the same form, sending somewhere else than when it was read
    finally:
        page.close()


def test_an_answer_the_person_gives_while_hunter_replies_stays_even_when_they_put_it_back(chrome, running, role):
    edit = """for (const [id, value] of [['question_10', '0'], ['question_15', '3']]) {
        const el = document.getElementById(id); el.value = value; el.dispatchEvent(new Event('change', {bubbles: true})); }
      const box = document.getElementById('terms'); box.click(); box.click();"""  # ticked and unticked again: still the person's
    page, context = run_bridge(chrome, running, role, at_answer=edit)
    try:
        assert page.eval("document.getElementById('question_10').value") == "0"
        assert page.eval("document.getElementById('question_15').value") == "3"
        assert checked(page, "terms") is False  # put back as it was: a rule does not tick it
        left = left_rows(page, context)
        assert "What is your expected salary range?" in left and "I agree to the Terms of Use and the Privacy Policy*" in left
        assert page.eval("document.getElementById('question_11').value") == "1"  # an untouched question still gets its saved «yes»
        assert checked(page, "truth") is True  # a box nobody touched is still ticked
    finally:
        page.close()


def test_only_the_questions_own_marks_make_it_required(chrome):
    page = chrome.open((FIXTURES / "greenhouse-reglas.html").as_uri())
    context = page.isolated()
    try:
        page.eval(FORM_JS, context)
        page.eval("""document.body.insertAdjacentHTML('beforeend', `
          <fieldset><legend>Consents *</legend><label><input type=checkbox name=shared1> Share one</label>
            <label><input type=checkbox name=shared2> Share two</label></fieldset>
          <div role=radiogroup aria-required=true aria-label="Do you accept the data terms?">
            <label><input type=radio name=grp value=y> Yes</label><label><input type=radio name=grp value=n> No</label></div>
          <div role=radiogroup aria-label="Do you accept the sms terms?">
            <label><input type=radio name=plain value=y> Yes</label><label><input type=radio name=plain value=n> No</label></div>
          <fieldset><legend>Your consents *</legend>
            <div><label><input type=radio name=r1 value=y> Yes</label><label><input type=radio name=r1 value=n> No</label></div>
            <div><label><input type=radio name=r2 value=y> Yes</label><label><input type=radio name=r2 value=n> No</label></div></fieldset>`)""")
        described = page.eval("MiBusquedaForm.describe()", context)
        found = {f["name"]: f.get("required", False) for f in described}
        assert all("Your consents" not in f["label"] for f in described if f["name"] in {"r1", "r2"})  # a legend over two questions names neither
        assert found["r1"] is False and found["r2"] is False
        assert found["shared1"] is False and found["shared2"] is False  # a legend over two questions marks neither
        assert found["grp"] is True and found["plain"] is False
    finally:
        page.close()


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
        f"--host-resolver-rules=MAP tenant.wd5.myworkdayjobs.com 127.0.0.1:{port}",))
    yield browser, port
    browser.close()
    server.shutdown()


def answer_next(page, context, running, role, seen, load):
    """Answers the bridge's next native message through the real door, as the macOS window program would."""
    page.wait(f"window.sent.length > {seen}", context=context)
    sent = page.eval(f"window.sent[{seen}].fields", context)
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    status, answer = win(running.app, "/llenar/ventana/llenar",
                         {"key": role, "load": load, "url": FORM_URL, "main": True, "fields": sent}, cred=credential(running))
    assert status == 200
    page.eval(f"window.sent[{seen}].resolve({json.dumps({'ok': True, **answer})})", context)
    return answer


def test_a_correction_survives_the_next_workday_step_the_bridges_own_watcher_runs(workday_chrome, running, role):
    chrome, port = workday_chrome
    b = running.browser
    assert b.post(BASE, {"csrf": b.csrf(), "consent_consent_required": "yes", "consent_marketing": "no"})[0] == 303
    page = chrome.open(f"http://tenant.wd5.myworkdayjobs.com:{port}/workday-reglas.html")
    context = page.isolated()
    try:
        page.eval(OPEN_PANEL, context)
        page.eval(FORM_JS, context)
        page.eval("""globalThis.webkit = {messageHandlers: {hunter: {postMessage: (m) => new Promise((resolve) => {
          (window.sent = window.sent || []).push({fields: m.fields, resolve}); })}}};""", context)
        page.eval(BRIDGE_JS, context)
        first = answer_next(page, context, running, role, 0, "wd1")
        assert any(d["action"] == "tick" and d["label"].startswith("I agree to the Terms") for d in first["fields"])
        page.wait("window.panels && window.panels.length", context=context)
        assert checked(page, "terms") is True  # the saved yes was written at the first step
        page.eval("document.getElementById('terms').click()")  # the person unticks it, as with any consent they changed their mind on
        assert checked(page, "terms") is False
        page.eval("document.getElementById('follow').hidden = false")  # the page shows its next question: the watcher fills again
        answer = answer_next(page, context, running, role, 1, "wd2")
        assert any(d["action"] == "tick" and d["label"].startswith("I agree to the Terms") for d in answer["fields"])  # the door asks again
        page.wait("window.panels.length >= 2", context=context)
        assert checked(page, "terms") is False  # the correction stands after the second pass
        assert checked(page, "newsletter") is False and page.eval("window.sent.length", context) == 2
        assert page.eval("window.submitted") == 0 and page.eval("window.clicked") == 0  # no button pressed
    finally:
        page.close()


def test_a_radio_group_whose_options_sit_in_two_forms_gets_no_rule(chrome, running, role):
    split = """document.getElementById('application-form').insertAdjacentHTML('beforeend', `<fieldset><legend>Do you accept the data processing terms?*</legend>
        <label><input type=radio name=dp value=y> Yes</label><label><input type=radio name=dp value=n form=other> No</label></fieldset>`);
      document.body.insertAdjacentHTML('beforeend', '<form id=other></form>')"""
    page, context = run_bridge(chrome, running, role, before=split)
    try:
        assert page.eval("[...document.getElementsByName('dp')].some((r) => r.checked)") is False
        assert checked(page, "terms") is False  # with a control of the question in another form, no form is certain to be the application
    finally:
        page.close()


def test_an_ordinary_chrome_fill_still_accepts_a_menu_the_form_rebuilds_but_a_rule_does_not(chrome, running, role):
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "no"})
    try:
        page.eval("""(() => { const s = document.getElementById('question_15'); s.value = '';
          s.addEventListener('change', () => { const v = s.value; s.innerHTML = s.innerHTML; s.value = v; }); })()""")  # the form rebuilds its options on change
        menu = next(f for f in page.eval("MiBusquedaForm.describe()", context) if f["label"] == "What is your expected salary range?")
        decision = {"id": menu["id"], "label": menu["label"], "action": "fill", "value": "MXN 90,000 per month"}
        assert page.eval(f"MiBusquedaForm.apply([{json.dumps(decision)}], {{}})", context, wait=True)[0]["done"] is True  # as it always was
        page.eval("document.getElementById('question_15').value = ''")
        rule = json.dumps({**decision, "origin": "regla", "category": "sueldo"})
        assert page.eval(f"MiBusquedaForm.apply([{rule}], {{}}, {{windowOnly: true}})", context, wait=True)[0]["done"] is False
    finally:
        page.close()
