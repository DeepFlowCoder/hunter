"""Local recording/transcript lifecycle. All mutations require app.lock.

Only coach() has network access. It accepts a reviewed, redacted text snapshot,
never an audio path. Transcription uses an existing local checkpoint only.
"""
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request

try:
    import applications as a
    import bank
    import discover
    import documents
    import interviews
    import retro_watch
    import gmail_alerts
except ImportError:
    from tooling import applications as a, bank, discover, documents, interviews, retro_watch, gmail_alerts

AUDIO = {'.m4a', '.mp3', '.wav', '.mp4', '.webm', '.ogg', '.flac'}
MAX_AUDIO = 256 * 1024 * 1024
KEYCHAIN_SERVICE = 'job-search-as-a-process.anthropic'
KEYCHAIN_ACCOUNT = 'api-key'
MODEL = os.environ.get('INTERVIEW_COACH_MODEL', 'claude-sonnet-4-6')


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _root(row):
    return documents.role_root(row)


def directory(row, session):
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}_[a-zA-Z0-9_-]{1,80}', session or ''):
        raise ValueError('No encuentro esa entrevista.')
    return a._inside(_root(row) / 'Entrevistas' / session, _root(row))


def file(row, session, name):
    return a._inside(directory(row, session) / name, _root(row))


def load(row, session):
    saved = json.loads(file(row, session, '.recording.json').read_text(encoding='utf-8'))
    if saved['key'] != row['key']:
        raise ValueError('Esta grabación pertenece a otra vacante.')
    return saved


def sessions(row):
    root = a._inside(_root(row) / 'Entrevistas', _root(row))
    return sorted([p.parent.name for p in root.glob('*/.recording.json')
                   if load(row, p.parent.name)['key'] == row['key']], reverse=True)


def _save(row, session, saved):
    bank.private_write(file(row, session, '.recording.json'), json.dumps(saved, ensure_ascii=False, indent=2))


def audio_path(saved):
    return a._inside(Path(retro_watch.REC) / saved['audio'], retro_watch.REC)


def receive(row, stream, length, extension, day, round_name, today):
    """Bounded streaming copy. Never trusts a client filename as a path."""
    if extension.lower() not in AUDIO or not 0 < length <= MAX_AUDIO:
        raise ValueError('Elige audio M4A, MP3, WAV, MP4, WebM, OGG o FLAC de hasta 256 MB.')
    if dt.date.fromisoformat(day) > dt.date.fromisoformat(today):
        raise ValueError('La fecha de entrevista está en el futuro.')
    round_name = discover._safe(round_name, 30) or 'entrevista'
    company = discover._safe(row.get('company'), 40)
    destination = a._inside(Path(retro_watch.REC) / company, retro_watch.REC)
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(dir=destination, prefix='.upload-')
    hashed = hashlib.sha256()
    try:
        with os.fdopen(fd, 'wb') as output:
            remaining = length
            while remaining:
                chunk = stream.read(min(remaining, 1024 * 1024))
                if not chunk:
                    raise ValueError('La grabación quedó incompleta; vuelve a seleccionarla.')
                output.write(chunk)
                hashed.update(chunk)
                remaining -= len(chunk)
        if hashlib.sha256(Path(temporary).read_bytes()).hexdigest() != hashed.hexdigest():
            raise OSError('No pude verificar la grabación.')
        session = f'{day}_{round_name}_{digest(row["key"])[:8]}_{hashed.hexdigest()[:12]}'
        relative = company + '/' + session + extension.lower()
        target = a._inside(Path(retro_watch.REC) / relative, retro_watch.REC)
        if target.exists():
            if hashlib.sha256(target.read_bytes()).hexdigest() != hashed.hexdigest():
                raise ValueError('Ya existe otro audio con ese nombre.')
        else:
            os.replace(temporary, target)
            if hashlib.sha256(target.read_bytes()).hexdigest() != hashed.hexdigest():
                raise OSError('No pude verificar el audio guardado.')
        if not file(row, session, '.recording.json').exists():
            _save(row, session, {'key': row['key'], 'audio': relative, 'date': day, 'round': round_name,
                                 'delete_after': (dt.date.fromisoformat(today) + dt.timedelta(days=30)).isoformat(),
                                 'managed': True, 'sha256': hashed.hexdigest()})
        return session
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def available(row):
    """Existing watched files: only show the company folder, attach by explicit tap."""
    root = a._inside(Path(retro_watch.REC) / discover._safe(row.get('company'), 40), retro_watch.REC)
    if not root.exists():
        return []
    return [str(a._inside(p, retro_watch.REC).relative_to(Path(retro_watch.REC).resolve()))
            for p in sorted(root.iterdir()) if p.is_file() and p.suffix.lower() in AUDIO | {'.txt'} and not p.is_symlink()]


