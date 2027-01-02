"""Stage clocks and manual transitions. Call writers under the app's DB lock.

The last matching status_history entry is the stage clock; updated_at is never
a clock (rescoring updates it). Dates and business-day arithmetic are local.
An interview booked for the current round (prep.agenda) restarts the clock on
its date: a booked round is never stuck before it happens, nor closed by silence.
"""
import datetime as dt
import os
import sqlite3

from tooling import acuse
from tooling import pipeline_db as db


STAGES = {"To Apply": "Preparando", "Ready to Apply": "Preparando", "Staged": "Preparando",
          "Applied": "Postulada", "Submitted": "Postulada", "Phone Screen": "Primera llamada",
          "Technical": "Técnica", "Onsite": "Final", "Offer": "Oferta"}
NEXT = {"To Apply": "Applied", "Ready to Apply": "Applied", "Staged": "Applied",
        "Applied": "Phone Screen", "Submitted": "Phone Screen", "Phone Screen": "Technical",
        "Technical": "Onsite", "Onsite": "Offer"}
DEADLINES = {"To Apply": 2, "Ready to Apply": 2, "Staged": 2, "Applied": 10, "Submitted": 10,
             "Phone Screen": 5, "Technical": 5, "Onsite": 5, "Offer": 5, "Hold": 7}
BUSINESS = {"Applied", "Submitted"}
SENT = {"Applied", "Submitted"}
PREPARING = acuse.PREPARING
INTERVIEWS = {"Phone Screen", "Technical", "Onsite"}
CLOSED = db.DEAD | {"Withdrawn"}
# Called with (key, day) after a role moves to Postulada; a module that keeps something about the send registers here (it cannot
# be imported from this one without a cycle) and a failing hook never undoes the move.
SENT_HOOKS = []
# Runs where the app moved a stage on its own; pace and news count only the person's moves.
AUTOMATIC = {"app-auto-close-30d", "app-missing-jd-5d", "app-snooze-return", "discover-getonboard-retired",
             "app-posting-gone"}
DISCARD_REASONS = ("sueldo", "ubicación", "nivel", "sector", "no me llama")
# The verdicts a Postular may go against on purpose; "" is a Postular the gate let through.
AGAINST = ("", "SKIP", "CONSIDER")
# `pipeline_db hold-expire` skips a Hold once it is 28 days old, so a pause the person dates comes back before that.
HOLD_MAX_DAYS = 27


def date(value):
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def deadline(start, days, business=False):
    if not business:
        return start + dt.timedelta(days=days)
    while days:
        start += dt.timedelta(days=1)
        if start.weekday() < 5:
            days -= 1
    return start


def booked(row):
    """The current round's agenda entry ({date, time, zone}) or {}. Reads the role's private Prep folder."""
    if (row.get("status") or "") not in INTERVIEWS:
        return {}
    from tooling import discover, prep
    try:
        if not row.get("folder") and row.get("slug"):  # raw DB rows: the same folder map the app uses
            name = db.load_fmap().get(row["slug"], "")
            row = {**row, "folder": os.path.join(discover.OPPS_DIR, name)} if name else row
        entry = prep.agenda(row).get(row["status"])
    except (OSError, ValueError):
        return {}
    return entry if isinstance(entry, dict) and date(entry.get("date")) else {}


def stage_label(status):
    """The words for a status: the stage, «Cerrada», «En pausa», or «Por decidir» when there is none."""
    closed = status in CLOSED or status.startswith("Rejected")
    return STAGES.get(status, "Cerrada" if closed else "En pausa" if status == "Hold" else status or "Por decidir")


