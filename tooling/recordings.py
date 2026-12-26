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

from tooling import applications as a, bank, discover, documents, failures, interviews, retro_watch, gmail_alerts  # noqa: F401 (tests reach rec.gmail_alerts.Keychain)

AUDIO = {'.m4a', '.mp3', '.wav', '.mp4', '.webm', '.ogg', '.flac'}
MAX_AUDIO = 256 * 1024 * 1024
KEYCHAIN_SERVICE = 'job-search-as-a-process.anthropic'
KEYCHAIN_ACCOUNT = 'api-key'
FACTORY_MODEL = 'claude-sonnet-5-5'
MODEL = os.environ.get('INTERVIEW_COACH_MODEL', FACTORY_MODEL)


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


BREW_DIRS = ('/opt/homebrew/bin', '/usr/local/bin')  # Hunter.app's PATH skips Homebrew
DIAR_DIR = 'diarization'
SHERPA_PIN = 'sherpa-onnx==2.0.4'
SEGMENTATION_URL = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2'
EMBEDDING_URL = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/nemo_en_titanet_small.onnx'
# Both setups install only from these hashed, wheels-only files, so a changed or pulled release never reaches the person unchecked.
REQUIREMENTS_PIP = Path(__file__).resolve().parent / 'requirements-pip.txt'
REQUIREMENTS_ENV = Path(__file__).resolve().parent / 'requirements-transcription.txt'
REQUIREMENTS_DIAR = Path(__file__).resolve().parent / 'requirements-diarization.txt'
DIAR_STEPS = ('"{data}/transcription-env/bin/python" -m pip install -r "' + str(REQUIREMENTS_DIAR) + '" && mkdir -p "{model}" && cd "{model}" && '
              'curl -fL -o seg.tar.bz2 ' + SEGMENTATION_URL + ' && '
              'tar xjf seg.tar.bz2 --strip-components=1 sherpa-onnx-pyannote-segmentation-3-0/model.onnx && '
              'mv model.onnx segmentation.onnx && rm seg.tar.bz2 && curl -fL -o embedding.onnx.part ' + EMBEDDING_URL + ' && mv embedding.onnx.part embedding.onnx')
# A new venv has the pip its Python bundles, and pip 24.2 to 25.3 stop with InvalidVersion on mlx-audio's extras
# before installing anything, so the pinned pip installs alone first and then reads the rest.
ENV_STEPS = ('python3 -m venv "{data}/transcription-env" && "{data}/transcription-env/bin/python" -m pip install '
             '-r "' + str(REQUIREMENTS_PIP) + '" && "{data}/transcription-env/bin/python" -m pip install '
             '-r "' + str(REQUIREMENTS_ENV) + '"')
MODEL_STEPS = ('"{data}/transcription-env/bin/python" -c "from huggingface_hub import snapshot_download; '
               'snapshot_download(\'mlx-community/cohere-transcribe-2.0-8bit\', local_dir=\'{model}\')"')


def find_ffmpeg():
    found = shutil.which('ffmpeg')
    for folder in BREW_DIRS:
        found = found or shutil.which('ffmpeg', path=folder)
    return found


def _ffmpeg_path():
    found = find_ffmpeg()
    if found is None:
        raise ValueError('Falta ffmpeg: consulta docs/interview-recordings.md.')
    return found


def _paths():
    data = Path(os.environ.get('INTERVIEW_DATA_DIR') or Path(discover.ROOT) / 'data')
    model = Path(os.environ.get('INTERVIEW_TRANSCRIBE_MODEL', str(data / 'models' / 'cohere-transcribe-2.0-8bit'))).expanduser()
    # The Desktop icon starts the app without a shell PATH, so the local venv from
    # docs/interview-recordings.md is the default; the env var still wins.
    local = data / 'transcription-env' / 'bin' / 'python'
    python = os.environ.get('INTERVIEW_TRANSCRIBE_PYTHON') or (str(local) if local.is_file() else '')
    return data, model, python


