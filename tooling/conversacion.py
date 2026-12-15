"""Conversación: what Hunter understands of a typed line by local rules, the person's own messages and the timeline of Historial.

Intent (approved plan «Hunter como usuario», part conversacion): the composer understands a few phrases
(cómo voy, qué sigue, buscar una empresa o puesto, abrir una vista o una vacante) with no model; everything else offers
«¿Pregunto al copiloto?», which goes to the reviewed question of the day. Nothing typed is stored.
"""
import re
import unicodedata

try:
    import ui_text
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import ui_text, workflow

MAX_TYPED = 200
MAX_FOUND = 5

# Name a person types -> (label, route, shown beside the conversation when the layout has a panel).
VIEWS = {"proceso": ("Proceso", "/proceso", True), "historial": ("Historial", "/historial", True),
         "biblioteca": ("Biblioteca", "/biblioteca", True), "conversacion": ("Conversación", "/", False),
         "en curso": ("En marcha", "/proceso", False), "decidir": ("Decidir", "/decidir", False),
         "mapa": ("Mapa", "/decidir?vista=mapa", False), "embudo": ("Embudo", "/embudo", False),
         "mi semana": ("Tu semana", "/embudo", False), "tu semana": ("Tu semana", "/embudo", False),
         "ajustes": ("Ajustes", "/ajustes", False), "fuentes": ("Fuentes", "/fuentes", False),
         "historias": ("Historias", "/banco", False), "documentos": ("Documentos", "/documentos", False),
         "contactos": ("Contactos", "/contactos", False), "lo que busco": ("Lo que busco", "/perfil", False),
         "perfil": ("Lo que busco", "/perfil", False)}

_HOW = {"como voy", "como va", "como va mi busqueda", "como voy con mi busqueda", "como va la busqueda",
        "como me va", "como vamos", "resumen"}
_NEXT = {"que sigue", "que sigue hoy", "que hago", "que hago hoy", "que toca", "que toca hoy", "siguiente",
         "con cual empiezo", "con cual empiezo hoy"}
_SEARCH = re.compile(r"^(?:buscar|busca|encuentra|encontrar)\s+(?:la\s+|el\s+|las\s+|los\s+)?(.+)$")
_OPEN = re.compile(r"^(?:abrir|abre|ir a|ve a|ver|muestrame|mostrar|llevame a)\s+(?:la\s+|el\s+|las\s+|los\s+|mi\s+|mis\s+)?(.+)$")


def fold(text):
    """Lowercase, no accents, no punctuation, single spaces: the form the rules compare."""
    plain = unicodedata.normalize("NFD", str(text or "")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9+ ]", " ", plain.lower()).split())


def interpret(text):
    """-> {"kind": "how"|"next"|"search"|"open"|"other", ...}; `other` carries the line for the copilot, and
    `what` when the person asked to open something that is no view (a role, perhaps)."""
    typed = " ".join(str(text or "").split())[:MAX_TYPED]
    said = fold(typed)
    if not said:
        return {"kind": "empty", "text": ""}
    if said in _HOW:
        return {"kind": "how", "text": typed}
    if said in _NEXT:
        return {"kind": "next", "text": typed}
    opened = _OPEN.match(said)
    if opened and opened.group(1) in VIEWS:
        label, route, panel = VIEWS[opened.group(1)]
        return {"kind": "open", "text": typed, "label": label, "route": route, "panel": panel}
    if said in VIEWS:  # the bare name of a view is a request to open it
        label, route, panel = VIEWS[said]
        return {"kind": "open", "text": typed, "label": label, "route": route, "panel": panel}
    found = _SEARCH.match(said)
    if found:
        return {"kind": "search", "text": typed, "what": found.group(1)}
    return {"kind": "other", "text": typed, **({"what": opened.group(1)} if opened else {})}


def find_roles(rows, what, limit=MAX_FOUND):
    """Roles whose company or title holds every word of `what`; (matches up to limit, total matches)."""
    words = fold(what).split()
    hits = [r for r in rows if words and all(w in fold(f"{r.get('company')} {r.get('title')}") for w in words)]
    return hits[:limit], len(hits)


# Closed and paused states are not in workflow.STAGES. An empty status is a first discovery, not an event of the person's.
CLOSED_ES = {"Skipped": "Descartada", "Hold": "En pausa", "Ghosted": "Cerrada por silencio", "Withdrawn": "Cerrada",
             "Expired": "Caducada"}
CHOICE_ES = {"To Apply": "Postular", "Hold": "Verla en 7 días", "Skipped": "Descartar"}
MAIL_ES = {"answered": "Correo respondido", "closed": "Rechazo cerrado"}


def _paused_until(history):
    """{(key, day): the return day the person chose} for each dated pause; a seven-day pause has no entry."""
    return {(h["key"], str(h.get("snapshot_date") or "")[:10]): str(h["due_on"])[:10]
            for h in history if h.get("status") == "Hold" and h.get("due_on")}


def _day(value):
    return str(value or "")[:10]


