"""Hunter sends one application, once, under a permission the person gave for that one role.

Everything that decides a send lives here, as code the model never reaches: the permit (one role, one use, 24 hours,
tied to the hashes of what the person saw), `may_send` (every condition at once; the first that fails is the one line
the person reads), the attempt written before the press, its outcome, the daily cap and the unlock of an application
system, which is computed from the person's own sent applications and is not a setting.

The press itself is `tooling/enviar_ventana.js`, which `envio_ui` hands to the form window only when `begin_attempt`
succeeded, and which is the only click on a final button in the product. No standing rule, quota, batch or schedule
reaches this module: a send traces to one permit.
"""
import datetime as dt
import hashlib
import json
import threading
import uuid
from pathlib import Path

from tooling import prefill, state_file

DIR = Path(prefill.STATE_DIR) / "envio"
PERMIT_TTL = 24 * 3600      # seconds a permit lives
UNLOCK_SYSTEM = 10          # the person's own applications, in a row without a corrected field, on one system
UNLOCK_TOTAL = 20           # and on every system together
DEFAULT_CAP, MAX_CAP = 3, 10
SYSTEMS = {"greenhouse", "lever", "ashby", "workable", "workday", "teamtailor", "bamboohr", "eightfold"}  # prefill.route names
OUTCOMES = ("confirmada", "rechazada", "desconocida", "cancelada")  # cancelada: nothing was pressed, so it is no attempt
# What a fill left to the person that a send must never decide for them: «¿usaste IA?» is theirs to answer, and no type of
# consent is accepted on their behalf until they save it once (the standing answers of the plan's second part).
BLOCKING_LEFT = {"ia": "Hay una pregunta sobre el uso de IA: la respondes tú.",
                 "consentimiento": "Hay un consentimiento: Hunter aún no consulta los que guardaste, así que lo decides tú."}
LOCK = threading.RLock()


def _path(name):
    return Path(DIR) / name


def _read(name, default):
    return state_file.read(_path(name), default)


def _write(name, value):
    state_file.write(_path(name), json.dumps(value, ensure_ascii=False, indent=2))


def _sha(raw):
    return hashlib.sha256(raw if isinstance(raw, bytes) else str(raw).encode("utf-8")).hexdigest()


def case_hashes(pdf, note, answers):
    """What the person saw before giving a permission: the exact PDF bytes, the approved note's text and the answers
    Hunter would place (their saved data and answers for this role). A change to any of them ends the permit."""
    return {"cv": _sha(pdf or b""), "note": _sha(note or ""),
            "answers": _sha(json.dumps(answers, sort_keys=True, ensure_ascii=False))}


# ---------- permits ----------
def grant(key, case, now):
    """The person's permission for this one role. Refused when an attempt already exists: nothing is retried."""
    with LOCK:
        if attempt_of(key) or applied(key):
            raise ValueError("Esta vacante ya tuvo un intento de envío: Hunter no lo repite. Revísala tú.")
        permits = _read("permisos.json", {})
        permits[key] = {"granted": now, "expires": now + PERMIT_TTL, "case": case}
        _write("permisos.json", permits)
        return permits[key]


def live(key, now):
    """The permit of a role while it lasts, else None. Reading never spends it."""
    permit = _read("permisos.json", {}).get(key)
    return permit if permit and now < permit.get("expires", 0) else None


def revoke(key):
    """One click removes the permit, and cancels an attempt whose press was not armed yet (`arm`): the person's word
    holds until the instant of the click."""
    with LOCK:
        permits = _read("permisos.json", {})
        removed = permits.pop(key, None) is not None
        if removed:
            _write("permisos.json", permits)
        pending = attempt_of(key)
        if pending and pending["outcome"] is None and not pending.get("armed"):
            finish(pending["id"], "cancelada")
            removed = True
        return removed


# ---------- attempts ----------
def attempts():
    return _read("intentos.json", [])


def attempt_of(key):
    """The role's attempt that counts: one cancelled before the press never happened."""
    return next((a for a in attempts() if a["key"] == key and a["outcome"] != "cancelada"), None)


def _day(now):
    return dt.datetime.fromtimestamp(now).date().isoformat()


def sent_today(now, skip=None):
    """Attempts that count on the day of `now`; `skip` leaves out the one now asking for its last word."""
    return sum(a["day"] == _day(now) and a["outcome"] != "cancelada" and a["id"] != skip for a in attempts())


def _is_cap(value):
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MAX_CAP