NANO_NAME = 'cohere-transcribe-2.0-nano-8bit'
NANO_STEPS = ('"{data}/transcription-env/bin/python" -c "from huggingface_hub import snapshot_download; '
              'snapshot_download(\'mlx-community/' + NANO_NAME + '\', local_dir=\'{model}\')"')


def nano_model():
    """The small model that practice answers use; the 2B stays the choice for real interviews."""
    data, _, _ = _paths()
    return data / 'models' / NANO_NAME


def missing(model=None):
    """What local transcription still lacks, each with the exact step; the app installs nothing."""
    data, default, python = _paths()
    steps = MODEL_STEPS if model is None else NANO_STEPS
    size = 'unos 2,6 GB' if model is None else 'unos 0,8 GB'
    model = default if model is None else Path(model)
    out = []
    if not find_ffmpeg():
        out.append(('ffmpeg', 'brew install ffmpeg'))
    if not (python and shutil.which(python)):
        out.append(('el entorno mlx-audio (con Python 3.11 o más)', ENV_STEPS.format(data=data)))
    if not (model / 'config.json').is_file():
        out.append((f'el modelo Cohere ({size})', steps.format(data=data, model=model)))
    return out


def diar_model():
    data, _, _ = _paths()
    return data / 'models' / DIAR_DIR


def diar_missing():
    """Optional piece: without it the transcript comes out the same, only unlabelled by voice.
    The package and both model files are all needed; a models folder alone would not run."""
    model = diar_model()
    data, _, python = _paths()
    site = Path(python).parent.parent / 'lib' if python else None
    installed = bool(site) and any(site.glob('python*/site-packages/sherpa_onnx'))
    if installed and (model / 'segmentation.onnx').is_file() and (model / 'embedding.onnx').is_file():
        return None
    return ('sherpa-onnx y los modelos de voces (unos 50 MB)', DIAR_STEPS.format(data=data, model=model))


def _env():
    # HF_HUB_OFFLINE: models are read from their folders only. PYTHONPATH is dropped because the
    # package exports its bundled Python's packages, which must not shadow the transcription env's.
    env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}
    return {**env, 'HF_HUB_OFFLINE': '1',
            'PATH': os.pathsep.join([str(Path(_ffmpeg_path()).parent), env.get('PATH', '')])}


def dependencies(model=None):
    lacking = missing(model)
    if lacking:
        raise ValueError('Transcripción local pendiente de instalar: ' + ', '.join(n for n, _ in lacking)
                         + '. Puedes adjuntar un TXT; consulta docs/interview-recordings.md.')
    _, default, python = _paths()
    found = shutil.which(python)
    if found is None:
        raise ValueError('Transcripción local pendiente de instalar: el entorno mlx-audio.')
    return found, Path(model or default).resolve()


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


def local_transcribe(audio, runner=None, model=None):
    python, model = dependencies(model)
    with tempfile.TemporaryDirectory(prefix='interview-local-') as temporary:
        os.chmod(temporary, 0o700)
        result = (runner or subprocess.run)([python, '-m', 'mlx_audio.stt.generate', '--model', str(model),
                                            '--audio', str(audio), '--output-path', str(Path(temporary) / 'out'),
                                            '--format', 'json', '--gen-kwargs', '{"word_timestamps": true}'],
                                           capture_output=True, timeout=7200,
                                           env=_env())
        if result.returncode:
            raise ValueError('No pude transcribir localmente. El audio sigue guardado; revisa mlx-audio/ffmpeg o adjunta un TXT.')
        return group_words(json.loads((Path(temporary) / 'out.json').read_text(encoding='utf-8')))


DIAR_SCRIPT = """
import json, subprocess, sys
import numpy as np
import sherpa_onnx as so
folder, audio = sys.argv[1], sys.argv[2]
raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', audio, '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'],
                     capture_output=True, check=True).stdout
config = so.OfflineSpeakerDiarizationConfig(
    segmentation=so.OfflineSpeakerSegmentationModelConfig(
        pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=folder + '/segmentation.onnx')),
    embedding=so.SpeakerEmbeddingExtractorConfig(model=folder + '/embedding.onnx'),
    clustering=so.FastClusteringConfig(num_clusters=2, threshold=0.5),
    min_duration_on=0.2, min_duration_off=0.3)
result = so.OfflineSpeakerDiarization(config).process(np.frombuffer(raw, dtype='float32').copy()).sort_by_start_time()
print(json.dumps([{'start': t.start, 'end': t.end, 'voice': str(t.speaker)} for t in result]))
"""