def clock(row, history=(), today=None):
    today = date(today) or dt.date.today()
    status = row.get("status") or ""
    matches = [h for h in history if h["key"] == row["key"] and h["status"] == status]
    since = date(matches[-1]["snapshot_date"]) if matches else date(row.get("date_added"))
    days = DEADLINES.get(status)
    due = deadline(since, days, status in BUSINESS) if since and days else None
    promised = date(matches[-1].get("due_on")) if matches else None
    if promised:
        due = promised
    entry = booked(row)
    interview = date(entry.get("date"))
    if interview and since and interview < since:
        interview = None  # a later stage event (debrief, re-entry) already superseded the booking
    if interview:
        due = max(filter(None, (due, deadline(interview, days))))
    age = max(0, (today - since).days) if since else None
    state = ("closed" if status in CLOSED or status.startswith("Rejected") else
             "stuck" if due and today > due else
             "moving" if not status or status in {"To Apply", "Ready to Apply", "Staged"} or age is not None and age <= 3 else "waiting")
    return {"state": state, "since": since.isoformat() if since else "", "age": age,
            "due": due.isoformat() if due else "", "days": days,
            "interview": interview.isoformat() if interview else "", "booking": entry if interview else {},
            "label": stage_label(status)}


def history():
    if not os.path.isfile(db.DB):
        return []
    con = sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute("SELECT h.*, r.op AS op FROM status_history h "
                                             "LEFT JOIN runs r ON r.run_id = h.run_id ORDER BY h.id")]
    finally:
        con.close()


def week_start(day):
    """The Monday of `day`'s week: «esta semana» runs from it to today on the home and in Historial."""
    return day - dt.timedelta(days=day.weekday())


def news(hist, since, until):
    """{"sent": {key: day}, "called": {key: day}}: the roles the person sent, and the roles that reached or moved on to
    an interview, between two days, both included, each once at its first such day, in `hist` order.

    The one count behind the home's sentence and Historial's weeks, so the two never disagree. The app's own moves
    (AUTOMATIC) are not news; a role brought back and sent again by hand is."""
    out = {"sent": {}, "called": {}}
    for h in hist:
        day = date(h.get("snapshot_date"))
        if not day or not since <= day <= until or h.get("op") in AUTOMATIC:
            continue
        kind = "sent" if h.get("status") in SENT else "called" if h.get("status") in INTERVIEWS else ""
        if kind and (h["key"] not in out[kind] or day < out[kind][h["key"]]):
            out[kind][h["key"]] = day
    return out


def _change(con, row, status, today, run_id, due_on=None):
    con.execute("UPDATE opportunities SET status=?,outcome=?,updated_at=?,hold_since=? WHERE key=?",
                (status, db.outcome(status), dt.datetime.now().isoformat(timespec="seconds"),
                 today if status == "Hold" else None, row["key"]))
    con.execute("INSERT INTO status_history(key,company,title,status,score,snapshot_date,run_id,due_on) "
                "VALUES(?,?,?,?,?,?,?,?)", (row["key"], row["company"], row["title"], status,
                                          row["score"], today, run_id, due_on))


def transition(key, status, expected, today=None):
    """Compare-and-set: stale forms and repeated taps cannot reset the clock."""
    today = (date(today) or dt.date.today()).isoformat()
    con = db.connect()
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone()
        if row is None:
            raise ValueError("No encuentro esa vacante.")
        current = row["status"] or ""
        if current == status:
            return False
        if current != expected:
            raise ValueError("La etapa ya cambió; recarga la vacante.")
        if status != "Withdrawn" and status != NEXT.get(current):
            raise ValueError("Esa transición no corresponde a la etapa actual.")
        if current not in STAGES:
            raise ValueError("Esta vacante no está en curso.")
        run_id = db._new_run(con, "app-stage")
        _change(con, row, status, today, run_id)
        db._finish_run(con, run_id, 1)
        db.commit_back(con)
        con = None
        if status in SENT:
            moved_to_sent(key, today)
        return True
    finally:
        if con is not None:
            con.close()


def moved_to_sent(key, today):
    for hook in SENT_HOOKS:
        try:
            hook(key, today)
        except Exception:  # noqa: BLE001 - a hook never blocks the person's stage
            pass


def auto_close(today=None):
    """Archive submitted roles after 30 calendar days in the same stage.

    A booked interview restarts those 30 days on its date. Preparing, Hold,
    offers and unknown dates are never silently closed.
    Runs on authenticated app visits; no timer or extra DB process is needed.
    """
    if not os.path.isfile(db.DB):
        return 0
    today = date(today) or dt.date.today()
    hist = history()
    con = db.connect()
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM opportunities")]
    expired = [r for r in rows if r["status"] in {"Applied", "Submitted"} | INTERVIEWS and _silent(r, hist, today) >= 30]
    if not expired:
        con.close()
        return 0
    run_id = db._new_run(con, "app-auto-close-30d")
    for row in expired:
        _change(con, row, "Ghosted", today.isoformat(), run_id)
    db._finish_run(con, run_id, len(expired))
    db.commit_back(con)
    return len(expired)


