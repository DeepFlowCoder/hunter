"""Decision cards: which decisions wait for the person and in what order, with no model. The home draws a role's
cards inside its case in En curso and the set-up cards above the lanes; Ajustes draws «Lo que falta».

Every card comes from a rule the app already has: the stage clocks, booked interviews, the mail states (never a
body) and this Mac's import record. Deciding a new role is the deck's (`deck_ui`), not a card. Nothing here writes
or sends: `decision_cards_html` draws each card with buttons that post to the handler its own screen already uses,
so a card can do nothing its screen refuses.
"""
import datetime as dt

from tooling import grouping, mail_process, outreach, workflow

REPLY_DAYS = 14  # a company's mail asks for an answer this long; older ones stay in the role's own screen
STALE_DAYS = 2  # a search older than this, or no daily schedule, earns the search card
MAIL_KINDS = ("reply", "invite", "rejection")


def _day_word(n, one, many):
    return f"{n} {one if n == 1 else many}"


def setup_cards(setup):
    """«Empecemos» on a first start (`bring`) and «Lo que falta» after an import (`record`, datos_zip.import_record)."""
    cards = []
    if setup.get("bring"):
        cards.append({"id": "bring", "kind": "bring"})
    record = setup.get("record") or {}
    if record.get("imported_on") and not record.get("done_on"):
        cards.append({"id": "setup", "kind": "setup", "imported_on": record["imported_on"]})
    return cards


def _replies(mails, rows, hist, today):
    """One card per role with a mail the person has not dealt with: its newest one, newest role first."""
    day, by_key, newest = workflow.date(today) or dt.date.today(), {r["key"]: r for r in rows}, {}
    for e in mails:
        at = workflow.date(e.get("at"))
        if (e.get("handled") or e.get("kind") not in MAIL_KINDS or e.get("key") not in by_key or at is None
                or (day - at).days > REPLY_DAYS):
            continue
        if e["key"] not in newest or str(e["at"]) >= str(newest[e["key"]]["at"]):
            newest[e["key"]] = e
    cards = []
    for e in sorted(newest.values(), key=lambda e: str(e["at"]), reverse=True):
        row = by_key[e["key"]]
        live = (row.get("status") or "") in workflow.STAGES
        cards.append({"id": "mail:" + str(e.get("id")), "kind": "reply", "mail": e, "row": row, "live": live,
                      "draft": e["kind"] != "rejection" and outreach.allowed(row, "reply", hist, today)})
    return cards


def _offers(mails, rows, answered):
    """«¿Es una oferta?»: one card per role with a mail flagged as a possible offer that the person has neither kept nor
    dismissed (`answered`: the ids ofertas.index() already holds). Newest mail first."""
    by_key = {r["key"]: r for r in rows}
    found = [e for e in mails if e.get("offer") and e.get("key") in by_key and e.get("id") not in answered]
    return [{"id": "offer:" + str(e["id"]), "kind": "offer", "mail": e, "row": by_key[e["key"]]}
            for e in sorted(found, key=lambda e: str(e.get("at") or ""), reverse=True)]


def _next(sit, rows, hist, receipts, answering, asked=frozenset(), gone=None):
    """«Siguiente paso»: did the application go out, interviews in the next seven days, what passed its stage's deadline.

    One card per role in progress: a role still being prepared gets the «¿Enviaste…?» question instead of a
    late-stage card, or, when its own site no longer publishes it (`gone`: key -> the day Hunter saw that,
    expiry.run), «Ya no está publicada». A role in `answering` (a mail waits) is not also called stuck. A follow-up
    already sent waits its own five days before the role comes back. A role whose mail asks «¿Es tu proceso?»
    (`asked`) is not also asked whether it was sent."""
    today, gone = sit["today"], gone or {}
    preparing = [(workflow.clock(r, hist, today)["since"], r) for r in rows
                 if (r.get("status") or "") in grouping.PREPARING and r["key"] not in asked]
    cards = [{"id": "gone:" + r["key"], "kind": "gone", "row": r, "since": since, "checked_on": gone[r["key"]]}
             if r["key"] in gone else {"id": "sent:" + r["key"], "kind": "sent", "row": r, "since": since}
             for since, r in sorted(preparing, key=lambda x: x[0], reverse=True)]
    cards += [{"id": "interview:" + r["key"], "kind": "interview", "row": r, "clock": c, "when": when, "stories": stories}
              for r, c, when, _, stories in sit["interviews"]]
    for r, c, over in sit["stuck"]:
        if r["key"] in answering or (r.get("status") or "") in grouping.PREPARING:
            continue
        sent = outreach.receipt(r, "followup", hist, receipts)
        due = workflow.date(outreach.due(r, "followup", hist, today, receipts))
        if sent and due and (workflow.date(today) or dt.date.today()) < due:
            continue
        cards.append({"id": "stuck:" + r["key"], "kind": "stuck", "row": r, "clock": c, "over": over,
                      "followed": sent["sent_on"] if sent else "",
                      "follow": not sent and outreach.allowed(r, "followup", hist, today)})
    return cards


