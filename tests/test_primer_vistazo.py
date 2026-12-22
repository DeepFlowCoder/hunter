"""Intent (the UX audit's approved part `primer-vistazo`): Conversación, the role page and En marcha open with what
comes next. Conversación leads with the headline, then the decision cards, then the value-profile offer row while its
condition holds, and folds the past; its composer is one sticky row whose shortcuts and note show only on focus and
never covers a card's buttons. A role chosen for Postular opens with its three steps, each named once, done marked,
anchored to #postular and with an honest filled button; its verdict shrinks to one line behind «Ver por qué la
elegiste», while an undecided role keeps its verdict header first. En marcha writes lateness as a chip with sign and
words, deadlines relative to today, single stage names and an offer's chip, and folds the roles still being prepared
into one row. Synthetic search of tests/test_app.py, today Wednesday 25 Nov 2026."""
import json
import re
import urllib.parse

import pytest

from tests.chrome_pipe import Chrome, needs_chrome, settle_page
from tests.test_app import _key, running  # noqa: F401 (fixture)
from tests.test_discover import TODAY, env  # noqa: F401 (fixture)
from tooling import conversacion_ui, proceso_ui, role_fit, workflow

def _main(page):
    return page.split("<main")[1].split("</main>")[0]


def test_home_leads_with_the_headline_the_cards_the_offer_row_and_a_closed_past_fold(running):
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", "2026-11-17")
    main = _main(running.browser.get("/")[2])
    chat = main.split('<section class=chat aria-label=Conversación>')[1].split("</section>")[0]
    opening = chat.index("<p class=voice>")
    card = chat.index('class="box dcard"')
    offer = chat.index('<div class="box offer-row" data-offer=valor>')
    past = chat.index('<details class=past><summary>Lo último que hiciste</summary>')
    composer = chat.index("<div class=composer>")
    assert opening < card < offer < past < composer
    # the past is one closed fold holding the person's own lines, never bubbles above the cards
    assert chat.index('<div class="say me">') > past
    assert "<details class=past open" not in chat
    assert ('<div class="box offer-row" data-offer=valor><p><a href=/perfil/encuesta>'
            '<b>Crea tu perfil de valor con IA</b></a>') in chat
    # the offer row is not a second filled button
    assert "btn p" not in chat[offer:past]


def test_the_value_profile_offer_stays_one_row_after_the_cards_while_its_condition_holds(monkeypatch):
    views = conversacion_ui.Views(None, None, None)

    class H:
        def __init__(self, profiles):
            self.profiles = profiles

        def _profiles(self):
            return self.profiles

    monkeypatch.setattr(role_fit, "enabled", lambda: True)
    without_lists = H([("test", {"fit": {}})])
    shown = views._offer(without_lists, False)
    assert shown.startswith('<div class="box offer-row" data-offer=valor>')
    assert "<a href=/perfil/encuesta><b>Crea tu perfil de valor con IA</b></a>" in shown
    assert views._offer(without_lists, True) == ""  # a first start offers the profile in its own «Empecemos» card
    with_lists = H([("test", {"fit": {"do": ["Program Manager"], "strengths": ["SQL"]}})])
    assert views._offer(with_lists, False) == ""  # condition met: the row goes


