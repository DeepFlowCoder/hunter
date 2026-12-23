"""Negotiation coach, code only: terms are read by rules and confirmed by the person, compared with
figures they already gave, and the message carries only figures code inserts."""
import threading
from pathlib import Path

import pytest

from tooling import datos_zip, negociacion as ng, ofertas, oferta_ui
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401
from tests.test_ofertas import EVENT, Handler, Keychain, OFFER, sealed_env  # noqa: F401

LETTER = ("Hi Ana, we are pleased to offer you the Senior Planner role at Example Co. Base salary: MXN 78,000 per month, "
          "a 10% annual bonus and 15 days of aguinaldo. You will have 12 vacation days. Please reply by 2026-12-04.")
SPANISH = "Nos complace ofrecerte el puesto. Tu salario base será de $1,200,000 MXN por año, con bono de 8% y 20 días de vacaciones."


def test_terms_are_read_by_rules_with_the_sentence_they_came_from():
    found = ng.extract_terms(LETTER)
    assert found['base']['value'] == {'amount': 78000.0, 'currency': 'MXN', 'period': 'month'}
    assert found['base']['quote'].startswith('Base salary: MXN 78,000 per month')
    assert (found['bonus_pct']['value'], found['aguinaldo_days']['value'], found['vacation_days']['value'], found['reply_by']['value']) == (10, 15, 12, '2026-12-04')


def test_spanish_terms_with_a_yearly_figure_are_read_too():
    found = ng.extract_terms(SPANISH)
    assert found['base']['value'] == {'amount': 1200000.0, 'currency': 'MXN', 'period': 'year'}
    assert found['bonus_pct']['value'] == 8 and found['vacation_days']['value'] == 20 and 'aguinaldo_days' not in found


def test_a_letter_without_figures_yields_no_terms_to_invent():
    assert ng.extract_terms('Nos da gusto que te unas. Hablamos pronto con los detalles.') == {}


def good_form(**over):
    return {'base_amount': '78,000', 'base_currency': 'MXN', 'base_period': 'month', 'bonus_pct': '10', 'aguinaldo_days': '15',
            'vacation_days': '12', 'reply_by': '2026-12-04', **over}


def test_confirmation_refuses_what_is_not_a_figure():
    terms = ng.confirm(good_form())
    assert terms == {'base': {'amount': 78000.0, 'currency': 'MXN', 'period': 'month'}, 'bonus_pct': 10, 'aguinaldo_days': 15,
                     'vacation_days': 12, 'reply_by': '2026-12-04'}
    for bad, match in [({'base_amount': 'mucho'}, 'Sueldo base'), ({'base_currency': 'GBP'}, 'moneda'), ({'base_period': 'week'}, 'moneda'),
                       ({'bonus_pct': '900'}, 'Bono'), ({'reply_by': '4 de diciembre'}, 'AAAA-MM-DD'), ({'base_amount': '0'}, 'Sueldo base')]:
        with pytest.raises(ValueError, match=match):
            ng.confirm(good_form(**bad))


def test_comparison_is_per_year_in_the_offers_currency_and_never_converts():
    terms = ng.confirm(good_form())  # 936,000 MXN a year
    rows = ng.comparison(terms, floor={'yearly': 800000, 'currency': 'MXN'}, target={'yearly': 1000000, 'currency': 'MXN'},
                         posting={'yearly': 900000, 'currency': 'USD'},
                         others=[('Otra oferta: Acme', {'yearly': 1170000, 'currency': 'MXN'})])
    assert [(r['label'], r['comparable'], r['gap_pct']) for r in rows] == [
        ('Tu mínimo', True, 17), ('Lo que dijiste que buscas', True, -6), ('Lo que publicó la vacante', False, None),
        ('Otra oferta: Acme', True, -20)]


