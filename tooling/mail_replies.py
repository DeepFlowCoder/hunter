#!/usr/bin/env python3
"""mail_replies.py — detect replies, rejections and interview invites (D3, limited).

Reads mail only from (a) the companies already in the pipeline and (b) careers
domains and ATS senders (`mail_domains.py`), over the existing gmail.readonly grant —
no new credential. The body is classified in memory and discarded; only the
resulting state (reply / rejection / invite), the company, the time, a
date the mail names (an interview or a deadline) and, for a message that reads
like an offer, only the flag `offer` and its id are stored, in
data/mail_events.json (gitignored), plus the day the person marked it as
dealt with (`settle`). Stages move on their own from those states
(workflow.apply_mail): a rejection closes the role, an invite to a
just-applied role opens the screen stage, and a receipt of an application (`acuse.settle`) moves the one role of a company
whose send the person's own click left unconfirmed to Applied, on the receipt's own day. The Fuentes screen says exactly
this, and its switch «Leer correos de empresas» (`reads_company_mail`) stops
these reads altogether.

A shared domain is not enough: a message is kept only when it is about an
application (`about_an_application`), so a receipt, a newsletter or a
colleague's note from a pipeline company's domain records nothing. A company
the person followed from a recruiter message is the exception: its person mail
and calendar invitations count after the bulk, retail and receipt checks.

Nothing is ever sent (D4): drafts remain copy-and-send.

A company is matched by the registrable name of the domain (wren.ai ~ 'Wren AI',
exampleco.com.mx ~ 'Example Co'), prefix-related to the folded company name.
The role comes from the job id or title the mail names, else from the company's
one role that already has process mail (`mail_link.py`); with none of these the
event stays unlinked. Known limit: a short public
domain that prefixes the folded name also matches (example.com ~ 'Example
Co'); the cost is one extra body read in memory and, only when that mail is
about an application, a mislabeled event, never a stored body.

Wired in by `gmail_alerts.py sync --replies` (daily.sh runs it through `mail_sync.py`, which adds the optional model reader) and the app's
"Buscar ahora"; there is no separate CLI run of its own to schedule.
"""
import contextlib
import datetime
import email
import email.header
import email.utils
import glob
from html import unescape as html_unescape
import json
import os
import re
import sqlite3

from tooling import acuse, discover, mail_domains, mail_follow, mail_link, mail_recruiters
from tooling import pipeline_db as db
from tooling import state_file, workflow

EVENTS_PATH = os.environ.get("MAIL_EVENTS") or os.path.join(discover.ROOT, "data", "mail_events.json")
RULES_VERSION = 4  # bumped when the rules change what is kept or where it links: a stored event is judged again; `judge` stamps it on each event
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
               "oferta laboral", "oferta de trabajo", "assessment", "evaluacion en linea", "coding challenge",
               "prueba tecnica")
_WHOLE = ("puesto", "position", "applied", "vacante")  # short words that sit inside others: «impuestos», «disposition»


def _word_pattern(words):
    """The words as folded text uses them: those of `_WHOLE` only as whole words (with an optional plural), the
    rest at the start of a word."""
    return re.compile("(?<![a-z0-9])(?:" + "|".join(re.escape(w) + ("s?(?![a-z0-9])" if w in _WHOLE else "") for w in words) + ")")


_RECRUITING_RE = _word_pattern(_RECRUITING)


def recruiting_words(text):
    """The recruiting words (`_RECRUITING`) this folded text uses, each once."""
    return set(_RECRUITING_RE.findall(text))


# Subjects of receipts, orders, bills and promotions, as whole words: never about an application (the trip
# receipt from a company that also has a role open), unless the subject also names one or a person writes about
# a Payments or Facturación role (`_person_writes`).
_RECEIPT = re.compile(r"(?<!\w)(receipts?|recibos?|your order|tu pedido|order confirmation|invoices?|facturas?|"
                      r"billing|payments?|pagos?|trip with|tu viaje|subscriptions?|suscripcion(es)?|statements?|"
                      r"estado de cuenta|newsletters?|boletin(es)?|promos?|promocion(es)?|descuentos?|\d+ ?% off)(?!\w)")
