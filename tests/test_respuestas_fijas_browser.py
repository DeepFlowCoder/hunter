"""The window's tick of a lone checkbox and its «tu regla» marks, run by the real form.js in headless Chrome.

Intent (the approved form-window plan, part «Respuestas de una vez»): `tick` goes through press() under its owner checks, ticks only an unticked
checkbox the plan named, presses no button and sends nothing; a field filled from a standing answer is outlined apart and
listed under «Con tu regla» in the panel.
"""
import json

import pytest

from tooling import prefill, respuestas_fijas as fijas
from tests.chrome_pipe import EXTENSION, FIXTURES, Chrome, needs_chrome
from tests.support_prefill import ANA, fields

pytestmark = needs_chrome
FORM_JS = (EXTENSION / "form.js").read_text(encoding="utf-8")
STANDING = {"consents": {"consent_required": "yes", "certify_truth": "yes", "marketing": "yes"},
            "salary": {"k": "MXN 90,000"}}


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


@pytest.fixture
def page(chrome):
    opened = chrome.open((FIXTURES / "greenhouse-reglas.html").as_uri())
    context = opened.isolated()
    opened.eval(FORM_JS, context)
    opened.eval("MiBusquedaForm.describe().length", context)
    yield opened, context
    opened.close()


def decisions():
    form = fields("greenhouse-reglas")
    return fijas.apply(form, prefill.plan(form, {**ANA, "answers": []}, "k", "greenhouse"), STANDING, "k")


def checked(opened, name):
    return opened.eval(f"document.getElementsByName({json.dumps(name)})[0].checked")


def test_ticks_exactly_the_boxes_the_rules_name_and_presses_and_sends_nothing(page):
    opened, context = page
    results = opened.eval(f"MiBusquedaForm.apply({json.dumps(decisions())}, {{}})", context, wait=True)
    assert all(r["done"] for r in results if r["action"] != "leave"), [r for r in results if not r["done"]]
    ticked = {"terms", "truth", "newsletter"}
    for name in ("terms", "truth", "talent", "newsletter", "arbitration", "bundled", "background", "noncompete", "mystery", "aiassist"):
        assert checked(opened, name) is (name in ticked), name
    assert opened.eval("document.getElementById('question_10').value") == "1"  # «Yes» in the page's own select
    assert opened.eval("document.getElementById('question_12').value") == "MXN 90,000"
    assert opened.eval("document.getElementById('question_13').value") == ""
    assert opened.eval("window.submitted") == 0 and opened.eval("window.clicked") == 0


def test_a_box_already_ticked_stays_ticked_and_a_tick_on_anything_else_does_nothing(page):
    opened, context = page
    opened.eval("document.getElementById('terms').checked = true")
    tick = {"id": "f7", "label": "x", "action": "tick", "origin": "regla", "category": "consent_required"}
    assert opened.eval(f"MiBusquedaForm.apply([{json.dumps(tick)}], {{}})", context, wait=True)[0]["done"] is True
    assert checked(opened, "terms") is True  # never toggled off
    not_a_box = {**tick, "id": "f0"}  # the first-name text input
    assert opened.eval(f"MiBusquedaForm.apply([{json.dumps(not_a_box)}], {{}})", context, wait=True)[0]["done"] is False
    assert opened.eval("window.clickLog") == []  # neither call clicked anything


def test_the_rules_fields_are_outlined_apart_from_the_ordinary_fills(page):
    opened, context = page
    results = opened.eval(f"MiBusquedaForm.apply({json.dumps(decisions())}, {{}})", context, wait=True)
    for r in results:
        opened.eval(f"MiBusquedaForm.mark({json.dumps(r['id'])}, {json.dumps(r['action'] != 'leave' and r['done'])}, "
                    f"{json.dumps(r.get('origin'))})", context)
    own = opened.eval("document.getElementById('terms').style.outline")
    plain = opened.eval("document.getElementById('first_name').style.outline")
    assert "dashed" in own and "dashed" not in plain
    filled = [r for r in results if r["action"] != "leave" and r["done"]]
    opened.eval(f"MiBusquedaForm.panel({{company: 'X', title: 'Y', filled: {json.dumps(filled)}, left: [], warnings: []}})", context)
    assert opened.eval("Boolean(document.getElementById('mi-busqueda-panel'))")