@needs_chrome
@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_the_composer_is_one_row_at_rest_shows_its_shortcuts_on_focus_and_clears_the_cards_buttons(
        running, tmp_path, width, height):
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1,
                                                           "mobile": width < 500}, page.session)
        url = f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"
        chrome.send("Page.navigate", {"url": url}, page.session)
        page.wait("document.readyState === 'complete' && document.querySelector('.dcard button')")
        page.eval("document.fonts.ready.then(() => null)", wait=True)
        settle_page(page)
        rest = page.eval("""(() => {
            const c = document.querySelector('.composer'), send = [...c.querySelectorAll('button')]
                .find(b => b.textContent.trim() === 'Enviar');
            return {sug: c.querySelector('.sug').checkVisibility(), hint: c.querySelector('.hint').checkVisibility(),
                    field: c.querySelector('#escribe').checkVisibility(), send: !!send && send.checkVisibility()};
        })()""")
        assert rest == {"sug": False, "hint": False, "field": True, "send": True}
        focused = page.eval("""(() => {
            document.querySelector('#escribe').focus();
            const c = document.querySelector('.composer');
            return {sug: c.querySelector('.sug').checkVisibility(), hint: c.querySelector('.hint').checkVisibility()};
        })()""")
        assert focused == {"sug": True, "hint": True}
        page.eval("document.activeElement.blur()")
        settle_page(page)
        covered = page.eval("""(() => {
            const c = document.querySelector('.composer'), out = [];
            const tabs = document.querySelector('.mobile-tabs');
            if (tabs && tabs.checkVisibility()) {
                const a = c.getBoundingClientRect(), b = tabs.getBoundingClientRect();
                if (a.bottom > b.top + .5 && a.top < b.bottom) out.push('composer over the bottom bar');
            }
            for (const b of document.querySelectorAll('.dcard .btn, .dcard button')) {
                if (!b.checkVisibility()) continue;
                b.scrollIntoView({block: 'center'});
                const r = b.getBoundingClientRect(), cr = c.getBoundingClientRect();
                const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
                if (!(hit === b || b.contains(hit))) out.push('button covered: ' + b.textContent.trim());
                if (r.bottom > cr.top + .5 && r.top < cr.bottom) out.push('button under composer: ' + b.textContent.trim());
            }
            return out;
        })()""")
        assert covered == []
    finally:
        chrome.close()


def test_a_role_chosen_for_postular_opens_with_its_three_steps_and_a_folded_verdict(running):
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", TODAY)
    main = _main(running.browser.get("/vacante?k=" + urllib.parse.quote(key, safe=""))[2])
    steps = main.index('<section class=box id=postular>')
    assert main.index("<h1>Senior Program Manager, Operations</h1>") < steps
    line = main.index('<p class=verdict-line>')
    fold = main.index('<details class=box><summary>Ver por qué la elegiste</summary><div class=verdict>')
    assert steps < line < fold
    # the three steps come before the verdict, and the ruler and criteria wait behind the fold
    before_fold = main[:fold]
    assert "class=ruler" not in before_fold and "criteria" not in before_fold
    assert "Ver por qué la elegiste" in main and "class=ruler" in main[fold:]


def test_each_step_is_named_once_done_is_marked_links_land_on_the_step_and_the_button_says_what_is_missing(running):
    key = _key(running, "Senior Program Manager, Operations")
    b = running.browser
    workflow.decide(key, "To Apply", TODAY)
    url = "/vacante?k=" + urllib.parse.quote(key, safe="")
    main = _main(b.get(url)[2])
    section = main[main.index('<section class=box id=postular>'):main.index("</section>", main.index('<section class=box id=postular>'))]
    tabs = re.findall(r'<li><a href="([^"]+)"( class=is-done)?( aria-current=step)?>([^<]+)', section)
    headings = re.findall(r"<h3>([^<]+)</h3>", section)
    assert [label for *_, label in tabs] == ["Revisa tu CV", "Abre y llena", "Confírmala"]
    assert headings == ["Revisa tu CV"]  # the current step's heading carries the same name as its tab
    assert all(href.endswith("#postular") for href, *_ in tabs)
    assert [bool(cur) for _, _, cur, _ in tabs] == [True, False, False]
    for n, name in (("2", "Abre y llena"), ("3", "Confírmala")):
        page_n = _main(b.get(url + "&paso=" + n)[2])
        sec_n = page_n[page_n.index('<section class=box id=postular>'):page_n.index("</section>", page_n.index('<section class=box id=postular>'))]
        assert re.findall(r"<h3>([^<]+)</h3>", sec_n) == [name]
        cur = re.findall(r'<li><a href="([^"]+)"( class=is-done)?( aria-current=step)?>([^<]+)', sec_n)
        assert [(bool(c), label) for _, _, c, label in cur if c] == [(True, name)]
    # without a packet the filled button is the one that prepares it
    assert "<button class=p>Preparar carpeta y CV</button>" in section
    assert "Listo, abrir la vacante" not in section
    assert "class=is-done" not in section  # no step is done while no packet exists
    page = b.get(url + "&paso=3")[2]
    main3 = _main(page)
    section3 = main3[main3.index('<section class=box id=postular>'):main3.index("</section>", main3.index('<section class=box id=postular>'))]
    assert [bool(cur) for _, _, cur, _ in re.findall(r'<li><a href="([^"]+)"( class=is-done)?( aria-current=step)?>([^<]+)', section3)] == [False, False, True]
    assert "<button class=p name=etapa value=Applied>Sí, hoy</button>" in section3


