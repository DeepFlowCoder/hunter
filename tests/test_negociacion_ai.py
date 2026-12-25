"""Model wording of the counteroffer: what leaves, that code inserts every figure, and the gates.

Intent sources: the approved plan's part 5 (use «negociacion», wording only, code inserts the figures, verify_free on
every answer, activation before any key read, about US$0.02 a draft with Sonnet 5.5) and the Vision's rule that a model
never writes a number outside scoring a role. Transports are stand-ins and the Keychain is a stub: no network."""
import json

import pytest

from tooling import negociacion as ng, negociacion_ai as nai, ofertas, providers, second_reader as sr
from tests.support_discover import TODAY
from tests.support_negociacion import good_form, make_views, turn_on_fields
from tests.support_ofertas import EVENT, Handler, Keychain, OFFER
from tests.support_providers import KEY, Store

TERMS = ng.confirm(good_form())
ASK = {'kind': 'base', 'amount': 90000.0}
GOOD = ['Gracias de nuevo por la oferta para {puesto} en {empresa}. Me entusiasma el equipo.',
        'Con la oferta de {sueldo_oferta} al mes, ¿podríamos revisar el sueldo a {sueldo_pedido} al mes? Quedo atento.']


@pytest.fixture(autouse=True)
def isolated(env):
    return env


def api(calls, paragraphs=None):
    def call(text, key, **kw):
        calls.append((text, key))
        kw['usage'].update({'input_tokens': 2400, 'output_tokens': 500})
        return json.dumps({'parrafos': GOOD if paragraphs is None else paragraphs})
    return call


def turn_on():
    sr.set_selection(nai.USE, 'anthropic', 'claude-sonnet-5-5')
    nai.activate('anthropic', 'claude-sonnet-5-5', TODAY)


def test_a_draft_costs_about_two_cents_with_sonnet_and_spends_the_daily_budget():
    assert providers.estimate(nai.USE, 'anthropic', 'claude-sonnet-5-5') == pytest.approx(0.02)
    assert sr.selection(nai.USE) == {'provider': 'anthropic', 'model': 'claude-sonnet-5-5'}
    assert nai.USE in sr.BUDGET_VIAS


def test_the_request_names_the_terms_and_the_ask_but_carries_no_figure_and_no_name():
    text = nai.envelope(TERMS, ASK, 'es')
    assert 'PIDE: subir el sueldo base a {sueldo_pedido}' in text and 'Bono: confirmado' in text
    assert not any(ch.isdigit() for ch in text)
    for private in ('78', '90', 'Example Co', 'Senior Planner', 'MXN'):
        assert private not in text


def test_code_inserts_every_figure_and_the_model_cannot_add_its_own():
    kept, dropped = nai.compose(GOOD, TERMS, ASK, company='Example Co', title='Senior Planner')
    assert dropped == 0
    assert ' '.join(kept) == ('Gracias de nuevo por la oferta para Senior Planner en Example Co. Me entusiasma el equipo. '
                              'Con la oferta de MXN 78,000 al mes, ¿podríamos revisar el sueldo a MXN 90,000 al mes? Quedo atento.')
    sneaky = GOOD + ['Otra empresa me ofrece 120 mil, así que {sueldo_pedido} es justo.', 'Mira https://example.com/oferta {sueldo_pedido}.',
                     'Pido {bono_extra} también.', 'Necesito {vacaciones_pedidas} días.']
    kept, dropped = nai.compose(sneaky, TERMS, ASK, company='Example Co', title='Senior Planner')
    assert dropped == 4 and 'Otra empresa' not in ' '.join(kept) and 'https' not in ' '.join(kept) and '{' not in ' '.join(kept)


def test_a_draft_that_does_not_ask_for_what_was_chosen_is_refused_whole():
    with pytest.raises(nai.Unavailable, match='no redactó el mensaje que pediste'):
        nai.compose(['Gracias por la oferta de {sueldo_oferta}.'], TERMS, ASK, company='Example Co', title='Senior Planner')


def test_no_key_is_read_and_nothing_is_sent_before_the_person_turns_it_on():
    store, calls = Store(), []
    with pytest.raises(nai.Unavailable, match='Todavía no enciendes'):
        nai.draft(TERMS, ASK, 'es', company='Example Co', title='Senior Planner', keychain=store, api=api(calls))
    assert calls == []
    turn_on()
    out = nai.draft(TERMS, ASK, 'es', company='Example Co', title='Senior Planner', keychain=store, api=api(calls), today=TODAY)
    assert len(calls) == 1 and calls[0][1] == KEY and out['dropped'] == 0 and 'MXN 90,000 al mes' in ' '.join(out['paragraphs'])
    assert sum(1 for e in sr._usage_entries() if e.get('via') == 'negociacion') == 1