def local_diarize(audio, runner=None):
    """Speaker turns from sherpa-onnx with pyannote segmentation 3.0, a subprocess of the transcription
    env with local models and no network. Two clusters: the interviewer and the person. Chosen over
    Sortformer (mlx-audio), which runs out of GPU memory on interview-length audio;
    docs/interview-recordings.md has the measurements."""
    python, _ = dependencies()
    result = (runner or subprocess.run)([python, '-c', DIAR_SCRIPT, str(diar_model()), str(audio)],
                                        capture_output=True, timeout=3600, env=_env())
    if result.returncode:
        raise ValueError('No pude separar las voces.')
    out = result.stdout.decode() if isinstance(result.stdout, bytes) else result.stdout
    return json.loads(out.strip().splitlines()[-1])


def with_voices(audio, segments):
    """(segments, problem): labels segments by voice when the optional voice model is installed;
    a failure never blocks the transcript, it comes back as the sentence to show."""
    if diar_missing():
        return segments, None
    try:
        return propose_voices(segments, local_diarize(audio)), None
    except Exception as error:
        failures.record("worker voice proposal", error)
        return segments, 'No pude proponer quién habla; confirma cada tramo a mano.'


def propose_voices(segments, turns):
    """Label each segment with the voice that overlaps it most. Turns come from a local
    diarizer as [{'start','end','voice'}]; the person still decides who is who."""
    out = []
    for segment in segments:
        overlap = {}
        for turn in turns:
            share = min(segment['end'], turn['end']) - max(segment['start'], turn['start'])
            if share > 0:
                voice_id = str(turn['voice'])
                overlap[voice_id] = overlap.get(voice_id, 0) + share
        voice = max(overlap, key=lambda k: overlap[k]) if overlap else None
        out.append({**segment, **({'voice': voice} if voice is not None else {})})
    return out


def voices(data):
    return sorted({s['voice'] for s in data['segments'] if s.get('voice')})


def required_transcript(row, session):
    data = transcript(row, session)
    if data is None:
        raise ValueError('Todavía no hay transcripción.')
    return data


def propose_self(row, session, voice, expected):
    """«¿Cuál voz eres tú?»: a proposal per segment, never a confirmation."""
    data = required_transcript(row, session)
    if voice not in voices(data):
        raise ValueError('Elige una de las voces propuestas.')
    segments = [{**s, 'proposal': 'yo' if s.get('voice') == voice else 'otra'} if s['speaker'] == '?' and s.get('voice') else s
                for s in data['segments']]
    save_segments(row, session, segments, data['timed'], expected)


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
        kept = {k: str(segment[k]) for k in ('voice', 'proposal') if segment.get(k) is not None}
        cleaned.append({'start': start, 'end': end, 'speaker': speaker, 'text': text, **kept})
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


def has_number(answer):
    return bool(re.search(r'\d', answer))


def has_result(answer):
    return bool(re.search(r'(?i)\b(result|resultado|logramos|logr[eé]|reduj|improv|reduc|increas|aument|consegu)', answer))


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
        q['number'], q['result'] = has_number(q['answer']), has_result(q['answer'])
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


def real_answers(rows):
    """One checklist line per answer in every real interview with saved feedback, across the given roles."""
    out = []
    for row in rows:
        try:
            found = sessions(row)
        except (ValueError, OSError):
            continue
        for session in found:
            value = feedback(row, session)
            for q in (value or {}).get('questions', []):
                if q.get('answer', '').strip():
                    # short is None for an untimed transcript: `analyze` never judges its length
                    out.append({'short': (q['duration'] <= 120 if q.get('duration', 0) > 0 else None),
                                'result': q['result'], 'number': q['number'], 'story': bool(q.get('story_id'))})
    return out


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