def _silent(row, hist, today):
    """Days since the stage's last known event: entering it, or its booked interview."""
    c = clock(row, hist, today)
    if c["interview"]:
        return max(0, (today - date(c["interview"])).days)
    return c["age"] or 0


def decide(key, status, today=None, reason="", referral_reason="", return_on="", against=""):
    """One transaction for the decision, its audit record and the stage history.

    `reason` is a discard reason (Skipped only). `referral_reason` is the
    one-line justification for applying under the score gate, with a confirmed
    referral or on purpose against the verdict (To Apply only). It lives in
    app_decisions, never in notes_raw, so it cannot fake a warm-path bonus
    (triage._detect_warm). `against` is the verdict such a Postular went
    against (SKIP or CONSIDER), and it always comes with that reason.
    `return_on` is the day the person wants a paused role back (Hold only);
    without it the pause lasts seven days.
    """
    today = (date(today) or dt.date.today()).isoformat()
    referral_reason = " ".join((referral_reason or "").split())[:140]
    if (status not in {"To Apply", "Hold", "Skipped"} or reason and reason not in DISCARD_REASONS
            or referral_reason and status != "To Apply"
            or against not in AGAINST or against and not referral_reason):
        raise ValueError("Decisión o razón de descarte inválida.")
    back = date(return_on) if return_on else None
    today_day = date(today)
    if return_on and (status != "Hold" or back is None or today_day is None
                      or not 0 < (back - today_day).days <= HOLD_MAX_DAYS):
        raise ValueError(f"Elige una fecha entre mañana y {HOLD_MAX_DAYS} días para volver a verla.")
    con = db.connect()
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone()
        if row is None or row["status"]:
            raise ValueError("Esta vacante ya tiene una decisión; recarga la página.")
        run_id = db._new_run(con, "app-decision")
        _change(con, row, status, today, run_id, due_on=back.isoformat() if back else None)
        note = reason if status == "Skipped" else referral_reason if status == "To Apply" else ""
        con.execute("INSERT INTO app_decisions(key,day,choice,reason,against) VALUES(?,?,?,?,?)",
                    (key, today, status, note, against or None))
        db._finish_run(con, run_id, 1)
        db.commit_back(con)
        con = None
    finally:
        if con is not None:
            con.close()


def offer_received(key, today=None):
    """The person kept an offer for this role: it becomes Offer whatever its stage, closed ones included (Ghosted by
    Hunter after silence, Rejected by a misread mail), so the 30-day deletion clock of the kept offer starts only when
    the role leaves Oferta. -> True when the stage moved."""
    today = (date(today) or dt.date.today()).isoformat()
    con = db.connect()
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone()
        if row is None or row["status"] == "Offer":
            return False
        run_id = db._new_run(con, "app-offer")
        _change(con, row, "Offer", today, run_id)
        db._finish_run(con, run_id, 1)
        db.commit_back(con)
        con = None
        return True
    finally:
        if con is not None:
            con.close()


def apply_mail(key, kind, today=None):
    """A detected company/ATS mail moves the stage on its own (D3).

    rejection -> Rejected from any active application/interview stage;
    invite -> Phone Screen from Applied/Submitted; replies never move a stage.
    -> the new status, or "" when the current stage stays.
    """
    today = (date(today) or dt.date.today()).isoformat()
    target = {"rejection": "Rejected", "invite": "Phone Screen"}.get(kind)
    if not target:
        return ""
    con = db.connect()
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone()
        if row is None:
            return ""
        current = row["status"] or ""
        allowed = ({"Applied", "Submitted", "Phone Screen", "Technical", "Onsite"} if kind == "rejection"
                   else {"Applied", "Submitted"})
        if current not in allowed:
            return ""
        run_id = db._new_run(con, f"mail-{kind}")
        _change(con, row, target, today, run_id)
        db._finish_run(con, run_id, 1)
        db.commit_back(con)
        con = None
        return target
    finally:
        if con is not None:
            con.close()


