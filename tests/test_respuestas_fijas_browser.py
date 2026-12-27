"""The window's tick of a lone checkbox and its «tu regla» marks, run by the real form.js and puente_ventana.js in headless Chrome.

Intent (the approved form-window plan, part «Respuestas de una vez»): the window's bridge ticks only an unticked checkbox the
plan named, under its owner checks, presses no button and sends nothing; a box saved as «no» stays off and an already
ticked one is left to the person; a person's own untick is never undone by a later step; a field filled from a standing
answer is outlined apart and listed under «Con tu regla» in the panel. The macOS WebKit window cannot run here: a stub
of its native handler returns what the door computes, and everything after it is the shipped JavaScript.
"""
import json

import pytest

from tooling import prefill, respuestas_fijas as fijas
from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_prefill import ANA, fields

pytestmark = needs_chrome
FORM_JS = (EXTENSION / "form.js").read_text(encoding="utf-8")
BRIDGE_JS = (EXTENSION.parent / "tooling" / "puente_ventana.js").read_text(encoding="utf-8")
STANDING = {"consents": {"consent_required": "yes", "certify_truth": "yes", "marketing": "yes", "talent_pool": "no"},
            "demographic": {"gender": fijas.PREFER_NOT}, "salary": {"k": "MXN 90,000 per month"}}
OPEN_PANEL = """(() => { const real = Element.prototype.attachShadow; window.panels = [];
  Element.prototype.attachShadow = function (init) { const root = real.call(this, {...init, mode: "open"}); window.panels.push(root); return root; };
})()"""


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


def run_bridge(chrome, system, standing, system_name="greenhouse", before=""):
    """Opens the fixture, answers the bridge's native call with the door's plan and waits for the panel."""
    form = fields(system)
    plan = fijas.apply(form, prefill.plan(form, {**ANA, "answers": []}, "k", system_name), standing, "k")
    answer = {"ok": True, "fields": plan, "company": "Example Co", "title": "Program Manager", "warnings": []}
    page = chrome.open((FIXTURES / f"{system}.html").as_uri())
    context = page.isolated()
    page.eval(OPEN_PANEL, context)
    page.eval(FORM_JS, context)
    if before:
        page.eval(before)
    page.eval(f"""globalThis.webkit = {{messageHandlers: {{hunter: {{postMessage: async () => ({json.dumps(answer)})}}}}}};""", context)
    page.eval(BRIDGE_JS, context)
    page.wait("window.panels && window.panels.length", context=context)
    return page, context


def panel_rows(page, context):
    return page.eval("[...window.panels.at(-1).querySelectorAll('details li')].map((li) => li.textContent)", context)


def checked(page, name):
    return page.eval(f"document.getElementsByName({json.dumps(name)})[0].checked")


def test_the_bridge_ticks_exactly_the_boxes_the_rules_name_and_presses_and_sends_nothing(chrome):
    page, context = run_bridge(chrome, "greenhouse-reglas", STANDING)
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
    finally:
        page.close()


def test_the_panel_lists_each_field_of_the_rule_and_the_outline_is_dashed_only_for_them(chrome):
    page, context = run_bridge(chrome, "greenhouse-reglas", STANDING)
    try:
        rows = panel_rows(page, context)
        assert "I agree to the Terms of Use and the Privacy Policy*" in rows and "Send me the marketing newsletter" in rows
        assert "First Name*" not in rows and "I consent to a background check" not in rows
        assert "dashed" in page.eval("document.getElementById('terms').style.outline")
        assert "dashed" not in page.eval("document.getElementById('first_name').style.outline")
    finally:
        page.close()


def test_a_box_saved_as_no_that_the_page_already_ticked_is_left_to_the_person(chrome):
    page, context = run_bridge(chrome, "greenhouse-reglas", {"consents": {"marketing": "no"}},
                               before="document.getElementById('newsletter').checked = true")
    try:
        assert checked(page, "newsletter") is True  # never unticked by Hunter
        left = page.eval("window.panels.at(-1).textContent", context)
        assert "Send me the marketing newsletter" in left and "hazlo tú" in left
    finally:
        page.close()


def test_a_box_the_person_unticks_is_not_ticked_again_by_a_later_step(chrome):
    page, context = run_bridge(chrome, "greenhouse-reglas", STANDING)
    try:
        page.eval("document.getElementById('terms').checked = false")
        form = fields("greenhouse-reglas")
        again = fijas.apply(form, prefill.plan(form, {**ANA, "answers": []}, "k", "greenhouse"), STANDING, "k")
        page.eval("MiBusquedaForm.describe().length", context)
        page.eval(f"MiBusquedaForm.apply({json.dumps(again)}, {{}}, {{onlyEmpty: true, windowOnly: true}})", context, wait=True)
        assert checked(page, "terms") is False
    finally:
        page.close()


def test_the_extension_world_never_ticks_a_box_even_when_told_to(chrome):
    page, context = run_bridge(chrome, "greenhouse-reglas", {})
    try:
        page.eval("MiBusquedaForm.describe().length", context)
        terms = next(f["id"] for f in fields("greenhouse-reglas") if f["name"] == "terms")
        tick = {"id": terms, "label": "x", "action": "tick", "origin": "regla", "category": "consent_required"}
        result = page.eval(f"MiBusquedaForm.apply([{json.dumps(tick)}], {{}})", context, wait=True)[0]
        assert result["done"] is False and checked(page, "terms") is False and page.eval("window.clickLog") == []
    finally:
        page.close()


def test_the_lever_demographics_fill_from_the_saved_choice_through_the_same_bridge(chrome):
    page, context = run_bridge(chrome, "lever", {"demographic": {"gender": fijas.PREFER_NOT, "race": fijas.PREFER_NOT}},
                               system_name="lever")
    try:
        rows = panel_rows(page, context)
        assert "What is your gender identity?" in rows and "Race" in rows
        assert page.eval("window.submitted") == 0
    finally:
        page.close()
