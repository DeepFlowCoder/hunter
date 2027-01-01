"""The CV the window attached identifies the application only while its field still asks the question it was attached for.

Intent: a page that reuses the file field for another question (here once the CV is in) must not leave Hunter certifying
that field as the application's CV, so «Comprobar ahora» asks for help instead of reading the form.
"""
import json

import pytest

from tests.chrome_pipe import FIXTURES, Chrome, needs_chrome
from tests.support_form_scripts import WINDOW_JS

pytestmark = needs_chrome
CV = {"resume": {"name": "CV.pdf", "data": "JVBERi0xLjQK"}}
TRACK = {"windowOnly": True, "track": True, "vacancy": {"destinations": ["file:///jobs/1234567/applications"]}}


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    browser = Chrome(tmp_path_factory.mktemp("chrome-profile"))
    yield browser
    browser.close()


@pytest.mark.parametrize("renamed, state", [(False, "missing"), (True, "help")])
def test_the_cv_field_is_the_applications_only_while_it_keeps_asking_its_question(chrome, renamed, state):
    page = chrome.open((FIXTURES / "comprobar-base.html").as_uri() + "?job=1234567")
    context = page.isolated()
    try:
        page.eval(WINDOW_JS, context)
        if renamed:
            page.eval("document.querySelector('input[name=name]').addEventListener('input', () => document.querySelector('input[type=file]').setAttribute('aria-label', 'Portfolio upload'))")  # while a later field is written
        got = page.eval(f"""(async () => {{
          const all = MiBusquedaForm.describe({{windowOnly: true}});
          const [asks, name] = [all.find((e) => e.kind === 'file'), all.find((e) => e.name === 'name')];
          await MiBusquedaForm.apply([{{id: asks.id, action: 'file', which: 'resume'}}, {{id: name.id, action: 'fill', value: 'Ana'}}], {json.dumps(CV)}, {json.dumps(TRACK)});
          await new Promise((done) => setTimeout(done, 1700));
          return MiBusquedaForm.inspect();
        }})()""", context, wait=True)
        assert got["state"] == state  # an unchanged field identifies the form (its empty answers are still missing); a renamed one identifies nothing
        if renamed:
            assert got["reason"] == "forms"
    finally:
        page.close()