# A company's own automated senders write receipts, notices and marketing; a
# recruiting team's mailbox writes about applications.
_AUTOMATED = re.compile(r"(?<![a-z0-9])(no-?reply|do-?not-?reply|notifications?|newsletters?|news|marketing|billing|"
                        r"receipts?|invoices?|orders?|support|info|auto-?confirm|store|shipment|account)([-_.+]|$)")
# A careers mailbox also sends its job board's suggestions; a suggested job is no process of the person's.
_JOB_ALERT = re.compile(r"this job is a match|jobs? (?:alert|recommendation)s?|new jobs? (?:for you|matching)|"
                        r"jobs? (?:we think )?you(?: might| may)? like|vacantes? (?:para ti|recomendadas?)|empleos? recomendados?")
_RECRUITING_SENDER = re.compile(r"recruit|talent|career|hiring|reclut|seleccion|^(jobs?|hr|rrhh|people|empleos?)([-_.+]|$)")


def _fold(text):
    return discover._fold(text or "")


def _token(company):
    """A company name as a domain-label-ish token: 'Wren AI' -> 'wrenai'."""
    return re.sub(r"[^a-z0-9]", "", _fold(company))


def pipeline_companies():
    """{token: company} for every company in the pipeline and every one the person added to follow (`mail_follow`),
    tokens of >= 4 chars."""
    out, names = {}, []
    if os.path.isfile(db.DB):
        con = sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True)
        try:
            names = [r[0] for r in con.execute("SELECT DISTINCT company FROM opportunities")]
        except sqlite3.OperationalError:
            names = []
        finally:
            con.close()
    for name in sorted(n for n in names if n) + mail_follow.names():
        token = _token(name)
        if len(token) >= 4:
            out.setdefault(token, name)
    return out


def sender_company(sender, companies):
    """-> the pipeline company this sender speaks for, or "".

    Only the registrable name counts (`mail_domains.registrable`: exampleco.com.mx ~ 'Example Co', wren.ai ~ 'Wren AI',
    acme-corp.com ~ 'Acme'), and exampleco.com.evil.net and evil-exampleco.com do NOT match 'Example Co'.
    ATS mail (is_ats) says nothing about the company in its address, so the
    caller attributes those from the content instead.
    """
    return mail_domains.matches_company(sender.rsplit("@", 1)[-1], companies)


def is_ats(sender):
    return mail_domains.is_ats(sender.rsplit("@", 1)[-1])


def _subject(msg):
    return str(email.header.make_header(email.header.decode_header(msg.get("Subject", ""))))


_TAG = re.compile(r"<(?:script|style)\b.*?</(?:script|style)>|<[^>]+>", re.S | re.I)


def _decoded(part):
    body = part.get_payload(decode=True) or b""
    try:
        return body.decode(part.get_content_charset() or "utf-8", errors="replace")
    except (LookupError, ValueError):
        return body.decode("utf-8", errors="replace")


def _plain(raw, limit):
    """Subject + a bounded slice of the body, as written; a mail with only an HTML part is read as its text."""
    msg = email.message_from_bytes(raw)
    parts = list(msg.walk()) if msg.is_multipart() else [msg]
    plain = next((_decoded(p) for p in parts if p.get_content_type() == "text/plain"), "")
    if not plain:
        html = next((_decoded(p) for p in parts if p.get_content_type() == "text/html"), "")
        plain = re.sub(r"\s+", " ", html_unescape(_TAG.sub(" ", html))) if html else ""
    return _subject(msg) + "\n" + plain[:limit]


def _calendar(raw):
    """The text of the mail's calendar part (an invitation's .ics), "" when it has none. In memory only."""
    msg = email.message_from_bytes(raw)
    for part in msg.walk():
        if part.get_content_type() == "text/calendar" or (part.get_filename() or "").lower().endswith(".ics"):
            return _decoded(part)[:20000]
    return ""


def _text(raw):
    """Subject + a bounded slice of the body, folded. In memory only."""
    return _fold(_plain(raw, MAX_BODY))


MAX_OFFER = 30000  # characters of an offer kept once the person says yes; a letter is never longer


def readable_text(raw):
    """The mail as the person wrote it to read, for the one place that keeps an offer (ofertas.py, encrypted)."""
    return _plain(raw, MAX_OFFER)


