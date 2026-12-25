#!/usr/bin/env python3
"""apns.py — the daily notice reaching a paired iPhone through Apple's push service, straight from this Mac.

No relay server. The push carries nothing of the search: a fixed title and body and `mutable-content`, so the app's
Notification Service Extension asks this Mac for today's sentence (`GET /api/extensiones/frase`, a request signed with
the device's extensions key after the Mac proved it holds it) and replaces the body on the phone. If that fails the
placeholder stays.

The key is the person's own APNs key (.p8), topic-specific and production-only for TOPIC. It is stored in the login
Keychain (SERVICE), never in a file, as the base64 of the PEM because `gmail_alerts.Keychain` only keeps that alphabet.
Python reads it back once, right after saving, only to check the save (`gmail_alerts.Keychain.set`); to send, the window
program (`busqueda --apns`, tooling/ventana/Apns.swift) reads it from the Keychain itself, signs the ES256 token and sends
over HTTP/2 to HOST, the only address it accepts. Key id and team id
are not secret and live in STATE_PATH (per Mac: datos_zip.MACHINE_FILES).

The request on the window program's stdin names the key id, team id and device tokens and holds the fixed payload;
`tests/test_apns.py` pins that the sentence is never in it.
"""
import base64
import contextlib
import json
import os
import re
import subprocess

try:
    import discover
    import documents
    import phone
    import state_file
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, documents, phone, state_file

HOST = "api.push.apple.com"
# The one address a push may go to; the window program knows only this one too.
ALLOWED_HOSTS = frozenset({"api.push.apple.com"})
TOPIC = "io.github.deepflowcoder.hunter"
SERVICE = "job-search-as-a-process.apns"
ACCOUNT = "p8"
TITLE = "Hunter"
BODY = "Hunter tiene algo para ti"
STATE_PATH = os.environ.get("APNS_STATE") or os.path.join(discover.ROOT, "data", "apns.json")
MAX_KEY = 4096
TIMEOUT = 60

# Apple's ids are ten letters or digits.
_ID_RX = re.compile(r"^[A-Z0-9]{10}$")
# What follows a PKCS#8 key's outer length: version 0, then the algorithm id-ecPublicKey on prime256v1 (P-256), the
# only curve APNs signs with. The outer length is not part of it: Apple's .p8 carries the curve parameters inside the
# private key too (outer 0x93), where openssl's own writer leaves them out (outer 0x87).
_P256_ALGORITHM = bytes.fromhex("020100301306072a8648ce3d020106082a8648ce3d030107")
_PEM_RX = re.compile(rb"^-----BEGIN PRIVATE KEY-----\s*([A-Za-z0-9+/=\s]+?)\s*-----END PRIVATE KEY-----\s*$")


def payload():
    """What Apple delivers: no sentence, no badge, no sound."""
    return {"aps": {"alert": {"title": TITLE, "body": BODY}, "mutable-content": 1}}


def valid_id(text, what):
    value = (text or "").strip().upper()
    if not _ID_RX.match(value):
        raise ValueError(f"{what}: son 10 letras o números, como los muestra tu cuenta de Apple.")
    return value


def _is_p256_pkcs8(der):
    """A DER SEQUENCE (short or one-byte long-form length) whose first fields are version 0 and the P-256 algorithm."""
    if len(der) < 4 or der[0] != 0x30:
        return False
    skip = 2 if der[1] < 0x80 else 3 if der[1] == 0x81 else 0
    return bool(skip) and der[skip:skip + len(_P256_ALGORITHM)] == _P256_ALGORITHM


def check_key(raw):
    """The .p8 bytes -> the same bytes when they are a P-256 private key in PEM; ValueError otherwise."""
    if not raw or len(raw) > MAX_KEY:
        raise ValueError("Ese archivo no es una llave .p8 de Apple.")
    found = _PEM_RX.match(raw.strip())
    try:
        der = base64.b64decode(found.group(1), validate=False) if found else b""
    except ValueError:
        der = b""
    if not _is_p256_pkcs8(der):
        raise ValueError("Ese archivo no es una llave .p8 de Apple: debe ser una llave privada P-256.")
    return raw.strip()


def state(path=None):
    """{"key_id", "team_id", "has_key"}; a missing or unreadable file is empty."""
    try:
        found = state_file.read(path or STATE_PATH, {})
    except state_file.Unreadable:
        return {}
    return found if isinstance(found, dict) else {}


def configured(path=None):
    s = state(path)
    return bool(s.get("has_key") and s.get("key_id") and s.get("team_id"))


