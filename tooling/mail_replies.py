#!/usr/bin/env python3
"""mail_replies.py — detect replies, rejections and interview invites (D3, limited).

Reads mail only from (a) the companies already in the pipeline and (b) the ATS
senders (Greenhouse, Lever, Ashby), over the existing gmail.readonly grant —
no new credential. The body is classified in memory and discarded; only the
resulting state (reply / rejection / invite), the company, the time, a
date the mail names (an interview or a deadline) and, for a message that reads
like an offer, only the flag `offer` and its id are stored, in
data/mail_events.json (gitignored), plus the day the person marked it as
dealt with (`settle`). Stages move on their own from those states
(workflow.apply_mail): a rejection closes the role, an invite to a
just-applied role opens the screen stage. The Fuentes screen says exactly
this, and its switch «Leer correos de empresas» (`reads_company_mail`) stops
these reads altogether.

A shared domain is not enough: a message is kept only when it is about an
application (`about_an_application`), so a receipt, a newsletter or a
colleague's note from a pipeline company's domain records nothing.

Nothing is ever sent (D4): drafts remain copy-and-send.

A company is matched by the domain label before the TLD, prefix-related to
the folded company name (wren.ai ~ 'Wren AI'). Known limit: a short public
domain that prefixes the folded name also matches (example.com ~ 'Example
Co'); the cost is one extra body read in memory and, only when that mail is
about an application, a mislabeled event, never a stored body.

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
    import state_file
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover
    from tooling import pipeline_db as db
    from tooling import state_file, workflow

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
# Words of mail about an application, folded. Each also appears in the mail it
# should keep: a recruiter's reply, an ATS notice, an invitation or a rejection.
_RECRUITING = ("application", "applied", "applying", "candidat", "interview", "recruit", "hiring",
               "position", "your resume", "curriculum", "postulacion", "postulaste", "vacante",
               "entrevista", "proceso de seleccion", "reclut", "puesto", "job offer", "offer letter",
               "oferta laboral", "oferta de trabajo")
# Subjects of receipts, orders, bills and promotions, as whole words: never about an application (the trip
# receipt from a company that also has a role open), unless the subject also names one, as a recruiter's reply
# about a Payments or Facturación role does.
_RECEIPT = re.compile(r"(?<!\w)(receipts?|recibos?|your order|tu pedido|order confirmation|invoices?|facturas?|"
                      r"billing|payments?|pagos?|trip with|tu viaje|subscriptions?|suscripcion(es)?|statements?|"
                      r"estado de cuenta|newsletters?|boletin(es)?|promos?|promocion(es)?|descuentos?|\d+ ?% off)(?!\w)")
# A company's own automated senders write receipts, notices and marketing; a
# recruiting team's mailbox writes about applications.
_AUTOMATED = re.compile(r"(no-?reply|do-?not-?reply|notifications?|newsletters?|news|marketing|billing|"
                        r"receipts?|invoices?|orders?|support|info)([-_.+]|$)")
_RECRUITING_SENDER = re.compile(r"recruit|talent|career|hiring|reclut|seleccion|^(jobs?|hr|rrhh|people|empleos?)([-_.+]|$)")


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


def _subject(msg):
    return str(email.header.make_header(email.header.decode_header(msg.get("Subject", ""))))


def _plain(raw, limit):
    """Subject + a bounded slice of the body, as written."""
    msg = email.message_from_bytes(raw)
    subject = _subject(msg)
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
    return subject + "\n" + text[:limit]


def _text(raw):
    """Subject + a bounded slice of the body, folded. In memory only."""
    return _fold(_plain(raw, MAX_BODY))


MAX_OFFER = 30000  # characters of an offer kept once the person says yes; a letter is never longer


def readable_text(raw):
    """The mail as the person wrote it to read, for the one place that keeps an offer (ofertas.py, encrypted)."""
    return _plain(raw, MAX_OFFER)


def about_an_application(raw, sender, ats, text):
    """Whether this message is about an application, so its state may be kept.

    ATS mail is: the system only writes to candidates, from no-reply addresses.
    From a company's own domain, a list's mail (newsletters, marketing) never
    is; a recruiting mailbox (talent@, jobs@) is; a receipt, order, bill or
    promotion never is; an automated mailbox (no-reply@) only when its subject
    speaks of an application; anyone else only when the subject or the body
    does, since sharing the company's domain says nothing on its own.
    """
    if ats:
        return True
    msg = email.message_from_bytes(raw)
    if (msg.get("List-Unsubscribe") or msg.get("List-Id")
            or (msg.get("Precedence") or "").strip().lower() in ("bulk", "list", "junk")):
        return False
    local = sender.rsplit("@", 1)[0]
    if _RECRUITING_SENDER.search(local):
        return True
    subject = _fold(_subject(msg))
    if _RECEIPT.search(subject) and not any(p in subject for p in _RECRUITING):
        return False
    words = subject if _AUTOMATED.match(local) else text
    return any(p in words for p in _RECRUITING)


_MONTHS = {"enero": 1, "ene": 1, "january": 1, "jan": 1, "febrero": 2, "february": 2, "feb": 2,
           "marzo": 3, "march": 3, "abril": 4, "april": 4, "abr": 4, "apr": 4, "mayo": 5, "may": 5,
           "junio": 6, "june": 6, "jun": 6, "julio": 7, "july": 7, "jul": 7, "agosto": 8, "august": 8,
           "ago": 8, "aug": 8, "septiembre": 9, "setiembre": 9, "september": 9, "sept": 9, "sep": 9,
           "octubre": 10, "october": 10, "oct": 10, "noviembre": 11, "november": 11, "nov": 11,
           "diciembre": 12, "december": 12, "dic": 12, "dec": 12}
# No "mar" for March: in Spanish mail «mar 3 dic» is a Tuesday, and the month that follows is the date.
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE = re.compile(rf"\b(?:(\d{{4}})-(\d{{2}})-(\d{{2}})"
                   rf"|(\d{{1,2}})(?:st|nd|rd|th)?(?: de)? ({_MONTH})\b\.?(?:,? (?:de |del )?(\d{{4}}))?"
                   rf"|({_MONTH})\.? (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (\d{{4}}))?)")
_TIME = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?\s?m\b\.?|p\.?\s?m\b\.?|h(?:rs?)?\b)?"
                   r"(?:\s*\(?(cst|cdt|est|edt|pst|pdt|mst|mdt|et|pt|ct|mt|cet|cest|bst|gmt|utc)\b([+-]\d{1,2})?\)?)?")
_DEADLINE = re.compile(r"\b(deadline|fecha limite|a mas tardar|no later than|antes del|plazo|due(?! to)|"
                       r"complete by|submit by|vence|expira|expires|hasta el)\b")
DATE_KINDS = ("interview", "deadline")
AHEAD_DAYS = 180  # a date further than this from the mail is not the next step of a process


def _time_after(text):
    """«10:00» or «15:30 CST» when the words right after a date give an hour; "" otherwise."""
    for m in _TIME.finditer(text[:40]):
        mark = (m.group(3) or "")[:1]
        if not (m.group(2) or mark in ("a", "p")):
            continue  # a lone number is a day or a count, not an hour
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        hour = hour % 12 + (12 if mark == "p" else 0) if mark in ("a", "p") else hour
        if hour > 23 or minute > 59:
            continue
        zone = (m.group(4) or "").upper() + (m.group(5) or "")
        return f"{hour:02d}:{minute:02d}" + (f" {zone}" if zone else "")
    return ""


def read_date(text, kind, received):
    """The date a mail names for what comes next, as {date, time, on}, or None.

    The first day written from the mail's own day on, within AHEAD_DAYS: a
    deadline when a deadline word stands just before it, an interview when the
    mail is an invite. A reply's date with no deadline word and any date in a
    rejection mean nothing to keep. A day without a year takes the next one.
    """
    if kind == "rejection":
        return None
    sent = datetime.date.fromisoformat(received)
    for m in _DATE.finditer(text):
        g = m.groups()
        try:
            if g[0]:
                day = datetime.date(int(g[0]), int(g[1]), int(g[2]))
            else:
                number, month, year = (g[3], g[4], g[5]) if g[3] else (g[7], g[6], g[8])
                day = datetime.date(int(year) if year else sent.year, _MONTHS[month], int(number))
                if not year and day < sent:
                    day = day.replace(year=sent.year + 1)
        except ValueError:
            continue
        if not sent <= day <= sent + datetime.timedelta(days=AHEAD_DAYS):
            continue
        on = "deadline" if _DEADLINE.search(text[max(0, m.start() - 60):m.start()]) else "interview" if kind == "invite" else ""
        if not on:
            continue
        return {"date": day.isoformat(), "time": _time_after(text[m.end():]), "on": on}
    return None


_OFFER = ("pleased to offer", "excited to offer", "offer letter", "letter of offer", "extend an offer",
          "extend you an offer", "carta oferta", "carta de oferta", "oferta de trabajo", "oferta laboral",
          "te ofrecemos", "nos complace ofrecerte", "base salary", "salario base", "compensation package",
          "paquete de compensacion")


def possible_offer(text):
    """Folded subject+body -> whether it reads like a job offer. Only a hint: the person decides to keep it."""
    return classify(text) != "rejection" and any(p in text for p in _OFFER)


def classify(text):
    """subject+body, folded -> rejection | invite | reply. Rejection wins ties:
    a process email often names the interview it is closing."""
    if any(p in text for p in _REJECTION):
        return "rejection"
    if any(p in text for p in _INVITE):
        return "invite"
    return "reply"


def load_events(path=None):
    """The recorded events, for reading: a file that cannot be read shows as none. Writers use `_events_for_write`."""
    try:
        with open(path or EVENTS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return [e for e in (data if isinstance(data, list) else []) if isinstance(e, dict)]
    except (OSError, ValueError):
        return []


def _events_for_write(path=None):
    """The events a writer adds to: an unreadable file raises `state_file.Unreadable` and is never replaced by the new
    event alone; a damaged one is set aside with its date and a fresh list starts."""
    return [e for e in state_file.read_for_write(path or EVENTS_PATH, []) if isinstance(e, dict)]


def save_events(events, path=None):
    state_file.write(path or EVENTS_PATH, json.dumps(events, ensure_ascii=False, indent=2))


def events_for(key, path=None):
    return [e for e in load_events(path) if e.get("key") == key]


def set_offer_deadline(key, company, date, at, path=None):
    """The reply-by date the person confirmed on an offer becomes the role's deadline, the date its clocks and cards read
    from mail. One such event per role: confirming again replaces it. It has no `kind`, so no reply card comes of it."""
    event_id = "fecha-oferta:" + key
    events = [e for e in _events_for_write(path) if e.get("id") != event_id]
    events.append({"id": event_id, "key": key, "company": company, "at": at, "on": "deadline", "date": date, "time": ""})
    save_events(events, path)


def upcoming(today=None, path=None):
    """Every date read from mail that is still ahead for a role still open: [{key, company, date, time, on}],
    soonest first, once each. Once the role is rejected, withdrawn or closed, its interview or deadline is gone."""
    today = (workflow.date(today) or datetime.date.today()).isoformat()
    out = {}
    for e in load_events(path):
        if e.get("on") in DATE_KINDS and str(e.get("date") or "") >= today and e.get("key"):
            entry = {k: e.get(k) or "" for k in ("key", "company", "date", "time", "on")}
            out.setdefault((entry["key"], entry["date"], entry["time"], entry["on"]), entry)
    live = _open_keys() if out else set()
    return sorted((e for e in out.values() if e["key"] in live), key=lambda x: (x["date"], x["time"]))


def _open_keys():
    """Keys of the roles whose stage is not closed (workflow.CLOSED)."""
    if not os.path.isfile(db.DB):
        return set()
    con = sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True)
    try:
        return {key for key, status in con.execute("SELECT key, status FROM opportunities")
                if (status or "") not in workflow.CLOSED}
    finally:
        con.close()


def dates_for(key, today=None, path=None):
    """The dates a role's mail named that are still ahead, soonest first."""
    return [e for e in upcoming(today, path) if e["key"] == key]


def reads_company_mail(state):
    """The Fuentes switch «Leer correos de empresas», kept in the Gmail state; on until the person turns it off."""
    return state.get("company_mail") is not False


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
    events = _events_for_write(path)
    found = next((e for e in events if e.get("id") == event_id and e.get("key")), None)
    if found is None:
        raise ValueError("No encuentro ese correo; recarga la página.")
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
    if not about_an_application(raw, sender, ats=not direct, text=text):
        return None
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
    event = {"id": msg_id, "company": company, "kind": kind, "at": received, "key": key,
             **(read_date(text, kind, received) or {}), **({"offer": True} if possible_offer(text) else {})}

    def write():
        events = _events_for_write(events_path)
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
