import datetime as dt
import io
import json
import re
import threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import pytest

from tooling import documents, drafting, evaluator, interview_coach as coach, recordings as rec, second_reader as sr, triage
from tooling import app_core, cards_html, providers
from tooling.process_lock import ProcessLock
from tooling import failures, pipeline_db, providers
from tests.test_app import running, _key, Browser  # noqa: F401
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401
from tests.test_drafting import drafted, Store, OUTPUT, VARIANT, setup_material, finish_claude  # noqa: F401
from tests.test_recordings import ready, segments
from tests.test_second_reader import JD, ask, score, _daily_env
from tests.test_triage import make_profile


@pytest.mark.parametrize('status,kind,retries', [(429, 'http', True), (529, 'http', True),
    (None, 'timeout', True), (400, 'http', False), (401, 'http', False), (500, 'http', False),
    (None, 'network', False)])
def test_only_automatic_transients_retry_without_lock(tmp_path, status, kind, retries):
    lock = ProcessLock(str(tmp_path / 'app.lock'))
    calls, sleeps = [], []
    def api(text, key, **kwargs):
        assert lock.depth == 0
        calls.append(text)
        if len(calls) == 1:
            raise coach.APIError(kind, 'synthetic failure', status=status)
        kwargs['usage'].update(input_tokens=31, output_tokens=17)
        return json.dumps({'profiles': []})
    def sleep(delay):
        assert lock.depth == 0
        sleeps.append(delay)
    caller = sr.Caller(keychain=Store(), api=api, lock=lock, automatic=True, sleep=sleep, jitter=lambda: .25)
    answer = ask(caller)
    assert len(calls) == (2 if retries else 1)
    assert sleeps == ([1.25] if retries else [])
    assert (answer is not None) == retries
    entries = list(sr._usage_entries())
    assert len(entries) == len(calls) and entries[0]['ok'] is False
    assert all(e['via'] == 'evaluador' and e['elapsed_ms'] >= 0 for e in entries)
    assert sr.daily_usage()['reserved_usd'] == 0


def test_retry_after_and_existing_two_failure_breaker():
    calls, sleeps = [], []
    def api(*args, **kwargs):
        calls.append(1)
        error = coach.APIError('http', 'synthetic', status=429)
        error.details['retry_after'] = 4
        raise error
    caller = sr.Caller(keychain=Store(), api=api, automatic=True, sleep=sleeps.append, jitter=lambda: 0)
    for _ in range(4):
        assert ask(caller) is None
    assert len(calls) == 2 and sleeps == [4]
    assert caller.consecutive_failed == 2 and caller.calls == caller.failed == 2


def test_long_retry_after_defers_and_manual_calls_do_not_retry():
    calls = []
    def api(*args, **kwargs):
        calls.append(1)
        error = coach.APIError('http', 'synthetic', status=529)
        error.details['retry_after'] = 90
        raise error
    for automatic in (False, True):
        caller = sr.Caller(keychain=Store(), api=api, automatic=automatic,
                           sleep=lambda _: pytest.fail('no long or manual retry'))
        ask(caller)
    assert len(calls) == 2


def test_money_budget_reserves_concurrently_and_settles_only_second_reader(monkeypatch):
    sr.set_daily_budget('0.01')
    with ThreadPoolExecutor(max_workers=8) as pool:
        reserve = lambda text: sr._reserve_call(text, system=evaluator.SYSTEM, schema=evaluator.SCHEMA)  # noqa: E731
        results = list(pool.map(reserve, ['synthetic'] * 8))
    accepted = [token for token, _ in results if token]
    assert len(accepted) == 2  # each conservatively reserves the output ceiling
    assert sr.daily_usage()['reserved_usd'] <= .01
    for token in accepted:
        sr._release_call(token)
    sr._log_usage({'input_tokens': 1000, 'output_tokens': 200}, sr.MODEL, True, via='evaluador')
    sr._log_usage({'input_tokens': 999999, 'output_tokens': 999999}, rec.MODEL, True, via='coaching')
    budget = sr.daily_usage()
    assert budget['usd'] == pytest.approx(.0002) and budget['calls'] == 1
    assert sr.month_usage()['calls'] == 2
    assert sr._reserve_call('synthetic', system=evaluator.SYSTEM, schema=evaluator.SCHEMA)[0]
    monkeypatch.setattr(sr, 'MODEL', 'unknown-model')
    assert sr._reserve_call('synthetic', system=evaluator.SYSTEM, schema=evaluator.SCHEMA) == (None, 'unpriced')


