"""Private interview bank and deterministic import. Call writers under app.lock.

Import is preview -> explicit acceptance; source files are never modified.
"""
import copy
import csv
import hashlib
import io
import os
import tempfile
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import subprocess
import unicodedata

import yaml

try:
    import applications as a
    import discover
    import documents
    import state_file
except ImportError:
    from tooling import applications as a, discover, documents, state_file

ROOT = Path(os.environ.get('BANK_DIR') or Path(discover.ROOT) / 'data' / 'banco')
THEMES = {
    'liderazgo': ('leadership', 'leader', 'lider', 'team', 'equipo'),
    'conflicto': ('conflict', 'conflicto', 'disagree', 'desacuerdo'),
    'datos': ('data', 'datos', 'sql', 'planning', 'planeacion', 'metric'),
    'fracaso': ('failure', 'failed', 'mistake', 'fracaso', 'error'),
    'ambiguedad': ('ambigu', 'uncertain', 'incertidumbre'),
    'influencia': ('influenc', 'stakeholder', 'convencer'),
    'cliente': ('customer', 'client', 'usuario'),
    'automatizacion': ('automat', 'agent', 'deployment', 'llm'),
}
KINDS = {'story': 'historias', 'case': 'casos', 'question': 'preguntas'}
MAX_SOURCE = 8_000_000


def norm(text):
    text = unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', text).strip()


def themes(text):
    text = norm(text)
    return [key for key, words in THEMES.items() if any(word in text for word in words)]


def identity(kind, text):
    return hashlib.sha256((kind + ':' + norm(text)).encode()).hexdigest()[:20]


def path(relative):
    return a._inside(Path(ROOT) / relative, ROOT)


def write(relative, text):
    target = path(relative)
    private_write(target, text)


def private_write(target, text):
    state_file.write(target, text)


_headers = {}  # a story's YAML header -> its parsed record: PyYAML dominates a screen that reads the bank many times


def library():
    out = []
    for kind in ('story', 'case'):
        directory = path(KINDS[kind])
        if not directory.exists():
            continue
        for candidate in sorted(directory.glob('*.md')):
            text = path(candidate.relative_to(ROOT)).read_text(encoding='utf-8')
            if text.startswith('---\n'):
                _, header, body = text.split('---\n', 2)
                parsed = _headers.get(header)
                if parsed is None:
                    parsed = yaml.safe_load(header)
                    if len(_headers) > 500:
                        _headers.clear()
                    _headers[header] = parsed
                record = copy.deepcopy(parsed)
                out.append({**record, 'kind': kind, 'body': body.strip()})
    questions = path('preguntas.yaml')
    if questions.exists():
        out.extend(yaml.safe_load(questions.read_text(encoding='utf-8')) or [])
    return out


def named_themes(text):
    """The themes a person wrote, comma separated, in the stored spelling (no accents, lowercase)."""
    return list(dict.fromkeys(norm(x) for x in str(text).split(',') if norm(x)))


def candidate(kind, title, body='', source='', tags=(), hint='', detect=True):
    # detect=False keeps exactly `tags`: keyword detection is a guess («errores» reads as fracaso),
    # fine for an import the person reviews, wrong for themes the person typed.
    title, body = title.strip(), body.strip()
    found = themes(title + ' ' + body) if detect else []
    return {'id': identity(kind, title if kind == 'question' else body), 'kind': kind,
            'title': title[:300], 'body': body, 'themes': list(dict.fromkeys([*tags, *found])),
            'source': source, 'hint': hint, 'profiles': [], 'uses': [],
            'numbers_verified': False}


def _markdown(record, body):
    return '---\n' + yaml.safe_dump(record, allow_unicode=True, sort_keys=False) + '---\n\n' + body + '\n'


def find(record_id):
    return next((r for r in library() if r['id'] == record_id), None)


def update(record_id, title, body, tags, hint=None):
    """Replace what the person wrote in one saved item; `hint` changes only when given.

    The id, source, uses and pending-figures mark stay: citations and a repeated import still find it by its first id."""
    record = find(record_id)
    if record is None:
        raise ValueError('No encuentro ese material; quizá ya lo borraste.')
    changes = {'title': title.strip()[:300], 'body': body.strip(), 'themes': list(tags)}
    if hint is not None:
        changes['hint'] = hint.strip()
    if record['kind'] == 'question':
        questions = [{**r, **changes} if r['id'] == record_id else r for r in library() if r['kind'] == 'question']
        write('preguntas.yaml', yaml.safe_dump(questions, allow_unicode=True, sort_keys=False))
        return
    record.update(changes)
    kind, text = record.pop('kind'), record.pop('body')
    write(KINDS[kind] + '/' + record_id + '.md', _markdown(record, text))


