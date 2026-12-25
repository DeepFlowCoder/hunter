"""Spoken practice: the question is spoken by macOS, the answer is transcribed on this
Mac with the small model, scored by the checklist real interviews use, and its audio never outlives the attempt."""
import errno
import io
import json
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from tooling import app as appmod, ensayo, ensayo_ui, recordings as rec
from tests.support_discover import TODAY
from tests.support_recordings import COHERE_JSON, segments

GOOD = 'En Northstar Labs construí la planeación de capacidad y reduje la espera 12% con un equipo de tres.'
STORIES = [{'kind': 'story', 'title': 'Planeación de capacidad en Northstar'}]


def test_the_four_marks_are_the_ones_real_interviews_use():
    """The same checklist, per answer: result and number are recordings' own checks, not a second copy."""
    done = ensayo.marks(GOOD, 90, STORIES)
    assert done == {'short': True, 'result': True, 'number': True, 'story': True}
    bare = ensayo.marks('Escuché al equipo y expliqué mi acción.', 130, STORIES)
    assert bare == {'short': False, 'result': False, 'number': False, 'story': False}
    real = rec.analyze(segments(), True, [])
    assert [q['result'] for q in real['questions']] == [ensayo.marks(q['answer'], 1, [])['result'] for q in real['questions']]
    assert [q['number'] for q in real['questions']] == [ensayo.marks(q['answer'], 1, [])['number'] for q in real['questions']]


def test_an_unmeasured_answer_is_never_short():
    assert ensayo.marks(GOOD, 0, [])['short'] is False


def test_the_question_goes_to_say_on_stdin_with_the_mexican_voice():
    seen = {}

    def say(args, input, **kwargs):
        seen.update(args=args, input=input)
        Path(args[args.index('-o') + 1]).write_bytes(b'RIFFwav')
        return SimpleNamespace(returncode=0)
    assert ensayo.speak('-v Cuéntame de una vez en que convenciste a un equipo.', say) == b'RIFFwav'
    assert seen['args'][:3] == ['say', '-v', 'Paulina'] and '-f' in seen['args']
    assert seen['input'].decode().startswith('-v Cuéntame') and 'Cuéntame' not in ' '.join(seen['args'])
    with pytest.raises(ValueError):
        ensayo.speak('  ', say)
    with pytest.raises(ValueError, match='No pude decir'):
        ensayo.speak('Hola', lambda args, **k: SimpleNamespace(returncode=1))


def fake_transcriber(calls):
    def runner(args, **kwargs):
        calls.append(args)
        Path(args[args.index('--output-path') + 1] + '.json').write_text(COHERE_JSON.read_text(encoding='utf-8'), encoding='utf-8')
        return SimpleNamespace(returncode=0)
    return runner


@pytest.fixture
def installed(tmp_path, monkeypatch):
    data = tmp_path / 'datos'
    (data / 'transcription-env' / 'bin').mkdir(parents=True)
    monkeypatch.setenv('INTERVIEW_DATA_DIR', str(data))
    monkeypatch.setenv('INTERVIEW_TRANSCRIBE_PYTHON', '/fake/python')
    monkeypatch.delenv('INTERVIEW_TRANSCRIBE_MODEL', raising=False)
    monkeypatch.setattr(rec.shutil, 'which', lambda name, path=None: '/fake/' + name.lstrip('/').split('/')[-1])
    for name in ('cohere-transcribe-2.0-8bit', rec.NANO_NAME):
        (data / 'models' / name).mkdir(parents=True)
        (data / 'models' / name / 'config.json').write_text('{}')
    return data


def test_practice_uses_the_small_model_and_real_interviews_keep_the_big_one(installed):
    calls = []
    text = ensayo.transcribe(Path('answer.webm'), fake_transcriber(calls))
    assert text.startswith('Cuéntame sobre tu experiencia')
    assert calls[0][calls[0].index('--model') + 1] == str((installed / 'models' / rec.NANO_NAME).resolve())
    rec.local_transcribe(Path('interview.m4a'), fake_transcriber(calls))
    assert calls[1][calls[1].index('--model') + 1].endswith('cohere-transcribe-2.0-8bit')


def test_practice_without_the_small_model_falls_back_to_the_installed_one(installed):
    (installed / 'models' / rec.NANO_NAME / 'config.json').unlink()
    calls = []
    ensayo.transcribe(Path('answer.webm'), fake_transcriber(calls))
    assert calls[0][calls[0].index('--model') + 1].endswith('cohere-transcribe-2.0-8bit')