_GENERIC_LOCAL = {"no", "reply", "noreply", "donotreply", "do", "not", "auto", "confirm", "store", "news", "account",
                  "update", "shipment", "tracking", "customer", "service", "support", "info", "billing", "payments",
                  "receipts", "orders", "notifications", "team", "marketing", "jobs", "careers"}


def _person_writes(local, text):
    """A person's own mailbox (first.last@) whose body speaks of recruiting in at least two ways: a recruiter's note
    about a role whose title or team is named like a receipt (a Payments role)."""
    parts = re.split(r"[._]", local)
    return (len(parts) == 2 and all(p.isalpha() and len(p) >= 2 and p not in _GENERIC_LOCAL for p in parts)
            and len(recruiting_words(text)) >= 2)


def about_an_application(raw, sender, ats, text, followed=False):
    """Whether this message is about an application, so its state may be kept.

    ATS mail is: the system only writes to candidates, from no-reply addresses.
    From a company's own domain, a list's mail (newsletters, marketing) never
    is, nor is the mail of its store, cloud or billing hosts; a recruiting
    mailbox (talent@, jobs@) or a careers domain (amazon.jobs) is, whatever
    its sender name; a receipt, order, bill or promotion never is, unless a
    person writes about a role; an automated mailbox (no-reply@) only when
    its subject speaks of an application; anyone else only when the subject
    or the body does, since sharing the company's domain says nothing on its
    own. A company followed from a recruiter message counts after those bulk,
    retail and receipt checks without recruiting words when a person writes or
    the message carries a calendar part.
    """
    if ats:
        return True
    msg = email.message_from_bytes(raw)
    if (msg.get("List-Unsubscribe") or msg.get("List-Id")
            or (msg.get("Precedence") or "").strip().lower() in ("bulk", "list", "junk")):
        return False
    local, domain = sender.rsplit("@", 1) if "@" in sender else (sender, "")
    if mail_domains.is_retail(domain):
        return False
    if _JOB_ALERT.search(text):
        return False
    if mail_domains.is_careers(domain) or _RECRUITING_SENDER.search(local):
        return True
    subject = _fold(_subject(msg))
    if _RECEIPT.search(subject) and not recruiting_words(subject):
        return _person_writes(local, text)
    if followed and (not _AUTOMATED.search(local) or bool(_calendar(raw))):
        return True
    return bool(recruiting_words(subject if _AUTOMATED.search(local) else text))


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
# What sets an interview's day: a day in a sentence that speaks of the interview itself, and never one that offers or
# thanks for availability or one that only stands in the mail.
_INTERVIEW = re.compile(r"interview|entrevista|phone screen|videollamada|video call|llamada|meeting|reunion|call you|talk to you|talking to you")
_AVAILABLE = re.compile(r"availab|disponib")
DATE_KINDS = ("interview", "deadline")
AHEAD_DAYS = 180  # a date further than this from the mail is not the next step of a process
_DTSTART = re.compile(r"^DTSTART(;[^:\r\n]*)?:(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})\d{2}(Z)?)?", re.M)
_TZID = re.compile(r"TZID=([^;:]+)")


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


def _calendar_start(calendar):
    """The start of the invitation's VEVENT in a calendar part as {date, time}, or None: «DTSTART;TZID=America/Monterrey:...»
    keeps the hour as written with the zone's own name, a UTC one is marked UTC. A cancelled one has none."""
    unfolded = re.sub(r"\r?\n[ \t]", "", calendar)
    if re.search(r"^(METHOD:CANCEL|STATUS:CANCELLED)", unfolded, re.M):
        return None
    event = re.search(r"^BEGIN:VEVENT\r?\n(.*?)^END:VEVENT", unfolded, re.M | re.S)
    m = _DTSTART.search(event.group(1)) if event else None  # a VTIMEZONE block has DTSTARTs of 1970 of its own
    if not m:
        return None
    try:
        day = datetime.date(int(m.group(2)), int(m.group(3)), int(m.group(4)))
    except ValueError:
        return None
    if not m.group(5):
        return {"date": day.isoformat(), "time": ""}
    tz = _TZID.search(m.group(1) or "")
    zone = "UTC" if m.group(7) else (tz.group(1).strip() if tz else "")
    return {"date": day.isoformat(), "time": f"{m.group(5)}:{m.group(6)}" + (f" {zone}" if zone else "")}