def test_a_draft_the_daily_budget_cannot_cover_sends_nothing_and_reads_no_key():
    turn_on()
    sr.set_daily_budget(0)
    calls, reads = [], []

    class Watching(Store):
        def get(self, *a, **kw):
            reads.append(a)
            return super().get(*a, **kw)
    with pytest.raises(nai.Unavailable, match='presupuesto diario'):
        nai.draft(TERMS, ASK, 'es', company='Example Co', title='Senior Planner', keychain=Watching(), api=api(calls))
    assert calls == [] and reads == []
    sr.set_daily_budget(1.0)
    nai.draft(TERMS, ASK, 'es', company='Example Co', title='Senior Planner', keychain=Store(), api=api(calls))
    assert len(calls) == 1 and sr.daily_usage()['reserved_usd'] == 0


def test_the_role_page_turns_it_on_drafts_and_forgets_a_draft_when_the_ask_changes(sealed_env, prepared, monkeypatch):
    _, row, _ = prepared
    keychain = Keychain()
    views = make_views(row, keychain, monkeypatch)
    event = {**EVENT, 'key': row['key']}
    ofertas.keep(event, OFFER, keychain, TODAY)
    h = Handler(q={'k': row['key']})
    h._profiles = lambda: []
    ident = {'k': row['key'], 'id': event['id']}
    views.confirm(h, {**ident, **good_form()})
    views.choose(h, {**ident, 'ask': 'base', 'ask_amount': '90000'})
    views.write(h, {**ident, 'lang': 'es'})
    assert h.flashes[-1][0] == 'err' and 'Todavía no enciendes' in h.flashes[-1][1]
    drawn = Handler(q={'k': row['key']})
    drawn._profiles = lambda: []
    views.show(drawn)
    views.turn_on(h, turn_on_fields(drawn.pages[0][1]))
    calls = []
    real_draft = nai.draft
    monkeypatch.setattr(nai, 'draft', lambda *a, **k: real_draft(*a, **k, keychain=Store(), api=api(calls)))
    views.write(h, {**ident, 'lang': 'es'})
    page = Handler(q={'k': row['key']})
    page._profiles = lambda: []
    views.show(page)
    assert len(calls) == 1 and 'MXN 90,000 al mes' in page.pages[0][1] and 'las cifras las puso Hunter' in page.pages[0][1]
    views.choose(h, {**ident, 'ask': 'base', 'ask_amount': '95000'})
    again = Handler(q={'k': row['key']})
    again._profiles = lambda: []
    views.show(again)
    assert 'las cifras las puso Hunter' not in again.pages[0][1]


def test_a_figure_spelled_out_in_words_is_dropped_like_a_digit():
    words = GOOD + ['¿Sería posible un diez por ciento más?', 'Dos semanas más me ayudarían.', 'Could you add ten percent?', 'Un día para pensarlo.']
    kept, dropped = nai.compose(words, TERMS, ASK, company='Example Co', title='Senior Planner')
    assert dropped == 3 and 'diez' not in ' '.join(kept) and 'Dos semanas' not in ' '.join(kept) and 'ten percent' not in ' '.join(kept)
    assert 'Un día para pensarlo.' in kept


def test_a_draft_whose_only_sentence_with_the_ask_is_dropped_by_the_checks_is_refused():
    with pytest.raises(nai.Unavailable, match='no redactó el mensaje que pediste'):
        nai.compose(['Gracias por la oferta de {sueldo_oferta}.', 'Mira https://example.com y sube a {sueldo_pedido}.'],
                    TERMS, ASK, company='Example Co', title='Senior Planner')


def test_a_digit_the_model_wrote_is_dropped_even_when_it_matches_a_figure_code_would_insert():
    typed = GOOD + ['Pido MXN 90,000 al mes por esa razón.']
    kept, dropped = nai.compose(typed, TERMS, ASK, company='Example Co', title='Senior Planner')
    assert dropped == 1 and 'por esa razón' not in ' '.join(kept)


@pytest.mark.parametrize('sentence', ['Veinticinco días me ayudarían.', 'Dieciséis días me ayudarían.', 'Necesito doscientos mil.',
                                      'Pido quinientos más.', 'I would like seventeen days.', 'Nineteen would be fine.',
                                      'Una docena de días.', 'Veintiuno es poco.'])
def test_every_family_of_number_words_is_dropped(sentence):
    kept, dropped = nai.compose(GOOD + [sentence], TERMS, ASK, company='Example Co', title='Senior Planner')
    assert dropped == 1 and sentence not in ' '.join(kept)


def test_a_vacation_ask_is_not_found_inside_an_inserted_salary():
    terms = ng.confirm(good_form(base_amount='150,000'))
    ask = {'kind': 'vacation', 'days': 15}
    with pytest.raises(nai.Unavailable, match='no redactó el mensaje que pediste'):
        nai.compose(['Con {sueldo_oferta} al mes, gracias.', 'Pido {vacaciones_pedidas} días de vacaciones en https://example.com.'],
                    terms, ask, company='Example Co', title='Senior Planner')
