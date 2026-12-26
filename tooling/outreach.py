"""Manual outreach receipts, never delivery. Call writers under the app lock.

No contact names, message bodies or scoring notes are persisted. A contact is
not a referral: only the user's explicit confirmation makes one count.
"""
import sqlite3
import os
import datetime as dt

from tooling import pipeline_db as db, workflow, interviews, mail_replies

# `reply` answers a company's mail: it has no receipt row here; the mail's own handled mark (mail_replies.settle) is its receipt.
KINDS = {"referral", "referral_followup", "followup", "thanks", "reply"}
ANSWER_DAYS = 5  # calendar days, not business days (docs/app.md «Referencias y seguimientos»)


def answer_by(sent_on):
    """The day a request or follow-up sent on `sent_on` stops waiting: its reminder or review is due from then on.
    None when `sent_on` is not a date."""
    sent = workflow.date(sent_on)
    return workflow.deadline(sent, ANSWER_DAYS) if sent else None


def records():
    if not os.path.isfile(db.DB):
        return []
    with sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in con.execute("SELECT * FROM outreach ORDER BY sent_on")]
        except sqlite3.OperationalError:  # DB before its first migration
            return []


def scope(row, kind, hist):
    if kind not in KINDS:
        raise ValueError("Tipo de mensaje inválido.")
    if kind.startswith("referral"):
        return "", ""
    return row.get("status") or "", workflow.clock(row, hist)["since"]


def receipt(row, kind, hist, saved=None):
    stage, since = scope(row, kind, hist)
    return next((r for r in (records() if saved is None else saved)
                 if (r["key"], r["kind"], r["stage"], r["since"]) ==
                 (row["key"], kind, stage, since)), None)


def due(row, kind, hist, today=None, saved=None):
    saved = records() if saved is None else saved
    sent = receipt(row, kind, hist, saved)
    if sent:
        answer = answer_by(sent["sent_on"])
        return answer.isoformat() if answer else ""
    if kind == "referral_followup":
        ask = receipt(row, "referral", hist, saved)
        answer = answer_by(ask["sent_on"]) if ask and ask["state"] == "sent" else None
        return answer.isoformat() if answer else ""
    return workflow.clock(row, hist, today)["due"] if kind == "followup" else ""


def allowed(row, kind, hist, today=None):
    scope(row, kind, hist)
    c = workflow.clock(row, hist, today)
    if c["state"] == "closed" or row.get("status") == "Hold":
        return False
    if kind == "referral":
        return True  # a request can also be made to someone outside the CSV
    if kind == "thanks":
        return bool(interviews.records(row["key"]))
    if kind == "reply":
        return mail_replies.waiting(row["key"]) is not None
    if kind == "referral_followup":
        d = due(row, kind, hist, today)
        ask = receipt(row, "referral", hist)
        due_day = workflow.date(d)
        return bool(ask and ask["state"] == "sent" and due_day and
                    due_day <= (workflow.date(today) or dt.date.today()))
    return row.get("status") in {"Applied", "Submitted", "Phone Screen", "Technical", "Onsite"}


def asked_contacts(key, saved=None):
    """{fingerprint: sent_on} of every person already asked about this vacancy, never a name.

    `outreach` holds one referral row per vacancy (its first person); the others are in outreach_contacts.
    """
    found = {r["contact_fp"]: r["sent_on"] for r in (records() if saved is None else saved)
             if r["key"] == key and r.get("kind") == "referral" and r.get("contact_fp")}
    if os.path.isfile(db.DB):
        with sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True) as con:
            try:
                found.update(con.execute("SELECT fp, sent_on FROM outreach_contacts WHERE key=?", (key,)))
            except sqlite3.OperationalError:  # DB before its first migration
                pass
    return found


def referral_state(records, key):
    """Latest state of this vacancy's referral ask: "", sent, confirmed or declined."""
    state = ""
    for r in records:
        if r["key"] == key and r.get("kind") == "referral":
            state = r["state"]
    return state


def confirm(key, kind, stage, since, action="sent", today=None, fp=""):
    """Only a POST after the human sends (or hears back) creates a receipt.

    `fp` is the one-way fingerprint of the person asked (referrals.fingerprint);
    a name is never stored.
    """
    if kind == "reply":
        raise ValueError("Tipo de mensaje inválido.")
    hist = workflow.history()
    today = (workflow.date(today) or dt.date.today()).isoformat()
    con = db.connect()
    con.row_factory = sqlite3.Row
    try:
        raw = con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone()
        if raw is None:
            raise ValueError("No encuentro esa vacante.")
        row = dict(raw)
        if scope(row, kind, hist) != (stage, since) or not allowed(row, kind, hist, today):
            raise ValueError("La etapa ya cambió; recarga el mensaje.")
        old = con.execute("SELECT * FROM outreach WHERE key=? AND kind=? AND stage=? AND since=?",
                          (key, kind, stage, since)).fetchone()
        if action == "sent":
            person = bool(fp) and kind == "referral" and con.execute(
                "INSERT OR IGNORE INTO outreach_contacts(key,fp,sent_on) VALUES(?,?,?)", (key, fp, today)).rowcount
            if old:
                if not person:
                    return False
                db.commit_back(con)
                con = None
                return True
            con.execute("INSERT INTO outreach(key,kind,stage,since,state,sent_on,confirmed_on,contact_fp)"
                        " VALUES(?,?,?,?,?,?,?,?)",
                        (key, kind, stage, since, "sent", today, None, fp or None))
        elif action in {"confirmed", "declined"} and kind == "referral" and old:
            if old["state"] == action:
                return False
            if old["state"] != "sent":
                raise ValueError("La respuesta ya estaba guardada.")
            con.execute("UPDATE outreach SET state=?,confirmed_on=? WHERE key=? AND kind='referral'",
                        (action, today if action == "confirmed" else None, key))
        else:
            raise ValueError("Primero confirma que enviaste la petición.")
        db.commit_back(con)
        con = None
        return True
    finally:
        if con is not None:
            con.close()


def greeting(row, kind):
    """Added locally: contact names never go into a Claude draft request."""
    contacts = row.get("contacts") or []
    return f"Hola {contacts[0]['name']}," if contacts and kind.startswith("referral") else "Hola,"


def draft(row, kind):
    if kind not in KINDS:
        raise ValueError("Tipo de mensaje inválido.")
    role = f"{row.get('title') or 'este puesto'} en {row.get('company') or 'la empresa'}"
    hello = greeting(row, kind)
    # Hunter does not know the gender of whoever sends these, so no sentence agrees an adjective with them.
    text = {"referral": f"vi la vacante de {role}. ¿Me podrías referir o poner en contacto con quien lleva la contratación? Gracias.",
            "referral_followup": f"quería retomar mi mensaje sobre {role}. ¿Tuviste oportunidad de verlo? Gracias por tu ayuda.",
            "followup": f"quería dar seguimiento a mi proceso para {role}. El puesto me sigue interesando y me gustaría saber si hay novedades sobre el siguiente paso. Gracias.",
            "thanks": f"gracias por la conversación sobre {role}. Me dio mucho gusto conocer más del equipo. Quedo pendiente del siguiente paso.",
            "reply": f"gracias por su mensaje sobre {role}. El puesto me sigue interesando y quedo pendiente para coordinar el siguiente paso."}[kind]
    return f"{hello} {text}"