def store_key(keychain, raw, key_id, team_id, path=None):
    """Keeps the key in the Keychain and its two ids beside it. Nothing is written when any part is refused."""
    key_id, team_id = valid_id(key_id, "Identificador de la llave"), valid_id(team_id, "Identificador del equipo")
    pem = check_key(raw)
    keychain.set(ACCOUNT, base64.b64encode(pem).decode("ascii"))
    state_file.write(path or STATE_PATH, json.dumps({"key_id": key_id, "team_id": team_id, "has_key": True}, indent=2))


def forget_key(keychain, path=None):
    keychain.delete(ACCOUNT)
    state_file.write(path or STATE_PATH, json.dumps({}, indent=2))


def unavailable():
    """Why the switch cannot work on this Mac, or ''."""
    if not documents._ventana():
        return ("Hunter manda los avisos con el programa de su ventana, y esta copia no lo tiene. "
                "Abre Hunter desde su ventana (Hunter.app) para usarlo.")
    return ""


def request(tokens, path=None):
    """The JSON the window program reads on stdin; refuses an unconfigured key or a token that is not a device token."""
    s = state(path)
    if not configured(path):
        raise ValueError("Falta la llave de avisos de Apple en Ajustes → Teléfono.")
    clean = [t for t in tokens if phone.TOKEN_RX.match(t)]
    return {"host": HOST, "topic": TOPIC, "service": SERVICE, "account": ACCOUNT, "key_id": s["key_id"],
            "team_id": s["team_id"], "tokens": clean, "payload": payload()}


def deliver(tokens, *, runner=None, path=None):
    """Hands the tokens to the window program; -> [{"token", "status", "reason"}] in its words, [] when it fails.
    A request for any address outside ALLOWED_HOSTS is refused before the program starts."""
    if not tokens:
        return []
    body = request(tokens, path)
    if body["host"] not in ALLOWED_HOSTS:
        raise ValueError("Solo se envía a api.push.apple.com.")
    program = documents._ventana()
    if not program:
        return []
    try:
        done = (runner or subprocess.run)([str(program), "--apns"], input=json.dumps(body).encode(),
                                          capture_output=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    if done.returncode:
        return []
    answers = []
    for line in (done.stdout or b"").decode("utf-8", "replace").splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("token") in body["tokens"] and isinstance(item.get("status"), int):
            answers.append({"token": item["token"], "status": item["status"], "reason": str(item.get("reason") or "")[:80]})
    return answers


def send_to(devices, *, runner=None, path=None, phone_path=None, lock=None):
    """Pushes the fixed notice to (device id, token) pairs; drops a token Apple says is gone (410), under `lock`
    when given (the daily step's: the push itself goes out without it).
    -> (how many Apple took, Apple's reasons for the ones it refused, such as BadDeviceToken)."""
    by_token = {token: device_id for device_id, token in devices}
    took, reasons = 0, []
    for answer in deliver(list(by_token), runner=runner, path=path):
        if answer["status"] == 200:
            took += 1
            continue
        reasons.append(answer["reason"] or f"HTTP {answer['status']}")
        if answer["status"] == 410:
            with lock or contextlib.nullcontext():
                phone.drop_token(by_token[answer["token"]], answer["token"], phone_path)
    return took, reasons


def targets(path=None, phone_path=None):
    """The (device id, token) pairs a notice would go to now; [] when no key is configured."""
    if not configured(path):
        return []
    try:
        return phone.tokens(phone.load(phone_path))
    except state_file.Unreadable:
        return []


def test_notice(device_id, *, runner=None, path=None, phone_path=None):
    """«Probar aviso»: the same fixed notice, now, to one device. -> (sent, a sentence for the person).
    Not a daily notice: it records nothing, so the day's own notice still goes out, and the phone's extension
    finds no sentence unless the day's notice already ran."""
    if not configured(path):
        return False, "Falta la llave de avisos de Apple: súbela en Ajustes → Teléfono de tu Mac."
    why = unavailable()
    if why:
        return False, why
    try:
        found = [(i, t) for i, t in phone.tokens(phone.load(phone_path)) if i == device_id]
    except state_file.Unreadable:
        return False, "No pude leer el archivo del teléfono."
    if not found:
        return False, "Este iPhone no tiene los avisos activados."
    took, reasons = send_to(found, runner=runner, path=path, phone_path=phone_path)
    if took:
        return True, "Listo: el aviso va en camino."
    why = f" Apple dijo: {reasons[0]}." if reasons else " Apple no contestó."
    return False, "Apple no aceptó el aviso." + why + " Revisa la llave y los identificadores en Ajustes → Teléfono."
