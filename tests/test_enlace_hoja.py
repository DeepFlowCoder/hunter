"""«Postular y llenar en Hunter» on the ＋ sheet.

Intent (the person's ask: fill company forms from the link they paste): from a link pasted in ＋ Hunter's window offers to apply and fill that role's
form in one press, only for a role whose verdict is Postular and that has its description; below the score the sheet
keeps «Abrir la vacante». The real sheet HTML comes from the synthetic app; the press runs the shipped script in
headless Chrome with the window's message handler and Hunter's answers stood in for.
"""
import json
import re
import urllib.parse

from tooling import intake_assets
from tests.chrome_pipe import FIXTURES, needs_chrome
from tests.support_agente_puente import HOSTILE
from tests.support_app import _db

PASSING = {"title": "Program Manager", "company": "Fictional Works", "location": "Remote US",
           "texto": ("Program Manager for a SaaS fintech team in Remote US: python, sql, lean, six sigma and "
                     "stakeholder management, with a continuous improvement mandate. ") * 2}
BELOW = {"title": "Customer Service Representative", "company": "Another Works", "location": "Madrid",
         "texto": "Synthetic support role with a long description for a staffing agency. " * 4}


def sheet(running, role):
    b = running.browser
    status, _, body = b.post("/capturar", {"csrf": b.csrf("/capturar"), **role, "hoja": "1"})
    assert status == 200
    return json.loads(body)["html"]


def test_a_role_that_passes_offers_apply_and_fill_for_the_window_only(running):
    html = sheet(running, PASSING)
    key = _db(running, "SELECT key FROM opportunities WHERE company='Fictional Works'")[0][0]
    assert "Postular y llenar en Hunter</button>" in html and f'data-clave="{key}"' in html
    assert html.index("data-solo-ventana") < html.index("data-postular-llenar ") < html.index("Abrir la vacante</a>")
    assert 'class="btn p" data-secundario-en-ventana href="/vacante?k=' in html


def test_the_buttons_ref_is_the_one_the_decision_gate_decides_with(running):
    """The sheet only names the role by its short ref: the same /disposicion gate Decidir uses saves the decision."""
    html = sheet(running, PASSING)
    ref = re.search(r'data-ref="([^"]+)"', html)[1]
    b = running.browser
    lote = json.dumps([{"r": ref, "d": "aplicar", "envio": "e1"}])
    status, _, body = b.post("/disposicion", {"csrf": b.csrf("/capturar"), "lote": lote}, headers={"Accept": "application/json"})
    result = json.loads(body)["resultados"][0]
    assert status == 200 and result["ok"] and "Program Manager" in result["mensaje"]
    assert _db(running, "SELECT status FROM opportunities WHERE company='Fictional Works'")[0][0] == "To Apply"


def test_a_role_below_the_score_keeps_only_opening_the_role(running):
    html = sheet(running, BELOW)
    assert "Abrir la vacante</a>" in html and "Postular y llenar" not in html and "data-postular-llenar" not in html


def sheet_page(chrome, replies):
    """The sheet's real script on a page with the result's markup; `replies` maps a request path to Hunter's answer."""
    page = chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    html = ('<div data-postular-llenar-caja><input type=hidden name=csrf value=tok-1><button type=button '
            'data-postular-llenar data-ref=ref-1 data-visita=/formulario/visita data-clave=role-1>Postular y llenar en Hunter</button></div>')
    page.eval(f"document.body.insertAdjacentHTML('beforeend', {json.dumps(html)})")
    page.eval("window.posted = []; window.requests = []; "
              "window.webkit = {messageHandlers: {llenar: {postMessage: (m) => window.posted.push(m)}}}; "
              f"const replies = {json.dumps(replies)}; "
              "window.fetch = (url, init) => { window.requests.push([url, String(init.body)]); "
              "return Promise.resolve({ok: true, json: () => Promise.resolve(replies[url].shift())}); }")
    page.eval(intake_assets.SCRIPT)
    return page


@needs_chrome
def test_the_press_decides_through_the_gate_and_then_opens_the_form(bridge_chrome):
    page = sheet_page(bridge_chrome, {"/disposicion": [{"resultados": [{"ok": True, "mensaje": "Postulación guardada"}]}],
                                      "/formulario/visita": [{"visita": "tok-visit"}]})
    try:
        page.eval("document.querySelector('[data-postular-llenar]').click()")
        page.wait("window.posted.length === 1")
        assert page.eval("window.posted[0]") == {"clave": "role-1", "visita": "tok-visit"}
        first = page.eval("window.requests[0]")
        assert first[0] == "/disposicion" and "csrf=tok-1" in first[1]
        lote = json.loads(urllib.parse.parse_qs(first[1])["lote"][0])
        assert lote[0]["r"] == "ref-1" and lote[0]["d"] == "aplicar" and "misma_empresa" not in lote[0]
        assert page.eval("window.requests[1][0]") == "/formulario/visita"
    finally:
        page.close()


@needs_chrome
def test_a_refused_decision_opens_nothing_and_a_same_company_warning_asks_for_a_second_press(bridge_chrome):
    warning = "Ya postulaste a Fictional Works. Marca «Sí, postular también a esta» para seguir."
    page = sheet_page(bridge_chrome, {"/disposicion": [{"resultados": [{"ok": False, "mensaje": warning}]},
                                                       {"resultados": [{"ok": True, "mensaje": "Postulación guardada"}]}],
                                      "/formulario/visita": [{"visita": "tok-visit"}]})
    try:
        page.eval("document.querySelector('[data-postular-llenar]').click()")
        page.wait("document.querySelector('[role=status]')?.textContent.includes('Ya postulaste')")
        assert page.eval("window.posted") == [] and page.eval("window.requests.length") == 1
        assert page.eval("document.querySelector('[data-postular-llenar]').textContent") == "Sí, postular también a esta"
        page.eval("document.querySelector('[data-postular-llenar]').click()")
        page.wait("window.posted.length === 1")
        assert "misma_empresa" in page.eval("window.requests[1][1]")
    finally:
        page.close()
