"""Decision cards of the Conversación: which decisions wait for the person and in what order, with no model.

Every card comes from a rule the app already has: the apply threshold and its confirmed-referral exception, the
same-company note, the stage clocks, booked interviews, the mail states (never a body) and this Mac's import
record. Nothing here writes or sends: `decision_cards_html` draws each card with buttons that post to the handler
its own screen already uses, so a card can do nothing its screen refuses.
"""
try:
    import grouping
    import outreach
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import grouping, outreach, workflow

REPLY_DAYS = 14  # a company's mail asks for an answer this long; older ones stay in the role's own screen
STALE_DAYS = 2  # a search older than this, or no daily schedule, earns the search card
MAIL_KINDS = ("reply", "invite", "rejection")


def _day_word(n, one, many):
    return f"{n} {one if n == 1 else many}"


def _setup(setup):
    cards = []
    if setup.get("bring"):
        cards.append({"id": "bring", "kind": "bring"})
    record = setup.get("record") or {}
    if record.get("imported_on") and not record.get("done_on"):
        cards.append({"id": "setup", "kind": "setup", "imported_on": record["imported_on"]})
    return cards


def _apply(sit, rows, hist):
    """One «¿Postulas…?» per role that may be applied to: APPLY roles, then CONSIDER roles with a confirmed referral.

    A CONSIDER role (under the threshold, or a related role the profile caps) is in `sit["referral"]` only with a
    confirmed referral; without one it gets no card."""
    earlier = grouping.applied([r for r in rows if r.get("status")], hist, sit["today"])
    cards = []
    for c, referral in [(c, False) for c in sit["apply"]] + [(c, True) for c in sit["referral"]]:
        same = earlier.get(grouping.company_key(c.get("company")))
        cards.append({"id": "apply:" + c["key"], "kind": "apply", "row": c, "referral": referral,
                      "same": same if same and same["key"] != c["key"] else None})
    return cards


def _replies(mails, rows, hist, today):
    """One card per role with a mail the person has not dealt with: its newest one, newest role first."""
    day, by_key, newest = workflow.date(today), {r["key"]: r for r in rows}, {}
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


def _next(sit, rows, hist, receipts, answering):
    """«Siguiente paso»: did the application go out, interviews in the next seven days, what passed its stage's deadline.

    One card per role in progress: a role still being prepared gets the «¿Enviaste…?» question instead of a
    late-stage card, and a role in `answering` (a mail waits) is not also called stuck. A follow-up already sent
    waits its own five days before the role comes back."""
    today = sit["today"]
    preparing = [(workflow.clock(r, hist, today)["since"], r) for r in rows if (r.get("status") or "") in grouping.PREPARING]
    cards = [{"id": "sent:" + r["key"], "kind": "sent", "row": r, "since": since}
             for since, r in sorted(preparing, key=lambda x: x[0], reverse=True)]
    cards += [{"id": "interview:" + r["key"], "kind": "interview", "row": r, "clock": c, "when": when, "stories": stories}
              for r, c, when, _, stories in sit["interviews"]]
    for r, c, over in sit["stuck"]:
        if r["key"] in answering or (r.get("status") or "") in grouping.PREPARING:
            continue
        sent = outreach.receipt(r, "followup", hist, receipts)
        if sent and workflow.date(today) < workflow.date(outreach.due(r, "followup", hist, today, receipts)):
            continue
        cards.append({"id": "stuck:" + r["key"], "kind": "stuck", "row": r, "clock": c, "over": over,
                      "followed": sent["sent_on"] if sent else "",
                      "follow": not sent and outreach.allowed(r, "followup", hist, today)})
    return cards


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


def build(sit, rows, hist, mails=(), receipts=(), setup=None):
    """-> every waiting card, in the order the Conversación shows them three at a time.

    `sit` is copiloto.situation, `rows` every role in the pipeline, `hist` workflow.history(), `mails`
    mail_replies.load_events(), `receipts` outreach.records() and `setup` {"bring": first start on this Mac,
    "record": datos_zip.import_record}. The families (set-up, applying, mail, next step) take turns, so the
    first three cards are of different kinds and none starves the others; the search reminder is no decision
    about a role and comes after all of them.
    """
    replies = _replies(mails, rows, hist, sit["today"])
    families = [_setup(setup or {}), _apply(sit, rows, hist), replies,
                _next(sit, rows, hist, receipts, {c["row"]["key"] for c in replies})]
    return [f[i] for i in range(max(map(len, families))) for f in families if i < len(f)] + _search(sit)