def _revision(rows, revision):
    """«Revisión de la vacante»: one card per role whose end-to-end review (`revision.avisos`, given as {key: notices}) found
    something; it lists them by stage and counts nothing."""
    by_key = {r["key"]: r for r in rows}
    return [{"id": "revision:" + key, "kind": "revision", "row": by_key[key], "avisos": avisos}
            for key, avisos in sorted(revision.items()) if avisos and key in by_key]


def _search(sit):
    found = sit.get("search")
    if not found:
        return []
    off = found["daily"] in ("off", "unloaded")
    stale = found["age"] is not None and found["age"] > STALE_DAYS
    if not (off or stale):
        return []
    if found["age"] is None:
        when = "Hunter no tiene ninguna búsqueda terminada"
    elif found["age"] == 0:
        when = "La última búsqueda terminó hoy"
    else:
        when = f"La última búsqueda terminó hace {_day_word(found['age'], 'día', 'días')}"
    why = " y la búsqueda diaria está apagada" if off else ""
    return [{"id": "search", "kind": "search",
             "text": f"{when}{why}: sin buscar no llegan vacantes nuevas. Puedes buscar ahora o dejar la "
                     "búsqueda cada mañana en Fuentes y conexiones."}]


def _recruiters(recruiters):
    """«¿Es una oportunidad?»: one card per pending recruiter message, newest first."""
    found = [e for e in recruiters if e.get("state", "proposed") == "proposed" and e.get("id")]
    return [{"id": "opportunity:" + str(e["id"]), "kind": "opportunity", "mail": e,
             "subject": e.get("subject") or "", "company": e.get("company") or ""}
            for e in sorted(found, key=lambda e: str(e.get("at") or ""), reverse=True)]


def build(sit, rows, hist, mails=(), receipts=(), setup=None, answered=(), recruiters=(), gone=None, revision=None):
    """-> every waiting card, set-up first, then the roles' cards, then the search reminder.

    `sit` is copiloto.situation, `rows` every role in the pipeline, `hist` workflow.history(), `mails`
    mail_replies.load_events(), `receipts` outreach.records() and `setup` as `setup_cards` takes it, `answered` the offer-mail ids already kept or dismissed, `recruiters` mail_recruiters.load(), `gone` the roles whose own site no longer publishes them (key -> the day it said so), `revision` the notices of the roles reviewed ({key: revision.avisos}). The families
    (set-up, mail, offers, a process the mail shows, a recruiter's message, next step, the role's review) take turns, so a role with a mail opens with it; the search reminder is no decision
    about a role and comes after all of them.
    """
    replies = _replies(mails, rows, hist, sit["today"])
    process = mail_process.asks(mails, rows, sit["today"])
    recruiter_cards = _recruiters(recruiters)
    families = [setup_cards(setup or {}), replies, _offers(mails, rows, set(answered)), process, recruiter_cards,
                _next(sit, rows, hist, receipts, {c["row"]["key"] for c in replies},
                      frozenset(c["row"]["key"] for c in process if c["kind"] == "process"), gone),
                _revision(rows, revision or {})]
    return [f[i] for i in range(max(map(len, families))) for f in families if i < len(f)] + _search(sit)