def attach(row, relative, day, round_name):
    if relative not in available(row):
        raise ValueError('Elige un archivo de la carpeta de grabaciones de esta empresa.')
    dt.date.fromisoformat(day)
    source = a._inside(Path(retro_watch.REC) / relative, retro_watch.REC)
    session = f'{day}_{discover._safe(round_name, 30) or "entrevista"}_{digest(row["key"] + relative)[:12]}'
    if not file(row, session, '.recording.json').exists():
        _save(row, session, {'key': row['key'], 'audio': relative, 'date': day, 'round': round_name,
                             'managed': False, 'delete_after': None})
    if source.suffix.lower() == '.txt' and not file(row, session, 'transcripcion.json').exists():
        text = source.read_text(encoding='utf-8')
        save_segments(row, session, text_segments(text), timed=False)
    return session


def text_segments(text):
    segments = []
    for line in text.splitlines():
        if not line.strip():
            continue
        speaker, sep, words = line.partition(':')
        recognized = sep and speaker.strip() in {'yo', 'otra'}
        segments.append({'start': 0, 'end': 0, 'speaker': speaker.strip() if recognized else '?',
                         'text': words.strip() if recognized else line.strip()})
    return segments


PAUSE = 0.5  # seconds of silence between words that starts a new segment


def dependencies():
    data = Path(os.environ.get('INTERVIEW_DATA_DIR') or Path(discover.ROOT) / 'data')
    model = Path(os.environ.get('INTERVIEW_TRANSCRIBE_MODEL', str(data / 'models' / 'cohere-transcribe-2.0-8bit'))).expanduser()
    # The Desktop icon starts the app without a shell PATH, so the repo-local venv from
    # docs/interview-recordings.md is the default; the env var still wins.
    local = data / 'transcription-env' / 'bin' / 'python'
    python = os.environ.get('INTERVIEW_TRANSCRIBE_PYTHON') or (str(local) if local.is_file() else '')
    executable = shutil.which(python) if python else None
    if not executable or not shutil.which('ffmpeg') or not (model / 'config.json').is_file():
        raise ValueError('Transcripción local pendiente de instalar: mlx-audio, ffmpeg y el modelo Cohere local. Puedes adjuntar un TXT; consulta docs/interview-recordings.md.')
    return executable, model.resolve()


def group_words(content):
    """Segments cut wherever the speaker pauses; the model gives word times, not turns."""
    words = [w for s in content.get('segments', []) for w in s.get('words') or []]
    if not words:
        return [{'start': s['start'], 'end': s['end'], 'speaker': '?', 'text': s['text'].strip()}
                for s in content.get('segments', []) if s['text'].strip()]
    segments, current = [], []
    for word in words:
        if current and word['start'] - current[-1]['end'] >= PAUSE:
            segments.append(current)
            current = []
        current.append(word)
    segments.append(current)
    return [{'start': g[0]['start'], 'end': max(g[-1]['end'], g[0]['start']), 'speaker': '?',
             'text': ' '.join(w['word'].strip() for w in g)} for g in segments]


def local_transcribe(audio, runner=None):
    python, model = dependencies()
    with tempfile.TemporaryDirectory(prefix='interview-local-') as temporary:
        os.chmod(temporary, 0o700)
        # HF_HUB_OFFLINE: the audio never needs a network and the model is read from its folder only.
        result = (runner or subprocess.run)([python, '-m', 'mlx_audio.stt.generate', '--model', str(model),
                                            '--audio', str(audio), '--output-path', str(Path(temporary) / 'out'),
                                            '--format', 'json', '--gen-kwargs', '{"word_timestamps": true}'],
                                           capture_output=True, timeout=7200,
                                           env={**os.environ, 'HF_HUB_OFFLINE': '1'})
        if result.returncode:
            raise ValueError('No pude transcribir localmente. El audio sigue guardado; revisa mlx-audio/ffmpeg o adjunta un TXT.')
        return group_words(json.loads((Path(temporary) / 'out.json').read_text(encoding='utf-8')))


