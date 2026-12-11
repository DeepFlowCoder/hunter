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
