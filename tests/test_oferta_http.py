"""The offer flow against the running app, over real HTTP with a session cookie, the page's Content-Security-Policy and
the route's lock marks (lock="own"): paste an offer, confirm its terms, choose the ask, read the message, delete the sealed text.

Intent sources: the approved plan's part 3 («Puedes soltar o pegar una oferta») and part 4 (terms confirmed by the person,
they stay), the choice that keeping an offer moves the role to Oferta, and the visible fix that a page with no offer
shows the paste form instead of folding it away. The window program and the
Keychain are the stand-ins of tests/conftest.py and tests/test_ofertas.py."""
import html
import re

from tooling import app_core as core, negociacion_ai, second_reader as sr
from tests.support_negociacion import good_form

OFFER = 'Hi Ana, we are pleased to offer you the role. Base salary: MXN 78,000 per month, a 10% annual bonus and 15 days of aguinaldo. Please reply by 2026-12-04.'


def test_pasting_an_offer_confirming_its_terms_and_asking_runs_end_to_end(running, sealed_env):
    b = running.browser
    origin = {'Origin': f'http://127.0.0.1:{running.app.port}'}
    key = core.db_rows('SELECT key FROM opportunities')[0]['key']
    page_url = '/oferta?k=' + key.replace(':', '%3A')

    status, headers, page = b.get(page_url)
    assert status == 200 and "script-src 'nonce-" in headers['Content-Security-Policy']
    nonce = re.search(r"script-src 'nonce-([^']+)'", headers['Content-Security-Policy']).group(1)
    assert 'ondrop' not in page and 'id=oferta-texto' in page and f'<script nonce="{nonce}">' in page and "getElementById('oferta-texto')" in page
    assert '<section class=box><h2>Me llegó la oferta por otro lado</h2><form' in page and '<details class=fold>' not in page
    csrf = re.search(r'name=csrf value="([^"]+)"', page).group(1)

    assert b.post('/oferta/pegar', {'csrf': csrf, 'k': key, 'text': OFFER}, headers=origin)[0] == 303
    _, _, page = b.get(page_url)
    assert 'Oferta guardada' in page and 'Confirma los términos' in page and 'value="78000"' in page
    assert '<details class=fold><summary>Me llegó la oferta por otro lado</summary>' in page  # beside an offer it folds
    mail_id = re.search(r'data-offer="([^"]+)"', page).group(1)
    assert core.db_rows('SELECT status FROM opportunities WHERE key=?', (key,))[0]['status'] == 'Offer'

    form = {'csrf': csrf, 'k': key, 'id': mail_id, **good_form()}
    assert b.post('/oferta/terminos', form, headers=origin)[0] == 303
    assert b.post('/oferta/pedir', {'csrf': csrf, 'k': key, 'id': mail_id, 'ask': 'base', 'ask_amount': '90000'}, headers=origin)[0] == 303
    _, _, page = b.get(page_url)
    assert 'Tus términos confirmados' in page and 'MXN 78,000 al mes a MXN 90,000 al mes' in page and 'Hunter no envía nada' in page

    assert b.post('/oferta/borrar', {'csrf': csrf, 'k': key, 'id': mail_id}, headers=origin)[0] == 303
    _, _, page = b.get(page_url)
    assert 'Oferta guardada' not in page and 'Términos de una oferta' in page and 'MXN 78,000 al mes a MXN 90,000 al mes' in page


def test_turning_on_the_wording_refuses_a_model_changed_after_the_page_named_another(running, sealed_env):  # noqa: F811
    """Intent: the security review's finding that turning on the model wording activated whatever model was chosen at
    the click, not the one the page named; the form carries the provider and model it showed."""
    b = running.browser
    origin = {'Origin': f'http://127.0.0.1:{running.app.port}'}
    key = core.db_rows('SELECT key FROM opportunities')[0]['key']
    page_url = '/oferta?k=' + key.replace(':', '%3A')
    page = b.get(page_url)[2]
    csrf = re.search(r'name=csrf value="([^"]+)"', page).group(1)
    assert b.post('/oferta/pegar', {'csrf': csrf, 'k': key, 'text': OFFER}, headers=origin)[0] == 303
    mail_id = re.search(r'data-offer="([^"]+)"', b.get(page_url)[2]).group(1)
    assert b.post('/oferta/terminos', {'csrf': csrf, 'k': key, 'id': mail_id, **good_form()}, headers=origin)[0] == 303
    assert b.post('/oferta/pedir', {'csrf': csrf, 'k': key, 'id': mail_id, 'ask': 'base', 'ask_amount': '90000'},
                  headers=origin)[0] == 303

    def turn_on_form():
        form = re.search(r'action="/oferta/redaccion/encender">(.*?)</form>', b.get(page_url)[2], re.S).group(1)
        return {name: html.unescape(value) for name, value in re.findall(r'name=(\w+) value="([^"]*)"', form)}
    shown = turn_on_form()
    assert (shown['proveedor'], shown['modelo']) == ('anthropic', 'claude-sonnet-5-5')
    sr.set_selection('negociacion', 'anthropic', 'claude-opus-5-5')  # chosen in another tab after the page loaded
    assert b.post('/oferta/redaccion/encender', shown, headers=origin)[0] == 303
    assert 'Cambió el modelo de la redacción' in b.get(page_url)[2]
    assert not negociacion_ai.any_activated()
    assert b.post('/oferta/redaccion/encender', turn_on_form(), headers=origin)[0] == 303
    assert negociacion_ai.activated('anthropic', 'claude-opus-5-5') and not negociacion_ai.activated('anthropic', 'claude-sonnet-5-5')
