"""Spoken practice: a question is spoken by macOS, the answer is recorded in the person's own browser or window,
transcribed on this Mac and scored by the checklist that real interviews use. Nothing leaves the Mac.

The recorded audio is practice, not an interview: it is deleted as soon as its text exists, or when
transcription fails. Only the text, the seconds and the four marks are kept, in the role's own folder.
"""
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import uuid

try:
    import applications as a
    import bank
    import documents
    import failures
    import recordings
    import state_file
except ImportError:
    from tooling import applications as a, bank, documents, failures, recordings, state_file

VOICE = 'Paulina'            # the Mexican Spanish voice macOS ships; no model is installed for speaking
MAX_QUESTION = 600           # characters handed to `say`
MAX_SECONDS = 600            # a longer take is a stuck recorder, not an answer
SHORT_ANSWER = 120           # seconds; the checklist's two-minute rule, same as recordings.evaluate
MARKS = ('short', 'result', 'number', 'story')
LABELS = {'short': 'Dura menos de dos minutos', 'result': 'Dice un resultado', 'number': 'Trae una cifra',
          'story': 'Cuenta una de tus historias'}
EXTENSIONS = {'.webm', '.m4a', '.mp4', '.ogg', '.wav'}
MAX_AUDIO = 64 * 1024 * 1024
PREFIX = 'ensayo-'           # every practice scratch folder, the spoken question's included
STALE = 3600                 # seconds; far past any transcription, so a folder this old has no owner left


def available():
    """Practice speaks with macOS `say` and transcribes with a local model: Mac only."""
    return platform.system() == 'Darwin' and shutil.which('say') is not None


def speak(text, runner=None):
    """The question as WAV bytes. The text goes in on stdin, never as an argument."""
    text = (text or '').strip()[:MAX_QUESTION]
    if not text:
        raise ValueError('No hay pregunta que decir.')
    with tempfile.TemporaryDirectory(prefix=PREFIX + 'voz-') as temporary:
        os.chmod(temporary, 0o700)
        out = Path(temporary) / 'pregunta.wav'
        result = (runner or subprocess.run)(['say', '-v', VOICE, '-o', str(out), '--file-format=WAVE',
                                             '--data-format=LEI16@22050', '-f', '-'],
                                            input=text.encode('utf-8'), capture_output=True, timeout=60)
        if result.returncode or not out.is_file():
            raise ValueError('No pude decir la pregunta en voz alta.')
        return out.read_bytes()


def marks(answer, seconds, records):
    """The same four checks recordings.analyze applies to a real answer, on one answer."""
    answer_words = set(bank.norm(answer).split())
    shared = max((len(set(bank.norm(r['title']).split()) & answer_words) for r in records if r['kind'] == 'story'), default=0)
    return {'short': 0 < seconds <= SHORT_ANSWER, 'result': recordings.has_result(answer),
            'number': recordings.has_number(answer), 'story': shared >= 2}


def _store(row):
    return a._inside(documents.role_root(row) / 'Ensayos' / 'ensayos.json', documents.role_root(row))


def attempts(row):
    return state_file.read(_store(row), [])


def record(row, question, answer, seconds, today, records):
    """Saves one scored attempt. Held under the app lock by the caller."""
    done = {'date': today, 'question': question[:MAX_QUESTION], 'answer': answer, 'seconds': round(seconds),
            'marks': marks(answer, seconds, records)}
    target = _store(row)
    saved = state_file.read_for_write(target, [])
    saved.append(done)
    bank.private_write(target, json.dumps(saved[-200:], ensure_ascii=False, indent=2))
    return done


def lacking():
    """What practice still lacks to transcribe: nothing when the small model, or failing that the 2B one, is complete."""
    if not recordings.missing(recordings.nano_model()) or not recordings.missing():
        return []
    return recordings.missing(recordings.nano_model())


def transcribe(audio, runner=None):
    """Text of one practice answer, transcribed with the small model when it is installed.

    The 2B model is the fallback only when the small one is missing: practice must not
    load 2.85 GB on a Mac that is already short of memory.
    """
    nano = recordings.nano_model()
    model = None if (not (nano / 'config.json').is_file() and not recordings.missing()) else nano
    segments = recordings.local_transcribe(audio, runner, model)
    return ' '.join(s['text'] for s in segments).strip()