def test_budget_has_no_twenty_call_cap_and_caches_do_not_reserve_again():
    calls = []
    def api(*args, **kwargs):
        calls.append(1)
        kwargs['usage'].update(input_tokens=1, output_tokens=1)
        return json.dumps({'profiles': []})
    caller = sr.Caller(keychain=Store(), api=api)
    for _ in range(25):
        assert ask(caller) == {}
    assert caller.calls == 25 and sr.daily_usage()['calls'] == 25
    assert score(caller)['fit']['status'] == 'no_evidence'
    spent = sr.daily_usage()['usd']
    sr.set_daily_budget('0')
    assert score(sr.Caller(keychain=Store(), api=api))['fit']['status'] == 'no_evidence'
    assert len(calls) == 26 and sr.daily_usage()['usd'] == spent


def test_midnight_accounts_an_inflight_call_to_its_start_day(monkeypatch):
    started_day = dt.date.today().isoformat()
    class Tomorrow(dt.date):
        @classmethod
        def today(cls):
            return super().today() + dt.timedelta(days=1)
    def api(*args, **kwargs):
        monkeypatch.setattr(sr.dt, 'date', Tomorrow)
        kwargs['usage'].update(input_tokens=1000, output_tokens=200)
        return json.dumps({'profiles': []})
    assert ask(sr.Caller(keychain=Store(), api=api)) == {}
    assert sr.daily_usage()['usd'] == 0 and sr.daily_usage()['reserved_usd'] == 0
    assert list(sr._usage_entries())[0]['budget_day'] == started_day


def test_budget_defers_rules_and_reads_them_on_another_day(env, monkeypatch):
    _daily_env(env)
    sr.set_daily_budget('0')
    store, calls = Store(), []
    def api(*args, **kwargs):
        calls.append(1)
        kwargs['usage'].update(input_tokens=1000, output_tokens=200)
        return json.dumps({'profiles': []})
    result = triage.run_daily([('test', make_profile())], caller=sr.Caller(keychain=store, api=api))
    assert len(result['scored']) > 2 and not calls and not store.calls
    eligible = [row for row in result['scored'] if row['result']['fit']['status'] == 'pending']
    assert eligible
    budget = sr.daily_usage()
    assert len(budget['pending']) == len(eligible)
    assert 'por presupuesto insuficiente' in cards_html.second_box_html('csrf')
    sr.set_daily_budget('0.01')
    # Nearly the whole budget was already spent today, including a failed call.
    sr._log_usage({'input_tokens': 90000, 'output_tokens': 0}, sr.MODEL, False, via='evaluador')
    res = triage.score_jd_multi(JD, company='Fictional Co', title='Delivery Lead', location='', profiles=[('test', make_profile())],
                                role_key='role-1', caller=sr.Caller(keychain=store, api=api))
    assert res['fit']['status'] == 'pending'
    class Tomorrow(dt.date):
        @classmethod
        def today(cls):
            return super().today() + dt.timedelta(days=1)
    monkeypatch.setattr(sr.dt, 'date', Tomorrow)
    result = triage.run_daily([('test', make_profile())], caller=sr.Caller(keychain=store, api=api))
    assert len(calls) == len(eligible)  # all that fit, no per-run count cap
    assert sr.daily_usage()['pending'] == {} and sr.daily_usage()['limit_usd'] == .01


def test_budget_form_is_authenticated_validated_and_csrf_checked(running):
    b = running.browser
    assert b.post('/perfil/presupuesto', {'usd': '2'})[0] == 403
    csrf = b.csrf('/perfil')
    for invalid in ('-1', 'nan', 'inf', '0.001', 'bad'):
        assert b.post('/perfil/presupuesto', {'csrf': csrf, 'usd': invalid})[0] == 303
        assert sr.daily_usage()['limit_usd'] == sr.DEFAULT_DAILY_USD
    assert b.post('/perfil/presupuesto', {'csrf': csrf, 'usd': '2.50'})[0] == 303
    assert sr.daily_usage()['limit_usd'] == 2.5
    assert 'name=usd min=0 step=0.01 value="2.50"' in b.get('/ajustes/claude')[2]
    assert b.post('/perfil/presupuesto', {'csrf': csrf, 'centavos': '125'})[0] == 303
    assert sr.daily_usage()['limit_usd'] == 1.25


