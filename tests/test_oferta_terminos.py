"""/oferta shows every confirmed term, in readable dates, with the days left to reply; the ask form shows the chosen ask's
field; a page with no offer and no Gmail says so.

Intent sources: the task «Oferta: todos tus términos y lo que pides» (defects: bonus, aguinaldo and vacation confirmed but
never shown; ISO dates on screen; every ask field always visible; the empty state waiting for a mail that cannot come).
The stored terms stay ISO (design: only the view changes). Real HTTP against the running app, as test_oferta_http.py."""
import re

from tooling import app_core as core, gmail_alerts, negociacion as ng, ofertas
from tests.support_negociacion import good_form
from tests.test_oferta_http import OFFER


def _terms_page(running, monkeypatch, **terms):
    monkeypatch.setattr(core, '_today', lambda: '2026-11-24')
    b = running.browser
    origin = {'Origin': f'http://127.0.0.1:{running.app.port}'}
    key = core.db_rows('SELECT key FROM opportunities')[0]['key']
    url = '/oferta?k=' + key.replace(':', '%3A')
    csrf = re.search(r'name=csrf value="([^"]+)"', b.get(url)[2]).group(1)
    assert b.post('/oferta/pegar', {'csrf': csrf, 'k': key, 'text': OFFER}, headers=origin)[0] == 303
    mail_id = re.search(r'data-offer="([^"]+)"', b.get(url)[2]).group(1)
    assert b.post('/oferta/terminos', {'csrf': csrf, 'k': key, 'id': mail_id, **good_form(**terms)}, headers=origin)[0] == 303
    return b, origin, key, mail_id, csrf, url


def test_every_confirmed_term_is_in_the_table_with_its_year_figure_and_readable_dates(running, sealed_env, monkeypatch):
    b, _, key, mail_id, _, url = _terms_page(running, monkeypatch, start_date='2027-01-11', equity='500 RSUs')
    page = b.get(url)[2]
    rows = re.findall(r'<tr><td>([^<]+)</td><td>([^<]+)</td><td>([^<]+)</td></tr>', page.split('<table class=terms>')[1])
    assert rows == [('Sueldo base', 'MXN 78,000 al mes', 'MXN 936,000'), ('Bono', '10 % del sueldo base', 'MXN 93,600'),
                    ('Aguinaldo', '15 días de sueldo', 'MXN 38,466'), ('Vacaciones', '12 días al año', '—'),
                    ('Acciones u opciones', '500 RSUs', '—'), ('Inicio', '11 ene 2027', '—'), ('Responder antes de', '4 dic 2026', '—')]
    assert '<th>Término</th><th>La oferta</th><th>Por año</th>' in page and '2027-01-11' not in page and '2026-12-04' not in page
    assert ofertas.load_terms(key, mail_id)['terms']['start_date'] == '2027-01-11'  # what is kept stays ISO


def test_the_days_left_to_reply_lead_the_terms_with_their_basis(running, sealed_env, monkeypatch):
    b, *_, url = _terms_page(running, monkeypatch)
    page = b.get(url)[2]
    assert re.search(r'<p class="datum-num is-big">10 días</p><p class=datum-basis>La fecha que confirmaste del correo de la oferta', page)
    assert page.index('datum-num') < page.index('<table class=terms>')


def test_the_ask_form_names_each_field_for_the_script_to_keep_only_the_chosen_one(running, sealed_env, monkeypatch):
    b, origin, key, mail_id, csrf, url = _terms_page(running, monkeypatch, base_amount='62,000')
    page = b.get(url)[2]
    assert all(f'<label data-ask={kind}>' in page for kind in ('base', 'vacation', 'time'))  # without a script all three show
    assert "getElementById('oferta-pedir')" in page
    assert b.post('/oferta/pedir', {'csrf': csrf, 'k': key, 'id': mail_id, 'ask': 'base', 'ask_amount': '70000'}, headers=origin)[0] == 303
    assert '<p class=ask-line aria-live=polite data-kind="base" data-saved="840,000 al año, 12.9 % sobre la oferta">840,000 al año, 12.9 % sobre la oferta</p>' in b.get(url)[2]


def test_ask_line_compares_each_kind_with_the_offer_in_one_line():
    terms = ng.confirm(good_form())
    assert ng.ask_line(terms, {'kind': 'base', 'amount': 90000.0}) == '1,080,000 al año, 15.4 % sobre la oferta'
    assert ng.ask_line(terms, {'kind': 'vacation', 'days': 18}) == '18 días, 6 más que la oferta'
    assert ng.ask_line(terms, {'kind': 'time', 'until': '2026-12-20'}, date=lambda d: 'X') == 'hasta el X, 16 días más'


def test_with_gmail_disconnected_an_empty_page_says_so_and_links_fuentes(running, sealed_env):
    b = running.browser
    key = core.db_rows('SELECT key FROM opportunities')[0]['key']
    url = '/oferta?k=' + key.replace(':', '%3A')
    page = b.get(url)[2]
    assert 'Gmail no está conectado' in page and '<a href="/fuentes?fuente=gmail">' in page and 'Todavía no hay una oferta en tu correo' not in page
    gmail_alerts.save_state({'connected': True})
    page = b.get(url)[2]
    assert 'Todavía no hay una oferta en tu correo' in page and 'Gmail no está conectado' not in page


def test_only_one_button_is_filled_on_each_state_of_the_page(running, sealed_env, monkeypatch):
    b, origin, key, mail_id, csrf, url = _terms_page(running, monkeypatch)
    assert b.get(url)[2].count('class="btn p"') == 1  # the asking form is the one thing to do
    assert b.post('/oferta/pedir', {'csrf': csrf, 'k': key, 'id': mail_id, 'ask': 'base', 'ask_amount': '90000'}, headers=origin)[0] == 303
    assert b.get(url)[2].count('class="btn p"') <= 1