def test_the_posting_pay_is_found_by_rules_and_annualised_when_monthly():
    jd = 'Great team. Salary: USD 4,000 per month plus benefits. Remote.'
    assert ng.posting_pay(jd) == {'quote': 'Salary: USD 4,000 per month plus benefits.', 'yearly': 48000.0, 'currency': 'USD'}
    assert ng.posting_pay('Competitive pay for everyone.') is None


def test_the_ask_must_actually_ask_for_more():
    terms = ng.confirm(good_form())
    assert ng.ask_from({'ask': 'base', 'ask_amount': '90,000'}, terms) == {'kind': 'base', 'amount': 90000.0}
    for form, match in [({'ask': 'base', 'ask_amount': '78000'}, 'mayor'), ({'ask': 'vacation', 'ask_days': '12'}, 'más que'),
                        ({'ask': 'time', 'ask_until': '2026-12-01'}, 'posterior'), ({'ask': 'nada'}, 'Elige')]:
        with pytest.raises(ValueError, match=match):
            ng.ask_from(form, terms)


def test_every_figure_in_the_message_is_one_code_inserted():
    terms = ng.confirm(good_form())
    ask = {'kind': 'base', 'amount': 90000.0}
    es = ng.message(terms, ask, company='Example Co', title='Senior Planner', lang='es')
    en = ng.message(terms, ask, company='Example Co', title='Senior Planner', lang='en')
    assert 'de MXN 78,000 al mes a MXN 90,000 al mes' in es and 'salary of MXN 78,000 per month to MXN 90,000 per month' in en
    assert ng.ask_figures(terms, ask) == ['MXN 78,000', 'MXN 90,000']
    import re
    for text in (es, en):
        assert {x.replace(',', '') for x in re.findall(r'\d[\d,]*', text)} == {'78000', '90000'}


def make_views(row, prep_keychain, monkeypatch):
    monkeypatch.setattr(oferta_ui.mail_replies, 'load_events', lambda path=None: [{**EVENT, 'key': row['key']}])
    monkeypatch.setattr(oferta_ui.core, 'find_row', lambda key, targets=None: row if key == row['key'] else None)
    app = type('A', (), {'lock': threading.RLock(), 'keychain': object(), 'targets_path': None})()
    views = oferta_ui.Views(app)
    monkeypatch.setattr(views, 'keychain', lambda: prep_keychain)
    monkeypatch.setattr(oferta_ui.core, 'score_row', lambda r, profiles, memo=None: ('', {'profile': 'p'}))
    monkeypatch.setattr(oferta_ui.core, 'undispositioned', lambda targets: [])
    monkeypatch.setattr(oferta_ui.memoria, 'load', lambda: {})
    monkeypatch.setattr(oferta_ui.memoria, 'answers', lambda mem: {'salary': 1000000, 'currency': 'MXN'})
    return views


