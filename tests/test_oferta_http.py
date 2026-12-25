"""The offer flow against the running app, over real HTTP with a session cookie, the page's Content-Security-Policy and
the dispatcher's lock sets: paste an offer, confirm its terms, choose the ask, read the message, delete the sealed text.

Intent sources: the approved plan's part 3 («Puedes soltar o pegar una oferta») and part 4 (terms confirmed by the person,
they stay), the choice that keeping an offer moves the role to Oferta, and the visible fix that a page with no offer
shows the paste form instead of folding it away. The window program and the
Keychain are the stand-ins of tests/conftest.py and tests/test_ofertas.py."""
import re

from tooling import app_core as core
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_negociacion import good_form
from tests.test_ofertas import sealed_env  # noqa: F401 (fixture)

OFFER = 'Hi Ana, we are pleased to offer you the role. Base salary: MXN 78,000 per month, a 10% annual bonus and 15 days of aguinaldo. Please reply by 2026-12-04.'


def test_pasting_an_offer_confirming_its_terms_and_asking_runs_end_to_end(running, sealed_env):  # noqa: F811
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