def _ready_role(running):
    """A role chosen for Postular whose packet is ready, so its first step is done."""
    from pathlib import Path
    from tooling import applications
    variants = Path(applications.VARIANTS_DIR)
    variants.mkdir()
    (variants / "Program-Regulated.pdf").write_bytes(b"%PDF-synthetic-only")
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar"})
    return key


def test_a_ready_packet_marks_step_one_done_and_moves_the_filled_button_forward(running):
    url = "/vacante?k=" + urllib.parse.quote(_ready_role(running), safe="")
    main = _main(running.browser.get(url)[2])
    section = main[main.index('<section class=box id=postular>'):main.index("</section>", main.index('<section class=box id=postular>'))]
    tabs = re.findall(r'<li><a href="([^"]+)"( class=is-done)?( aria-current=step)?>([^<]+)', section)
    assert [(bool(done), bool(cur)) for _, done, cur, _ in tabs] == [(True, True), (False, False), (False, False)]
    assert " (hecho)" in section
    assert '<a class="btn p" href="/vacante?k=' in section and "&amp;paso=2#postular\">Listo, abrir la vacante</a>" in section
    assert "Preparar carpeta y CV" not in section and "Volver a preparar" in section


@needs_chrome
@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_a_done_step_shows_a_check_and_its_tab_lines_up_with_the_others(running, tmp_path, width, height):
    key = _ready_role(running)
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        chrome.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1,
                                                           "mobile": width < 500}, page.session)
        origin = f"http://127.0.0.1:{running.app.port}"
        chrome.send("Page.navigate", {"url": f"{origin}/entrar?t={running.app.mint_entry()}"}, page.session)
        page.wait("document.readyState === 'complete' && location.pathname === '/'")
        for step, marks in (("1", ['"✓"', "counter(paso)", "counter(paso)"]), ("3", ['"✓"', '"✓"', "counter(paso)"])):
            url = f"{origin}/vacante?k={urllib.parse.quote(key, safe='')}&paso={step}"
            chrome.send("Page.navigate", {"url": url}, page.session)
            page.wait(f"location.href === {json.dumps(url)} && document.readyState === 'complete'")
            page.eval("document.fonts.ready.then(() => null)", wait=True)
            settle_page(page)
            tabs = page.eval("""[...document.querySelectorAll('#postular .apply-steps a')].map(a => {
                const r = a.getBoundingClientRect(), li = a.parentElement.getBoundingClientRect();
                return {mark: getComputedStyle(a, '::before').content, top: r.top, height: r.height,
                        left: r.left - li.left, right: li.right - r.right};
            })""")
            assert [t["mark"] for t in tabs] == marks, step
            for t in tabs:
                assert abs(t["top"] - tabs[0]["top"]) < .5 and abs(t["height"] - tabs[0]["height"]) < .5, (step, tabs)
                assert abs(t["left"]) < .5 and abs(t["right"]) < .5, (step, tabs)  # each tab fills its column
    finally:
        chrome.close()


def test_an_undecided_roles_page_keeps_its_verdict_header_first(running):
    key = _key(running, "Operations Manager")
    main = _main(running.browser.get("/vacante?k=" + urllib.parse.quote(key, safe=""))[2])
    assert main.index("<div class=verdict>") < main.index("<h2>Siguiente paso</h2>")
    assert "Ver por qué la elegiste" not in main


