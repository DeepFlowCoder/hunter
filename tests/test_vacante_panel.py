"""Intent (the approved part `vacante-un-pliegue` of the third UX wave): a role's page folds the loose score line and the
boxed folds into one panel with thin lines between them. The first fold's summary says the verdict; open, it holds the
verdict header, the keyword rules and «Leer con el modelo». On the Oferta stage the next step names the reply-by date
with a filled «Abrir la oferta»; «Preparar entrevista con tus historias» shows only while an interview is ahead.
Synthetic search of tests/test_app.py, today Wednesday 25 Nov 2026."""
import json
import re
import urllib.parse

import pytest

from tests.chrome_pipe import Chrome, needs_chrome, settle_page
from tests.support_app import _key
from tests.support_discover import TODAY
from tooling import mail_replies, workflow

ROLE = "Senior Program Manager, Operations"


def _page(running, key, **query):
    url = "/vacante?k=" + urllib.parse.quote(key, safe="") + "".join(f"&{k}={v}" for k, v in query.items())
    return running.browser.get(url)[2].split("<main")[1].split("</main>")[0]


def _move(key, *stages):
    """The person's own stage changes, one after the other, from the status the role starts in."""
    workflow.decide(key, "To Apply", TODAY)
    for before, after in zip(("To Apply",) + stages, stages):
        workflow.transition(key, after, before, TODAY)


def _panel(main):
    return main[main.index("<div class=vpanel>"):]


def test_a_chosen_role_folds_its_verdict_and_the_rest_into_one_panel_in_order(running):
    key = _key(running, ROLE)
    workflow.decide(key, "To Apply", TODAY)
    main = _page(running, key)
    assert main.count("<div class=vpanel>") == 1
    assert "<p class=verdict-line>" not in main and "<details class=box" not in main
    panel = _panel(main)
    titles = re.findall(r"<details(?: open)?><summary>(.*?)</summary>", panel)
    assert "Por qué la elegiste" in titles[0]
    assert [t for t in titles[1:] if not t.startswith("Reglas")] == ["Descripción del puesto", "Referencias y seguimiento", "Documentos e historial"]
    summary = re.sub(r"<[^>]+>", " ", titles[0])
    assert re.fullmatch(r"\s*\d+\s+(Postular|Considerar|No pasa)\s+·\s+Por qué la elegiste\s+(·\s+Ojo: .+?\s+)?·\s+por reglas\s*", summary), summary
    first = panel[:panel.index("Descripción del puesto")]
    assert "class=ruler" in first and "Reglas por palabras clave" in first


def test_the_panel_folds_start_closed_and_a_role_to_decide_keeps_its_reasons_above_the_gate(running):
    chosen = _key(running, ROLE)
    workflow.decide(chosen, "To Apply", TODAY)
    assert "<details open>" not in _page(running, chosen)
    undecided = _page(running, _key(running, "Operations Manager"))
    assert "<details open>" not in undecided
    assert undecided.index("<div class=verdict>") < undecided.index("Por qué no encaja del todo") < undecided.index("<h2>Siguiente paso</h2>") < undecided.index("<div class=vpanel>")


def test_an_offer_names_when_to_reply_and_opens_it_with_the_one_filled_button(running):
    key = _key(running, ROLE)
    _move(key, "Applied", "Phone Screen", "Technical", "Onsite", "Offer")
    mail_replies.set_offer_deadline(key, "Example Co", "2026-12-03", TODAY)
    main = _page(running, key)
    step = main[main.index("<h2>Siguiente paso</h2>"):main.index("<div class=vpanel>")]
    assert "Responde antes del 3 dic 2026, en 8 días" in step
    assert f'<a class="btn p" href="/oferta?k={urllib.parse.quote(key, safe="")}">Abrir la oferta</a>' in step
    assert "Oferta: guardarla y negociar" not in main
    assert len(re.findall(r'class="?btn p|<button class=p', main)) == 1


def test_an_offer_with_no_reply_date_says_so_instead_of_inventing_one(running):
    key = _key(running, ROLE)
    _move(key, "Applied", "Phone Screen", "Technical", "Onsite", "Offer")
    assert "Sin fecha para responder todavía" in _page(running, key)


def test_preparing_an_interview_is_offered_only_while_one_is_ahead(running):
    key = _key(running, ROLE)
    _move(key, "Applied")
    assert "Preparar entrevista con tus historias" not in _page(running, key)
    mail_replies.save_events([{"id": "inv1", "key": key, "company": "Example Co", "kind": "invite", "at": TODAY,
                               "on": "interview", "date": "2026-12-02", "time": ""}])
    assert "Preparar entrevista con tus historias" in _page(running, key)


@needs_chrome
@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_every_fold_title_starts_at_one_x_and_a_wrapped_summary_line_starts_under_the_score(running, tmp_path, width, height):
    key = _key(running, ROLE)
    workflow.decide(key, "To Apply", TODAY)
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1,
                                                           "mobile": width < 500}, page.session)
        origin = f"http://127.0.0.1:{running.app.port}"
        chrome.send("Page.navigate", {"url": f"{origin}/entrar?t={running.app.mint_entry()}"}, page.session)
        page.wait("document.readyState === 'complete' && location.pathname === '/'")
        url = f"{origin}/vacante?k={urllib.parse.quote(key, safe='')}"
        chrome.send("Page.navigate", {"url": url}, page.session)
        page.wait(f"location.href === {json.dumps(url)} && document.readyState === 'complete'")
        page.eval("document.fonts.ready.then(() => null)", wait=True)
        page.eval("document.querySelector('.vpanel > details').open = true")
        settle_page(page)
        seen = page.eval("""(() => {
            const start = el => { const r = document.createRange(); r.selectNodeContents(el); return r.getClientRects()[0].left; };
            const titles = [...document.querySelectorAll('.vpanel > details > summary, .vpanel .vsub > summary')];
            const items = [...document.querySelector('.vpanel .vsum').children].map(c => c.getBoundingClientRect());
            return {titles: titles.map(s => [s.textContent.trim().slice(0, 30), start(s)]),
                    first: items[0].left, later: items.filter((r, i) => i && r.left < items[i - 1].left).map(r => r.left)};
        })()""")
        lefts = [x for _, x in seen["titles"]]
        assert any(t.startswith("Reglas") for t, _ in seen["titles"]) and max(lefts) - min(lefts) < .5, seen["titles"]
        if width < 500:
            assert seen["later"], seen  # the phone's first summary wraps, so a second line is measured
        assert all(abs(x - seen["first"]) < .5 for x in seen["later"]), seen
    finally:
        chrome.close()