def day_of(match, sent):
    """The day a `_DATE` match names, as a date, or None when it is no real day; one without a year takes the next."""
    g = match.groups()
    try:
        if g[0]:
            return datetime.date(int(g[0]), int(g[1]), int(g[2]))
        number, month, year = (g[3], g[4], g[5]) if g[3] else (g[7], g[6], g[8])
        day = datetime.date(int(year) if year else sent.year, _MONTHS[month], int(number))
        return day.replace(year=sent.year + 1) if not year and day < sent else day
    except ValueError:
        return None


def read_date(text, kind, received, calendar=""):
    """The date a mail names for what comes next, as {date, time, on}, or None.

    An interview's day is read only for an invite, from its calendar part or from a sentence about the interview
    (`_INTERVIEW`), never from a day that merely stands in the text and never from one that offers or
    thanks for availability. A deadline is a day with a deadline word just before it. Both must fall from
    the mail's own day on, within AHEAD_DAYS. Nothing in a rejection. A day without a year takes the next one.
    """
    if kind == "rejection":
        return None
    text = text.replace("\r", "")  # a mail's lines end in CRLF; the sentence rule below looks at «:» then a newline
    sent = datetime.date.fromisoformat(received)
    horizon = sent + datetime.timedelta(days=AHEAD_DAYS)
    booked = _calendar_start(calendar) if kind == "invite" else None
    if booked and sent <= datetime.date.fromisoformat(booked["date"]) <= horizon:
        return {**booked, "on": "interview"}
    for m in _DATE.finditer(text):
        day = day_of(m, sent)
        if day is None or not sent <= day <= horizon:
            continue
        sentence = re.split(r"[.!?] ?|(?<!:)\n ?", text[max(0, m.start() - 120):m.start()])[-1]  # «talk to you on:» then the day on its own line is one sentence
        if _DEADLINE.search(text[max(0, m.start() - 60):m.start()]):
            on = "deadline"
        elif kind == "invite" and _INTERVIEW.search(sentence) and not _AVAILABLE.search(sentence):
            on = "interview"
        else:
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


# A subject that confirms an application or the receipt of an availability is a reply: the body names the interview it
# may lead to or the days that were offered, and is no invitation.
_CONFIRMATION = ("application received", "received your application", "thank you for applying", "thanks for applying",
                 "your application has been received", "application submitted", "application confirmation",
                 "confirmation of your application", "recibimos tu postulacion", "hemos recibido tu postulacion",
                 "gracias por postularte", "gracias por aplicar", "confirmacion de tu postulacion")
_AVAILABILITY_RECEIVED = re.compile(r"(received|got|recibimos|recibido|thank you for (sharing|providing|submitting|"
                                    r"confirming)|gracias por (compartir|enviar|confirmar)) (your|tu|la)? ?"
                                    r"(availability|disponibilidad)")
_ASSESSMENT = ("assessment", "evaluacion en linea", "coding challenge", "prueba tecnica", "online test")


# «If you do not complete it, you will not move forward»: a warning in an invitation, not a decision. Only the words
# from the condition to the phrase go, so «unfortunately … if you want feedback, write» still rejects.
_CONDITIONAL = re.compile(r"(?<![a-z])(?:if|unless|otherwise|should you|in case|si no|de lo contrario|en caso de)(?![a-z])"
                          r"[^.!?]*?(?:" + "|".join(map(re.escape, _REJECTION)) + ")")


def classify(text, subject=""):
    """subject+body, folded -> rejection | invite | reply; `subject` (folded) is read first.

    Rejection wins ties: a process email often names the interview it is closing. A subject that confirms an
    application, a receipt of availability or an online assessment makes a reply, whatever else the body says."""
    if any(p in _CONDITIONAL.sub(' ', text) for p in _REJECTION):
        return "rejection"
    if any(p in subject for p in _ASSESSMENT):
        return "reply"
    if _asks_to_schedule(_AVAILABILITY_RECEIVED.sub(" ", subject)):
        return "invite"
    if any(p in subject for p in _CONFIRMATION + _ASSESSMENT) or _AVAILABILITY_RECEIVED.search(subject):
        return "reply"
    return "invite" if _asks_to_schedule(_AVAILABILITY_RECEIVED.sub(" ", text)) else "reply"


