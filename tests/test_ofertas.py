"""Offer mail kept encrypted: a flagged message is kept only on the person's yes, sealed with a key
that lives in this Mac's Keychain, and deleted 30 days after the role leaves Oferta."""
from pathlib import Path
import stat
import sys
import threading
import time

import pytest

from tooling import datos_zip, mail_replies as mr, ofertas, oferta_ui
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401

OFFER = ("Subject: Offer letter - Senior Planner\r\nFrom: People <people@exampleco.com>\r\nDate: Tue, 24 Nov 2026 09:00:00 -0600\r\n"
         "Content-Type: text/plain; charset=utf-8\r\n\r\n"
         "Hi Ana, we are pleased to offer you the Senior Planner role at Example Co. Base salary: MXN 78,000 per month, "
         "a 10% annual bonus and 15 days of aguinaldo. Please reply by 2026-12-04.\r\n").encode()
REJECTION = ("Subject: Your application\r\nFrom: People <people@exampleco.com>\r\nContent-Type: text/plain\r\n\r\n"
             "Unfortunately we are not moving forward. We will keep your CV for a future offer letter.\r\n").encode()

# Stands in for `busqueda --cifrar|--descifrar`: same stdin protocol (hex key, newline, bytes), an authenticated
# stream cipher built from the standard library. It proves Hunter's side (what goes where), not AES-GCM itself:
# the real one is checked by test_the_window_program_seals_with_aes_gcm on a Mac.
STAND_IN = r'''#!{python}
import hashlib, hmac, json, sys
mode = sys.argv[1]
open({log!r}, "a").write(json.dumps(sys.argv[1:]) + "\n")
data = sys.stdin.buffer.read()
key, _, body = data.partition(b"\n")
if len(key) != 64:
    sys.exit(2)
def stream(n):
    out = b""
    i = 0
    while len(out) < n:
        out += hashlib.sha256(key + i.to_bytes(4, "big")).digest()
        i += 1
    return out[:n]
if mode == "--cifrar":
    sealed = bytes(a ^ b for a, b in zip(body, stream(len(body))))
    sys.stdout.buffer.write(hmac.new(key, sealed, "sha256").digest() + sealed)
else:
    tag, sealed = body[:32], body[32:]
    if not hmac.compare_digest(tag, hmac.new(key, sealed, "sha256").digest()):
        sys.exit(1)
    sys.stdout.buffer.write(bytes(a ^ b for a, b in zip(sealed, stream(len(sealed)))))
'''


class Keychain:
    def __init__(self):
        self.items = {}

    def get(self, account):
        return self.items.get(account)

    def set(self, account, secret):
        self.items[account] = secret


@pytest.fixture
def sealed_env(env, tmp_path, monkeypatch):  # noqa: F811
    log = tmp_path / 'argv.log'
    program = tmp_path / 'busqueda'
    program.write_text(STAND_IN.format(python=sys.executable, log=str(log)))
    program.chmod(0o700)
    monkeypatch.setenv('BUSQUEDA_VENTANA', str(program))
    return log


EVENT = {'id': 'abc123def456', 'key': 'role-1', 'company': 'Example Co', 'kind': 'reply', 'at': '2026-11-24', 'offer': True}


def test_a_real_offer_letter_is_flagged_and_a_rejection_that_mentions_one_is_not():
    assert mr.possible_offer(mr._text(OFFER)) is True
    assert mr.possible_offer(mr._text(REJECTION)) is False
    assert mr.possible_offer(mr._text(b'Subject: Entrevista\r\n\r\nTe invitamos a una entrevista el lunes.')) is False


def test_the_flag_stores_the_id_and_never_the_text(env, tmp_path):  # noqa: F811
    events = tmp_path / 'events.json'
    event = mr.process('abc123def456', 'people@exampleco.com', lambda: OFFER, companies={'exampleco': 'Example Co'}, events_path=str(events), today=TODAY)
    assert event['offer'] is True and event['id'] == 'abc123def456'
    stored = events.read_text()
    assert 'MXN' not in stored and '78,000' not in stored and 'pleased' not in stored