@pytest.mark.parametrize('stale', [False, True])
def test_draft_post_returns_during_network_other_requests_work_and_stale_source_is_rejected(running, monkeypatch, stale):
    b, started, release = running.browser, threading.Event(), threading.Event()
    key = _key(running, 'Senior Program Manager, Operations')
    csrf = b.csrf()
    b.post('/disposicion', dict(csrf=csrf, k=key, d='aplicar', volver='/'))
    row = app_core.find_row(key, running.targets)
    setup_material(row)
    (running.tmp_path / 'cv-variants' / 'Program-Regulated.md').write_text(VARIANT)
    page = b.post('/borrador/revisar', dict(csrf=csrf, k=key, tipo='application'))[2]
    revision = re.search(r'name="revision" value="([^"]+)"', page)[1]
    monkeypatch.setattr(coach, 'api_key', lambda _: 'synthetic-test-credential')
    def api(text, key, **kwargs):
        assert running.app.lock.depth == 0 and kwargs['timeout'] == 240
        started.set()
        assert release.wait(3)
        kwargs['usage'].update(input_tokens=19, output_tokens=13)
        return json.dumps(OUTPUT)
    monkeypatch.setattr(coach, 'call_api', api)
    form = dict(csrf=csrf, k=key, tipo='application', revision=revision, confirmo='si')
    try:
        assert b.post('/borrador/redactar', form)[1]['Location'] == '/claude'
        assert started.wait(2)
        page = b.get('/claude')[2]
        assert 'Redactando con Claude...' in page and 'location.reload()' in page
        assert b.get('/perfil')[0] == 200
        assert b.post('/perfil/presupuesto', dict(csrf=csrf, usd='1'))[0] == 303
        assert b.post('/borrador/redactar', form)[1]['Location'] != '/claude'  # review consumed
        assert b.get('/claude', cookie=False)[0] == 403
        other = Browser(running.app.port)
        other.get('/entrar?t=' + running.app.mint_entry())
        assert other.get('/claude')[1]['Location'] == '/'
        if stale:
            with running.app.lock:
                master = documents.CV_ROOT / 'maestro.md'
                master.write_text(master.read_text() + '\nSynthetic correction.\n')
    finally:
        release.set()
    url = finish_claude(running)
    assert bool(drafting.drafts(row)) != stale
    page = b.get(url)[2]
    assert ('Revisa de nuevo' in page) if stale else ('Qué cambió' in page)
    entry = list(sr._usage_entries())[0]
    assert entry['via'] == 'borrador' and entry['input_tokens'] == 19


@pytest.mark.parametrize('failure', [False, True])
def test_coaching_background_single_attempt_and_plain_failure(running, monkeypatch, failure):
    b, started, release = running.browser, threading.Event(), threading.Event()
    key = _key(running, 'Senior Program Manager, Operations')
    csrf = b.csrf()
    b.post('/disposicion', dict(csrf=csrf, k=key, d='aplicar', volver='/'))
    row, session = ready((None, app_core.find_row(key, running.targets), None))
    monkeypatch.setattr(coach, 'local_names', lambda _: [])
    page = b.post('/grabaciones/privacidad', dict(csrf=csrf, k=key, sesion=session, nombres=''))[2]
    revision = re.search(r'name="revision" value="([^"]+)"', page)[1]
    monkeypatch.setattr(coach, 'api_key', lambda _: 'synthetic-test-credential')
    calls = []
    def api(text, key, **kwargs):
        assert running.app.lock.depth == 0 and kwargs['timeout'] == 90
        calls.append(1)
        started.set()
        assert release.wait(3)
        if failure:
            raise coach.APIError('http', 'synthetic safe diagnostic', status=401)
        kwargs['usage'].update(input_tokens=23, output_tokens=11)
        return '<script>untrusted</script> Practica.'
    monkeypatch.setattr(coach, 'call_api', api)
    try:
        assert b.post('/grabaciones/coaching', dict(csrf=csrf, k=key, sesion=session, revision=revision, confirmo='si'))[1]['Location'] == '/claude'
        assert started.wait(2)
        assert 'Evaluando entrevista con Claude' in b.get('/claude')[2]
        assert b.get('/perfil')[0] == 200
    finally:
        release.set()
    page = b.get(finish_claude(running))[2]
    assert len(calls) == 1
    assert ('rechazó la clave' in page) if failure else ('&lt;script&gt;untrusted' in page)
    entry = list(sr._usage_entries())[0]
    assert entry['via'] == 'coaching' and entry['ok'] != failure
    if failure:
        assert entry['error']['status'] == 401 and entry['input_tokens'] == 0
    else:
        assert entry['input_tokens'] == 23


