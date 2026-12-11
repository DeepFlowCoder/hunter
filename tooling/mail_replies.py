#!/usr/bin/env python3
"""mail_replies.py — detect replies, rejections and interview invites (D3, limited).

Reads mail only from (a) the companies already in the pipeline and (b) the ATS
senders (Greenhouse, Lever, Ashby), over the existing gmail.readonly grant —
no new credential. The body is classified in memory and discarded; only the
resulting state (reply / rejection / invite), the company and the time are
stored, in data/mail_events.json (gitignored), plus the day the person marked
it as dealt with (`settle`). Stages move on their own from
those states (workflow.apply_mail): a rejection closes the role, an invite to
a just-applied role opens the screen stage. The Fuentes screen says exactly
this.

Nothing is ever sent (D4): drafts remain copy-and-send.

A company is matched by the domain label before the TLD, prefix-related to
the folded company name (wren.ai ~ 'Wren AI'). Known limit: a short public
domain that prefixes the folded name also matches (example.com ~ 'Example
Co'); the cost is one extra body read in memory and a mislabeled event, never
a stored body.

Wired in by `gmail_alerts.py sync --replies` (daily.sh) and the app's
"Buscar ahora"; there is no separate CLI run of its own to schedule.
"""
import datetime
import email
import email.header
import email.utils
import json
import os
import re
import sqlite3

try:
    import discover
    import pipeline_db as db
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover
    from tooling import pipeline_db as db
    from tooling import workflow

EVENTS_PATH = os.environ.get("MAIL_EVENTS") or os.path.join(discover.ROOT, "data", "mail_events.json")
ATS_DOMAINS = ("greenhouse-mail.io", "greenhouse.io", "lever.co", "ashbyhq.com")
MAX_BODY = 4000  # characters of body text scanned for classification, then discarded

_REJECTION = ("unfortunately", "lamentamos", "not moving forward", "not move forward",
              "no seguiremos", "no continuaremos", "hemos decidido no", "decidimos no",
              "other candidates", "otros candidatos", "position has been filled",
              "will not be moving", "not be proceeding", "decidido avanzar con otras",
              "won't be moving forward", "no continuaras", "no continuaras en el proceso")
_INVITE = ("interview", "entrevista", "schedule", "agendar", "availability",
           "disponibilidad", "invitacion", "invitation", "calendar", "videollamada",
           "video call", "llamada")


def _fold(text):
    return discover._fold(text or "")


def _token(company):
    """A company name as a domain-label-ish token: 'Wren AI' -> 'wrenai'."""
    return re.sub(r"[^a-z0-9]", "", _fold(company))


def pipeline_companies():
    """{token: company} for every company in the pipeline, tokens of >= 4 chars."""
    out = {}
    if not os.path.isfile(db.DB):
        return out
    con = sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True)
    try:
        names = [r[0] for r in con.execute("SELECT DISTINCT company FROM opportunities")]
    except sqlite3.OperationalError:
        names = []
    finally:
        con.close()
    for name in sorted(n for n in names if n):
        token = _token(name)
        if len(token) >= 4:
            out.setdefault(token, name)
    return out


def sender_company(sender, companies):
    """-> the pipeline company this sender speaks for, or "".

    Only the label directly before the TLD counts (an approximate registrable
    name): wren.ai ~ 'Wren AI', acme-corp.com ~ 'Acme', but
    exampleco.com.evil.net and evil-exampleco.com do NOT match 'Example Co'.
    ATS mail (is_ats) says nothing about the company in its address, so the
    caller attributes those from the content instead.
    """
    labels = sender.rsplit("@", 1)[-1].split(".")
    if len(labels) < 2 or len(labels[-2]) < 4:
        return ""
    candidate = labels[-2]
    for token, name in companies.items():
        if candidate.startswith(token) or token.startswith(candidate):
            return name
    return ""


def is_ats(sender):
    domain = sender.rsplit("@", 1)[-1]
    return any(domain == d or domain.endswith("." + d) for d in ATS_DOMAINS)


def _text(raw):
    """Subject + a bounded slice of the body, folded. In memory only."""
    msg = email.message_from_bytes(raw)
    subject = str(email.header.make_header(email.header.decode_header(msg.get("Subject", ""))))
    body = b""  # multipart mail may have no text/plain part (HTML/attachments only)
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                body = part.get_payload(decode=True) or b""
                break
    else:
        body = msg.get_payload(decode=True) or b""
    charset = msg.get_content_charset() or "utf-8"
    try:
        text = body.decode(charset, errors="replace")
    except (LookupError, ValueError):
        text = body.decode("utf-8", errors="replace")
    return _fold(subject + "\n" + text[:MAX_BODY])


def classify(text):
    """subject+body, folded -> rejection | invite | reply. Rejection wins ties:
    a process email often names the interview it is closing."""
    if any(p in text for p in _REJECTION):
        return "rejection"
    if any(p in text for p in _INVITE):
        return "invite"
    return "reply"