def remove(record_id):
    record = find(record_id)
    if record is None:
        raise ValueError('No encuentro ese material; quizá ya lo borraste.')
    if record['kind'] == 'question':
        questions = [r for r in library() if r['kind'] == 'question' and r['id'] != record_id]
        write('preguntas.yaml', yaml.safe_dump(questions, allow_unicode=True, sort_keys=False))
    else:
        path(KINDS[record['kind']] + '/' + record_id + '.md').unlink()
    return record


def accept(records, selected):
    known = {r['id'] for r in library()}
    added = 0
    questions = [r for r in library() if r['kind'] == 'question']
    for raw in records:
        if raw['id'] not in selected or raw['id'] in known:
            continue
        record = dict(raw)
        kind = record.pop('kind')
        if kind not in KINDS:
            raise ValueError('Tipo de material desconocido.')
        if kind == 'question':
            questions.append({**record, 'kind': kind})
            write('preguntas.yaml', yaml.safe_dump(questions, allow_unicode=True, sort_keys=False))
        else:
            body = record.pop('body')
            relative = KINDS[kind] + '/' + record['id'] + '.md'
            target = path(relative)
            content = _markdown(record, body)
            # Stable content identity prevents retries from replacing human edits.
            if target.exists():
                continue
            documents._new(target, content.encode())
        known.add(raw['id'])
        added += 1
    return added


class HTMLText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style'}:
            self.skip += 1
        if not self.skip and tag in {'p', 'li', 'tr', 'div', 'h1', 'h2', 'h3', 'h4', 'summary', 'br', 'article'}:
            self.lines.append('\n')

    def handle_endtag(self, tag):
        if tag in {'script', 'style'}:
            self.skip = max(0, self.skip - 1)
        elif not self.skip and tag in {'p', 'li', 'tr', 'div', 'h1', 'h2', 'h3', 'h4', 'summary', 'article'}:
            self.lines.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.lines.append(data)


def extract(file, runner=None):
    file = Path(file)
    if file.stat().st_size > MAX_SOURCE:
        raise ValueError('Un archivo supera 8 MB; exporta una sección más pequeña.')
    ext = file.suffix.lower()
    if ext in {'.md', '.txt', '.csv', '.html', '.htm', '.json'}:
        text = file.read_text(encoding='utf-8-sig')
        if ext in {'.html', '.htm'}:
            parser = HTMLText()
            parser.feed(text)
            return ''.join(parser.lines)
        return text
    if ext == '.docx':
        return documents.text(file)
    if ext == '.pdf':
        binary = shutil.which('pdftotext')
        if binary or runner is not None:
            result = (runner or subprocess.run)([binary or 'pdftotext', '-layout', str(file.resolve()), '-'],
                                                capture_output=True, timeout=30)
            if result.returncode:
                raise ValueError('No pude leer el PDF. Exporta a texto; un escaneo necesita OCR local.')
            return result.stdout.decode('utf-8')
        return _pdf_with_window(file)
    raise ValueError('Usa HTML, CSV/Markdown de Notion, TXT, DOCX o PDF.')


