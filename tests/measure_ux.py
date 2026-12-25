#!/usr/bin/env python3
"""Export deterministic synthetic screens for browser measurements.

Run once per revision: python3 tests/measure_ux.py baseline|final [OUT_DIR]
Output stays in ignored data/ux-review unless OUT_DIR is given; credentials are stubbed before imports.
Use chrome-devtools-axi on the exported HTML at 360×780 and 1440×900.
"""
from html import unescape
import json
import os
from pathlib import Path
import random
import re
import sys
import threading
import urllib.parse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests import bench_screens as bench


def save(b, dest, name, url):
    status, _, html = b.get(url)
    assert status == 200, (name, status)
    target = dest / (name + '.html')
    target.write_text(html)
    assert target.read_text() == html


def has_module(name):
    """The screen exists in the measured revision: app.py no longer imports its modules, so look at the files."""
    return (ROOT / 'tooling' / f'{name}.py').is_file()


def sources_screens(a, b, dest, screens):
    """Fuentes by link: a synthetic report for status lines, then the preview and its unreadable case."""
    from tooling import discover, targets_edit
    from tests.support_discover import fake_client
    companies = [t['company'] for t in targets_edit.read_targets(a.targets_path)]
    report = {'date': bench.TODAY, 'dry_run': False, 'new': [],
              'targets': [{'company': c, 'found': 12, 'kept': i % 5} for i, c in enumerate(companies[2:])],
              'failed': [{'company': companies[0], 'error': 'try later: HTTP 429 (source rate limited)'},
                         {'company': companies[1], 'error': 'HTTP 404'}]}
    os.makedirs(discover.REPORTS_DIR, exist_ok=True)
    Path(discover.REPORTS_DIR, bench.TODAY + '-discovery.json').write_text(json.dumps(report))
    board = json.dumps([{'id': f'r{i}', 'text': title, 'categories': {'location': 'Madrid, Spain'}}
                        for i, title in enumerate(bench.TITLES[:8])]).encode()
    a.client_factory = lambda: fake_client(overrides={
        discover.lever_url('ejemplo'): (200, {}, board),
        'https://empleo.ejemplo.org/': (200, {}, b'<html><a href="/apply">Apply</a></html>')})
    b.post('/fuentes/revisar', {'csrf': b.csrf('/fuentes'), 'url': 'https://empleo.ejemplo.org/'})
    save(b, dest, 'fuentes-no-leida', '/fuentes/nueva')
    b.post('/fuentes/revisar', {'csrf': b.csrf('/fuentes'), 'url': 'https://jobs.lever.co/ejemplo'})
    screens.update({'fuentes-nueva': '/fuentes/nueva',
                    'fuentes-empresa': '/fuentes/empresa?c=' + urllib.parse.quote(companies[0], safe='')})


def in_motion(keys, workflow, app_core):
    """A search with enough going on to fill Proceso and Historial: eleven applications at different stages and ages
    (the oldest overdue), a discard per reason and two roles left for later. Only the synthetic pipeline is touched."""
    import datetime
    today = datetime.date.fromisoformat(bench.TODAY)

    def ago(days):
        return (today - datetime.timedelta(days=days)).isoformat()
    stages = ['Applied', 'Phone Screen', 'Technical', 'Onsite', 'Offer']
    free = [r['key'] for r in app_core.db_rows("SELECT key FROM opportunities WHERE status IS NULL OR status=''")]
    free = [k for k in keys if k in free and k not in keys[60:63]]
    for i, (days, stage) in enumerate([(3, 0), (5, 0), (6, 0), (9, 0), (12, 0), (16, 0), (24, 0), (14, 1), (11, 1), (9, 2), (8, 4)]):
        key = free[30 + i]
        workflow.decide(key, 'To Apply', ago(days + 1))
        workflow.transition(key, 'Applied', 'To Apply', ago(days))
        for n in range(stage):
            workflow.transition(key, stages[n + 1], stages[n], ago(days - n - 1))
    reasons = workflow.DISCARD_REASONS
    for i, key in enumerate(free[10:22]):
        workflow.decide(key, 'Skipped', ago(i % 9), reason=reasons[i % len(reasons)])
    for i, key in enumerate(free[22:24]):
        workflow.decide(key, 'Hold', ago(i), return_on=(today + datetime.timedelta(days=14 - i)).isoformat())


def start(home, port=0):
    """Build the synthetic search under `home` and serve the app over it on loopback (any free port unless `port`).

    Returns the app, a signed-in client, the role keys and the server, which the caller shuts down.
    tests/site_pictures.py photographs the public page's pictures from the same start."""
    bench.isolate(str(home))
    keys = bench.build(str(home), random.Random(7))
    from tooling import app, app_core, workflow, triage
    # The isolated root has no tooling/ folder: the wizard's examples come from this checkout's.
    triage.EXAMPLE_PROFILES_DIR = str(ROOT / 'tooling' / 'profiles')
    triage.EXAMPLE_PROFILE = str(ROOT / 'tooling' / 'targeting_profile.yaml')
    from tooling.daily_schedule import Schedule
    from tests.support_app import Browser
    from tests.support_daily_schedule import FakeLaunchd
    app_core._today = lambda: bench.TODAY
    # These actions only touch the synthetic pipeline (bench.isolate guards it).
    workflow.decide(keys[60], 'To Apply', bench.TODAY)
    workflow.decide(keys[61], 'To Apply', bench.TODAY)
    workflow.transition(keys[61], 'Applied', 'To Apply', bench.TODAY)
    workflow.transition(keys[61], 'Phone Screen', 'Applied', bench.TODAY)
    in_motion(keys, workflow, app_core)
    entry = home / 'entry'
    entry.mkdir(mode=0o700)
    a = app.App(port, str(entry / 'entrada'), targets_path=os.environ['DISCOVER_TARGETS'],
                schedule=Schedule(str(home / 'repo'), str(home / 'LA'), FakeLaunchd()))
    server = a.serve()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    b = Browser(a.port)
    b.get('/entrar?t=' + a.mint_entry())
    return a, b, keys, server


