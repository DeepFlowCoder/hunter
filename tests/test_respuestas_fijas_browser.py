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
from tooling import prefill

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
VACANCY = json.dumps({"destinations": [FORM_URL]})  # what the door sends with its answer for this vacancy
ORIGINAL = "original"  # run_bridge's `action`: leave the synthetic sample's form exactly as stored
# The recorded samples carry no method or action of their own. The positive cases below configure the form to post to the
# application address the app builds for the vacancy, the one sign of which form it is: that shows the rule's behaviour with
# such a form, not that a vendor's real forms expose that method and address.
APPLICATION_FORM = "document.querySelectorAll('form').forEach((f) => {{ f.setAttribute('method', 'post'); f.setAttribute('action', {url}); }})"


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def run_bridge(chrome, running, role, fixture="greenhouse-reglas", saved=None, before="", at_answer="", url=FORM_URL, action=None):
    """Saves the rules and opens the fixture. The bridge's own native message is read, its fields go to the real door and
    the door's answer is what the bridge gets back; `at_answer` runs just before, as a page changing under the person would."""
    b = running.browser
    scope = {"salary_scope": role} if (saved or ALL).get("salary") else {}
    assert b.post(BASE, {"csrf": b.csrf(), **(saved or ALL), **scope})[0] == 303
    page = chrome.open((FIXTURES / f"{fixture}.html").as_uri())
    if action != ORIGINAL:
        page.eval(APPLICATION_FORM.format(url=json.dumps(action or url)))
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
        raw = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
        status, answer = win(running.app, "/llenar/ventana/llenar",
                             {"key": role, "load": "again", "url": FORM_URL, "main": True, "fields": raw}, cred=credential(running))
        page.eval("MiBusquedaForm.describe({windowOnly: true}).length", context)
        assert status == 200 and [d["label"] for d in answer["fields"] if d["action"] == "tick" and d.get("origin") == "regla"] \
            == ["I agree to the Terms of Use and the Privacy Policy*", "I certify that the information in this application is true and complete",
                "Send me the marketing newsletter"]
        page.eval(f"MiBusquedaForm.apply({json.dumps(answer['fields'])}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert checked(page, "terms") is False  # the person's untick stands though the node was replaced
    finally:
        page.close()


def test_a_ticked_box_found_at_a_later_step_against_a_saved_no_is_reported_not_skipped(chrome, running, role):
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "no"})
    try:
        page.eval("document.getElementById('newsletter').checked = true")
        raw = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
        status, answer = win(running.app, "/llenar/ventana/llenar",
                             {"key": role, "load": "later", "url": FORM_URL, "main": True, "fields": raw}, cred=credential(running))
        page.eval("MiBusquedaForm.describe({windowOnly: true}).length", context)
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(answer['fields'])}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})",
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
        terms = next(f for f in page.eval("MiBusquedaForm.describe({windowOnly: true})", context) if f["name"] == "terms")
        tick = json.dumps({"id": terms["id"], "label": terms["label"], "action": "tick", "origin": "regla", "category": "consent_required"})
        extension = page.eval(f"MiBusquedaForm.apply([{tick}], {{}})", context, wait=True)[0]
        assert extension["done"] is False and checked(page, "terms") is False
        pay = next(f for f in page.eval("MiBusquedaForm.describe({windowOnly: true})", context) if f["label"] == "What is your expected salary range?")
        fill = json.dumps({"id": pay["id"], "label": pay["label"], "action": "fill", "value": "MXN 90,000 per month", "origin": "regla",
                           "category": "sueldo"})
        assert page.eval(f"MiBusquedaForm.apply([{fill}], {{}})", context, wait=True)[0]["done"] is False
        assert page.eval("document.getElementById('question_15').value") == ""  # a menu is as closed to the extension as a box
        window = page.eval(f"MiBusquedaForm.apply([{tick}], {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)[0]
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
        raw = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
        status, answer = win(running.app, "/llenar/ventana/llenar",
                             {"key": role, "load": "step2", "url": FORM_URL, "main": True, "fields": raw}, cred=credential(running))
        assert status == 200 and any(d["label"] == "What is your expected salary range?" and d["action"] == "fill" for d in answer["fields"])
        page.eval("MiBusquedaForm.describe({windowOnly: true}).length", context)
        page.eval(f"MiBusquedaForm.apply({json.dumps(answer['fields'])}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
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
    "document.getElementById('application-form').insertAdjacentHTML('beforeend', '<button type=submit formaction=\"https://elsewhere.example/send\">Send</button>')",
], ids=["moved to another form", "option no longer unique", "option no longer selectable", "equivalent label", "value shared by another option",
        "menu disabled", "menu in a disabled fieldset", "a button now sends elsewhere"])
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
    page.eval(APPLICATION_FORM.format(url=json.dumps(FORM_URL)))
    context = page.isolated()
    try:
        page.eval(FORM_JS, context)
        page.eval("""document.getElementById('application-form').insertAdjacentHTML('beforeend', `
          <select id=grouped><option value=''>Select</option><optgroup label=g disabled><option value=1>Woman</option></optgroup>
            <option value=2>Man</option></select>
          <fieldset><legend>Do you accept the data processing terms?</legend>
            <label><input type=radio name=dp value=y required> Yes</label><label><input type=radio name=dp value=n required> No</label></fieldset>`)""")
        select = next(f for f in page.eval("MiBusquedaForm.describe({windowOnly: true})", context) if f["options"] == ["Man"])
        rule = {"id": select["id"], "action": "fill", "value": "Woman", "label": select["label"], "origin": "regla", "category": "demografica"}
        chosen = page.eval(f"MiBusquedaForm.apply([{json.dumps(rule)}], {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)[0]
        assert chosen["done"] is False and page.eval("document.getElementById('grouped').value") == ""
        radios = next(f for f in page.eval("MiBusquedaForm.describe({windowOnly: true})", context) if f["kind"] == "radio" and f["name"] == "dp")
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
            <div><label><input type=radio name=r2 value=y> Yes</label><label><input type=radio name=r2 value=n> No</label></div></fieldset>
          <div role=group aria-label="Marketing consents *"><label><input type=radio name=s1 value=y> Yes</label><label><input type=radio name=s1 value=n> No</label>
            <label><input type=radio name=s2 value=y> Yes</label><label><input type=radio name=s2 value=n> No</label></div>`)""")
        described = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        found = {f["name"]: f.get("required", False) for f in described}
        assert all("Your consents" not in f["label"] for f in described if f["name"] in {"r1", "r2"})  # a legend over two questions names neither
        assert found["r1"] is False and found["r2"] is False
        assert found["shared1"] is False and found["shared2"] is False  # a legend over two questions marks neither
        assert found["grp"] is True and found["plain"] is False
        assert found["s1"] is False and found["s2"] is False  # a group name over two questions marks neither
        assert all("Marketing consents" not in f["label"] for f in described if f["name"] in {"s1", "s2"})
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
    chrome, port = workday_chrome
    b = running.browser
    assert b.post(BASE, {"csrf": b.csrf(), "consent_consent_required": "yes", "consent_certify_truth": "yes", "consent_marketing": "no"})[0] == 303
    sqlite3.connect(running.db).execute("UPDATE opportunities SET url=? WHERE key=?", (WORKDAY, role)).connection.commit()
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200  # the only opening
    page = chrome.open(f"http://example.wd1.myworkdayjobs.com:{port}/workday-reglas.html")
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
        assert page.eval("window.submitted") == 0
        assert page.eval("window.clicked") == 1  # Hunter pressed no button: the one is the person's Save and Continue
    finally:
        page.close()


def test_a_salary_menu_the_page_replaces_before_the_next_workday_step_is_not_listed_as_the_rule(workday_chrome, running, role):
    """Intent (plan: «resaltado para revisar»): on the Workday step walk, the first pass fills the saved salary; the page then
    replaces the menu with another selection, and the panel the bridge draws after Save and Continue keeps the page's option,
    no outline and no «Con tu regla» row for it."""
    chrome, port = workday_chrome
    b = running.browser
    assert b.post(BASE, {"csrf": b.csrf(), "consent_consent_required": "yes", "consent_marketing": "no", "salary": PAY, "salary_scope": role})[0] == 303
    sqlite3.connect(running.db).execute("UPDATE opportunities SET url=? WHERE key=?", (WORKDAY, role)).connection.commit()
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    page = chrome.open(f"http://example.wd1.myworkdayjobs.com:{port}/workday-reglas.html")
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
        assert "dashed" in page.eval("document.getElementById('question_15').style.outline")
        assert any("expected salary range" in row for row in rows(page, context))
        page.eval("""(() => { const old = document.getElementById('question_15'); const fresh = old.cloneNode(true);
          fresh.selectedIndex = 1; old.replaceWith(fresh); })()""")  # the page redraws the menu with another selection
        page.eval("document.getElementById('save-continue').click()")
        answer_next(page, context, running, role, 1)
        page.wait("[...window.panels.at(-1).querySelectorAll('li b')].some((b) => b.textContent === 'Referral name')", context=context)
        assert page.eval("document.getElementById('question_15').selectedOptions[0].text") == "MXN 80,000 per month"
        assert page.eval("document.getElementById('question_15').style.outline") == ""
        assert not any("expected salary range" in row for row in rows(page, context))
        assert page.eval("window.submitted") == 0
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
  }
  let sent;
  document.addEventListener('submit', (event) => { event.preventDefault(); sent = {action: event.target.getAttribute('action'),
    fields: [...new FormData(event.target, event.submitter)]}; }, true);
  button[0].click();
  return sent;
})"""


def press_button(chrome, tmp_path, html, label, **typed):
    """Opens the screen in Chrome, fills what the person typed into the fields beside the button and presses the real
    button: the form data is what the browser itself would send (a form the page's markup nested is not one of them)."""
    path = tmp_path / f"screen-{next(LOADS)}.html"
    path.write_text(html, encoding="utf-8")
    page = chrome.open(path.as_uri())
    try:
        sent = page.eval(f"{PRESS}({json.dumps(label)}, {json.dumps(typed)})")
    finally:
        page.close()
    assert sent, f"pressing {label} sent nothing"
    return sent["action"], dict(sent["fields"])


def door(running, role, raw, load):
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    status, answer = win(running.app, "/llenar/ventana/llenar", {"key": role, "load": load, "url": FORM_URL, "main": True, "fields": raw},
                         cred=credential(running))
    assert status == 200
    return {d["label"]: d for d in answer["fields"]}


def test_save_edit_and_delete_a_salary_and_an_eligibility_rule_with_the_real_buttons_and_see_the_window_follow(chrome, running, role, tmp_path):
    """Intent (the approved plan: the person can save, change and undo a rule): each step presses the screen's own button in
    Chrome and the next fill at the real door follows it."""
    b = running.browser

    def press(html, label, **typed):
        action, fields = press_button(chrome, tmp_path, html, label, **typed)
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


def test_a_lone_form_that_posts_somewhere_else_gets_no_rule(chrome, running, role):
    """Intent (the approved plan: rules apply to the vacancy's own application form): an alerts form alone on the right page
    still has no saved answer written, whatever its address was from the start."""
    page, context = run_bridge(chrome, running, role, action="https://alerts.example.test/subscribe")
    try:
        assert checked(page, "terms") is False and checked(page, "truth") is False and checked(page, "newsletter") is False
        assert page.eval("document.getElementById('question_15').value") == ""
    finally:
        page.close()


@pytest.mark.parametrize("late, ticked", [("", True), ("""document.getElementById('application-form').insertAdjacentHTML('beforeend',
    '<label><input type=radio name=dp value=again> Yes</label>')""", False)])
def test_a_radio_added_to_the_group_after_it_was_read_leaves_the_question_to_the_person(chrome, running, role, late, ticked):
    """Intent (plan: a rule needs exactly one equivalent option): a third option equal to the planned one, added to the same
    group in the same form outside its container before the answer arrives, makes the saved answer ambiguous; without it the
    same question is answered, which shows the question is a real rule."""
    page, context = run_bridge(chrome, running, role, before="""document.getElementById('application-form').insertAdjacentHTML('beforeend',
      `<div id=dpbox><fieldset><legend>I accept the data processing terms*</legend>
       <label><input type=radio name=dp value=y> Yes</label><label><input type=radio name=dp value=n> No</label></fieldset></div>`)""",
                               at_answer=late)
    try:
        assert page.eval("[...document.getElementsByName('dp')].some((r) => r.checked)") is ticked
        assert checked(page, "truth") is True  # an unrelated question still gets its saved yes
    finally:
        page.close()


def test_an_edit_before_the_next_reading_is_kept_even_if_the_page_replaced_the_control(chrome, running, role):
    """Intent (plan: a person's correction is never undone): the person ticks a consent no rule covered yet and the page swaps
    the node; a rule saved afterwards, read at the next step, finds a new node, yet the question is still the person's."""
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "no"})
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
def test_a_yes_no_pair_that_shows_its_choice_only_by_a_class_is_left_to_the_person(chrome, running, role, pressed):
    """Intent (plan: «resaltado para revisar»; a person's correction is never undone): such a pair has no answer to read back, so
    Hunter neither presses it nor calls it the rule, whether or not the person already picked No (a click is their edit)."""
    page, context = run_bridge(chrome, running, role)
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
        assert page.eval("document.getElementById('ash').style.outline") == ""
    finally:
        page.close()


def test_the_extensions_reading_keeps_a_legend_over_a_field_that_is_not_a_choice_and_never_marks_required(chrome):
    """Intent (plan: the extension's path is unchanged): only the window's reading is strict about what a legend names."""
    page = chrome.open((FIXTURES / "greenhouse-reglas.html").as_uri())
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
def test_a_synthetic_sample_left_as_stored_gets_no_rule(chrome, running, role, fixture, url):
    """Intent (plan: rules need a positive sign of the vacancy's form): the repository's synthetic samples, modelled on each
    vendor's form and left as stored (no method or address of their own), get no rule, so the abstention does not depend on the
    test's rewriting. It shows abstention without a configured destination, not compatibility with a real vendor's form."""
    page, context = run_bridge(chrome, running, role, fixture=fixture, action=ORIGINAL)
    try:
        assert page.eval("document.querySelector('form').getAttribute('action')") is None
        assert checked(page, "terms") is False and checked(page, "newsletter") is False
        assert rows(page, context) == []
    finally:
        page.close()


@pytest.mark.parametrize("enable, ticked", [("", True), ("document.getElementById('late').disabled = false", False)])
def test_a_radio_that_was_disabled_when_read_and_is_enabled_before_the_write_makes_the_answer_ambiguous(chrome, running, role, enable, ticked):
    """Intent (decided design: one reading of the question, checked again before every write): the same nodes, but a usable
    option equal to the planned one now exists, so the saved answer no longer names exactly one option."""
    group = """document.getElementById('application-form').insertAdjacentHTML('beforeend',
      `<fieldset><legend>I accept the data processing terms*</legend><label><input type=radio name=dp value=y> Yes</label>
       <label><input type=radio name=dp value=n> No</label></fieldset>
       <label><input id=late type=radio name=dp value=z disabled> Yes</label>`)"""
    page, context = run_bridge(chrome, running, role, before=group, at_answer=enable)
    try:
        assert page.eval("[...document.getElementsByName('dp')].some((r) => r.checked)") is ticked
        assert checked(page, "truth") is True
    finally:
        page.close()


def test_a_question_keeps_its_identity_when_the_page_inserts_a_form_before_it(chrome, running, role):
    """Intent (decided design: a question's memory is the question, not its place on the page): the person's untick stays
    theirs when the page replaces the box and inserts an empty form ahead of the application form."""
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "no"})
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


def test_a_menu_the_page_recreates_with_another_selection_is_no_longer_called_the_persons_rule(chrome, running, role):
    """Intent (plan: «resaltado para revisar»): after the page puts another option in the salary menu, the next step neither
    lists it under «Con tu regla» nor leaves the rule's outline on it."""
    page, context = run_bridge(chrome, running, role)
    try:
        assert "dashed" in page.eval("document.getElementById('question_15').style.outline")  # the rule's mark before the page changes it
        page.eval("""(() => { const old = document.getElementById('question_15'); const fresh = old.cloneNode(true);
          for (const o of fresh.options) o.selected = false; fresh.selectedIndex = 1; old.replaceWith(fresh); })()""")
        other = page.eval("document.getElementById('question_15').selectedOptions[0].text")
        assert page.eval("document.getElementById('question_15').value") != "2"
        fields = door(running, role, page.eval("MiBusquedaForm.describe({windowOnly: true})", context), "after-recreate")
        results = page.eval(f"MiBusquedaForm.apply({json.dumps(list(fields.values()))}, {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert not any(r["label"] == "What is your expected salary range?" and r.get("done") for r in results)  # nothing for the panel to list
        assert page.eval("document.getElementById('question_15').selectedOptions[0].text") == other  # the page's option, not the rule's
        assert page.eval("document.getElementById('question_15').parentElement.style.outline + document.getElementById('question_15').style.outline") == ""
    finally:
        page.close()


def test_a_saved_eligibility_answer_is_chosen_and_marked_in_the_page_and_stops_after_its_delete_button(chrome, running, role, tmp_path):
    """Intent (the approved plan: what the rule marked returns to the person when it is revoked): the visible option, the
    dashed outline and the «Con tu regla» row are read in the page after Guardar respuesta; in a new form after Borrar the
    question is empty, no longer outlined as the rule's and no longer listed, whatever the door answered."""
    b = running.browser
    action, fields = press_button(chrome, tmp_path, b.get(BASE)[2], "Guardar respuesta", pregunta=SPONSORSHIP.rstrip("*"), respuesta="No")
    assert b.post(action, fields)[0] == 303
    page, context = run_bridge(chrome, running, role, fixture="greenhouse", saved={"consent_marketing": "no"})
    try:
        assert page.eval("document.getElementById('question_3').selectedOptions[0].text") == "No"
        assert "dashed" in page.eval("document.getElementById('question_3').style.outline")
        assert any(SPONSORSHIP.rstrip("*").split(" to work")[0] in row for row in rows(page, context))
    finally:
        page.close()
    action, fields = press_button(chrome, tmp_path, b.get(BASE)[2], "Guardar respuesta", pregunta=SPONSORSHIP.rstrip("*"), respuesta="Yes")
    assert b.post(action, fields)[0] == 303  # edited: the same question now saved as Yes
    page, context = run_bridge(chrome, running, role, fixture="greenhouse", saved={"consent_marketing": "no"})
    try:
        assert page.eval("document.getElementById('question_3').selectedOptions[0].text") == "Yes"
    finally:
        page.close()
    action, fields = press_button(chrome, tmp_path, b.get("/prellenado")[2], "Borrar")
    assert b.post(action, fields)[0] == 303
    page, context = run_bridge(chrome, running, role, fixture="greenhouse", saved={"consent_marketing": "no"})
    try:
        assert page.eval("document.getElementById('question_3').value") == ""
        assert "dashed" not in page.eval("document.getElementById('question_3').style.outline")  # pending again, not the rule's
        assert not any("visa sponsorship" in row for row in rows(page, context))
        assert any("visa sponsorship" in row for row in left_rows(page, context))  # back in the person's pending list
    finally:
        page.close()


DP_GROUP = """document.getElementById('application-form').insertAdjacentHTML('beforeend',
  `<fieldset><legend>I accept the data processing terms*</legend><label><input type=radio name=dp value=y> Yes</label>
   <label><input id=dpno type=radio name=dp value=n> No</label></fieldset>`)"""


def test_a_radio_of_the_group_given_to_another_form_before_the_write_leaves_the_question_to_the_person(chrome, running, role):
    """Intent (decided design: every member of the question is checked before a rule writes): the second radio is reassigned to
    another form without moving, so the browser would send the choice there."""
    page, context = run_bridge(chrome, running, role, before=DP_GROUP, at_answer="""document.body.insertAdjacentHTML('beforeend', '<form id=other></form>');
      document.getElementById('dpno').setAttribute('form', 'other')""")
    try:
        assert not page.eval("[...document.getElementsByName('dp')].some((r) => r.checked)")
        assert checked(page, "truth") is True
    finally:
        page.close()


@pytest.mark.parametrize("button, ticked", [
    (f"<button type=submit formaction={json.dumps(FORM_URL)}>Send</button>", True),
    ("<button type=submit formaction=\"https://elsewhere.example/send\">Send</button>", False)])
def test_a_submit_button_is_judged_against_the_vacancy_of_this_answer_at_the_first_reading(chrome, running, role, button, ticked):
    """Intent (decided design: the effective destination is judged with this answer's authorization, not a remembered one):
    a button posting to the vacancy's own route does not stop the rule on a first reading, one posting elsewhere does."""
    page, context = run_bridge(chrome, running, role, at_answer=f"document.getElementById('application-form').insertAdjacentHTML('beforeend', {json.dumps(button)})")
    try:
        assert checked(page, "terms") is ticked
    finally:
        page.close()


def test_a_member_of_the_group_that_is_enabled_but_hidden_counts_as_a_second_equal_option(chrome, running, role):
    """Intent (decided design: the options sent and the options checked come from one reading): a hidden radio of the same
    named group labelled Yes makes the saved Yes ambiguous at the door already, so nothing is chosen."""
    page, context = run_bridge(chrome, running, role, before=DP_GROUP + """;
      document.getElementById('application-form').insertAdjacentHTML('beforeend', '<label style=\"display:none\"><input type=radio name=dp value=h> Yes</label>')""")
    try:
        assert not page.eval("[...document.getElementsByName('dp')].some((r) => r.checked)")
    finally:
        page.close()


@pytest.mark.parametrize("order", [("No", "Yes"), ("Yes", "No")])
def test_a_pressed_state_that_is_not_the_saved_option_is_not_called_the_rule(chrome, running, role, order):
    """Intent (plan: «resaltado para revisar»): a Yes/No pair whose page presses both buttons beside the clicked Yes does not
    show the rule's Yes as the answer, whichever button comes first, so it is not reported as done."""
    page, context = run_bridge(chrome, running, role)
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


def test_a_no_for_a_subscription_box_is_not_reported_when_a_later_write_of_the_pass_ticks_the_box(chrome, running, role):
    """Intent (plan: a saved No stays No): the box was off when the rule looked, but the page ticks it while the pass writes the
    next answer, so the pass does not report the No as done."""
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "no", "salary": PAY})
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


def test_a_question_the_door_stops_answering_as_the_rule_loses_its_outline_at_the_next_step(chrome, running, role):
    """Intent (the approved plan: what the rule marked returns to the person when it is revoked): the salary menu the rule
    chose and outlined is left by the door at the next step, and the outline goes though the person's choice stays."""
    page, context = run_bridge(chrome, running, role)
    try:
        assert "dashed" in page.eval("document.getElementById('question_15').style.outline")
        raw = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        question = next(d for d in raw if d["label"] == "What is your expected salary range?")
        left = {"id": question["id"], "label": question["label"], "action": "leave", "reason": "sueldo"}
        page.eval(f"MiBusquedaForm.apply([{json.dumps(left)}], {{}}, {{onlyEmpty: true, windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert page.eval("document.getElementById('question_15').style.outline") == ""
        assert page.eval("document.getElementById('question_15').value") == "2"
    finally:
        page.close()


def test_two_different_saved_answers_to_one_question_are_announced_in_the_page_panel_and_the_ordinary_one_stays(chrome, running, role, tmp_path):
    """Intent (approved plan: the person is told when an ordinary answer and a window rule disagree): the warning reaches the
    panel the bridge draws, and the menu keeps the ordinary answer without the rule's outline."""
    b = running.browser
    prefill.save_answer(SPONSORSHIP.rstrip("*"), "Yes", "all", "choice")
    action, fields = press_button(chrome, tmp_path, b.get(BASE)[2], "Guardar respuesta", pregunta=SPONSORSHIP.rstrip("*"), respuesta="No")
    assert b.post(action, fields)[0] == 303
    page, context = run_bridge(chrome, running, role, fixture="greenhouse", saved={"consent_marketing": "no"})
    try:
        assert "dos respuestas distintas" in page.eval("window.panels.at(-1).textContent", context)
        assert page.eval("document.getElementById('question_3').selectedOptions[0].text") == "Yes"
        assert "dashed" not in page.eval("document.getElementById('question_3').style.outline")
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
def test_a_menu_the_page_stops_sending_while_the_pass_fills_the_next_question_is_not_called_the_rule(chrome, running, role, change):
    """Intent (plan: «resaltado para revisar»): a menu the browser would not send with the vacancy's form (disabled itself,
    its chosen option in a disabled group, or moved to another form) is neither reported as done nor left outlined as the rule's."""
    page, context = run_bridge(chrome, running, role, saved={"consent_consent_required": "yes", "salary": PAY})
    try:
        page.eval(f"""document.getElementById('terms').addEventListener('change', () => {{ {AFTER_TERMS[change]}; }});
          document.getElementById('terms').checked = false; document.getElementById('question_15').disabled = false;
          document.getElementById('question_15').value = ''""")
        assert "dashed" in page.eval("document.getElementById('question_15').style.outline")  # the rule's mark from the first pass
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
        assert page.eval("document.getElementById('question_15').style.outline") == ""  # the pass took the rule's mark off
    finally:
        page.close()


def test_a_salary_menu_the_form_hides_while_hunter_waits_is_never_answered_for_the_person(chrome, running, role):
    """Intent (plan: «resaltado para revisar»): a question the person can no longer see gets no rule, and nothing is outlined."""
    page, context = run_bridge(chrome, running, role, saved={"salary": PAY})
    try:
        page.eval("document.getElementById('question_15').value = ''; document.getElementById('question_15').style.removeProperty('outline')")
        raw = page.eval("MiBusquedaForm.describe({windowOnly: true})", context)
        fields = door(running, role, raw, "hidden-wait")
        salary = fields["What is your expected salary range?"]
        assert salary["action"] == "fill"
        page.eval("document.getElementById('question_15').style.display = 'none'")  # the form hides it while Hunter waits
        results = page.eval(f"MiBusquedaForm.apply([{json.dumps(salary)}], {{}}, {{windowOnly: true, vacancy: {VACANCY}}})", context, wait=True)
        assert [r["done"] for r in results] == [False]
        assert page.eval("document.getElementById('question_15').value") == ""
        assert page.eval("document.getElementById('question_15').parentElement.style.outline + document.getElementById('question_15').style.outline") == ""
    finally:
        page.close()


def test_a_second_label_that_adds_a_consent_keeps_the_box_with_the_person(chrome, running, role):
    """Intent (decided design: a rule answers only the statement the page shows): two labels name the terms box and the
    second asks for a background check, so the standing «yes» is not ticked for it."""
    page, context = run_bridge(chrome, running, role, before="""(() => { const box = document.getElementById('terms');
      box.checked = false; box.parentElement.insertAdjacentHTML('afterend', '<label for=terms>I consent to a background check</label>'); })()""")
    try:
        assert checked(page, "terms") is False
        assert not any("I agree to the Terms" in row for row in rows(page, context))
        assert any("I agree to the Terms" in row and "background check" in row for row in left_rows(page, context))
    finally:
        page.close()


def test_a_salary_the_person_changes_in_the_same_step_stops_being_called_the_rule(chrome, running, role):
    """Intent (plan: «resaltado para revisar»): in a form with no later step, choosing another option in the salary menu
    takes off the rule's outline and moves its row from «Con tu regla» to what the person has left."""
    page, context = run_bridge(chrome, running, role)
    try:
        assert "dashed" in page.eval("document.getElementById('question_15').style.outline")
        chosen = page.eval("document.getElementById('question_15').options[1].text")
        assert chosen != page.eval("document.getElementById('question_15').selectedOptions[0].text")
        page.eval("""(() => { const menu = document.getElementById('question_15'); menu.selectedIndex = 1;
          menu.dispatchEvent(new Event('change', {bubbles: true})); })()""")
        assert "dashed" not in page.eval("document.getElementById('question_15').style.outline")
        assert not any("expected salary range" in row for row in rows(page, context))
        assert any("expected salary range" in row for row in left_rows(page, context))
        assert page.eval("document.getElementById('question_15').selectedOptions[0].text") == chosen  # the person's choice stays
    finally:
        page.close()


def test_opening_the_salary_menu_without_changing_it_keeps_the_rule(chrome, running, role):
    """Intent (plan: «resaltado para revisar»): a click that only opens the menu is not a correction, so the outline and
    the «Con tu regla» row stay while the chosen option is the rule's."""
    page, context = run_bridge(chrome, running, role)
    try:
        page.eval("document.getElementById('question_15').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
        assert "dashed" in page.eval("document.getElementById('question_15').style.outline")
        assert any("expected salary range" in row for row in rows(page, context))
        assert not any("expected salary range" in row for row in left_rows(page, context))
    finally:
        page.close()


def test_a_second_label_on_a_radio_option_that_adds_a_consent_is_not_the_plain_yes(chrome, running, role):
    """Intent (decided design: a rule answers only the statement the page shows): the «Yes» option carries a second label
    that asks for a background check, so the saved answer to the data-processing question does not choose it."""
    page, context = run_bridge(chrome, running, role, before=DP_GROUP + """;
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
def test_a_consent_that_stops_qualifying_right_after_the_tick_is_not_called_the_rule(chrome, running, role, change):
    """Intent (decided design: the saved «yes» goes only to a consent the page requires, on the page it was read on): right after
    the tick the page drops the required mark (its asterisk, or only its attributes) or moves to another address, so the pass
    neither lists the box as done nor leaves the rule's outline."""
    before, after = AFTER_TICK[change]
    page, context = run_bridge(chrome, running, role, before=before)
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
        assert "dashed" not in page.eval("document.getElementById('terms').closest('label').style.outline + document.getElementById('terms').style.outline")
    finally:
        page.close()


def test_pressing_the_radio_the_rule_already_chose_again_keeps_the_rule(chrome, running, role):
    """Intent (plan: «resaltado para revisar»): a click on the selected radio changes no value, so the group keeps its outline
    and its row; choosing the other option does take them off."""
    page, context = run_bridge(chrome, running, role, before=DP_GROUP, saved={"consent_consent_required": "yes"})
    try:
        assert page.eval("document.querySelector('input[name=dp][value=y]').checked") is True
        outline = "document.querySelector('input[name=dp]').closest('fieldset').style.outline"
        assert "dashed" in page.eval(outline)
        listed = lambda: any("data processing" in row for row in rows(page, context))  # noqa: E731
        assert listed()
        page.eval("document.querySelector('input[name=dp][value=y]').click()")
        assert "dashed" in page.eval(outline) and listed()
        page.eval("document.getElementById('dpno').click()")
        assert "dashed" not in page.eval(outline) and not listed()
        assert "I accept the data processing terms*" in left_rows(page, context)
    finally:
        page.close()