def transcript(row, session):
    path = file(row, session, 'transcripcion.json')
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def save_segments(row, session, segments, timed=True, expected=None):
    if expected is not None and revision(row, session) != expected:
        raise ValueError('La transcripción cambió. Recarga antes de guardar.')
    previous = 0.0
    cleaned = []
    for segment in segments:
        start, end = float(segment['start']), float(segment['end'])
        speaker, text = segment.get('speaker', '?'), str(segment['text']).strip()
        if (not math.isfinite(start) or not math.isfinite(end) or start < previous or end < start
                or speaker not in {'yo', 'otra', '?'}):
            raise ValueError('Revisa los tiempos y las voces de la transcripción.')
        cleaned.append({'start': start, 'end': end, 'speaker': speaker, 'text': text})
        previous = end
    if not cleaned or not any(s['text'] for s in cleaned):
        raise ValueError('La transcripción está vacía.')
    data = {'timed': bool(timed), 'segments': cleaned}
    bank.private_write(file(row, session, 'transcripcion.json'), json.dumps(data, ensure_ascii=False, indent=2))
    text = '\n\n'.join(f'[{s["start"]:.1f}–{s["end"]:.1f}] {s["speaker"]}: {s["text"]}' for s in cleaned)
    bank.private_write(file(row, session, 'transcripcion.md'), '# Transcripción local\n\n' + text + '\n')
    # retro_watch sees a local TXT, never audio bytes or a cloud transcript.
    saved = load(row, session)
    relative = discover._safe(row.get('company'), 40) + '/' + session + '.txt'
    bank.private_write(a._inside(Path(retro_watch.REC) / relative, retro_watch.REC), text)
    # Any edit invalidates previous metrics/coaching for prep until re-evaluated.
    saved['transcript_revision'] = digest(json.dumps(data, sort_keys=True))
    _save(row, session, saved)


def revision(row, session):
    value = transcript(row, session)
    return digest(json.dumps(value, sort_keys=True)) if value else ''


def transcribe(row, session, transcriber=None):
    if transcript(row, session) is not None:
        return False  # preserve human corrections
    saved = load(row, session)
    audio = audio_path(saved)
    if not audio.is_file() or audio.suffix.lower() not in AUDIO:
        raise ValueError('El audio ya no está; adjunta una transcripción local.')
    save_segments(row, session, (transcriber or local_transcribe)(audio))
    return True


def analyze(segments, timed, records):
    if any(s['speaker'] == '?' for s in segments):
        raise ValueError('Confirma tu voz en cada tramo antes de evaluar.')
    questions, active = [], None
    for s in segments:
        if s['speaker'] == 'otra' and ('?' in s['text'] or '¿' in s['text'] or re.match(r'(?i)^(tell me|describe|cu[eé]ntame)', s['text'])):
            active = {'minute': round(s['start'] / 60, 1) if timed else None, 'question': s['text'], 'answer': '', 'duration': 0}
            questions.append(active)
        elif s['speaker'] == 'yo' and active is not None:
            active['answer'] += ' ' + s['text']
            active['duration'] += s['end'] - s['start']
    for q in questions:
        q['number'] = bool(re.search(r'\d', q['answer']))
        q['result'] = bool(re.search(r'(?i)\b(result|resultado|logramos|logr[eé]|reduj|improv|reduc|increas|aument|consegu)', q['answer']))
        q['bank_id'] = next((r['id'] for r in records if r['kind'] == 'question' and bank.norm(r['title']) == bank.norm(q['question'])), None)
        answer_words = set(bank.norm(q['answer']).split())
        matches = [(len(set(bank.norm(r['title']).split()) & answer_words), r['id']) for r in records if r['kind'] == 'story']
        best = max(matches, default=(0, None))
        q['story_id'] = best[1] if best[0] >= 2 else None
    total = sum(s['end'] - s['start'] for s in segments)
    own = sum(s['end'] - s['start'] for s in segments if s['speaker'] == 'yo')
    answered = [q for q in questions if q['answer'].strip()]
    average = sum(q['duration'] for q in answered) / len(answered) if timed and answered else None
    return {'questions': questions, 'talk_ratio': round(100 * own / total) if timed and total else None,
            'average_answer': round(average) if average is not None else None,
            'results': sum(q['result'] for q in answered), 'numbers': sum(q['number'] for q in answered),
            'answers': len(answered)}


