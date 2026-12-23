import json
import csv
import io
from pathlib import Path
from types import SimpleNamespace
import urllib.parse

import pytest

from tooling import bank
from tests.test_app import running, _key  # noqa: F401
from tests.test_discover import env  # noqa: F401


def test_synthetic_html_drillbank_and_notion_export_preserve_originals(tmp_path):
    folder = tmp_path / 'export'
    folder.mkdir()
    drill = folder / 'DrillBank_v2.html'
    drill.write_text('<html><style>hidden?</style><h2>Leadership</h2><article><h3>Tell me about a team you led?</h3><p>Use STAR</p></article><li>Describe a conflict?</li><script>private question?</script></html>')
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(['Name', 'Tipo', 'Competencia', 'Dificultad', 'Pista', 'Fuente', 'Estado', 'Veces practicada'])
    writer.writerow(['Tell me about a team you led?', 'Behavioral', 'Leadership', 'Medium', 'Use STAR', 'Synthetic', 'New', '0'])
    writer.writerow(['Size a fictional market', 'Case', 'Datos', 'Hard', 'State assumptions', 'Synthetic', 'New', '0'])
    (folder / 'Notion.csv').write_text(text.getvalue())
    originals = {p.name: p.read_bytes() for p in folder.iterdir()}
    records, errors = bank.preview(folder)
    assert not errors
    assert len(records) == 4 and sum(r['duplicate'] for r in records) == 1
    assert not Path(bank.ROOT).exists()  # preview has no writes
    assert bank.accept(records, {r['id'] for r in records}) == 3
    assert bank.accept(records, {r['id'] for r in records}) == 0
    assert originals == {p.name: p.read_bytes() for p in folder.iterdir()}
    case = next(r for r in bank.library() if r['kind'] == 'case')
    assert case['body'] == 'State assumptions' and case['source'].endswith('Notion.csv')
    assert not any('private question' in r['title'] for r in records)


def test_star_pdf_extraction_splitting_and_missing_optional_dependency(tmp_path, monkeypatch):
    pdf = tmp_path / 'STAR.pdf'
    pdf.write_bytes(b'%PDF-synthetic extraction input')
    body = '# Capacity planning\nSituation: demand moved.\nAction: I built a model.\nResult: reduced delays by 12%.\n\n# Client conflict\nSituación: disagreement.\nAcción: I listened.\nResultado: agreement. ‹PH›\n'
    calls = []
    def runner(args, **kw):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout=body.encode())
    records, errors = bank.preview(pdf, runner=runner)
    assert not errors and len(records) == 2 and all(r['kind'] == 'story' for r in records)
    assert calls[0][-2:] == [str(pdf), '-']
    bank.accept(records, {records[0]['id']})
    saved, = bank.library()
    assert not saved['numbers_verified'] and saved['source'] == str(pdf)
    original = bank.path('historias/' + saved['id'] + '.md')
    original.write_text(original.read_text() + '\nHuman edit\n')
    assert bank.accept(records, {records[0]['id']}) == 0
    assert 'Human edit' in original.read_text()
    monkeypatch.setattr(bank.shutil, 'which', lambda _: None)
    monkeypatch.setattr(bank.documents, '_ventana', lambda: None)
    assert 'No pude leer el PDF en este Mac' in bank.preview(pdf)[1][0]  # no pdftotext and no window program
    assert pdf.read_bytes() == b'%PDF-synthetic extraction input'


def test_notion_markdown_star_bullets_and_coverage_prep_learning():
    stories = bank.split_material('# Data project\n- **Situation** — pressure\n- **Action** — planned\n- **Result** — improved 12%', 'synthetic.md')
    other = bank.candidate('story', 'Client', 'Customer story', tags=['cliente'])
    fresh = bank.candidate('story', 'New data', 'New data story', tags=['datos'])
    records = [*stories, other, fresh, bank.candidate('question', 'How do you plan with data?')]
    bank.accept(records, {r['id'] for r in records})
    first = stories[0]
    bank.record_use(first['id'], 'Synthetic Co', '2026-12-01', 'Muy bien')
    bank.record_use(first['id'], 'Synthetic Co', '2026-12-01', 'Muy bien')
    assert len(next(r for r in bank.library() if r['id'] == first['id'])['uses']) == 1
    prep = bank.preparation({'company': 'Synthetic Co', 'title': 'Data leadership'}, 'uncertainty')
    assert prep['stories'][0]['id'] == fresh['id']
    assert 'ambiguedad' in prep['gaps'] and 'liderazgo' in prep['gaps']
    assert bank.coverage()['datos']['story'] == 2
    assert bank.preparation({'company': 'Different Co', 'title': 'Data'})['stories'][0]['id'] == first['id']


