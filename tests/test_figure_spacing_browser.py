"""The room /oferta gives its days-to-reply figure stays on /oferta, in a real browser.

Intent source: a defect. /oferta's sheet spaced its figure with `.box .datum`, and every page gets that sheet, so the
figure with its basis gained 12 px above and 16 px below in Tu semana's first-call box and its four stage boxes too.
Runs the real app over the synthetic search and a headless Chrome; skips without Chrome."""
import json
import re

from tests.chrome_pipe import Chrome, needs_chrome
from tests.support_app import _key
from tests.support_negociacion import good_form
from tooling import app_core as core, workflow

pytestmark = needs_chrome
FIGURES = """JSON.stringify([...document.querySelectorAll('main .datum')].map(d => {
  const s = getComputedStyle(d.closest('.offer-reply') || d);
  return [d.querySelector('.eyebrow').textContent, s.marginTop, s.marginBottom];
}))"""


def _figures(running, tmp_path, path):
    """Each figure on the page, with the margin above and below the block that holds it."""
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")
        page.navigate(f"http://127.0.0.1:{running.app.port}{path}")
        return [tuple(f) for f in json.loads(page.eval(FIGURES))]
    finally:
        chrome.close()


def test_tu_semanas_figures_take_no_margin_from_the_offer_page(running, tmp_path):
    for title in ("Senior Program Manager, Operations", "Operations Manager"):
        key = _key(running, title)
        workflow.decide(key, "To Apply", "2026-11-16")
        workflow.transition(key, "Applied", "To Apply", "2026-11-17")
    assert _figures(running, tmp_path, "/embudo") == [
        ("Llegaron a primera llamada", "0px", "0px"), ("Aplicadas", "0px", "0px"), ("Entrevistas", "0px", "0px"),
        ("Ofertas", "0px", "0px"), ("Cerradas", "0px", "0px")]


def test_the_offers_days_to_reply_figure_keeps_its_room_above_and_below(running, sealed_env, tmp_path):
    b = running.browser
    origin = {"Origin": f"http://127.0.0.1:{running.app.port}"}
    key = core.db_rows("SELECT key FROM opportunities")[0]["key"]
    url = "/oferta?k=" + key.replace(":", "%3A")
    csrf = re.search(r'name=csrf value="([^"]+)"', b.get(url)[2]).group(1)
    offer = "Base salary: MXN 78,000 per month, a 10% annual bonus and 15 days of aguinaldo. Please reply by 2026-12-04."
    assert b.post("/oferta/pegar", {"csrf": csrf, "k": key, "text": offer}, headers=origin)[0] == 303
    mail_id = re.search(r'data-offer="([^"]+)"', b.get(url)[2]).group(1)
    assert b.post("/oferta/terminos", {"csrf": csrf, "k": key, "id": mail_id, **good_form()}, headers=origin)[0] == 303
    # --sp-3 above, --sp-4 below
    assert _figures(running, tmp_path, url) == [("Para responder", "12px", "16px")]
