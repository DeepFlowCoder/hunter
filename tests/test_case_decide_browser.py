"""Todas' case and the role page decide in place through the deck's gate and notice, in a real browser.

Intent source: the goal of the part mazo-y-decidir (dec06 and dec12): the case in Todas and the Vacante page decide in
place through the same gate as the deck, with «Deshacer» for 8 s and the reason asked after; Postular stays on the
page with «Abrir ahora»; a failure after a decision shows plain words and reaches the private log, never a path on
screen. Runs the real app and a headless Chrome over the synthetic search; skips without Chrome.
"""
import json
import time
import urllib.parse


from tests.chrome_pipe import needs_chrome, settle_page
from tests.support_app import _confirm_referral, _db, _key
from tooling import app_core, applications
from tests.support_case_decide_browser import CASE, POSTS, open_case, status, wait_for

pytestmark = needs_chrome
APPLY_ROLE, CONSIDER_ROLE = "Senior Program Manager, Operations", "Operations Manager"


def open_vacancy(running, page, key):
    page.navigate(f"http://127.0.0.1:{running.app.port}/vacante?k={urllib.parse.quote(key, safe='')}")
    page.wait("document.querySelector('[data-disp] form') && document.readyState === 'complete'")
    settle_page(page)
    page.eval(POSTS)


def find_row(key):
    """The page expression for the row link of a role in Todas."""
    return ("[...document.querySelectorAll('a[data-row]')].find(x => "
            "new URL(x.href).searchParams.get('caso') === " + json.dumps(key) + ")")


def row_state(key):
    """The row link of a role in Todas: hidden or leaving, from the page."""
    return "(a => a ? [Boolean(a.hidden), a.hasAttribute('data-leaving')] : null)(" + find_row(key) + ")"


def at_once(page, steps):
    """Runs each step's page expression in order in one script run and returns their values by name.

    A page's timers run only between script runs, so a press and the reads of what it left see one moment. Read one
    round trip at a time instead, they race the row's 160 ms exit and a short decision wait: on a loaded hosted Mac
    runner a few round trips to Chrome outlast both."""
    return page.eval("({" + ", ".join(f"{json.dumps(name)}: {expression}" for name, expression in steps.items()) + "})")


def undo_once_the_row_is_gone(key):
    """Arms the case to press Deshacer the moment the row's exit hides it, keeping in `__gone` what the row showed then.

    The press runs in the observer's microtask right after the exit's timer, before any other task can run. That
    timer is set before the decision's wait and is shorter, so it fires first: the press lands after the exit, as a
    person's does, and before the wait ends, however slowly the runner gets there."""
    return ("(a => new MutationObserver((_, watch) => { if (!a.hidden) return; watch.disconnect(); "
            "window.__gone = " + row_state(key) + "; document.querySelector('.case[data-disp] [data-undo]').click(); })"
            ".observe(a, {attributeFilter: ['hidden']}))(" + find_row(key) + ")")