def test_bank_paths_reject_symlink_escape(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    Path(bank.ROOT).mkdir()
    (Path(bank.ROOT) / 'historias').symlink_to(outside)
    r = bank.candidate('story', 'Title', 'body')
    with pytest.raises(ValueError):
        bank.accept([r], {r['id']})
    assert not list(outside.iterdir())


def test_authenticated_bank_import_review_and_role_preparation(running, tmp_path):
    b = running.browser
    assert b.get('/banco', cookie=False)[0] == 403
    assert b.post('/banco/agregar', {})[0] == 403
    csrf = b.csrf('/banco')
    from tests.test_recordings import raw_upload
    body = b'# Leadership story\nSituation: pressure\nAction: led the team\nResult: solved it'
    status, answer = raw_upload(b, '/banco/subir?nombre=synthetic.md&tipo=auto', body, csrf)
    assert status == 200 and json.loads(answer)['url'] == '/banco/revisar'
    status, _, page = b.get('/banco/revisar')
    assert status == 200 and 'Revisar importación' in page
    import re
    revision = re.search(r'name="revision" value="([^"]+)"', page).group(1)
    record = running.app.sessions[next(iter(running.app.sessions))]['bank_import'][1][0]
    assert not bank.library()
    assert b.post('/banco/aceptar', dict(csrf=csrf, revision='stale'))[0] == 400
    b.post('/banco/aceptar', {'csrf': csrf, 'revision': revision, 'item_' + record['id']: 'si'})
    assert len(bank.library()) == 1
    assert 'Cifras pendientes' in b.get('/banco')[2]
    key = _key(running, 'Senior Program Manager, Operations')
    assert 'Preparar entrevista con tus historias' in b.get('/vacante?k=' + urllib.parse.quote(key))[2]
    assert 'Prepara esto' in b.get('/preparar?k=' + urllib.parse.quote(key))[2]
    assert b.get('/preparar?k=missing')[0] == 404
    b.post('/banco/agregar', dict(csrf=csrf, tipo='question', titulo='<script>Question?</script>', texto='', temas='datos'))
    assert '&lt;script&gt;Question?' in b.get('/banco')[2]


def test_bank_import_takes_no_path_from_the_browser(running, tmp_path, monkeypatch):
    # tooling/app.sh runs the app from the project root; here that working folder holds a readable story.
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'notes.md').write_text('# Private story\nSituation: s\nAction: a\nResult: r')
    read = []
    monkeypatch.setattr(bank, 'extract', lambda file, runner=None: read.append(file) or '')
    b = running.browser
    csrf = b.csrf('/banco')
    for form in ({'csrf': csrf}, {'csrf': csrf, 'ruta': str(tmp_path)}):
        assert b.post('/banco/importar', form)[0] == 404
    assert not read
    assert not any('bank_import' in s for s in running.app.sessions.values())
    with pytest.raises(ValueError, match='Elige un archivo o carpeta'):
        bank.preview('')
    assert not read


STORY = ('S: El cierre mensual tardaba 12 días. A: Automaticé conciliaciones con SQL y Python y coordiné a finanzas. '
         'R: Bajó a 5 días y se redujeron errores 40%.')


def _edit_link(page, title):
    import re
    found = re.search(r'<b>' + re.escape(title) + r'</b>.*?href="(/banco/editar\?id=[^"]+)">Editar o borrar</a>', page, re.S)
    return found and found.group(1)


def test_a_story_keeps_only_the_themes_the_person_wrote(running):
    # «errores» used to add fracaso and «Automaticé» automatizacion to a story saved with «datos».
    b = running.browser
    csrf = b.csrf('/banco')
    page = b.get('/banco')[2]
    assert 'name="temas" value=""' in page and 'Hunter usa estos: liderazgo' in page
    b.post('/banco/agregar', dict(csrf=csrf, tipo='story', titulo='Reduje el tiempo de cierre mensual', texto=STORY, temas='Datos, datos'))
    saved, = bank.library()
    assert saved['themes'] == ['datos']
    assert '<span class=chip>Datos</span>' in b.get('/banco')[2]
    assert bank.coverage()['fracaso']['story'] == 0
    b.post('/banco/agregar', dict(csrf=csrf, tipo='story', titulo='Otra', texto='Otra historia', temas=' , '))
    assert len(bank.library()) == 1
    assert 'Escribe al menos un tema' in b.get('/banco')[2]
    # An import still guesses themes from the text; the person corrects them with Editar.
    assert 'fracaso' in bank.candidate('story', 'Cierre', STORY)['themes']