def receive(stream, length, extension, scratch=None):
    """Bounded copy of the recorded answer into a private scratch file; the caller deletes it."""
    extension = extension.lower()
    if extension not in EXTENSIONS or not 0 < length <= MAX_AUDIO:
        raise ValueError('No pude leer la grabación del ensayo.')
    folder = tempfile.mkdtemp(prefix=PREFIX, dir=scratch)
    try:
        os.chmod(folder, 0o700)
        target = Path(folder) / ('respuesta' + extension)
        remaining = length
        with open(target, 'wb') as output:
            while remaining:
                chunk = stream.read(min(remaining, 1024 * 1024))
                if not chunk:
                    raise ValueError('La grabación quedó incompleta; vuelve a responder.')
                output.write(chunk)
                remaining -= len(chunk)
    except BaseException:
        # The dispatcher has already spooled the whole body (app.UPLOADS), so what can end the copy part way is an
        # OSError such as a full disk; the part of the answer already written goes with its folder.
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return target


def sweep(scratch=None, now=None):
    """Removes practice folders an earlier run left, such as an answer whose transcription a closed app cut short.

    Only folders of this user older than `STALE` seconds go: another Hunter on the same Mac may be transcribing an
    answer right now.
    """
    root = Path(scratch or tempfile.gettempdir())
    now = time.time() if now is None else now
    try:
        entries = list(os.scandir(root))
    except OSError:
        return
    for entry in entries:
        try:
            info = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if (entry.name.startswith(PREFIX) and stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                and now - info.st_mtime > STALE):
            shutil.rmtree(entry.path, ignore_errors=True)


def discard(audio):
    shutil.rmtree(Path(audio).parent, ignore_errors=True)


class Jobs:
    """One worker per practice answer, outside the app lock: transcribing takes seconds."""

    def __init__(self):
        self.state = {}
        self.guard = threading.Lock()
        # Built once per server start (ensayo_ui.Views in app.make_handler): no worker of this run holds a folder yet,
        # so what an earlier run left, such as an answer a closed app was transcribing, goes now.
        sweep()

    def start(self, work):
        ident = uuid.uuid4().hex[:16]
        with self.guard:
            self.state[ident] = {'status': 'working'}
            if len(self.state) > 50:
                self.state.pop(next(iter(self.state)))

        def run():
            try:
                result = work()
                new = {'status': 'ok', 'result': result}
            except (ValueError, OSError) as exc:
                new = {'status': 'error', 'error': str(exc)}
            except Exception as exc:  # noqa: BLE001 - the page needs an answer; the cause goes to the failure log
                failures.record('ensayo', exc)
                new = {'status': 'error', 'error': 'No pude pasar tu respuesta a texto.'}
            with self.guard:
                self.state[ident] = new

        threading.Thread(target=run, daemon=True, name='ensayo').start()
        return ident

    def get(self, ident):
        with self.guard:
            return dict(self.state.get(ident, {'status': 'error', 'error': 'Ese ensayo ya no está.'}))


def clean_extension(value):
    value = (value or '').lower()
    return value if re.fullmatch(r'\.[a-z0-9]{2,5}', value) else ''


# A debrief's «what failed» answer, as the checklist item it points to (interviews.WEAKNESSES).
DEBRIEF_MARK = {'Me faltaron cifras': 'number', 'Respuesta muy larga': 'short', 'Explicar mi impacto': 'result'}
ADVICE = {'short': 'Responde en dos minutos o menos y deja espacio para preguntas.',
          'result': 'Cierra la historia con un resultado explícito.',
          'number': 'Elige una historia que traiga una cifra verificable y dila.',
          'story': 'Apóyate en una de tus historias del banco en vez de improvisar.'}
MIN_SAMPLE = 3  # fewer answers than this say nothing about a habit


def weak_spots(rows, debriefs):
    """Checklist items ranked by how often they fail, across real interviews, their debriefs and practice.

    Code only, no model: every count is a tally of marks already computed. An item with fewer than
    MIN_SAMPLE observations is listed but never named as the weakest.
    """
    lines = list(recordings.real_answers(rows))
    for row in rows:
        try:
            lines += [x['marks'] for x in attempts(row)]
        except (ValueError, OSError, state_file.Unreadable):
            continue
    counts = {m: [0, 0] for m in MARKS}
    for line in lines:
        for m in MARKS:
            if line[m] is None:
                continue
            counts[m][1] += 1
            counts[m][0] += 0 if line[m] else 1
    for d in debriefs:
        m = DEBRIEF_MARK.get(d.get('weakness', ''))
        if m:
            counts[m][0] += 1
            counts[m][1] += 1
    ranked = [{'mark': m, 'misses': c[0], 'total': c[1], 'rate': c[0] / c[1] if c[1] else 0.0} for m, c in counts.items()]
    ranked.sort(key=lambda x: (-x['rate'], -x['misses'], MARKS.index(x['mark'])))
    return ranked


def weakest(ranked):
    """The one item to open the next practice with, or None while nothing has failed often enough."""
    top = next((x for x in ranked if x['total'] >= MIN_SAMPLE and x['misses']), None)
    return top