def test_the_offer_is_kept_sealed_with_a_keychain_key_and_opens_only_with_it(sealed_env, env):  # noqa: F811
    keychain = Keychain()
    entry = ofertas.keep(EVENT, OFFER, keychain, TODAY)
    assert entry == {'key': 'role-1', 'company': 'Example Co', 'saved_on': TODAY, 'left_on': None}
    key = keychain.items[ofertas.ACCOUNT]
    assert len(key) == 64 and int(key, 16) >= 0
    files = [p for p in ofertas.folder().iterdir() if p.suffix == '.enc']
    assert len(files) == 1 and stat.S_IMODE(files[0].stat().st_mode) == 0o600
    on_disk = b''.join(p.read_bytes() for p in ofertas.folder().iterdir())
    assert b'78,000' not in on_disk and b'pleased' not in on_disk and b'Senior Planner' not in on_disk
    assert '78,000 per month' in ofertas.read(EVENT['id'], keychain)
    argv = sealed_env.read_text()
    assert key not in argv and '--cifrar' in argv  # the key rides stdin, never the argument list
    other = Keychain()
    other.items[ofertas.ACCOUNT] = '0' * 64
    with pytest.raises(ValueError, match='No pude abrir'):
        ofertas.read(EVENT['id'], other)
    with pytest.raises(ValueError, match='Falta la llave'):
        ofertas.read(EVENT['id'], Keychain())
    files[0].write_bytes(files[0].read_bytes()[:-1] + b'\x00')
    with pytest.raises(ValueError, match='No pude abrir'):
        ofertas.read(EVENT['id'], keychain)


def test_the_key_is_made_once_and_reused(sealed_env, env):  # noqa: F811
    keychain = Keychain()
    first = ofertas.mac_key(keychain)
    assert ofertas.mac_key(keychain) == first


def test_two_first_keeps_on_a_mac_without_a_key_share_one_key(sealed_env, env):  # noqa: F811
    import threading

    class Racing(Keychain):
        """Both callers read before either writes: the moment the first key used to be made twice."""
        def __init__(self):
            super().__init__()
            self.gate = threading.Barrier(2, timeout=5)
            self.reads = 0

        def get(self, account):
            found = super().get(account)
            self.reads += 1
            if self.reads <= 2:
                self.gate.wait()
            return found

    keychain, lock = Racing(), threading.RLock()
    held = []
    real_set = keychain.set

    def set_outside_the_app_lock(account, secret):
        held.append(lock._is_owned())  # the Keychain can wait on a dialog: the app lock must be free
        time.sleep(0.3)  # a Keychain dialog: the other keep reaches its second read meanwhile
        real_set(account, secret)
    keychain.set = set_outside_the_app_lock
    events = [{**EVENT, 'id': 'aaaa00000001'}, {**EVENT, 'id': 'aaaa00000002'}]
    workers = [threading.Thread(target=lambda e=e: ofertas.keep(e, OFFER, keychain, TODAY, lock=lock)) for e in events]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(10)
    assert held == [False]
    assert [ofertas.read(e['id'], keychain) for e in events] == [mr.readable_text(OFFER)] * 2


def test_a_kept_or_dismissed_mail_is_not_offered_again(sealed_env, env):  # noqa: F811
    other = {**EVENT, 'id': 'ffff00001111'}
    events = [EVENT, other, {**EVENT, 'id': 'eeee', 'offer': False}, {**EVENT, 'id': 'dddd', 'key': ''}]
    assert [e['id'] for e in ofertas.pending(events)] == ['abc123def456', 'ffff00001111']
    ofertas.keep(EVENT, OFFER, Keychain(), TODAY)
    ofertas.dismiss('ffff00001111')
    assert ofertas.pending(events) == []
    with pytest.raises(ValueError, match='ya está guardada'):
        ofertas.keep(EVENT, OFFER, Keychain(), TODAY)