def evaluate(row, session, debrief_id=None):
    data = transcript(row, session)
    if not data:
        raise ValueError('Primero transcribe o adjunta el texto de la entrevista.')
    result = analyze(data['segments'], data['timed'], bank.library())
    saved = load(row, session)
    notes = interviews.records(row['key'])
    # Select the debrief for this round/day, never a later round's reflection.
    notes = [n for n in notes if n['saved_on'] == saved['date']]
    if debrief_id:
        debrief = next((n for n in notes if str(n.get('id')) == str(debrief_id)), None)
        if debrief is None:
            raise ValueError('Ese resumen no corresponde a esta entrevista y fecha.')
    else:
        debrief = notes[0] if len(notes) == 1 else None
    points = []
    if result['average_answer'] is not None and result['average_answer'] > 120:
        points.append('Ensaya respuestas de dos minutos y deja espacio para preguntas.')
    if result['results'] < result['answers']:
        points.append('Cierra cada historia con un resultado explícito.')
    if result['numbers'] < result['answers']:
        points.append('Lleva una cifra verificable para cada historia.')
    if debrief:
        points.append(interviews.LESSONS[debrief['weakness']])
    if not points:
        points.append('Revisa una respuesta y separa tu acción del resultado del equipo.')
    result.update({'revision': revision(row, session), 'next': list(dict.fromkeys(points))[:3],
                   'debrief': debrief, 'date': saved['date'], 'evaluated_at': dt.datetime.now(dt.timezone.utc).isoformat()})
    bank.private_write(file(row, session, 'feedback.json'), json.dumps(result, ensure_ascii=False, indent=2))
    lines = ['# Feedback local', '', 'Heurísticas: confirma las preguntas y los resultados al leer el texto.', '', '## Para la próxima', *['- ' + p for p in result['next']]]
    bank.private_write(file(row, session, 'feedback.md'), '\n'.join(lines) + '\n')
    if debrief:
        summary = '\n'.join(f'{k}: {debrief[k]}' for k in ('mood', 'question', 'weakness', 'next_step'))
        bank.private_write(file(row, session, 'resumen.md'), '# Resumen de cinco toques\n\n' + summary + '\n')
    # Detected questions grow the bank locally; never send bank sources/paths.
    additions = [bank.candidate('question', q['question'], source='Entrevista ' + row['company'], tags=bank.themes(q['question'])) for q in result['questions']]
    for r in additions:
        r['company'] = row['company']
    bank.accept(additions, {r['id'] for r in additions})
    # A watcher receipt matches this exact transcript and content revision.
    receipt = a._inside(Path(retro_watch.EVAL) / (discover._safe(row['company'], 40) + '_' + session + '_retro.md'), retro_watch.EVAL)
    bank.private_write(receipt, '<!-- role-recording-receipt -->\n' + '\n'.join(lines) + '\n')
    transcript_path = a._inside(Path(retro_watch.REC) / (discover._safe(row.get('company'), 40) + '/' + session + '.txt'), retro_watch.REC)
    exact = {'transcript': str(transcript_path.relative_to(Path(retro_watch.REC).resolve())),
             'sha256': hashlib.sha256(transcript_path.read_bytes()).hexdigest()}
    bank.private_write(receipt.with_suffix('.json'), json.dumps(exact))
    return result


def feedback(row, session):
    target = file(row, session, 'feedback.json')
    if not target.exists():
        return None
    value = json.loads(target.read_text(encoding='utf-8'))
    return value if value['revision'] == revision(row, session) else None


def next_lessons(row):
    try:
        found = sessions(row)
    except ValueError:
        return []
    values = [feedback(row, session) for session in found]
    values = [value for value in values if value]
    if not values:
        return []
    value = max(values, key=lambda item: (item['date'], item.get('evaluated_at', '')))
    return value['next'] + ([value['coaching']] if value.get('coaching') else [])


def cleanup(row, today):
    """Delete only expired app-uploaded audio with a preserved local transcript."""
    for session in sessions(row):
        saved = load(row, session)
        if not saved.get('managed') or not saved.get('delete_after') or saved['delete_after'] > today:
            continue
        if transcript(row, session) is None:
            continue  # never discard the sole interview record after a failed setup
        path = audio_path(saved)
        if path.exists():
            path.unlink()
            if path.exists():
                raise OSError('No pude borrar el audio vencido.')
        saved['audio_deleted'] = True
        _save(row, session, saved)