def test_from_a_kept_offer_to_a_message_the_person_copies(sealed_env, prepared, monkeypatch):  # noqa: F811
    _, row, _ = prepared
    keychain = Keychain()
    views = make_views(row, keychain, monkeypatch)
    event = {**EVENT, 'key': row['key']}
    ofertas.keep(event, OFFER, keychain, TODAY)
    h = Handler(q={'k': row['key']})
    h._profiles = lambda: [('p', {'comp': {'hard_floor': 800000, 'currency': 'MXN'}})]
    views.show(h)
    page = h.pages[0][1]
    assert 'Confirma los términos' in page and 'value="78000"' in page and 'MXN 78,000 per month' in page
    form = {'k': row['key'], 'id': event['id'], **good_form()}
    views.confirm(h, form)
    h2 = Handler(q={'k': row['key']})
    h2._profiles = h._profiles
    views.show(h2)
    page = h2.pages[0][1]
    assert 'Tus términos confirmados' in page and 'Tu mínimo' in page and '+17%' in page and '-6%' in page
    views.choose(h2, {'k': row['key'], 'id': event['id'], 'ask': 'base', 'ask_amount': '90000'})
    h3 = Handler(q={'k': row['key']})
    h3._profiles = h._profiles
    views.show(h3)
    assert 'MXN 78,000 al mes a MXN 90,000 al mes' in h3.pages[0][1] and 'Hunter no envía nada' in h3.pages[0][1]
    # the terms are the person's own data and travel in Tus datos; only the mail's text is sealed and deleted with it
    assert b'90000' not in b''.join(p.read_bytes() for p in ofertas.folder().iterdir() if p.suffix == '.enc')
    ofertas.forget(event['id'])
    assert not list(ofertas.folder().glob('*.enc')) and ofertas.load_terms(row['key'], event['id'])['ask'] == {'kind': 'base', 'amount': 90000.0}
    assert not datos_zip.excluded('data/' + ofertas._terms_path().name)
    # the terms stay reachable after «Borrar ahora», and on a Mac that never had the sealed mail (the index is per Mac)
    for gone in ('after_delete', 'other_mac'):
        if gone == 'other_mac':
            ofertas._index_path().unlink()
        h4 = Handler(q={'k': row['key']})
        h4._profiles = h._profiles
        views.show(h4)
        shown = h4.pages[0][1]
        assert 'Términos de una oferta' in shown and 'MXN 78,000 al mes a MXN 90,000 al mes' in shown and 'Borrar ahora' not in shown
    views.choose(h4, {'k': row['key'], 'id': event['id'], 'ask': 'base', 'ask_amount': '95000'})
    assert ofertas.load_terms(row['key'], event['id'])['ask']['amount'] == 95000.0


def test_tu_minimo_comes_from_the_profile_that_scored_the_role(sealed_env, prepared, monkeypatch):  # noqa: F811
    _, row, _ = prepared
    views = make_views(row, Keychain(), monkeypatch)
    monkeypatch.setattr(oferta_ui.core, 'score_row', lambda r, profiles, memo=None: ('', {'profile': 'second'}))
    h = Handler()
    h._profiles = lambda: [('first', {'comp': {'hard_floor': 500000, 'currency': 'MXN'}}),
                           ('second', {'comp': {'hard_floor': 900000, 'currency': 'MXN'}})]
    floor, _, _ = views.references(h, row)
    assert floor == {'yearly': 900000.0, 'currency': 'MXN'}


def stored_events():
    import json
    return json.loads(Path(oferta_ui.mail_replies.EVENTS_PATH).read_text(encoding='utf-8'))


def test_the_confirmed_reply_by_date_becomes_the_roles_deadline(sealed_env, prepared, monkeypatch):  # noqa: F811
    _, row, _ = prepared
    keychain = Keychain()
    views = make_views(row, keychain, monkeypatch)
    event = {**EVENT, 'key': row['key']}
    ofertas.keep(event, OFFER, keychain, TODAY)
    views.confirm(Handler(), {'k': row['key'], 'id': event['id'], **good_form(), 'reply_by': '2027-01-15'})
    found = [e for e in stored_events() if e.get('id') == 'fecha-oferta:' + row['key']]
    assert len(found) == 1 and found[0]['on'] == 'deadline' and found[0]['date'] == '2027-01-15'
    views.confirm(Handler(), {'k': row['key'], 'id': event['id'], **good_form(), 'reply_by': '2027-01-20'})
    assert [e['date'] for e in stored_events() if e.get('id') == 'fecha-oferta:' + row['key']] == ['2027-01-20']


def test_an_ask_before_confirming_terms_is_refused(sealed_env, prepared, monkeypatch):  # noqa: F811
    _, row, _ = prepared
    keychain = Keychain()
    views = make_views(row, keychain, monkeypatch)
    event = {**EVENT, 'key': row['key']}
    ofertas.keep(event, OFFER, keychain, TODAY)
    h = Handler()
    views.choose(h, {'k': row['key'], 'id': event['id'], 'ask': 'base', 'ask_amount': '90000'})
    assert h.flashes == [('err', 'Confirma primero los términos de la oferta.')]