def test_a_missing_window_program_refuses_instead_of_keeping_plain_text(env, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv('BUSQUEDA_VENTANA', str(tmp_path / 'nope'))
    monkeypatch.setattr(ofertas.documents, 'VENTANA_ARCHIVO', '')
    with pytest.raises(ValueError, match='programa de cifrado'):
        ofertas.keep(EVENT, OFFER, Keychain(), TODAY)
    assert not any(ofertas.folder().glob('*.enc')) if ofertas.folder().exists() else True


def test_the_offer_is_deleted_thirty_days_after_the_role_leaves_oferta(sealed_env, env):  # noqa: F811
    keychain = Keychain()
    ofertas.keep(EVENT, OFFER, keychain, '2026-11-24')
    sealed = next(ofertas.folder().glob('*.enc'))
    assert ofertas.sweep('2026-12-20', {'role-1': 'Offer'}) == [] and sealed.exists()
    assert ofertas.sweep('2026-12-21', {'role-1': 'Rejected'}) == [] and sealed.exists()  # leaving is dated today
    assert ofertas.sweep('2027-01-19', {'role-1': 'Rejected'}) == [] and sealed.exists()  # day 29
    assert ofertas.sweep('2027-01-20', {'role-1': 'Withdrawn'}) == ['abc123def456'] and not sealed.exists()
    assert ofertas.index()['abc123def456'].get('saved_on') is None
    with pytest.raises(ValueError, match='no está guardada'):
        ofertas.read('abc123def456', keychain)


def test_going_back_to_oferta_stops_the_clock(sealed_env, env):  # noqa: F811
    ofertas.keep(EVENT, OFFER, Keychain(), '2026-11-24')
    ofertas.sweep('2026-12-21', {'role-1': 'Onsite'})
    ofertas.sweep('2026-12-25', {'role-1': 'Offer'})
    assert ofertas.sweep('2027-02-01', {'role-1': 'Offer'}) == []
    assert ofertas.index()['abc123def456']['left_on'] is None


def test_the_sealed_folder_never_travels_in_tus_datos(sealed_env, env, tmp_path):  # noqa: F811
    ofertas.keep(EVENT, OFFER, Keychain(), TODAY)
    assert datos_zip.excluded('data/' + ofertas.FOLDER + '/abc.enc') and datos_zip.excluded('data/ofertas-cifradas/indice.json')


class Handler:
    def __init__(self, form=None, q=None):
        self.q, self.sess, self.flashes, self.redirected, self.pages = q or {}, {'csrf': 'tok', 'via': 'mac'}, [], [], []
        self.form = form

    def _flash(self, kind, text):
        self.flashes.append((kind, text))

    def _redirect(self, to):
        self.redirected.append(to)

    def _plain(self, status, text):
        self.pages.append((status, text))

    def page(self, active, title, body, **kw):
        self.pages.append((200, body))
        self.scripts = getattr(self, 'scripts', []) + [kw.get('script', '')]


def test_saving_from_the_role_page_reads_gmail_once_and_keeps_it_sealed(sealed_env, prepared, monkeypatch):  # noqa: F811
    _, row, _ = prepared
    event = {**EVENT, 'key': row['key']}
    monkeypatch.setattr(oferta_ui.mail_replies, 'load_events', lambda path=None: [event])
    monkeypatch.setattr(oferta_ui.core, 'find_row', lambda key, targets=None: row if key == row['key'] else None)
    keychain = Keychain()
    fetched = []
    monkeypatch.setattr(oferta_ui.gmail_alerts, 'fetch_message', lambda kc, mid, http=None: fetched.append(mid) or OFFER)
    app = type('A', (), {'lock': threading.RLock(), 'keychain': object(), 'targets_path': None})()
    views = oferta_ui.Views(app)
    monkeypatch.setattr(views, 'keychain', lambda: keychain)
    page = Handler(q={'k': row['key']})
    views.show(page)
    assert 'Este correo parece una oferta' in page.pages[0][1] and 'Guardar cifrada' in page.pages[0][1]
    h = Handler()
    views.keep(h, {'k': row['key'], 'id': event['id']})
    assert fetched == [event['id']] and h.flashes == [('ok', 'Guardé la oferta cifrada en este Mac. La vacante pasó a Oferta.')]
    after = Handler(q={'k': row['key']})
    views.show(after)
    assert 'Oferta guardada' in after.pages[0][1] and 'Este correo parece' not in after.pages[0][1]
    gone = Handler()
    views.delete(gone, {'k': row['key'], 'id': event['id']})
    assert not list(ofertas.folder().glob('*.enc')) and gone.flashes[0][0] == 'ok'
    # another role's offer cannot be deleted from this role's page
    ofertas.keep({**event, 'id': 'beef0000beef', 'key': 'someone-else'}, OFFER, keychain, TODAY)
    wrong = Handler()
    views.delete(wrong, {'k': row['key'], 'id': 'beef0000beef'})
    assert wrong.flashes[0][0] == 'err' and list(ofertas.folder().glob('*.enc'))


@pytest.mark.skipif(not (sys.platform == 'darwin' and __import__('shutil').which('swiftc')), reason='needs macOS and swiftc')
def test_the_window_program_seals_with_aes_gcm_and_refuses_a_wrong_key_or_edited_file(tmp_path):
    import subprocess
    (tmp_path / 'main.swift').write_text('import Foundation\nexit(Cifrado.ejecutar(descifrando: CommandLine.arguments[1] == "--descifrar"))\n')
    binary = tmp_path / 'cifrado'
    source = Path(__file__).parent.parent / 'tooling' / 'ventana' / 'Cifrado.swift'
    built = subprocess.run(['swiftc', '-swift-version', '5', str(source), str(tmp_path / 'main.swift'), '-o', str(binary)], capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    key, plain = 'ab' * 32, 'Base salary: MXN 78,000'.encode()

    def run(mode, key_hex, data):
        return subprocess.run([str(binary), mode], input=key_hex.encode() + b'\n' + data, capture_output=True)
    sealed = run('--cifrar', key, plain)
    assert sealed.returncode == 0 and plain not in sealed.stdout and len(sealed.stdout) == len(plain) + 28
    assert run('--descifrar', key, sealed.stdout).stdout == plain
    assert run('--descifrar', 'cd' * 32, sealed.stdout).returncode == 1
    assert run('--descifrar', key, sealed.stdout[:-1] + b'\x00').returncode == 1
    assert run('--cifrar', 'short', plain).returncode == 2


class LockedKeychain(Keychain):
    """A Keychain that refuses, as a locked login keychain or a denied dialog does."""

    def get(self, account):
        raise oferta_ui.gmail_alerts.GmailError('locked')

    def set(self, account, secret):
        raise oferta_ui.gmail_alerts.GmailError('locked')


def stub_views(row, event, keychain, monkeypatch):
    monkeypatch.setattr(oferta_ui.mail_replies, 'load_events', lambda path=None: [event])
    monkeypatch.setattr(oferta_ui.core, 'find_row', lambda key, targets=None: row if key == row['key'] else None)
    monkeypatch.setattr(oferta_ui.core, 'undispositioned', lambda targets: [])
    app = type('A', (), {'lock': threading.RLock(), 'keychain': object(), 'targets_path': None})()
    views = oferta_ui.Views(app)
    monkeypatch.setattr(views, 'keychain', lambda: keychain)
    return views


def test_a_locked_keychain_gives_a_sentence_and_never_a_500(sealed_env, prepared, monkeypatch):  # noqa: F811
    _, row, _ = prepared
    event = {**EVENT, 'key': row['key']}
    views = stub_views(row, event, LockedKeychain(), monkeypatch)
    monkeypatch.setattr(oferta_ui.gmail_alerts, 'fetch_message', lambda kc, mid, http=None: OFFER)
    h = Handler()
    views.keep(h, {'k': row['key'], 'id': event['id']})
    assert h.flashes == [('err', ofertas._LOCKED)] and ofertas.index() == {}
    ofertas.keep(event, OFFER, Keychain(), TODAY)
    page = Handler(q={'k': row['key']})
    views.show(page)
    assert page.pages[0][0] == 200 and ofertas._LOCKED in page.pages[0][1]


def test_a_failing_daily_sweep_is_recorded_and_the_page_still_opens(sealed_env, prepared, monkeypatch):  # noqa: F811
    _, row, _ = prepared
    views = stub_views(row, {**EVENT, 'key': row['key']}, Keychain(), monkeypatch)
    monkeypatch.setattr(oferta_ui.ofertas, 'sweep', lambda today, statuses: (_ for _ in ()).throw(OSError('disk')))
    monkeypatch.setattr(oferta_ui.core, 'db_rows', lambda sql: [])
    recorded = []
    monkeypatch.setattr(oferta_ui.failures, 'record', lambda source, exc: recorded.append(source))
    views.sweep()
    assert recorded == ['oferta barrido']


def test_a_damaged_index_is_set_aside_and_its_sealed_files_go_with_it(sealed_env, env):  # noqa: F811
    keychain = Keychain()
    ofertas.keep(EVENT, OFFER, keychain, TODAY)
    ofertas._index_path().write_text('{not json')
    ofertas.keep({**EVENT, 'id': 'fff000fff000'}, OFFER, keychain, TODAY)
    assert set(ofertas.index()) == {'fff000fff000'}
    assert [p.name for p in ofertas.folder().glob('*.enc')] == [ofertas._sealed('fff000fff000').name]
    assert list(ofertas.folder().glob('indice.json.corrupt-*'))


def test_a_pasted_offer_is_sealed_like_a_mail(sealed_env, prepared, monkeypatch):  # noqa: F811
    _, row, _ = prepared
    keychain = Keychain()
    views = stub_views(row, {**EVENT, 'key': row['key']}, keychain, monkeypatch)
    h = Handler()
    views.paste(h, {'k': row['key'], 'text': 'Base salary: MXN 78,000 per month.'})
    assert h.flashes == [('ok', 'Guardé la oferta cifrada en este Mac. La vacante pasó a Oferta.')]
    kept = ofertas.kept(row['key'])
    assert len(kept) == 1 and ofertas.read(kept[0]['id'], keychain) == 'Base salary: MXN 78,000 per month.'
    assert b'78,000' not in ofertas._sealed(kept[0]['id']).read_bytes()
    empty = Handler()
    views.paste(empty, {'k': row['key'], 'text': '  '})
    assert empty.flashes[0][0] == 'err' and len(ofertas.kept(row['key'])) == 1


def test_an_unanswered_offer_mail_asks_is_it_an_offer_in_the_roles_case_and_stops_once_answered():
    from tooling import decision_cards, decision_cards_html
    row = {'key': 'role-1', 'company': 'Example Co', 'title': 'Senior Planner', 'status': 'Applied'}
    sit = {'today': TODAY, 'search': None, 'interviews': [], 'stuck': []}
    mails = [EVENT, {**EVENT, 'id': 'plain', 'offer': False}]
    cards = decision_cards.build(sit, [row], {}, mails)
    asks = [c for c in cards if c['kind'] == 'offer']
    assert len(asks) == 1 and decision_cards_html.title_of(asks[0], TODAY).startswith('¿Es una oferta?')
    html = decision_cards_html.BODIES['offer'](asks[0], 'tok', TODAY, 'p')
    assert 'action=/oferta/guardar' in html and 'action=/oferta/descartar' in html
    assert not [c for c in decision_cards.build(sit, [row], {}, mails, answered={'abc123def456'}) if c['kind'] == 'offer']


class CountingLock:
    """An RLock that counts how deep its owner holds it, so a test can see what runs outside it."""

    def __init__(self):
        self.inner, self.depth = threading.RLock(), 0

    def __enter__(self):
        self.inner.acquire()
        self.depth += 1

    def __exit__(self, *exc):
        self.depth -= 1
        self.inner.release()


def test_sealing_and_opening_run_outside_the_app_lock(sealed_env, prepared, monkeypatch):  # noqa: F811
    _, row, _ = prepared
    event = {**EVENT, 'key': row['key']}
    keychain = Keychain()
    views = stub_views(row, event, keychain, monkeypatch)
    views.app.lock = CountingLock()
    monkeypatch.setattr(oferta_ui.gmail_alerts, 'fetch_message', lambda kc, mid, http=None: OFFER)
    depths = []
    real = ofertas._apply
    monkeypatch.setattr(ofertas, '_apply', lambda *a, **kw: depths.append(views.app.lock.depth) or real(*a, **kw))
    views.keep(Handler(), {'k': row['key'], 'id': event['id']})
    views.show(Handler(q={'k': row['key']}))
    assert len(depths) == 2 and depths == [0, 0]


def test_keeping_an_offer_moves_the_role_to_oferta_and_says_so(sealed_env, prepared, monkeypatch):  # noqa: F811
    _, row, _ = prepared
    event = {**EVENT, 'key': row['key']}
    views = stub_views(row, event, Keychain(), monkeypatch)
    moved = []
    monkeypatch.setattr(oferta_ui.workflow, 'offer_received', lambda key, today=None: moved.append(key) or True)
    monkeypatch.setattr(oferta_ui.gmail_alerts, 'fetch_message', lambda kc, mid, http=None: OFFER)
    h = Handler()
    views.keep(h, {'k': row['key'], 'id': event['id']})
    assert moved == [row['key']] and h.flashes == [('ok', 'Guardé la oferta cifrada en este Mac. La vacante pasó a Oferta.')]
    pasted = Handler()
    views.paste(pasted, {'k': row['key'], 'text': 'Base salary: MXN 78,000 per month.'})
    assert moved == [row['key']] * 2 and 'pasó a Oferta' in pasted.flashes[0][1]


def test_dropping_a_text_file_on_the_paste_box_fills_it_from_the_pages_own_script(sealed_env, prepared, monkeypatch, tmp_path):  # noqa: F811
    """The app's script-src admits only the page's nonce, so the drop cannot be an inline attribute. The page's script
    runs here in node against a stand-in box: dragover is allowed and the dropped file's text lands in the box."""
    import json
    import shutil
    import subprocess
    if not shutil.which('node'):
        pytest.skip('needs node')
    _, row, _ = prepared
    views = oferta_ui.Views(type('A', (), {'lock': threading.RLock(), 'keychain': Keychain(), 'targets_path': None,
                                           'scores': None})())
    h = Handler(q={'k': row['key']})
    h._profiles = lambda: []
    monkeypatch.setattr(oferta_ui.core, 'find_row', lambda key, path: row)
    monkeypatch.setattr(oferta_ui.core, 'undispositioned', lambda path: [])
    views.swept = oferta_ui.core._today()
    views.show(h)
    page, script = h.pages[0][1], h.scripts[0]
    assert 'ondrop' not in page and 'ondragover' not in page and 'id=oferta-texto' in page
    harness = tmp_path / 'drop.js'
    harness.write_text("""
const handlers = {}; const box = {value: '', addEventListener: (n, f) => { handlers[n] = f; }};
global.document = {getElementById: id => id === 'oferta-texto' ? box : null};
eval(process.argv[2]);
let prevented = 0; const mark = () => { prevented += 1; };
handlers.dragover({preventDefault: mark});
handlers.drop({preventDefault: mark, dataTransfer: {files: [{text: () => Promise.resolve('Base salary: MXN 78,000')}]}});
setTimeout(() => console.log(JSON.stringify({prevented, value: box.value})), 20);
""")
    out = subprocess.run(['node', str(harness), script], capture_output=True, text=True, timeout=30, check=True).stdout
    assert json.loads(out) == {'prevented': 2, 'value': 'Base salary: MXN 78,000'}