def cap():
    value = _read("ajustes.json", {}).get("cap", DEFAULT_CAP)
    return value if _is_cap(value) else DEFAULT_CAP


def set_cap(value):
    if not _is_cap(value):
        raise ValueError(f"El tope diario va de 1 a {MAX_CAP}.")
    with LOCK:
        state_file.update(_path("ajustes.json"), {"cap": value})


def begin_attempt(key, *, load, system, url, now, sent=()):
    """Write the attempt, then spend the permit: the record exists before the press, so a crash can never leave a send
    that nothing wrote down. Returns the attempt, or raises ValueError (the reason, one line) when it may not start."""
    with LOCK:
        permit = live(key, now)
        if not permit:
            raise ValueError(VERDICTS["sin_permiso"])
        if attempt_of(key) or applied(key):
            raise ValueError(VERDICTS["intento_previo"])
        if sent_today(now) >= cap():
            raise ValueError(VERDICTS["tope"].format(cap=cap()))
        entry = {"id": uuid.uuid4().hex, "key": key, "load": str(load), "system": system, "url": url, "at": now,
                 "day": _day(now), "case": permit["case"], "expires": permit["expires"], "sent": list(sent), "armed": False, "outcome": None}
        _write("intentos.json", attempts() + [entry])
        permits = _read("permisos.json", {})
        permits.pop(key, None)
        _write("permisos.json", permits)
        return entry


def arm(attempt_id, load, sent, now=None):
    """The last word before the click: only an attempt nobody cancelled, of this very page load and showing exactly the
    values that were written down, is armed (once). Armed, it counts on the day of the click, which is the day of the
    send. Returns the one-line reason when it is not."""
    with LOCK:
        items = attempts()
        entry = next((a for a in items if a["id"] == attempt_id), None)
        if entry is None or entry["outcome"] is not None:
            return "El envío se canceló antes del clic."
        if entry["armed"]:
            return "Este envío ya se intentó: Hunter no lo repite."
        if entry["load"] != str(load):
            return "La página cambió: Hunter no envía."
        if list(sent) != entry["sent"]:
            return VERDICTS["cambio"]
        entry["armed"] = True
        if now is not None:
            entry["day"] = _day(now)
        _write("intentos.json", items)
        return ""


def finish(attempt_id, outcome, now=None):
    """Record how an attempt ended, once. An attempt with no outcome stays «desconocida»; nothing runs it again."""
    if outcome not in OUTCOMES:
        raise ValueError("Resultado no válido.")
    with LOCK:
        items = attempts()
        entry = next((a for a in items if a["id"] == attempt_id), None)
        if entry is None or entry["outcome"] is not None:
            return None
        entry["outcome"], entry["ended"] = outcome, now
        _write("intentos.json", items)
        return entry


def outcome_of(entry):
    return entry["outcome"] or "desconocida"


# ---------- the person's own applications: what unlocks a system ----------
def registro():
    return _read("registro.json", [])


def record_application(key, system, by, changed, now, load="", unsure=False, click=""):
    """One application per role. It stays pending, and counts for nothing, until `confirm_application` marks it: no page of
    this version is ever tied to a click, so only the tests mark one; a click the site refused sends nothing and earns nothing. `changed` counts the fields Hunter filled that the person corrected (None
    when it was not measured). Only the person's own measured sends can unlock a system; Hunter's never do. `unsure` keeps
    the click on record as an uncertain send from the moment it is seen, so closing the window never frees the role for another permit."""
    if by not in ("persona", "hunter"):
        raise ValueError("Quién envió: persona u hunter.")
    with LOCK:
        if applied(key):
            # The first send of a role is the fact: a later measurement never replaces it. Another click of the same
            # uncertain record is only noted, so its own receipt can still be kept with the click that produced it.
            items = registro()
            entry = next((x for x in items if x["key"] == key), None)
            if entry and entry.get("unknown") and not entry["confirmed"] and click and click != entry.get("click") \
                    and all(c["click"] != str(click) for c in entry.get("clicks", [])):
                entry["clicks"] = [*entry.get("clicks", []), {"click": str(click), "load": str(load)}]
                _write("registro.json", items)
            return
        items = [x for x in registro() if x["key"] != key]
        items.append({"key": key, "system": system, "by": by, "changed": changed, "at": now, "load": str(load),
                      "confirmed": False, **({"unknown": True} if unsure else {}), **({"click": str(click)} if click else {})})
        _write("registro.json", items)