def is_confirmation(subject):
    """A subject (folded) that confirms an application was received."""
    return any(p in subject for p in _CONFIRMATION)


def _asks_to_schedule(text):
    return any(p in text for p in _INVITE)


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


def update(ids, changes, path=None, only=lambda event: True):
    """Set `changes` on the stored events with these ids that pass `only`, the person's own marks and links. -> those
    events, oldest first. Call under the app lock."""
    events = _events_for_write(path)
    hit = sorted((e for e in events if e.get("id") in set(ids) and only(e)), key=lambda e: str(e.get("at")))
    for e in hit:
        e.update(changes)
    if hit:
        save_events(events, path)
    return hit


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


def judge(msg_id, sender, fetch_raw, *, companies, prior=(), today=None, followed=None, reader=None):
    """One non-LinkedIn message -> the event it is, or None when it is not mail about an application of a pipeline
    company. Writes nothing: the body is read in memory and never stored; only a `reader`, when the person turned it on, sends a scrubbed excerpt of it to a model. `prior` are the events
    already kept, which decide the role of a mail naming neither its id nor its title. `followed` is an optional
    {company token: tuple of followed role keys} map of companies followed from recruiter messages (by default
    from `mail_recruiters.followed_keys()` and the pipeline); it controls the followed-company rule. `reader` is the run's
    `mail_llm.Reader` when the person turned the model reading on: it refines the stage, the date and the role title of a
    mail the rules already chose to read, and its event says so in `lectura`."""
    today = (workflow.date(today) or datetime.date.today()).isoformat()
    domain = sender.rsplit("@", 1)[-1]
    direct = sender_company(sender, companies)
    attributed = not direct and mail_domains.is_careers(domain)
    if mail_domains.is_retail(domain) or not (direct or attributed):
        return None
    roles = _roles(direct) if direct else []
    token = _token(direct) if direct else ""
    if followed is None:
        keys = mail_recruiters.followed_keys()
        mine = [r["key"] for r in roles if r["key"] in keys]
        followed = {token: tuple(mine)} if token and mine else {}
    followed_keys = tuple(followed.get(token, ())) if token else ()
    followed_company = bool(followed_keys)
    raw = fetch_raw()
    text = _text(raw)
    calendar = _calendar(raw)
    if not about_an_application(raw, sender, ats=is_ats(sender), text=text, followed=followed_company):
        return None
    company = direct or ""
    if not company:
        matches = [name for token, name in companies.items()
                   if re.search(r"(?<![a-z0-9])" + re.escape(_fold(name)) + r"(?![a-z0-9])", text)]
        if len(matches) != 1:
            return None  # careers or ATS mail we cannot attribute to one pipeline company
        company = matches[0]
        roles = _roles(company)
    msg = email.message_from_bytes(raw)
    subject = _fold(_subject(msg))
    kind = classify(text, subject)
    booked = _calendar_start(calendar) if calendar else None
    if booked and kind != "rejection":
        kind = "invite"
    received = _received_at(raw, today)
    when, offer, label, titled = read_date(text, kind, received, calendar) or {}, possible_offer(text), "", ""
    reading = reader.read(raw, received) if reader is not None else None
    if reader is not None and reading:
        kind, when, offer, label = reader.refine(reading, kind=kind, when=when, booked=bool(booked), offer=offer)
        label = label or reader.label  # a title that linked the role is the model's reading too: a recheck must keep it
        titled = " ".join(_fold(reading.get("title", "")).split())  # a title wrapped across lines still names its role
    key = mail_link.link(company, roles, text + "\n" + titled, prior, workflow.CLOSED)
    if not key and followed_company and len(followed_keys) == 1:
        key = followed_keys[0]
    return {"id": msg_id, "company": company, "kind": kind, "at": received, "rules": RULES_VERSION, "key": key,
            **({"ack": True} if kind == "reply" and is_confirmation(subject) else {}), **(when or {}), **({"offer": True} if offer else {}), **({"lectura": label} if label else {})}