def test_the_case_decides_in_place_with_its_notice_undo_and_reason_after(app_page, running):
    chrome, page = app_page
    key = _key(running, APPLY_ROLE)
    open_case(running, page, key)
    assert page.eval(f"document.querySelector({CASE!r}).dataset.wait") == "8000"
    assert page.eval("document.querySelector('.case[data-disp] .deck-why').hidden")
    assert page.eval("document.querySelector('.case[data-disp] [name=razon]') === null")
    assert page.eval("getComputedStyle(document.querySelector('.case[data-disp] .deck-notice')).display") == "none"
    assert page.eval("getComputedStyle(document.querySelector('.case[data-disp] .deck-notice + .hint')).marginTop") != "0px"
    page.eval("document.querySelector('.case[data-disp]').dataset.wait = 400")
    page.eval(undo_once_the_row_is_gone(key))
    seen = at_once(page, {
        "press": "document.querySelector('.case[data-disp] button[name=d][value=descartar]').click()",
        "path": "location.pathname",
        "said": "document.querySelector('.case[data-disp] .deck-say').textContent",
        "notice": "getComputedStyle(document.querySelector('.case[data-disp] .deck-notice')).display",
        "why_hidden": "document.querySelector('.case[data-disp] .deck-why').hidden",
        "why": "document.querySelector('.case[data-disp] .deck-why').textContent",
        "undo_hidden": "document.querySelector('.case[data-disp] [data-undo]').hidden",
        "form_hidden": "document.querySelector('.case[data-disp] form').hidden",
        "row": row_state(key),
    })
    assert seen["path"] == "/decidir"
    assert seen["said"].startswith("Descartada: ") and APPLY_ROLE in seen["said"]
    assert seen["notice"] != "none"
    assert not seen["why_hidden"] and "¿Por qué? (opcional)" in seen["why"]
    assert not seen["undo_hidden"] and seen["form_hidden"]
    assert seen["row"] == [False, True]  # it leaves with a short exit
    assert wait_for(lambda: page.eval("window.__gone") is not None)
    assert page.eval("window.__gone") == [True, True]  # the exit was over when Deshacer was pressed, inside the wait
    assert page.eval("document.querySelector('.case[data-disp] form').hidden") is False
    assert page.eval(row_state(key)) == [False, False]
    assert "Deshecho" in page.eval("document.querySelector('.case[data-disp] .deck-say').textContent")
    time.sleep(0.6)
    assert page.eval("window.__posts.length") == 0 and status(running, key) is None
    # decide again, ask the reason after, and send it with the decision
    page.eval("document.querySelector('.case[data-disp]').dataset.wait = 500")
    at_once(page, {
        "press": "document.querySelector('.case[data-disp] button[name=d][value=descartar]').click()",
        "reason": "(s => { s.value = 'sueldo'; s.dispatchEvent(new Event('change')); })"
                  "(document.querySelector('.case[data-disp] .deck-why select'))",
    })
    assert wait_for(lambda: status(running, key) == "Skipped")
    assert _db(running, "SELECT reason FROM app_decisions WHERE key=?", (key,))[0][0] == "sueldo"
    assert wait_for(lambda: page.eval("window.__posts.length") == 1)
    body = page.eval("window.__posts[0]")
    assert '"d":"descartar"' in body and '"razon":"sueldo"' in body
    assert page.eval("document.querySelector('.case[data-disp] form').hidden")
    assert wait_for(lambda: page.eval(row_state(key))[0] is True)


def test_postular_in_the_case_stays_in_decidir_and_opens_it_from_the_notice(app_page, running):
    chrome, page = app_page
    key = _key(running, APPLY_ROLE)
    open_case(running, page, key)
    page.eval("document.querySelector('.case[data-disp]').dataset.wait = 100")
    page.eval("document.querySelector('.case[data-disp] button[name=d][value=aplicar]').click()")
    assert wait_for(lambda: status(running, key) == "To Apply")
    page.wait("document.querySelector('.case[data-disp] .deck-open') && "
               "!document.querySelector('.case[data-disp] .deck-open').hidden")
    assert page.eval("location.pathname") == "/decidir"
    assert not page.eval("document.querySelector('.case[data-disp] .deck-open').hidden")
    assert page.eval("document.querySelector('.case[data-disp] .deck-open').getAttribute('href')") == \
        "/vacante?k=" + urllib.parse.quote(key, safe="")


def test_the_todas_count_follows_what_the_server_accepted(app_page, running):
    chrome, page = app_page
    key = _key(running, APPLY_ROLE)
    open_case(running, page, key)
    count = "Number(document.querySelector('a[href=\"/decidir?vista=todas\"] .n').textContent)"
    before = page.eval(count)
    page.eval("document.querySelector('.case[data-disp]').dataset.wait = 100")
    page.eval("document.querySelector('.case[data-disp] button[name=d][value=descartar]').click()")
    assert wait_for(lambda: status(running, key) == "Skipped")
    page.wait(f"{count} === {before - 1}")


def test_a_refused_case_decision_restores_the_form_and_the_row_with_hunters_sentence(app_page, running, monkeypatch):
    chrome, page = app_page
    key = _key(running, APPLY_ROLE)
    open_case(running, page, key)
    real = app_core.score_row

    def refuse(row, profiles, caller=None, **memo):
        jd, res = real(row, profiles, caller, **memo)
        return jd, ({**res, "recommendation": "SKIP"} if row.get("title") == APPLY_ROLE else res)
    monkeypatch.setattr(app_core, "score_row", refuse)
    page.eval("document.querySelector('.case[data-disp]').dataset.wait = 100")
    page.eval("document.querySelector('.case[data-disp] button[name=d][value=aplicar]').click()")
    page.wait("document.querySelector('.case[data-disp] .deck-msg')")
    assert page.eval("location.pathname") == "/decidir" and status(running, key) is None
    assert not page.eval("document.querySelector('.case[data-disp] form').hidden")
    assert "No pasa tu puntaje mínimo" in page.eval("document.querySelector('.case[data-disp] .deck-msg').textContent")
    assert page.eval(row_state(key)) == [False, False]