def attach_receipt(key, load, click, sent):
    """What the form verifiably held when the browser built the submission of the person's own click (answers and the
    attachment's digest), kept on that click's record apart from how it ended. Only the click that made the record may
    attach it (another click on the same page never does); it never changes the record's state or replaces a receipt."""
    with LOCK:
        items = registro()
        entry = next((x for x in items if x["key"] == key), None)
        if not entry or entry["by"] != "persona" or not click or entry.get("sent"):
            return False
        # The click that made the record, or a later click noted on it, each on its own load: never another click's data.
        own = [{"click": entry.get("click"), "load": entry["load"]}, *entry.get("clicks", [])]
        if not any(c["click"] == str(click) and c["load"] == str(load) for c in own):
            return False
        entry["sent"] = sent
        entry["sent_click"] = str(click)
        _write("registro.json", items)
        return True


def confirm_application(key, load, now):
    """A page of another load, within an hour of the click, says the application arrived: it counts. True if it did."""
    with LOCK:
        items = registro()
        entry = next((x for x in items if x["key"] == key), None)
        if not entry or entry["confirmed"] or entry["load"] == str(load) or now - entry["at"] > 3600:
            return False
        entry["confirmed"] = True
        _write("registro.json", items)
        return True


def mark_unknown(key, load, now):
    """A later page of another load, within an hour of the person's click, looks like a thank-you, but nothing ties it to
    that click: the click stays on record as an uncertain send (never credited, never repeated). True if it was noted."""
    with LOCK:
        items = registro()
        entry = next((x for x in items if x["key"] == key), None)
        if not entry or entry["confirmed"] or entry["load"] == str(load) or now - entry["at"] > 3600:
            return False
        entry["unknown"] = True
        _write("registro.json", items)
        return True


def receipt_of(key):
    """What the form held when the browser built the submission of the person's own click: the only receipt there is. What
    Hunter wrote down before its own press (an attempt, `.envio.json`) is what was authorized, never a transmission: it keeps
    the role from being sent twice and is not offered here."""
    return next((x["sent"] for x in registro() if x["key"] == key and x.get("sent")), None)


def uncertain(key):
    return any(x["key"] == key and x.get("unknown") and not x.get("confirmed") for x in registro())


def applied(key):
    """The person already sent this role's application themselves, confirmed or left uncertain by a later page: Hunter never sends it again."""
    return any(x["key"] == key and (x.get("confirmed") or x.get("unknown")) for x in registro())


def _streak(items):
    n = 0
    for entry in reversed(items):
        if entry["by"] != "persona":
            continue  # a send of Hunter's own neither adds to the person's run nor erases it
        if not isinstance(entry["changed"], int) or entry["changed"] > 0:
            break
        n += 1
    return n


def _confirmed():
    return [x for x in registro() if x.get("confirmed")]


def unlock_progress(system):
    """(system's run, overall run) of the person's own applications in which they corrected no field. One correction, or
    an application that was never measured, ends the run; one Hunter sent is ignored: a system earns sending only from
    the person's own evidence."""
    items = _confirmed()
    return _streak([x for x in items if x["system"] == system]), _streak(items)


def unlocked(system):
    mine, total = unlock_progress(system)
    return system in SYSTEMS and mine >= UNLOCK_SYSTEM and total >= UNLOCK_TOTAL


# ---------- every condition ----------
# The window cannot yet withdraw a permit in the instant between Hunter's last word and the click, so the click stays the
# person's until that is proven (the person's decision on «Dejarme el clic hasta garantizar la retirada»). Tests of the press
# turn it on; nothing in production does.
WITHDRAWAL_PROVEN = False

