"""Offer mail kept encrypted on this Mac, only after the person says yes.

mail_replies flags a message that reads like an offer and stores its id, nothing else. When the person agrees,
Hunter reads that one message from Gmail once, keeps its text sealed with AES-GCM (CryptoKit, in the window
program's windowless `--cifrar` mode) and puts the key in the login Keychain. The sealed file and its small index
stay in a folder that Tus datos never exports: without this Mac's Keychain they open for nobody. The text is
deleted 30 days after the role leaves Oferta.
"""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess

try:
    import documents
    import gmail_alerts
    import mail_replies
    import state_file
except ImportError:
    from tooling import documents, gmail_alerts, mail_replies, state_file

SERVICE = 'job-search-as-a-process.ofertas'
ACCOUNT = 'clave'
FOLDER = 'ofertas-cifradas'  # datos_zip.EXCLUDED_DIRS: per Mac, never exported
KEEP_DAYS = 30
STAGE = 'Offer'


def folder():
    return Path(mail_replies.EVENTS_PATH).parent / FOLDER


def _index_path():
    return folder() / 'indice.json'


def index():
    return state_file.read(_index_path(), {})


def _save_index(value):
    state_file.write(_index_path(), json.dumps(value, ensure_ascii=False, indent=2))


def _name(message_id):
    return hashlib.sha256(message_id.encode()).hexdigest()[:24]


def _sealed(message_id):
    return folder() / (_name(message_id) + '.enc')


def _terms_file(message_id):
    return folder() / (_name(message_id) + '.terminos.enc')


def save_terms(message_id, value, keychain, runner=None):
    """The person's confirmed terms and chosen ask, sealed beside the offer: figures are as private as the mail."""
    if not (index().get(message_id) or {}).get('saved_on'):
        raise ValueError('Esa oferta no está guardada en este Mac.')
    sealed = _apply('--cifrar', mac_key(keychain), json.dumps(value, ensure_ascii=False).encode('utf-8'), runner)
    fd = os.open(_terms_file(message_id), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as out:
        out.write(sealed)


def load_terms(message_id, keychain, runner=None):
    """What `save_terms` kept, or {} when nothing was confirmed yet."""
    target = _terms_file(message_id)
    if not target.is_file():
        return {}
    key = keychain.get(ACCOUNT)
    if not key:
        raise ValueError('Falta la llave de las ofertas en el Llavero de este Mac; la oferta no se puede abrir.')
    return json.loads(_apply('--descifrar', key, target.read_bytes(), runner).decode('utf-8'))


def pending(events):
    """Mail flagged as a possible offer that the person has neither kept nor dismissed, newest first."""
    seen = index()
    mine = [e for e in events if e.get('offer') and e.get('key') and e.get('id') not in seen]
    return sorted(mine, key=lambda e: str(e.get('at') or ''), reverse=True)


def kept(key):
    """The index entries of one role's kept offers, newest first."""
    mine = [{'id': i, **v} for i, v in index().items() if v.get('key') == key and v.get('saved_on')]
    return sorted(mine, key=lambda v: v['saved_on'], reverse=True)


def mac_key(keychain):
    """This Mac's offer key: read from the Keychain, made there on first use. 64 hex characters, never printed."""
    found = keychain.get(ACCOUNT)
    if found:
        return found
    fresh = secrets.token_hex(32)
    keychain.set(ACCOUNT, fresh)
    return fresh


def _window():
    program = documents._ventana()
    if not program:
        raise ValueError('Hunter no encuentra su programa de cifrado; abre Hunter desde su ventana.')
    return str(program)


def _apply(mode, key, data, runner):
    """Runs the window program's cifrar/descifrar: the key and bytes travel on stdin, never in arguments."""
    result = (runner or subprocess.run)([_window(), mode], input=key.encode() + b'\n' + data, capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError('No pude abrir la oferta guardada.' if mode == '--descifrar' else 'No pude cifrar la oferta.')
    return result.stdout


def keep(event, keychain, today, *, http=None, runner=None, fetch=None):
    """Reads the flagged message once and keeps its text sealed. Returns the index entry."""
    message_id = event['id']
    if message_id in index():
        raise ValueError('Esa oferta ya está guardada o descartada.')
    raw = fetch(message_id) if fetch else gmail_alerts.fetch_message(keychain, message_id, http=http)
    text = mail_replies.readable_text(raw)
    sealed = _apply('--cifrar', mac_key(keychain), text.encode('utf-8'), runner)
    target = _sealed(message_id)
    folder().mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as out:
        out.write(sealed)
    entry = {'key': event['key'], 'company': event.get('company', ''), 'saved_on': today, 'left_on': None}
    saved = index()
    saved[message_id] = entry
    _save_index(saved)
    return entry


def dismiss(message_id):
    saved = index()
    saved.setdefault(message_id, {'key': '', 'dismissed': True})
    _save_index(saved)


def read(message_id, keychain, runner=None):
    """The kept text, opened with this Mac's Keychain key. ValueError when it was never kept or does not open."""
    entry = index().get(message_id)
    if not entry or not entry.get('saved_on') or not _sealed(message_id).is_file():
        raise ValueError('Esa oferta no está guardada en este Mac.')
    key = keychain.get(ACCOUNT)
    if not key:
        raise ValueError('Falta la llave de las ofertas en el Llavero de este Mac; la oferta no se puede abrir.')
    return _apply('--descifrar', key, _sealed(message_id).read_bytes(), runner).decode('utf-8')


def forget(message_id):
    saved = index()
    entry = saved.get(message_id)
    if entry is None:
        return
    for target in (_sealed(message_id), _terms_file(message_id)):
        target.unlink(missing_ok=True)
    if _sealed(message_id).exists() or _terms_file(message_id).exists():
        raise OSError('No pude borrar la oferta guardada.')
    saved[message_id] = {'key': entry.get('key', ''), 'dismissed': True}
    _save_index(saved)


def sweep(today, statuses):
    """Deletes each kept offer 30 days after its role left Oferta. `statuses`: role key -> current stage.

    The first sweep that finds a role out of Oferta dates its leaving; coming back clears the date.
    Returns the ids deleted.
    """
    saved = index()
    deleted, changed = [], False
    for message_id, entry in list(saved.items()):
        if not entry.get('saved_on'):
            continue
        out = statuses.get(entry['key']) != STAGE
        if out and not entry.get('left_on'):
            entry['left_on'] = today
            changed = True
        elif not out and entry.get('left_on'):
            entry['left_on'] = None
            changed = True
        if entry.get('left_on') and dt.date.fromisoformat(today) >= dt.date.fromisoformat(entry['left_on']) + dt.timedelta(days=KEEP_DAYS):
            deleted.append(message_id)
    if changed:
        _save_index(saved)
    for message_id in deleted:
        forget(message_id)
    return deleted