def process(msg_id, sender, fetch_raw, *, companies, events_path=None, today=None, lock=None, dry_run=False, reader=None):
    """One non-LinkedIn message -> a stored event dict, or None when `judge` keeps nothing. A dry run judges and
    returns the event but writes nothing and moves no stage."""
    today = (workflow.date(today) or datetime.date.today()).isoformat()
    event = judge(msg_id, sender, fetch_raw, companies=companies, prior=load_events(events_path), today=today, reader=reader)
    if event is None:
        return None
    if dry_run:
        return event
    key, kind = event["key"], event["kind"]

    def write():
        events = _events_for_write(events_path)
        if any(e.get("id") == msg_id for e in events):
            return None
        verdict = acuse.settle(event, _roles(event["company"]))
        if verdict:
            event["acuse"] = verdict
        events.append(event)
        save_events(events, events_path)
        if key:
            moved = workflow.apply_ack(key, event["at"]) if verdict == acuse.LINKED else workflow.apply_mail(key, kind, today)
            if moved:
                label = {"Rejected": "Rechazo", "Phone Screen": "Invitación a screen",
                         "Applied": "Acuse de recibo"}[moved]
                _log_folder(key, f"{today} — {moved} — {label} detectado en el correo")
        return event

    if lock is not None:
        with lock:
            return write()
    return write()


def _roles(company):
    """Every role of that company for `mail_link`: its folded title and the job ids the pipeline knows for it (the ATS's
    own id and the long numbers of its link)."""
    if not os.path.isfile(db.DB):
        return []
    con = sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute("SELECT key, company, title, status, url FROM opportunities")]
        external = {}
        try:
            for key, ext in con.execute("SELECT key, external_id FROM discovered"):
                external.setdefault(key, set()).add(_fold(ext))
        except sqlite3.OperationalError:
            pass  # a DB from before discovery existed
    finally:
        con.close()
    return [{"key": r["key"], "title": _fold(r.get("title")).strip(), "status": r.get("status") or "",
             "ids": {i for i in external.get(r["key"], ()) if i} | mail_link.ids_in(_fold(r.get("url")))}
            for r in rows if _token(r.get("company")) == _token(company)]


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


def handler(*, events_path=None, today=None, lock=None, dry_run=False, reader=None):
    """The on_other callback gmail_alerts.sync expects: (msg_id, from, fetch_raw, fetch_meta) -> event|None."""
    companies = pipeline_companies()
    if not companies:
        return None
    seen = {e.get("id") for e in load_events(events_path)}

    def on_other(msg_id, sender, fetch_raw, fetch_meta=None):
        if msg_id in seen:
            return None
        return process(msg_id, sender, fetch_raw, companies=companies, events_path=events_path,
                       today=today, lock=lock, dry_run=dry_run, reader=reader)

    return on_other


# ---- judging the stored events again (after an update or a Gmail reconnect) ----

MARKS = ("handled", "how", "process", "acuse")
MODEL_READ = ("kind", "date", "time", "on", "lectura")  # the fields of an event read with the model (`mail_llm`)
KEEP_COPIES = 5  # dated copies of the events file left by `recheck_events`
STATE_KEY = "mail_rules"
MODEL_REREAD = "model_reread"  # Gmail state mark set when the «correo» model is turned on; it stays until a recheck whose reader read the stored mail without stopping, or until the use is turned off


def needed(state):
    """Whether the stored events were judged by older rules or the Gmail grant was renewed since."""
    return state.get(STATE_KEY) != RULES_VERSION or bool(state.get("recheck"))


def done(state):
    state[STATE_KEY] = RULES_VERSION
    state.pop("recheck", None)
    state.pop(MODEL_REREAD, None)


def _sender(raw):
    return email.utils.parseaddr(email.message_from_bytes(raw).get("From", ""))[1].lower()