def test_the_missing_small_model_names_its_exact_install_step(installed):
    (installed / 'models' / rec.NANO_NAME / 'config.json').unlink()
    lacking = rec.missing(rec.nano_model())
    assert len(lacking) == 1 and 'cohere-transcribe-2.0-nano-8bit' in lacking[0][1] and '0,8 GB' in lacking[0][0]


def test_a_bad_recording_is_refused_and_leaves_no_scratch_file(tmp_path):
    tmp_path = tmp_path / 'scratch'
    tmp_path.mkdir()
    for data, size, ext in [(b'x', 1, '.exe'), (b'', 0, '.webm'), (b'x', ensayo.MAX_AUDIO + 1, '.webm'), (b'abc', 9, '.webm')]:
        with pytest.raises(ValueError):
            ensayo.receive(io.BytesIO(data), size, ext, scratch=tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_an_answer_cut_off_by_a_full_disk_leaves_no_scratch_file(tmp_path, monkeypatch):
    class FullDisk(io.FileIO):
        """The disk fills once the answer's first megabyte is written."""
        def write(self, data):
            if self.tell():
                raise OSError(errno.ENOSPC, 'No space left on device')
            return super().write(data)

    monkeypatch.setattr(ensayo, 'open', lambda path, mode: FullDisk(path, mode), raising=False)
    scratch = tmp_path / 'scratch'
    scratch.mkdir()
    with pytest.raises(OSError):
        ensayo.receive(io.BytesIO(b'a' * (2 * 1024 * 1024)), 2 * 1024 * 1024, '.webm', scratch=scratch)
    assert list(scratch.iterdir()) == []


def _left(scratch, age):
    """An answer's scratch folder as `receive` makes it, last touched `age` seconds ago."""
    folder = ensayo.receive(io.BytesIO(b'abc'), 3, '.webm', scratch=scratch).parent
    then = time.time() - age
    os.utime(folder, (then, then))
    return folder


def test_only_practice_folders_older_than_any_transcription_are_swept(tmp_path):
    old, fresh = _left(tmp_path, 2 * ensayo.STALE), _left(tmp_path, 60)
    other = tmp_path / 'hunter-subida-abc'
    other.mkdir()
    (other / 'cv.pdf').write_bytes(b'%PDF')
    then = time.time() - 2 * ensayo.STALE
    os.utime(other, (then, then))

    ensayo.sweep(scratch=tmp_path)

    assert not old.exists() and fresh.is_dir() and (other / 'cv.pdf').is_file()


def test_starting_the_app_removes_the_practice_audio_an_earlier_run_left(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path))
    old = _left(tmp_path, 2 * ensayo.STALE)
    server = appmod.App(0, str(tmp_path / 'entrada')).serve()
    server.server_close()
    assert not old.exists()


class Handler:
    """The part of app.Handler a route reads."""
    def __init__(self, query, body=b'', via='mac'):
        self.q, self.rfile, self.sess, self.close_connection = query, io.BytesIO(body), {'via': via, 'csrf': 'c'}, False
        self.headers, self.sent = {'Content-Length': str(len(body))}, []

    def _send(self, status, body, kind='text/html'):
        self.sent.append((status, body, kind))


def views(row, app_lock):
    ask = 'Cuéntame de una vez que lideraste un cambio difícil.'  # what Practicar shows and says for the theme «Liderazgo»
    plan = lambda p: [{'ask': 'Liderazgo', 'say': ask}, {'ask': 'Cuéntame de un error.'}]  # noqa: E731
    assemble = lambda r, round_name: {}  # noqa: E731
    v = ensayo_ui.Views(SimpleNamespace(lock=app_lock), lambda key: row if key == row['key'] else None, lambda: TODAY, assemble)
    return v, ask, plan


def test_a_phone_never_reaches_the_microphone_routes(prepared, monkeypatch):
    _, row, _ = prepared
    monkeypatch.setattr(ensayo, 'available', lambda: True)
    v, _, _ = views(row, None)
    for route in (v.voice, v.upload, v.state):
        h = Handler({'k': row['key']}, b'x', via='phone')
        route(h)
        assert h.sent[0][0] == 403 and 'solo funciona en la Mac' in h.sent[0][1]