def test_each_saved_item_can_be_edited_and_deleted(running):
    b = running.browser
    csrf = b.csrf('/banco')
    b.post('/banco/agregar', dict(csrf=csrf, tipo='story', titulo='Reduje el tiempo de cierre mensual', texto=STORY, temas='datos'))
    b.post('/banco/agregar', dict(csrf=csrf, tipo='question', titulo='¿Cómo usas datos para decidir?', texto='', temas='datos'))
    story = next(r for r in bank.library() if r['kind'] == 'story')
    bank.record_use(story['id'], 'Synthetic Co', '2026-12-01', 'Bien')
    page = b.get('/banco')[2]
    link = _edit_link(page, 'Reduje el tiempo de cierre mensual')
    assert link and _edit_link(page, '¿Cómo usas datos para decidir?')

    status, _, form = b.get(link)
    assert status == 200 and 'Editar historia' in form and 'value="datos"' in form and 'Bajó a 5 días' in form
    assert 'Sí, borrar «Reduje el tiempo de cierre mensual»' in form

    # A refused edit keeps what the person typed and changes nothing.
    status, _, refused = b.post('/banco/editar', dict(csrf=csrf, id=story['id'], titulo='Nuevo título', texto='Texto nuevo', temas=''))
    assert status == 200 and 'Escribe al menos un tema' in refused and 'Texto nuevo' in refused
    assert bank.find(story['id'])['title'] == 'Reduje el tiempo de cierre mensual'

    status, headers, _ = b.post('/banco/editar', dict(csrf=csrf, id=story['id'], titulo='Cierre mensual en 5 días',
                                                       texto=STORY + ' Lo usé en dos equipos.', temas='datos, Automatización'))
    assert (status, headers['Location']) == (303, '/banco')
    edited = bank.find(story['id'])
    assert edited['title'] == 'Cierre mensual en 5 días' and edited['body'].endswith('dos equipos.')
    assert edited['themes'] == ['datos', 'automatizacion'] and edited['uses'] == story['uses'] + [
        {'company': 'Synthetic Co', 'date': '2026-12-01', 'outcome': 'Bien'}]
    assert not edited['numbers_verified']
    # The same text added again is still known by its first id: no duplicate, and the edit stays.
    assert bank.accept([story], {story['id']}) == 0 and bank.find(story['id'])['title'] == 'Cierre mensual en 5 días'

    question = next(r for r in bank.library() if r['kind'] == 'question')
    b.post('/banco/editar', dict(csrf=csrf, id=question['id'], titulo='¿Cómo decides con datos?', texto='', temas='datos, influencia'))
    assert bank.find(question['id'])['title'] == '¿Cómo decides con datos?'
    assert bank.find(question['id'])['themes'] == ['datos', 'influencia']

    status, headers, _ = b.post('/banco/borrar', dict(csrf=csrf, id=story['id']))
    assert (status, headers['Location']) == (303, '/banco')
    assert 'Borrado: «Cierre mensual en 5 días»' in b.get('/banco')[2]
    assert not bank.path('historias/' + story['id'] + '.md').exists()
    b.post('/banco/borrar', dict(csrf=csrf, id=question['id']))
    assert bank.library() == []
    assert b.get(link)[0] == 303
    assert 'ya lo borraste' in b.get('/banco')[2]
    assert b.post('/banco/borrar', dict(id=question['id']))[0] == 403  # no CSRF token, no delete


def test_editing_an_imported_case_keeps_its_hint_field():
    case = bank.candidate('case', 'Size a fictional market', 'State assumptions', 'Notion.csv', hint='State assumptions')
    bank.accept([case], {case['id']})
    bank.update(case['id'], 'Size a market', 'State assumptions first', ['datos'], 'Assumptions, then math')
    saved = bank.find(case['id'])
    assert (saved['hint'], saved['source'], saved['themes']) == ('Assumptions, then math', 'Notion.csv', ['datos'])
    bank.update(case['id'], 'Size a market', 'State assumptions first', ['datos'])
    assert bank.find(case['id'])['hint'] == 'Assumptions, then math'
    with pytest.raises(ValueError, match='No encuentro'):
        bank.update('missing', 'x', 'y', ['datos'])
    with pytest.raises(ValueError, match='No encuentro'):
        bank.remove('missing')