def _judged(event, fetch, companies, reader=None):
    """-> (the event as today's rules read it, or None for noise) or "gone" when Gmail no longer has the message."""
    raw = fetch(event["id"])
    if raw is None:
        return "gone"
    # An event the model already read is never sent again; one it could not read before gets one more try.
    fresh = judge(event["id"], _sender(raw), lambda: raw, companies=companies, today=event.get("at"),
                  reader=None if event.get("lectura") else reader)
    if fresh is None:
        return None
    marks = {k: event[k] for k in MARKS if k in event}
    if event.get("lectura"):
        # What the model read (its stage, day and label) was checked against the text then and cannot be read again
        # without sending the mail again; the role stays too when the rules alone cannot find it.
        fresh = {k: v for k, v in fresh.items() if k not in MODEL_READ}
        fresh.update({k: event[k] for k in MODEL_READ if k in event})
        fresh["key"] = fresh["key"] or event.get("key") or ""
    return {**fresh, **marks, **({"offer": True} if event.get("offer") else {})}


def _single(company, linked):
    return mail_link.only_with_mail(company, linked, _roles(company))


def backup_path(path, today):
    base = f"{path}.antes-{today}"
    taken, n = base, 1
    while os.path.exists(taken):
        n += 1
        taken = f"{base}-{n}"
    return taken


def recheck_events(fetch, *, companies=None, events_path=None, today=None, lock=None, dry_run=False, reader=None):
    """Judge every stored event again. `fetch(message id)` -> raw bytes or None. -> counts, never text.
    A `reader` (`mail_llm.Reader`) reads the events the model has not read yet, within its own budget and fallbacks.

    Gmail is read without `lock`; the file is read again and written under it, so an event added meanwhile stays."""
    path = events_path or EVENTS_PATH
    companies = companies if companies is not None else pipeline_companies()
    today = today or datetime.date.today().isoformat()
    judged = {e["id"]: _judged(e, fetch, companies, reader) for e in load_events(path)
              if e.get("id") and not str(e["id"]).startswith("fecha-oferta:")}
    with lock or contextlib.nullcontext():
        stored = _events_for_write(path)
        kept, counts = [], {"checked": len(judged), "dropped": 0, "moved": 0, "unlinked": 0, "unchanged": 0}
        for event in stored:
            result = judged.get(event.get("id"), "gone")
            if result == "gone":
                kept.append(dict(event))
            elif result is None and not any(event.get(k) for k in MARKS + ("offer",)):
                counts["dropped"] += 1
            else:
                kept.append(dict(event) if result is None else result)  # noise the person already dealt with stays
        linked = [e for e in kept if e.get("key")]
        for event in kept:
            if event.get("kind") and not event.get("key") and event.get("company"):
                event["key"] = _single(event["company"], linked)
        before = {e.get("id"): e for e in stored}
        for event in kept:
            old = before.get(event.get("id"), {})
            if event.get("key") != old.get("key"):
                counts["moved"] += 1
            elif event == old:
                counts["unchanged"] += 1
            counts["unlinked"] += bool(event.get("kind") and not event.get("key"))
        if not dry_run and kept != stored:
            if os.path.exists(path):
                with open(path, "rb") as f:
                    state_file.write_bytes(backup_path(path, today), f.read())
                for old in sorted(glob.glob(glob.escape(path) + ".antes-*"))[:-KEEP_COPIES]:
                    os.remove(old)
            save_events(kept, path)
    return counts


class Recheck:
    """What gmail_alerts.sync needs to judge the stored events again: whether it is due, the run, and its mark."""

    def __init__(self, *, events_path=None, lock=None, reader=None):
        self.events_path, self.lock, self.reader = events_path, lock, reader
        self.spent = False

    def needed(self, state):
        """Due by the rules or the grant, or because the model's re-read waits and this run has a model reader: with no
        reader the mark forces nothing, or every read would judge the stored mail again for no change."""
        return needed(state) or (self.reader is not None and bool(state.get(MODEL_REREAD)))

    def done(self, state):
        """Marks the recheck made. The model's one re-read of stored mail (`MODEL_REREAD`) is spent only by a recheck
        whose reader existed and had not stopped when the stored mail was read; otherwise the mark stays."""
        waiting = bool(state.get(MODEL_REREAD)) and not self.spent
        done(state)
        if waiting:
            state[MODEL_REREAD] = True

    def run(self, fetch, dry_run=False):
        counts = recheck_events(fetch, events_path=self.events_path, lock=self.lock, dry_run=dry_run, reader=self.reader)
        self.spent = self.reader is not None and not self.reader.stopped  # judged here: new mail read later must not undo it
        return counts