VERDICTS = {
    "retirada": "Hunter aún no puede retirar tu permiso hasta el último instante, así que el clic de enviar sigue siendo tuyo.",
    "sin_permiso": "No hay un permiso tuyo vigente para esta vacante.",
    "caso_cambio": "Cambió algo de lo que viste (el PDF o las respuestas): vuelve a dar el permiso.",
    "estado": "La vacante ya no está en preparación.",
    "puntaje": "No pasa tu puntaje mínimo y no hay una razón tuya guardada.",
    "sistema": "No conozco este sistema de postulación.",
    "sin_ganar": "Este sistema aún no gana el envío: {mine} de {need} tuyas sin corregir un campo.",
    "pagina": "La página no es la del formulario propio de esta vacante.",
    "intento_previo": "Esta vacante ya tuvo un intento de envío: Hunter no lo repite.",
    "tope": "Ya llegaste al tope de {cap} envíos de hoy.",
    "ia": BLOCKING_LEFT["ia"], "consentimiento": BLOCKING_LEFT["consentimiento"],
    "llenando": "Hunter todavía está llenando la página.",
    "captcha": "Hay un captcha: lo resuelves tú.",
    "contrasena": "La página pide una contraseña: la escribes tú.",
    "paso": "Esta página es un paso intermedio, no el final.",
    "faltan": "Quedan preguntas obligatorias sin responder.",
    "corregir": "La página marca algo por corregir.",
    "ayuda": "No puedo comprobar que esta página esté lista para enviar.",
    "botones": "No hay exactamente un botón final de envío.",
    "cambio": "Lo que hay en la página no es lo que Hunter llenó (cambió o ya venía puesto): lo revisas tú.",
    "prohibido": "La página dice que no admite envíos automáticos: el clic es tuyo.",
    "restriccion": "La página tiene ahora una pregunta que siempre contestas tú (IA o consentimiento): el clic es tuyo.",
    "archivo": "El archivo adjunto no es el CV que viste.",
    "llenado_previo": "Esta página se llenó antes de lo que viste ahora: ábrela de nuevo con «Llenar en Hunter».",
    "tocada": "Tocaste la página: Hunter no envía sobre lo que cambiaste.",
}


def _reading_code(reading):
    state, reason = reading.get("state"), reading.get("reason") or ""
    if state == "ready":
        return None
    if state == "filling":
        return "llenando"
    if state == "help":
        return {"captcha": "captcha", "password": "contrasena", "buttons": "botones", "no-send": "botones"}.get(reason, "ayuda")
    return {"missing": "faltan", "check": "corregir", "step": "paso"}.get(state, "ayuda")


def may_send(*, key, row, system, own_page, gate_ok, case, reading, left, now, earlier=False):
    """(code, line): ("ok", "") only when every condition holds; otherwise the first that fails and its one line.
    The caller computes what only it can read (`own_page`: the page is the role's own application form; `gate_ok`: the
    score or the person's recorded reason; `case`: hashes of what would go out now; `left`: reasons the fill left to the
    person; `reading`: the page's own reading, `touched` included). Nothing else may decide a send."""
    def no(code, **fmt):
        return code, VERDICTS[code].format(**fmt)

    permit = live(key, now)
    if not permit:
        return no("sin_permiso")
    if permit["case"] != case:
        return no("caso_cambio")
    if row.get("status") not in prefill.PREPARING:
        return no("estado")
    if not gate_ok:
        return no("puntaje")
    if system not in SYSTEMS:
        return no("sistema")
    if not unlocked(system):
        return no("sin_ganar", mine=unlock_progress(system)[0], need=UNLOCK_SYSTEM)
    if not own_page:
        return no("pagina")
    if attempt_of(key) or earlier or applied(key):
        return no("intento_previo")
    if sent_today(now) >= cap():
        return no("tope", cap=cap())
    if reading.get("forbids"):
        return no("prohibido")
    for reason in left:
        if reason in BLOCKING_LEFT:
            return no(reason)
    code = _reading_code(reading)
    if code:
        return no(code)
    if reading.get("touched") is not False:
        return no("tocada")
    if reading.get("drift") != 0 or reading.get("prefilled") != 0:
        return no("cambio")
    return "ok", ""


# ---------- receipts in the role's own folder ----------
def has_receipt(root, skip=None):
    """A send of Hunter's own written in the role's folder (it travels with Tus datos): an attempt that happened on
    another Mac still counts here, so a restored role is never sent twice. `skip` is the attempt now asking, whose own
    receipt was written before its press."""
    target = Path(root) / ".envio.json"
    try:
        return any(x.get("by") == "hunter" and x.get("outcome") != "cancelada" and x.get("id") != skip for x in state_file.read(target, []))
    except state_file.Unreadable:
        return True


def write_receipt(root, entry):
    """The role's `.envio.json`, written before the click: exactly the labels, values and file names of the form that
    would go out (never a password: the page's reading leaves those out), and later the outcome, kept apart."""
    root = Path(root)
    target = root / ".envio.json"
    if target.is_symlink() or not root.is_dir():
        raise OSError("No pude guardar el recibo del envío.")
    items = state_file.read(target, [])
    items = [x for x in items if x.get("id") != entry["id"]]
    items.append({"id": entry["id"], "at": entry["at"], "system": entry["system"], "url": entry["url"],
                  "case": entry["case"], "sent": entry["sent"], "outcome": outcome_of(entry), "by": "hunter"})
    state_file.write(target, json.dumps(items, ensure_ascii=False, indent=2))