def apply_ack(key, today=None):
    """An application receipt linked to a role still in Preparando (`acuse.settle`) moves it to Applied, like a rejection or an
    invitation moves theirs. It changes the stage only: the send registry of envio_auto stays as it was. -> "Applied" or ""."""
    today = (date(today) or dt.date.today()).isoformat()
    con = db.connect()
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone()
        if row is None or (row["status"] or "") not in PREPARING:
            return ""
        run_id = db._new_run(con, "mail-ack")
        _change(con, row, "Applied", today, run_id)
        db._finish_run(con, run_id, 1)
        db.commit_back(con)
        con = None
    finally:
        if con is not None:
            con.close()
    moved_to_sent(key, today)
    return "Applied"


def hold_return(row, history=()):
    """The day a paused role comes back: the date the person chose for this pause, else seven days after it began."""
    promised = next((h.get("due_on") for h in reversed(history) if h["key"] == row["key"] and h["status"] == "Hold"), None)
    start = date(row.get("hold_since"))
    return date(promised) or (start + dt.timedelta(days=DEADLINES["Hold"]) if start else None)


def return_holds(today=None):
    """A dated snooze: seven days, or the day the person chose. A second ignored snooze archives the role."""
    if not os.path.isfile(db.DB):
        return
    today = date(today) or dt.date.today()
    hist = history()
    con = db.connect()
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM opportunities WHERE status='Hold'")]
    due = [r for r in rows if (hold_return(r, hist) or today + dt.timedelta(days=1)) <= today]
    if not due:
        con.close()
        return
    run_id = db._new_run(con, "app-snooze-return")
    for r in due:
        n = con.execute("SELECT COUNT(*) FROM app_decisions WHERE key=? AND choice='Hold'", (r["key"],)).fetchone()[0]
        _change(con, r, "Skipped" if n > 1 else "", today.isoformat(), run_id)
    db._finish_run(con, run_id, len(due))
    db.commit_back(con)


def resume_hold(key, today=None):
    """«Decidir ahora»: the person takes a paused role back before its day, and it waits for a decision again."""
    today = (date(today) or dt.date.today()).isoformat()
    con = db.connect()
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone()
        if row is None:
            raise ValueError("No encuentro esa vacante.")
        if row["status"] != "Hold":
            raise ValueError("Esa vacante ya no está en pausa; recarga la página.")
        run_id = db._new_run(con, "app-hold-resume")
        _change(con, row, "", today, run_id)
        db._finish_run(con, run_id, 1)
        db.commit_back(con)
        con = None
    finally:
        if con is not None:
            con.close()


def reopen_expired(key, today=None):
    """A role Hunter expired for lack of a description is the person's own process after all (its mail says so): it waits
    for a decision again, and the answer that follows is the person's. -> True when the stage moved."""
    today = (date(today) or dt.date.today()).isoformat()
    con = db.connect()
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone()
        if row is None or row["status"] != "Expired":
            return False
        run_id = db._new_run(con, "app-expired-reopen")
        _change(con, row, "", today, run_id)
        db._finish_run(con, run_id, 1)
        db.commit_back(con)
        con = None
        return True
    finally:
        if con is not None:
            con.close()


def expire_missing(rows, today=None):
    """Only the app knows which private folders still lack a description. -> how many expired."""
    today = date(today) or dt.date.today()
    expired = [r for r in rows if not r.get("jd_path") and (added := date(r.get("date_added"))) and
               (today - added).days >= 5]
    return expire(expired, today, "app-missing-jd-5d")


def expire(rows, today, op):
    """Close these undecided rows as Expired (shown as «Caducada»). -> how many."""
    if not rows:
        return 0
    con = db.connect()
    run_id = db._new_run(con, op)
    for r in rows:
        _change(con, r, "Expired", today.isoformat(), run_id)
    db._finish_run(con, run_id, len(rows))
    db.commit_back(con)
    return len(rows)
