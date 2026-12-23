"""Offer mail kept encrypted on this Mac, only after the person says yes.

mail_replies flags a message that reads like an offer and stores its id, nothing else. When the person agrees,
Hunter reads that one message from Gmail once, keeps its text sealed with AES-GCM (CryptoKit, in the window
program's windowless `--cifrar` mode) and puts the key in the login Keychain. The sealed file and its small index
stay in a folder that Tus datos never exports: without this Mac's Keychain they open for nobody. The text is
deleted 30 days after the role leaves Oferta. The terms the person confirmed and the ask they chose are their own
figures, not the mail: they sit in `ofertas-terminos.json` beside the mail events, travel in Tus datos and stay.
"""
import contextlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import threading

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
_first_key = threading.Lock()  # only this process keeps offers; never the app lock, a Keychain dialog can wait 30 s
_LOCKED = 'El Llavero de este Mac no dejó leer la llave de las ofertas; desbloquéalo e inténtalo de nuevo.'


def folder():
    return Path(mail_replies.EVENTS_PATH).parent / FOLDER


def _index_path():
    return folder() / 'indice.json'


def index():
    return state_file.read(_index_path(), {})


def _index_for_write():
    """The index for a writer. One that fails to parse is set aside by `read_for_write`; sealed files it no longer
    names are removed then, or the 30-day deletion would silently never reach them."""
    value = state_file.read_for_write(_index_path(), {})
    known = {_name(i) for i in value}
    for target in folder().glob('*.enc'):
        if target.name.split('.')[0] not in known:
            target.unlink(missing_ok=True)
    return value


def _save_index(value):
    state_file.write(_index_path(), json.dumps(value, ensure_ascii=False, indent=2))


def _name(message_id):
    return hashlib.sha256(message_id.encode()).hexdigest()[:24]


def _sealed(message_id):
    return folder() / (_name(message_id) + '.enc')


def _terms_path():
    return Path(mail_replies.EVENTS_PATH).parent / 'ofertas-terminos.json'


def save_terms(role_key, message_id, value, company=''):
    """The person's confirmed terms, chosen ask and last model draft for one offer, filed under its role in the private
    data that Tus datos exports. Nothing here needs the sealed mail, so they open on another Mac and outlive its deletion."""
    store = state_file.read_for_write(_terms_path(), {})
    store[role_key] = {**(store.get(role_key) or {}), message_id: {**value, 'company': company}}
    state_file.write(_terms_path(), json.dumps(store, ensure_ascii=False, indent=2))


def terms_for(role_key):
    """Every offer's saved terms of one role: {message id: value}."""
    return state_file.read(_terms_path(), {}).get(role_key) or {}


def load_terms(role_key, message_id):
    """What `save_terms` kept, or {} when nothing was confirmed yet."""
    return terms_for(role_key).get(message_id) or {}


def all_terms():
    """{role key: {message id: value}} of every role."""
    return state_file.read(_terms_path(), {})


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
    """This Mac's offer key: read from the Keychain, made there on first use. 64 hex characters, never printed. The
    first key is made under a lock of this module after reading again: two first keeps must not each make one, or the
    offer sealed with the overwritten key would never open."""
    try:
        found = keychain.get(ACCOUNT)
        if found:
            return found
        with _first_key:
            found = keychain.get(ACCOUNT)
            if found:
                return found
            fresh = secrets.token_hex(32)
            keychain.set(ACCOUNT, fresh)
    except gmail_alerts.GmailError:
        raise ValueError(_LOCKED) from None
    return fresh


def _key(keychain):
    try:
        key = keychain.get(ACCOUNT)
    except gmail_alerts.GmailError:
        raise ValueError(_LOCKED) from None
    if not key:
        raise ValueError('Falta la llave de las ofertas en el Llavero de este Mac; la oferta no se puede abrir.')
    return key


def _window():
    program = documents._ventana()
    if not program:
        raise ValueError('Hunter no encuentra su programa de cifrado; abre Hunter desde su ventana.')
    return str(program)


def _apply(mode, key, data, runner):
    """Runs the window program's cifrar/descifrar: the key and bytes travel on stdin, never in arguments."""
    try:
        result = (runner or subprocess.run)([_window(), mode], input=key.encode() + b'\n' + data, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise ValueError('No pude abrir la oferta guardada.' if mode == '--descifrar' else 'No pude cifrar la oferta.') from None
    if result.returncode:
        raise ValueError('No pude abrir la oferta guardada.' if mode == '--descifrar' else 'No pude cifrar la oferta.')
    return result.stdout


def keep(event, raw, keychain, today, *, runner=None, lock=None):
    """Keeps the flagged message's text sealed (`raw` is the message Gmail returned, or the text the person pasted). The Keychain and the window
    program run outside `lock`; only the file and the index are written inside it. Returns the index entry."""
    message_id = event['id']
    sealed = _apply('--cifrar', mac_key(keychain), (raw[:mail_replies.MAX_OFFER] if isinstance(raw, str) else mail_replies.readable_text(raw)).encode('utf-8'), runner)
    with lock or contextlib.nullcontext():
        saved = _index_for_write()
        if message_id in saved:
            raise ValueError('Esa oferta ya está guardada o descartada.')
        folder().mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(_sealed(message_id), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'wb') as out:
            out.write(sealed)
        entry = {'key': event['key'], 'company': event.get('company', ''), 'saved_on': today, 'left_on': None}
        saved[message_id] = entry
        _save_index(saved)
    return entry


def dismiss(message_id):
    saved = _index_for_write()
    saved.setdefault(message_id, {'key': '', 'dismissed': True})
    _save_index(saved)


def read(message_id, keychain, runner=None):
    """The kept text, opened with this Mac's Keychain key. ValueError when it was never kept or does not open."""
    entry = index().get(message_id)
    if not entry or not entry.get('saved_on') or not _sealed(message_id).is_file():
        raise ValueError('Esa oferta no está guardada en este Mac.')
    return _apply('--descifrar', _key(keychain), _sealed(message_id).read_bytes(), runner).decode('utf-8')


def forget(message_id):
    saved = _index_for_write()
    entry = saved.get(message_id)
    if entry is None:
        return
    _sealed(message_id).unlink(missing_ok=True)
    if _sealed(message_id).exists():
        raise OSError('No pude borrar la oferta guardada.')
    saved[message_id] = {'key': entry.get('key', ''), 'dismissed': True}
    _save_index(saved)


def sweep(today, statuses):
    """Deletes each kept offer 30 days after its role left Oferta. `statuses`: role key -> current stage.

    The first sweep that finds a role out of Oferta dates its leaving; coming back clears the date.
    Returns the ids deleted.
    """
    saved = _index_for_write()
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