def test_preparing_roles_fold_into_one_row_and_the_extra_rows_show_themselves():
    def item(n):
        return {"row": {"key": f"k{n}", "title": f"Role {n}", "company": "Co"}, "clock": {"state": "waiting"},
                "stage": "postulada", "group": "toca", "why": "Plazo vencido hace 2 días · sin respuesta", "label": "Dar seguimiento",
                "href": f"/mensaje?k=k{n}"}
    views = proceso_ui.Views(None)
    listed = [item(n) for n in range(9)]
    closed = views._group("toca", "Te toca", listed, set(), "", True)
    assert closed.count("<div class=paso><div class=paso-role>") == 8
    assert '<a href="/proceso?ver=toca">Ver 1 más</a>' in closed and "Ver 2 más" not in closed
    assert "Ver " not in views._group("toca", "Te toca", listed[:8], set(), "", True)
    # preparing roles fold into one row with one way forward, never one button each
    prep = [{"row": {"key": f"p{n}", "title": f"Prep {n}", "company": "Co"}, "clock": {"since": "2026-11-20" if n == 0 else "2026-11-23"},
             "stage": "preparando", "group": "toca", "why": "Falta preparar tu CV y tu nota", "label": "Continuar postulación",
             "href": f"/preparar?k=p{n}"} for n in range(7)]
    folded = views._preparing_row(prep, "2026-11-25")
    assert "7 postulaciones por preparar" in folded and "la más antigua desde el 20 nov" in folded
    assert '<a class="btn p" href=/por-enviar>Preparar en orden</a>' in folded
    assert "Continuar postulación" not in folded
    assert "1 postulación por preparar" in views._preparing_row(prep[:1], "2026-11-25")


def test_proceso_folds_its_preparing_roles_and_drops_the_head_button(running):
    keys = [_key(running, t) for t in ("Senior Program Manager, Operations", "Operations Manager")]
    for key in keys:
        workflow.decide(key, "To Apply", "2026-11-20")
    page = _main(running.browser.get("/proceso")[2])
    assert '<h1>Proceso</h1><p class=sub>Lo que está en marcha. Primero lo que te toca.</p>' in page
    assert "Por enviar" not in page.split("<h2>Te toca</h2>")[0]
    assert page.count("data-preparando") == 1 and page.count("href=/por-enviar") == 1
    assert "2 postulaciones por preparar" in page and "la más antigua desde el 20 nov" in page
    assert '<a class="btn p" href=/por-enviar>Preparar en orden</a>' in page
    assert "Falta preparar tu CV y tu nota" not in page


def test_deadlines_read_relative_to_today_and_lateness_is_a_chip_with_words_not_colour():
    assert proceso_ui._deadline_words("2026-12-02", "2026-12-01") == "vence mañana"
    assert proceso_ui._deadline_words("2026-12-04", "2026-12-01") == "vence en 3 días"
    assert proceso_ui._deadline_words("2026-12-01", "2026-12-01") == "vence hoy"
    assert proceso_ui._deadline_words("2026-11-20", "2026-12-01") == "venció hace 11 días"
    late = {"row": {"key": "k", "title": "T", "company": "C"}, "clock": {"state": "stuck", "due": "2026-11-16"},
            "stage": "postulada", "group": "toca", "why": "Plazo vencido hace 9 días · sin respuesta",
            "why_html": '<span class="chip is-warn" title="16 nov 2026">Plazo vencido hace 9 días</span> · sin respuesta',
            "label": "Dar seguimiento", "href": "/mensaje?k=k"}
    row = proceso_ui.Views._row(late, True)
    assert '<b class=stage>Postulada</b> · <span class="chip is-warn" title="16 nov 2026">Plazo vencido hace 9 días</span> · sin respuesta' in row
    offer = {**late, "stage": "oferta", "group": "espera", "why": "Desde el 20 nov · vence en 3 días",
             "why_html": 'Desde el 20 nov · <span title="28 nov 2026">vence en 3 días</span>', "label": "", "href": ""}
    offer_row = proceso_ui.Views._row(offer, False)
    assert '<span class="chip is-ok">Oferta</span>' in offer_row and "Postulada" not in offer_row
    assert '<span class=chev aria-hidden=true>›</span>' in offer_row
