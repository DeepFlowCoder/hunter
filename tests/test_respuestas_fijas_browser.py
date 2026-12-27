"""The window's bridge ticks, fills and marks the standing answers, run by the shipped form.js and puente_ventana.js in
headless Chrome against the real door.

Intent (the approved form-window plan, part «Respuestas de una vez»): the window ticks only an unticked checkbox the plan
named, under its owner checks, presses no button and sends nothing; a box saved as «no» stays off and a ticked one is left
to the person; a person's own untick is never undone by a later step, even when the page replaces the node; nothing is
written into a question that changed while the door answered; a field filled from a standing answer is outlined apart and
listed under «Con tu regla» in the panel. The macOS WebKit window cannot run here: a stub of its native handler returns
what the real door (`/llenar/ventana/llenar`) answers for the page's live descriptors; everything after it is shipped code.
"""
import json

import pytest

from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_formulario_ui import credential, win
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
    """Saves the rules, opens the fixture, asks the real door for the page's live descriptors and lets the bridge apply
    its answer; `at_answer` runs inside the native call, as a page changing under the person would."""
    b = running.browser
    scope = {"salary_scope": role} if (saved or ALL).get("salary") else {}
    assert b.post(BASE, {"csrf": b.csrf(), **(saved or ALL), **scope})[0] == 303
    page = chrome.open((FIXTURES / f"{fixture}.html").as_uri())
    context = page.isolated()
    page.eval(OPEN_PANEL, context)
    page.eval(FORM_JS, context)
    if before:
        page.eval(before)
    raw = page.eval("MiBusquedaForm.describe()", context)
    assert win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))[0] == 200
    status, answer = win(running.app, "/llenar/ventana/llenar",
                         {"key": role, "load": f"l{next(LOADS)}", "url": url, "main": True, "fields": raw},
                         cred=credential(running))
    assert status == 200
    page.eval(f"""globalThis.webkit = {{messageHandlers: {{hunter: {{postMessage: async () => {{ {at_answer}
      return {json.dumps({"ok": True, **answer})}; }}}}}}}};""", context)
    page.eval(BRIDGE_JS, context)
    page.wait("window.panels && window.panels.length", context=context)
    return page, context


def rows(page, context):
    return page.eval("[...window.panels.at(-1).querySelectorAll('details li')].map((li) => li.textContent)", context)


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
        left = page.eval("window.panels.at(-1).textContent", context)
        assert "Send me the marketing newsletter" in left and "hazlo tú" in left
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
        again = json.dumps(answer["fields"]) if status == 200 else "[]"
        page.eval(f"MiBusquedaForm.apply({again}, {{}}, {{onlyEmpty: true, windowOnly: true}})", context, wait=True)
        assert checked(page, "terms") is False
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
      document.querySelector('label[for=question_10]').textContent = 'Do you accept the arbitration clause?';
      document.getElementById('terms').closest('label').lastChild.textContent = ' I agree to the arbitration clause';""")
    try:
        assert page.eval("document.getElementById('question_10').value") == ""  # the question changed: no rule writes there
        assert checked(page, "terms") is False
        assert page.eval("document.getElementById('question_15').value") == "2"  # an unchanged question still fills
    finally:
        page.close()


def test_the_extension_world_never_ticks_a_box_even_when_told_to(chrome, running, role):
    page, context = run_bridge(chrome, running, role, saved={"consent_marketing": "no"})
    try:
        page.eval("MiBusquedaForm.describe().length", context)
        terms = page.eval("MiBusquedaForm.describe().find((f) => f.name === 'terms').id", context)
        tick = {"id": terms, "label": "x", "action": "tick", "origin": "regla", "category": "consent_required"}
        result = page.eval(f"MiBusquedaForm.apply([{json.dumps(tick)}], {{}})", context, wait=True)[0]
        assert result["done"] is False and checked(page, "terms") is False
    finally:
        page.close()


def test_a_box_in_a_disabled_fieldset_is_neither_ticked_nor_counted_as_done(chrome, running, role):
    page, context = run_bridge(chrome, running, role, saved={"consent_certify_truth": "yes", "consent_marketing": "no"},
                               before="""document.body.insertAdjacentHTML('beforeend', '<fieldset id=fs disabled></fieldset>');
      for (const id of ['truth', 'newsletter']) document.getElementById('fs').append(document.getElementById(id).closest('label'));""")
    try:
        assert checked(page, "truth") is False  # a click on it would do nothing; it is reported as the person's to tick
        left = page.eval("window.panels.at(-1).textContent", context)
        assert "I certify that the information in this application is true and complete" in left
        assert "Send me the marketing newsletter" in left  # a «no» is not «kept off» on a control Hunter cannot trust
    finally:
        page.close()


def test_the_lever_demographics_fill_from_the_saved_choice_through_the_same_bridge(chrome, running, role):
    page, context = run_bridge(chrome, running, role, fixture="lever", saved={"demo_gender": "prefer_not", "demo_race": "prefer_not"})
    try:
        listed = rows(page, context)
        assert "What is your gender identity?" in listed and "Race" in listed
        assert page.eval("window.submitted") == 0
    finally:
        page.close()