def export(phase, out=None):
    dest = (Path(out) if out else ROOT / 'data' / 'ux-review') / phase
    dest.mkdir(parents=True, exist_ok=False)
    home = dest / 'synthetic'
    home.mkdir()
    a, b, keys, server = start(home)
    from tooling import app_core, second_reader
    screens = {'vacante-decidir': '/vacante?k=' + urllib.parse.quote(keys[62], safe=''),
               'vacante-preparando': '/vacante?k=' + urllib.parse.quote(keys[60], safe=''),
               'vacante-abre': '/vacante?paso=2&k=' + urllib.parse.quote(keys[60], safe=''),
               'vacante-confirma': '/vacante?paso=3&k=' + urllib.parse.quote(keys[60], safe=''),
               'vacante-entrevista': '/vacante?k=' + urllib.parse.quote(keys[61], safe=''),
               'ajustes': '/ajustes', 'caso-listo': '/ajustes/caso-listo', 'perfil': '/perfil', 'comparar': '/comparar',
               'sin-descripcion': '/decidir?vista=sin-descripcion', 'despues': '/?carril=despues', 'banco': '/banco',
               'bienvenida-paso-1': '/bienvenida', 'bienvenida-paso-2': '/bienvenida?paso=2&base=ai-fde',
               'bienvenida-paso-3': '/bienvenida?paso=3&base=ai-fde&pais=CO',
               'inicio': '/', 'en-curso': '/?carril=curso', 'historial': '/historial', 'historial-descartes': '/historial?filtro=desc',
               'biblioteca': '/biblioteca', 'tu-semana': '/embudo', 'por-decidir': '/?carril=decidir', 'decidir-todas': '/decidir'}
    try:
        # Enable only the UI laboratory, when that independent setting exists.
        if hasattr(second_reader, 'set_laboratory'):
            second_reader.set_laboratory(True)
            screens.update({'claude': '/ajustes/claude', 'laboratorio': '/comparar',
                            'telefono': '/ajustes/telefono', 'fuentes': '/fuentes'})
        if has_module('sources'):
            sources_screens(a, b, dest, screens)
        if has_module('sources_rows_ui'):
            screens.update({'fuentes-' + name: '/fuentes?fuente=' + name for name in ('gmail', 'getonboard', 'conexiones', 'alerta')})
        if has_module('grouping'):
            screens['decidir-todas-lugar'] = '/decidir?vista=todas&agrupar=lugar'
        if has_module('survey_ui'):
            # Lo que busco › encuesta and borrador with synthetic answers; the step-3 screen exists only after the path does.
            from tooling import survey
            survey.save_answers(survey.clean({'q_do': '* análisis de datos\nmejora de procesos', 'q_strengths': '* SQL\nPython',
                                              'q_avoid': 'ventas en frío', 'q_learn': 'aprendizaje automático',
                                              'q_salary': '480000', 'q_mode': 'hibrido', 'q_places': 'CDMX'}))
            screens.update({'encuesta': '/perfil/encuesta', 'borrador': '/perfil/borrador'})
            from tooling import fit_review_ui
            if hasattr(fit_review_ui.Views, 'valor'):
                screens['perfil-valor'] = '/perfil/valor'
        for name, url in screens.items():
            save(b, dest, name, url)
        # A role's case as its row opens it (a sheet on the phone): the second row, so the choice is not the default.
        cases = re.findall(r'href="(/decidir\?[^"#]*caso=[^"#]+)#caso"', (dest / 'decidir-todas.html').read_text())
        if cases:
            screens['decidir-caso'] = unescape(cases[min(1, len(cases) - 1)])
            save(b, dest, 'decidir-caso', screens['decidir-caso'])
        if has_module('quadrant'):
            # The fixture has no fit readings: give each scored role synthetic role/strengths/learning
            # parts, in this export only, so the map has points (no reading, key or network involved).
            real = app_core.score_row

            def with_fit(row, profiles, **kw):
                jd, res = real(row, profiles, **kw)
                pick = random.Random(row['key'])
                if pick.random() < .8:
                    res['fit'] = {'status': 'ok', 'maxima': {'role': 30, 'strengths': 25, 'learning': 15},
                                  'parts': {k: round(pick.random(), 3) for k in ('role', 'strengths', 'learning')}}
                return jd, res
            app_core.score_row = with_fit
            from tooling import role_fit
            if hasattr(role_fit, 'set_enabled'):
                role_fit.set_enabled(True)  # the Mapa tab exists only with fit by role on
            screens['decidir-mapa'] = '/decidir?vista=mapa'
            save(b, dest, 'decidir-mapa', screens['decidir-mapa'])
        (dest / 'screens.json').write_text(json.dumps(list(screens)))
        assert json.loads((dest / 'screens.json').read_text()) == list(screens)
        print(dest)
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    export(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