def test_a_link_waits_for_the_case_decision_before_it_goes(app_page, running):
    chrome, page = app_page
    key = _key(running, APPLY_ROLE)
    open_case(running, page, key)
    page.eval("document.querySelector('.case[data-disp] button[name=d][value=descartar]').click()")
    page.eval("document.querySelector('a[href=\"/historial\"]').click()")
    assert wait_for(lambda: status(running, key) == "Skipped")
    assert wait_for(lambda: page.eval("location.pathname") == "/historial")


HOLD_POST = ("(() => { const f = window.fetch; window.__held = []; window.fetch = (u, o) => { "
             "if (!String(u).includes('/disposicion')) return f(u, o); "
             "return new Promise(ok => { window.__held.push(() => ok(f(u, o))); }); }; })()")


def release_held(page):
    page.eval("window.__held.splice(0).forEach(run => run())")


def test_case_links_save_the_list_place_wait_and_never_navigate_twice(app_page, running):
    chrome, page = app_page
    apply_key = _key(running, APPLY_ROLE)
    consider_key = _key(running, CONSIDER_ROLE)
    open_case(running, page, apply_key)
    page.eval(HOLD_POST)
    page.eval("window.scrollTo(0, 0)")
    page.eval("document.querySelector('.case[data-disp] button[name=d][value=descartar]').click()")
    page.eval("document.querySelector('.case[data-disp] a[data-close-case]').click()")
    assert wait_for(lambda: page.eval("window.__held.length") == 1)
    assert page.eval("sessionStorage.getItem('decidir:todas')") == "0"  # SHEET_SCRIPT's place key
    here = page.eval("location.pathname + location.search")
    assert here.endswith("caso=" + urllib.parse.quote(apply_key, safe=""))
    page.eval("document.querySelector('.case[data-disp] a[data-close-case]').click()")  # a second press waits too
    assert page.eval("location.pathname + location.search") == here
    release_held(page)
    assert wait_for(lambda: status(running, apply_key) == "Skipped")
    assert wait_for(lambda: page.eval("location.pathname + location.search + location.hash") == "/decidir?vista=todas")
    open_case(running, page, consider_key)
    page.eval(HOLD_POST)
    page.eval("window.scrollTo(0, 0)")
    page.eval("document.querySelector('.case[data-disp] button[name=d][value=despues]').click()")
    page.eval("[...document.querySelectorAll('a[data-row]')].find(x => new URL(x.href).searchParams.get('caso') === "
              + json.dumps(consider_key) + ").click()")
    assert wait_for(lambda: page.eval("window.__held.length") == 1)
    assert page.eval("sessionStorage.getItem('decidir:todas')") == "0"
    release_held(page)
    assert wait_for(lambda: status(running, consider_key) == "Hold")
    assert wait_for(lambda: page.eval("location.pathname + location.search + location.hash") ==
                    "/decidir?vista=todas&caso=" + urllib.parse.quote(consider_key, safe=""))


def test_a_failure_after_the_case_decision_shows_plain_words_and_logs_the_path(app_page, running, monkeypatch):
    chrome, page = app_page
    key = _key(running, APPLY_ROLE)
    secret = "/".join(("", "Users", "someone", "private", "secret"))

    def broken(*args, **kwargs):
        raise OSError(secret + " [Errno 2] sin espacio")
    monkeypatch.setattr(applications, "prepare", broken)
    open_case(running, page, key)
    page.eval("document.querySelector('.case[data-disp]').dataset.wait = 100")
    page.eval("document.querySelector('.case[data-disp] button[name=d][value=aplicar]').click()")
    page.wait("document.querySelector('.case[data-disp] .deck-say').textContent.includes('No pude preparar la carpeta')")
    text = page.eval("document.body.innerText")
    assert f"Postulación guardada: Example Co — {APPLY_ROLE}. No pude preparar la carpeta; ábrela para intentarlo otra vez." in text
    assert secret not in text and "Errno" not in text
    assert page.eval("document.querySelector('.case[data-disp] .deck-open').hidden") is True
    assert not page.eval("document.querySelector('.case[data-disp] .deck-recover').hidden")
    assert page.eval("document.querySelector('.case[data-disp] .deck-recover').getAttribute('href')") == \
        "/vacante?k=" + urllib.parse.quote(key, safe="")
    log = (running.tmp_path / "search-errors.log").read_text(encoding="utf-8")
    assert "sin espacio" in log and secret in log