def load_events(path=None):
    try:
        with open(path or EVENTS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return [e for e in (data if isinstance(data, list) else []) if isinstance(e, dict)]
    except (OSError, ValueError):
        return []


def save_events(events, path=None):
    discover._write_atomic(path or EVENTS_PATH, json.dumps(events, ensure_ascii=False, indent=2))


def events_for(key, path=None):
    return [e for e in load_events(path) if e.get("key") == key]


HANDLED = ("answered", "closed")
GMAIL = "https://mail.google.com/mail/"
_GMAIL_ID = re.compile(r"[0-9a-f]{8,32}")


def gmail_url(event):
    """Where the person reads this mail in their own Gmail: the message when its id is a Gmail one, else the inbox.

    Only a link for the person's browser; Hunter never requests it."""
    mid = str(event.get("id") or "")
    return GMAIL + ("#all/" + mid if _GMAIL_ID.fullmatch(mid) else "")


def waiting(key, event_id="", path=None):
    """The role's unanswered reply or invite a message would answer: the one named, else the newest. None when none waits."""
    mine = [e for e in events_for(key, path) if e.get("kind") in ("reply", "invite") and not e.get("handled")]
    if event_id:
        return next((e for e in mine if e.get("id") == event_id), None)
    return max(mine, key=lambda e: str(e.get("at") or ""), default=None)


def settle(event_id, how, today=None, path=None):
    """The person dealt with this mail: mark it, and the same role's earlier unmarked ones. -> the event or None.

    Only the mark (`handled`: the day, `how`: answered | closed) is added; call it under the app lock."""
    if how not in HANDLED:
        raise ValueError("No reconozco esa respuesta.")
    today = (workflow.date(today) or datetime.date.today()).isoformat()
    events = load_events(path)
    found = next((e for e in events if e.get("id") == event_id and e.get("key")), None)
    if found is None:
        raise ValueError("No encuentro ese correo; recarga la Conversación.")
    if found.get("handled"):
        return None
    for e in events:
        if e.get("key") == found["key"] and not e.get("handled") and str(e.get("at") or "") <= str(found.get("at") or ""):
            e["handled"] = today
            if e is not found:
                e["how"] = "earlier"  # settled with a later mail of the same role: no message of its own
    found["how"] = how
    save_events(events, path)
    return found


def _received_at(msg_raw, today):
    msg = email.message_from_bytes(msg_raw)
    try:
        parsed = email.utils.parsedate_to_datetime(msg.get("Date", ""))
        return parsed.date().isoformat() if parsed else today
    except (TypeError, ValueError):
        return today


def process(msg_id, sender, fetch_raw, *, companies, events_path=None, today=None, lock=None):
    """One non-LinkedIn message -> a stored event dict, or None when the sender
    is not a pipeline company or ATS. Body text never leaves this function."""
    today = (workflow.date(today) or datetime.date.today()).isoformat()
    direct = sender_company(sender, companies)
    if not direct and not is_ats(sender):
        return None
    raw = fetch_raw()
    text = _text(raw)
    company = direct
    if not company:
        matches = [name for token, name in companies.items()
                   if re.search(r"(?<![a-z0-9])" + re.escape(_fold(name)) + r"(?![a-z0-9])", text)]
        if len(matches) != 1:
            return None  # ATS mail we cannot attribute to one pipeline company
        company = matches[0]
    kind = classify(text)
    received = _received_at(raw, today)
    key = _key_for(company)
    event = {"id": msg_id, "company": company, "kind": kind, "at": received, "key": key}

    def write():
        events = load_events(events_path)
        if any(e.get("id") == msg_id for e in events):
            return None
        events.append(event)
        save_events(events, events_path)
        if key:
            moved = workflow.apply_mail(key, kind, today)
            if moved:
                label = {"Rejected": "Rechazo", "Phone Screen": "Invitación a screen"}[moved]
                _log_folder(key, f"{today} — {moved} — {label} detectado en el correo")
        return event

    if lock is not None:
        with lock:
            return write()
    return write()


def _key_for(company):
    """The most-progressed open role of that company, else "" (event kept, stage stays)."""
    if not os.path.isfile(db.DB):
        return ""
    con = sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute("SELECT key, company, status FROM opportunities")]
    finally:
        con.close()
    mine = [r for r in rows if _token(r.get("company")) == _token(company)]
    open_rows = [r for r in mine if (r.get("status") or "") not in workflow.CLOSED]
    best = max(open_rows or mine, key=lambda r: db.status_rank(r.get("status")), default=None)
    return best["key"] if best else ""


def _log_folder(key, line):
    """Append to the role's private decision log; silently skipped without a folder."""
    try:
        con = sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True)
        row = con.execute("SELECT slug FROM opportunities WHERE key=?", (key,)).fetchone()
        con.close()
    except (sqlite3.Error, OSError):
        return
    if not row:
        return
    folder = db.load_fmap().get(row[0])
    if folder:
        discover.append_decision(os.path.join(discover.OPPS_DIR, folder), line)


def handler(*, events_path=None, today=None, lock=None):
    """The on_other callback gmail_alerts.sync expects: (msg_id, from, fetch_raw) -> event|None."""
    companies = pipeline_companies()
    if not companies:
        return None
    seen = {e.get("id") for e in load_events(events_path)}

    def on_other(msg_id, sender, fetch_raw):
        if msg_id in seen:
            return None
        return process(msg_id, sender, fetch_raw, companies=companies, events_path=events_path,
                       today=today, lock=lock)

    return on_other