def test_an_answer_becomes_text_marks_and_a_saved_attempt_and_its_audio_is_deleted(prepared, monkeypatch, installed):
    import threading
    _, row, _ = prepared
    monkeypatch.setattr(ensayo, 'available', lambda: True)
    v, ask, plan = views(row, threading.RLock())
    monkeypatch.setattr(ensayo_ui.prep, 'plan', plan)
    monkeypatch.setattr(ensayo_ui.prep, 'round_for', lambda r, chosen='': 'Phone Screen')
    monkeypatch.setattr(ensayo, 'transcribe', lambda audio, runner=None: (audio.is_file() or pytest.fail('no audio')) and GOOD)
    kept = []
    real_discard = ensayo.discard
    monkeypatch.setattr(ensayo, 'discard', lambda audio: (kept.append(Path(audio)), real_discard(audio)))
    h = Handler({'k': row['key'], 'ronda': 'Phone Screen', 'n': '1', 'extension': '.webm', 'segundos': '95.4'}, b'synthetic audio only')
    v.upload(h)
    assert h.sent[0][0] == 200
    ident = json.loads(h.sent[0][1])['id']
    for _ in range(200):
        state = v.jobs.get(ident)
        if state['status'] != 'working':
            break
        threading.Event().wait(0.02)
    assert state['status'] == 'ok' and 'Trae una cifra' in state['result'] and '1:35' in state['result']
    assert kept and not kept[0].exists() and not kept[0].parent.exists()
    saved = ensayo.attempts(row)
    assert saved == [{'date': TODAY, 'question': ask, 'answer': GOOD, 'seconds': 95,
                      'marks': {'short': True, 'result': True, 'number': True, 'story': False}}]


def test_the_voice_speaks_the_on_screen_question_not_the_theme_label(prepared, monkeypatch):
    import threading
    _, row, _ = prepared
    monkeypatch.setattr(ensayo, 'available', lambda: True)
    v, ask, plan = views(row, threading.RLock())
    monkeypatch.setattr(ensayo_ui.prep, 'plan', plan)
    monkeypatch.setattr(ensayo_ui.prep, 'round_for', lambda r, chosen='': 'Phone Screen')
    spoken = []
    monkeypatch.setattr(ensayo, 'speak', lambda text, runner=None: (spoken.append(text), b'RIFFwav')[1])
    for n, expected in (('1', ask), ('2', 'Cuéntame de un error.')):  # the second item has no `say`: it falls back to its `ask`
        h = Handler({'k': row['key'], 'ronda': 'Phone Screen', 'n': n})
        v.voice(h)
        assert h.sent[0][0] == 200 and spoken[-1] == expected
    assert spoken == [ask, 'Cuéntame de un error.']


def test_a_failed_transcription_still_deletes_the_audio_and_says_why(prepared, monkeypatch):
    import threading
    _, row, _ = prepared
    monkeypatch.setattr(ensayo, 'available', lambda: True)
    v, _, plan = views(row, threading.RLock())
    monkeypatch.setattr(ensayo_ui.prep, 'plan', plan)
    monkeypatch.setattr(ensayo_ui.prep, 'round_for', lambda r, chosen='': 'Phone Screen')
    seen = []

    def broken(audio, runner=None):
        seen.append(Path(audio))
        raise ValueError('Transcripción local pendiente de instalar: el modelo Cohere.')
    monkeypatch.setattr(ensayo, 'transcribe', broken)
    h = Handler({'k': row['key'], 'ronda': 'Phone Screen', 'n': '1', 'extension': '.webm', 'segundos': '30'}, b'abc')
    v.upload(h)
    ident = json.loads(h.sent[0][1])['id']
    for _ in range(200):
        state = v.jobs.get(ident)
        if state['status'] != 'working':
            break
        threading.Event().wait(0.02)
    assert state['status'] == 'error' and 'pendiente de instalar' in state['error']
    assert seen and not seen[0].parent.exists() and ensayo.attempts(row) == []


def test_the_practice_block_appears_on_the_mac_window_only(prepared, monkeypatch):
    _, row, _ = prepared
    v, _, _ = views(row, None)
    monkeypatch.setattr(ensayo, 'available', lambda: True)
    monkeypatch.setattr(ensayo, 'lacking', lambda: [])
    block = v.block(Handler({}), row, 'Phone Screen', 2)
    assert 'Ensayar en voz alta' in block and 'data-n="2"' in block and 'data-csrf="c"' in block
    assert v.block(Handler({}, via='phone'), row, 'Phone Screen', 2) == ''
    monkeypatch.setattr(ensayo, 'available', lambda: False)
    assert v.block(Handler({}), row, 'Phone Screen', 2) == ''