def test_a_transport_called_without_an_argument_leaves_its_trace_and_never_reads_as_a_rejected_answer(drafted,
                                                                                                    monkeypatch):
    """Bug guard: a transport called without an argument it requires raised a TypeError that read as «La respuesta de
    Claude no se pudo usar» and left no trace; it names Hunter's own failure and its traceback reaches the failure log."""
    _, row, result = drafted
    sr.set_selection('borradores', 'deepseek', 'deepseek-flash')
    snapshot = drafting.preview(row, result, 'application')

    def transport(text, key, opener=None, *, reasoning, **kw):  # an argument no caller sends
        pytest.fail('a transport missing an argument never runs')
    monkeypatch.setattr(providers, '_call_deepseek', transport)
    with pytest.raises(coach.APIError) as failure:
        drafting.draft(row, result, 'application', snapshot, True, TODAY, keychain=Store())
    assert str(failure.value) == ('No pude consultar DeepSeek. Hunter falló antes de recibir la respuesta; '
                                  'la falla quedó anotada en su registro. (internal) No se guardó nada.')
    log = (Path(pipeline_db.DB).parent / failures.LOG_NAME).read_text(encoding='utf-8')
    assert '[model call borrador]' in log and "missing 1 required keyword-only argument: 'reasoning'" in log
    entry = list(sr._usage_entries())[-1]
    assert entry['ok'] is False and entry['provider'] == 'deepseek' and entry['error']['kind'] == 'internal'
    assert drafting.drafts(row) == []


def test_an_answer_the_mac_rejects_stays_an_unusable_answer_with_no_trace(drafted):
    _, row, result = drafted
    snapshot = drafting.preview(row, result, 'application')
    with pytest.raises(coach.APIError) as failure:
        drafting.draft(row, result, 'application', snapshot, True, TODAY, keychain=Store(),
                       api=lambda text, key, **kw: json.dumps({'cv_changes': [], 'cover_note': []}))
    assert failure.value.details['kind'] == 'invalid_response' and 'no se pudo usar' in str(failure.value)
    assert not (Path(pipeline_db.DB).parent / failures.LOG_NAME).exists()
    assert drafting.drafts(row) == []


def test_coaching_cannot_save_over_a_concurrent_transcript_correction(prepared, tmp_path):
    row, session = ready(prepared)
    snapshot = coach.preview(row, session, [], detector=lambda _: [])
    lock = ProcessLock(str(tmp_path / 'app.lock'))
    def api(*args, **kwargs):
        assert lock.depth == 0
        with lock:
            data = segments()
            data[1]['text'] = 'A corrected synthetic answer.'
            rec.save_segments(row, session, data)
        return 'Stale feedback.'
    with pytest.raises(ValueError, match='Revisa de nuevo'):
        coach.coach(row, session, snapshot, True, keychain=Store(), api=api, lock=lock)
    assert not rec.file(row, session, 'coaching.md').exists()


# DeepSeek has no server-side schema mode, so a JSON object without a required field is an answer it can send.
REJECTED_DRAFT = json.dumps({'cv_changes': [], 'cover_note': []})


@pytest.mark.parametrize('provider,model,answer,service', [
    ('deepseek', 'deepseek-flash',
     {'choices': [{'finish_reason': 'stop', 'message': {'content': REJECTED_DRAFT}}],
      'usage': {'prompt_tokens': 3120, 'completion_tokens': 41}}, 'DeepSeek'),
    ('anthropic', 'claude-sonnet-5-5',
     {'content': [{'type': 'text', 'text': REJECTED_DRAFT}], 'stop_reason': 'end_turn',
      'usage': {'input_tokens': 3120, 'output_tokens': 41}}, 'Claude')])
def test_an_answer_the_mac_rejects_names_the_provider_that_sent_it(drafted, provider, model, answer, service):
    """Bug guard: a draft answer that fails the Mac's check names the provider that sent it, never Claude for DeepSeek."""
    _, row, result = drafted
    sr.set_selection('borradores', provider, model)
    snapshot = drafting.preview(row, result, 'application')
    sent = []

    def wire(request, timeout):
        sent.append(request.full_url)
        return io.BytesIO(json.dumps(answer).encode())
    with pytest.raises(coach.APIError) as failure:
        drafting.draft(row, result, 'application', snapshot, True, TODAY, keychain=Store(),
                       api=lambda text, key, **kw: providers.call(text, key, wire, **kw))
    assert len(sent) == 1
    assert str(failure.value) == (f'No pude consultar {service}. La respuesta de {service} no se pudo usar. '
                                  '(invalid_response) No se guardó nada.')
    assert drafting.drafts(row) == []