def timeline(decisions, history, debriefs, roles, mails=(), receipts=(), imported=None):
    """Newest first: [{"day", "kind": "decision"|"event"|"debrief"|"mail"|"message"|"setup", "key", "text"}].

    Built only from records that already exist: app_decisions (what the person decided), status_history
    (stage moves, minus the ones the app made on its own), interview_debriefs (the five-tap summaries), the
    mails the person marked as dealt with, the follow-ups they confirmed sending and this Mac's import record.
    A stage move that the decision itself wrote is the decision, so it is not listed twice.
    """
    named = {r["key"]: f"{r.get('company') or 'una empresa'} · {r.get('title') or ''}".strip(" ·") for r in roles}
    out, decided = [], {(d["key"], _day(d["day"])) for d in decisions}
    until = _paused_until(history)
    for d in decisions:
        day = _day(d["day"])
        text = CHOICE_ES.get(d["choice"], d["choice"])
        if d["choice"] == "Hold" and (d["key"], day) in until:
            text = f"Verla el {ui_text.date(until[(d['key'], day)])}"
        out.append({"day": day, "kind": "decision", "key": d["key"],
                    "text": f"{text} · {named.get(d['key'], d['key'])}" + (f" ({d['reason']})" if d.get("reason") else "")})
    for h in history:
        day = _day(h.get("snapshot_date"))
        status = h.get("status") or ""
        if not status or h.get("op") in workflow.AUTOMATIC or (h["key"], day) in decided and h.get("op") == "app-decision":
            continue
        label = workflow.STAGES.get(status) or CLOSED_ES.get(status) or ("Rechazada" if status.startswith("Rejected") else status)
        out.append({"day": day, "kind": "event", "key": h["key"],
                    "text": f"{label} · {h.get('company') or 'una empresa'} · {h.get('title') or ''}".strip(" ·")})
    for b in debriefs:
        out.append({"day": _day(b["saved_on"]), "kind": "debrief", "key": b["key"],
                    "text": f"Resumen de entrevista · {named.get(b['key'], b['key'])}"})
    for m in mails:
        if m.get("how") in MAIL_ES and m.get("key"):
            out.append({"day": _day(m.get("handled")), "kind": "mail", "key": m["key"],
                        "text": f"{MAIL_ES[m['how']]} · {named.get(m['key'], m.get('company') or m['key'])}"})
    for r in receipts:
        if r.get("kind") == "followup":
            out.append({"day": _day(r.get("sent_on")), "kind": "message", "key": r["key"],
                        "text": f"Seguimiento enviado · {named.get(r['key'], r['key'])}"})
    for field, text in (("imported_on", "Datos importados en esta Mac"), ("done_on", "Lo que faltaba en esta Mac, listo")):
        if (imported or {}).get(field):
            out.append({"day": _day(imported[field]), "kind": "setup", "key": "", "text": text})
    return sorted((e for e in out if e["day"]), key=lambda e: e["day"], reverse=True)


MOVED = {"Applied": ("Postulé a ", ""), "Submitted": ("Postulé a ", ""), "Withdrawn": ("Cerré ", "")}


def messages(decisions, history, mails=(), receipts=(), imported=None, limit=5):
    """The person's last choices as their own messages, oldest first: [{"day", "key", "before", "after"}].

    The screen puts the role's link between `before` and `after`; an entry with no key (the import) is `before`
    alone. Same records as the timeline, but only what the person chose: decisions, the stage moves they made
    themselves, mails they marked, follow-ups they sent and the import. Only days are stored, so within one day
    the order is decisions, stage moves, mails, follow-ups, import.
    """
    out, until = {}, _paused_until(history)

    def say(day, rank, n, key, before, after=""):
        if _day(day):
            out.setdefault((_day(day), key, before, after), (_day(day), rank, n))  # closing a rejection that also closes the role says it once

    for n, d in enumerate(decisions):
        day = _day(d["day"])
        if d["choice"] == "To Apply":
            say(day, 0, n, d["key"], "Decidí postular a ")
        elif d["choice"] == "Hold":
            back = until.get((d["key"], day))
            say(day, 0, n, d["key"], "Dejé ", f" para el {ui_text.date(back)}" if back else " para dentro de 7 días")
        elif d["choice"] == "Skipped":
            say(day, 0, n, d["key"], "Descarté ", f" ({d['reason']})" if d.get("reason") else "")
    for n, h in enumerate(history):
        if h.get("op") != "app-stage":
            continue
        status = h.get("status") or ""
        words = MOVED.get(status) or (("Pasé ", f" a {workflow.STAGES[status]}") if status in workflow.STAGES else None)
        if words:
            say(h.get("snapshot_date"), 1, n, h["key"], *words)
    for n, m in enumerate(mails):
        if m.get("key") and m.get("how") == "answered":
            say(m.get("handled"), 2, n, m["key"], "Ya respondí a ")
        elif m.get("key") and m.get("how") == "closed":
            say(m.get("handled"), 2, n, m["key"], *MOVED["Withdrawn"])
    for n, r in enumerate(receipts):
        if r.get("kind") == "followup":
            say(r.get("sent_on"), 3, n, r["key"], "Di seguimiento a ")
    for n, (field, text) in enumerate((("imported_on", "Importé mis datos"), ("done_on", "Ya puse lo que faltaba en esta Mac"))):
        if (imported or {}).get(field):
            say(imported[field], 4, n, "", text)
    ordered = sorted(out.items(), key=lambda item: item[1])
    return [{"day": day, "key": key, "before": before, "after": after} for (day, key, before, after), _ in ordered][-limit:]