def test_the_role_page_decides_in_place_and_undoes_before_the_wait_ends(app_page, running):
    chrome, page = app_page
    key = _key(running, APPLY_ROLE)
    open_vacancy(running, page, key)
    assert page.eval("document.querySelector('[data-disp]').dataset.wait") == "8000"
    page.eval("document.querySelector('[data-disp]').dataset.wait = 500")
    seen = at_once(page, {
        "press": "document.querySelector('[data-disp] button[name=d][value=despues]').click()",
        "path": "location.pathname",
        "said": "document.querySelector('[data-disp] .deck-say').textContent",
        "form_hidden": "document.querySelector('[data-disp] form').hidden",
        "undo": "document.querySelector('[data-disp] [data-undo]').click()",
        "form_back": "document.querySelector('[data-disp] form').hidden",
    })
    assert seen["path"] == "/vacante"
    assert seen["said"].startswith("En 7 días: ") and APPLY_ROLE in seen["said"]
    assert seen["form_hidden"] and seen["form_back"] is False
    time.sleep(0.7)
    assert page.eval("window.__posts.length") == 0 and status(running, key) is None
    page.eval("document.querySelector('[data-disp]').dataset.wait = 100")
    page.eval("document.querySelector('[data-disp] button[name=d][value=despues]').click()")
    assert wait_for(lambda: status(running, key) == "Hold")
    assert page.eval("location.pathname") == "/vacante"
    assert wait_for(lambda: page.eval("window.__posts.length") == 1)
    assert '"d":"despues"' in page.eval("window.__posts[0]")


def test_the_role_page_builds_consider_from_the_cases_gate_and_asks_for_a_referral(app_page, running, monkeypatch):
    chrome, page = app_page
    key = _key(running, APPLY_ROLE)
    real = app_core.score_row

    def consider(row, profiles, caller=None, **memo):
        jd, res = real(row, profiles, caller, **memo)
        return jd, ({**res, "recommendation": "CONSIDER", "final_score": 68.0} if row.get("title") == APPLY_ROLE else res)
    monkeypatch.setattr(app_core, "score_row", consider)
    open_vacancy(running, page, key)
    k = urllib.parse.quote(key, safe="")
    step = page.eval("document.querySelector('[data-disp]').textContent")
    assert "Pedir referencia" in step
    assert page.eval("[...document.querySelectorAll('[data-disp] button[value=aplicar]')]"
                     ".every(b => b.closest('details.anyway'))")  # its only Postular is «de todos modos»
    assert page.eval("document.querySelector('[data-disp] a.btn.p').getAttribute('href')") == f"/mensaje?k={k}&tipo=referral"
    assert page.eval("document.querySelector('[data-disp] [name=razon]') === null")
    _confirm_referral(running.browser, key)
    open_vacancy(running, page, key)
    assert "Postular con referencia" in page.eval("document.querySelector('[data-disp]').textContent")
    assert page.eval("document.querySelector('[data-disp] input[name=motivo]') !== null")
    assert page.eval("document.querySelector('[data-disp] [name=razon]') === null")


def test_a_decided_role_page_keeps_the_plain_next_step_without_the_in_place_tag(app_page, running):
    chrome, page = app_page
    browser = running.browser
    for role, choice, expected in ((APPLY_ROLE, "despues", "Hold"), (CONSIDER_ROLE, "descartar", "Skipped")):
        key = _key(running, role)
        browser.post("/disposicion", {"csrf": browser.csrf(), "k": key, "d": choice})
        assert status(running, key) == expected
        page.navigate(f"http://127.0.0.1:{running.app.port}/vacante?k={urllib.parse.quote(key, safe='')}")
        page.wait("document.readyState === 'complete'")
        assert page.eval("document.querySelector('[data-disp]') === null")
        assert page.eval("document.querySelector('.deck-notice') === null")
        assert page.eval("[...document.querySelectorAll('h2')].some(h => h.textContent === 'Siguiente paso')")