def real_feedback(row, session, answers):
    """A saved feedback file of a real interview, shaped like recordings.evaluate writes it."""
    questions = [{'answer': text, 'duration': secs, 'number': rec.has_number(text), 'result': rec.has_result(text), 'story_id': sid}
                 for text, secs, sid in answers]
    saved = {'revision': rec.revision(row, session), 'questions': questions, 'next': [], 'date': TODAY}
    rec.bank.private_write(rec.file(row, session, 'feedback.json'), json.dumps(saved))


def test_the_item_that_fails_most_across_real_interviews_debriefs_and_practice_opens_the_next_practice(prepared):
    _, row, _ = prepared
    session = rec.receive(row, io.BytesIO(b'a'), 1, '.m4a', TODAY, 'technical', TODAY)
    rec.save_segments(row, session, segments())
    # Real interview: three answers; every one lacks a figure, one lacks a result, one runs past two minutes, one tells no story.
    real_feedback(row, session, [('Reduje la espera con el equipo', 100, 'r1'), ('Expliqué mi acción al equipo', 150, 'r2'),
                                 ('Logramos mejorar el proceso', 80, None)])
    ensayo.record(row, 'Cuéntame de un conflicto.', GOOD, 90, TODAY, STORIES)  # practice: passes all four checks
    debriefs = [{'weakness': 'Me faltaron cifras'}, {'weakness': 'Nada por ahora'}]
    ranked = ensayo.weak_spots([row], debriefs)
    assert {x['mark']: (x['misses'], x['total']) for x in ranked} == {
        'number': (4, 5), 'result': (1, 4), 'short': (1, 4), 'story': (1, 4)}
    assert ranked[0]['mark'] == 'number' and ensayo.weakest(ranked)['mark'] == 'number'
    v, _, _ = views(row, None)
    v.rows, v.debriefs = (lambda: [row]), (lambda: debriefs)
    assert 'data-weakest="number"' in v.focus_html([row], debriefs) and 'faltó en 4 de 5' in v.focus_html([row], debriefs)


def test_with_too_few_answers_nothing_is_named_the_weakest():
    ranked = ensayo.weak_spots([], [{'weakness': 'Me faltaron cifras'}, {'weakness': 'Respuesta muy larga'}])
    assert ensayo.weakest(ranked) is None


def test_without_the_small_model_the_block_names_that_step_instead_of_recording(prepared, monkeypatch):
    _, row, _ = prepared
    v, _, _ = views(row, None)
    monkeypatch.setattr(ensayo, 'available', lambda: True)
    monkeypatch.setattr(ensayo.recordings, 'missing', lambda model=None: [('el modelo Cohere (unos 0,8 GB)', 'hf download x')] if model else [('el modelo Cohere (unos 2,6 GB)', 'y')])
    block = v.block(Handler({}), row, 'Phone Screen', 1)
    assert 'unos 0,8 GB' in block and '2,6 GB' not in block and 'data-say' not in block


def test_an_untimed_transcript_never_counts_as_a_miss_of_the_two_minute_rule(prepared):
    _, row, _ = prepared
    session = rec.receive(row, io.BytesIO(b'a'), 1, '.m4a', TODAY, 'technical', TODAY)
    rec.save_segments(row, session, segments())
    real_feedback(row, session, [('Reduje la espera con el equipo', 0, 'r1'), ('Expliqué mi acción al equipo', 0, 'r2'),
                                 ('Logramos mejorar el proceso', 0, None)])
    ranked = {x['mark']: (x['misses'], x['total']) for x in ensayo.weak_spots([row], [])}
    assert ranked['short'] == (0, 0) and ranked['number'] == (3, 3)


def test_a_damaged_practice_file_is_set_aside_and_practice_goes_on(prepared):
    _, row, _ = prepared
    ensayo.record(row, 'Cuéntame de un conflicto.', GOOD, 90, TODAY, STORIES)
    ensayo._store(row).write_text('{broken')
    ensayo.record(row, 'Otra pregunta.', GOOD, 60, TODAY, STORIES)
    assert [x['question'] for x in ensayo.attempts(row)] == ['Otra pregunta.']
    assert list(ensayo._store(row).parent.glob('ensayos.json.corrupt-*'))


def test_preparar_shows_the_four_tallies_even_before_one_is_named_the_weakest(prepared):
    _, row, _ = prepared
    v, _, _ = views(row, None)
    html = v.focus_html([row], [{'weakness': 'Me faltaron cifras'}])
    assert 'data-weakest' not in html and 'faltó en 1 de 1' in html and 'con tres o más' in html
    assert v.focus_html([], []) == ''