def _pdf_with_window(file):
    """The PDF's text read by the Mac's own reader through Hunter's window program, with no window."""
    program = documents._ventana()
    if not program:
        raise ValueError('No pude leer el PDF en este Mac. Exporta tu CV a texto (Markdown o TXT) o a DOCX.')
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'texto.txt'
        try:
            done = subprocess.run([program, '--texto', str(file.resolve()), str(out)], capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            raise ValueError('El lector de PDF de este Mac tardó demasiado; exporta tu CV a texto o a DOCX.')
        if done.returncode or not out.is_file():
            raise ValueError('No pude leer el PDF. Exporta a texto; un escaneo necesita OCR local.')
        return out.read_text(encoding='utf-8')


def split_material(text, source, kind='auto'):
    """Headings/STAR blocks; preserve uncertain fragments as reviewable candidates."""
    records = []
    blocks = re.split(r'(?m)(?=^#{1,2} )|\f', text)
    for block in blocks:
        lines = [x.strip() for x in block.splitlines() if x.strip()]
        if not lines:
            continue
        star = re.search(r'(?im)(?:^|\*\*|[-•]\s*)(?:situation|situación|situacion|action|acción|accion|result|resultado)\b', block)
        chosen = kind if kind != 'auto' else ('story' if star else 'case' if re.search(r'\b(case|caso)\b', lines[0], re.I) else 'question')
        if chosen in {'story', 'case'}:
            records.append(candidate(chosen, lines[0].lstrip('# '), block, source))
        else:
            for line in lines:
                # Drill banks often include a category heading before the questions.
                if '?' in line or '¿' in line or re.match(r'(?i)^(tell me|describe|give an example|cu[eé]ntame|h[aá]blame)', line):
                    records.append(candidate('question', re.sub(r'^[-*#\d.)\s]+', '', line), source=source))
    return records


def preview(source, kind='auto', runner=None):
    # Path('') is the working folder: the project itself, private data/ included.
    if not str(source).strip():
        raise ValueError('Elige un archivo o carpeta: escribe su ruta en este Mac.')
    source = Path(source).expanduser().resolve()
    if kind not in {'auto', *KINDS} or not source.exists():
        raise ValueError('Elige un archivo o carpeta existente y el tipo de material.')
    files = sorted(source.rglob('*')) if source.is_dir() else [source]
    if len(files) > 500:
        raise ValueError('Elige una carpeta con hasta 500 archivos.')
    records, errors, seen = [], [], {r['id'] for r in library()}
    for file in files:
        if not file.is_file() or file.is_symlink() or file.suffix.lower() not in {'.html', '.htm', '.md', '.txt', '.csv', '.pdf', '.docx', '.json'}:
            continue
        try:
            text = extract(file, runner)
            if file.suffix.lower() == '.csv':
                rows = list(csv.DictReader(io.StringIO(text)))
                found = []
                for row in rows:
                    def field(*names):
                        return next((v or '' for k, v in row.items() if norm(k) in names), '')
                    title = field('name', 'nombre', 'question', 'pregunta', 'title')
                    if not title:
                        continue
                    category = field('tipo', 'type')
                    k = 'case' if norm(category) in {'case', 'caso'} else 'question'
                    found.append(candidate(k, title, field('pista', 'hint', 'estructura') if k == 'case' else '', str(file),
                                           themes(field('competencia', 'competency', 'theme')), field('pista', 'hint')))
            else:
                found = split_material(text, str(file), kind)
            for record in found:
                record['duplicate'] = record['id'] in seen
                seen.add(record['id'])
                records.append(record)
            if not found:
                errors.append(f'{file.name}: no detecté preguntas ni secciones; elige Historia/Caso o exporta a texto.')
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f'{file.name}: {exc}')
    return records, errors


def coverage(records=None):
    records = library() if records is None else records
    return {t: {kind: sum(r['kind'] == kind and t in r.get('themes', []) for r in records)
                for kind in KINDS} for t in THEMES}


def preparation(row, jd='', records=None):
    records = library() if records is None else records
    required = themes(str(row.get('title', '')) + ' ' + jd)
    if not required:
        required = list(THEMES)
    company = norm(row.get('company', ''))
    def rank(record):
        uses = record.get('uses') or []
        repeat = any(norm(u.get('company', '')) == company for u in uses)
        successes = sum(u.get('outcome') in {'Bien', 'Muy bien', 'good'} for u in uses)
        return (not repeat, len(set(record.get('themes', [])) & set(required)), successes)
    stories = sorted([r for r in records if r['kind'] == 'story' and set(required) & set(r.get('themes', []))], key=rank, reverse=True)
    return {'themes': required, 'stories': stories[:4],
            'questions': [r for r in records if r['kind'] == 'question' and set(required) & set(r.get('themes', []))][:8],
            'cases': sorted([r for r in records if r['kind'] == 'case'], key=rank, reverse=True)[:2],
            'gaps': [t for t in required if not any(t in r.get('themes', []) for r in stories)]}


def record_use(story_id, company, date, outcome):
    for record in library():
        if record['id'] == story_id and record['kind'] == 'story':
            use = {'company': company, 'date': date, 'outcome': outcome}
            if use in record['uses']:
                return
            record['uses'].append(use)
            body = record.pop('body')
            record.pop('kind')
            write('historias/' + story_id + '.md', _markdown(record, body))
            return
    raise ValueError('No encuentro esa historia.')
