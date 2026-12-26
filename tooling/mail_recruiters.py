#!/usr/bin/env python3
"""mail_recruiters.py — LinkedIn notices of recruiters' messages copied to Gmail.

A hiring process can start outside Hunter: a recruiter writes on LinkedIn and LinkedIn copies that message to
Gmail from an `inmail…@linkedin.com` address, never the job-alert sender. Reading Gmail's own copy needs no
request to linkedin.com and follows no link in it. Each such message becomes one proposal on the home
(«¿Es una oportunidad?»): its id, date, state, the subject line while it waits, and a company hint parsed from
the subject for the person to correct. No body, link or sender name is stored.

Following creates the opportunity elsewhere (the screen's handler calls `app_core.capture_one`) and records only
the message id, its state and the new role key; the subject and hint are dropped. Dismissing records only the
state. `followed_keys` lets `mail_replies.judge` treat a company followed this way as the source of its process
mail, including a meeting invitation whose date comes from its calendar part.
"""

import contextlib
import datetime
import email
import email.header
import email.utils
import json
import os
import re

from tooling import state_file

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = ""  # tests point this at a scratch file; otherwise it sits beside MAIL_EVENTS
STATE_PROPOSED, STATE_FOLLOWED, STATE_DISMISSED = "proposed", "seguida", "no"
VERSION = 1  # stored state's recruiter-rules mark: a state without it reads recent mail once more
MAX_SUBJECT = 200

_RECRUITER_LOCAL = re.compile(r"^inmail(?:[-_.]|$)", re.I)
_LINKEDIN = re.compile(r"^(?:[a-z0-9-]+\.)*linkedin\.com$", re.I)
_AT = re.compile(r"^(.+?)\s+(?:at|en)\s+(.+)$", re.I)
_CONTACT = re.compile(
    r"^(?:contacto|contact|mensaje de|message from|inmail de)\s+(?:con\s+)?(.+)$", re.I
)
_ROLE_WORD = re.compile(
    r"(?<![a-z])(manager|engineer|developer|director|analyst|consultant|project|program|head|lead|"
    r"senior|specialist|operations|opportunity|oportunidad|trabajo|laboral|vacante|puesto|remote|"
    r"remoto)(?![a-z])",
    re.I,
)
_GENERIC_TITLE = {
    "oportunidad",
    "oportunidad laboral",
    "oportunidad de trabajo",
    "opportunity",
    "vacante",
    "puesto",
    "job",
    "role",
    "position",
}
_SEPARATORS = re.compile(r"\s+[-–—|]\s+")
_COLON = re.compile(r"^([^:]{2,32}):\s*(.+)$")


def path():
    """The proposals file: beside MAIL_EVENTS unless a test points PATH at its own scratch file."""
    if PATH:
        return PATH
    events = os.environ.get("MAIL_EVENTS") or os.path.join(
        ROOT, "data", "mail_events.json"
    )
    return os.path.join(os.path.dirname(events), "mail_recruiters.json")


def _file(target=None):
    return target or path()


def reads(state):
    """The Fuentes switch «Leer mensajes de reclutadores», kept in the Gmail state; on until turned off."""
    return state.get("recruiter_mail") is not False


def is_recruiter(sender):
    """Whether an address is LinkedIn's copy of a recruiter message (the inmail form), not the job-alert sender."""
    addr = email.utils.parseaddr(sender or "")[1].lower()
    if "@" not in addr:
        return False
    local, domain = addr.rsplit("@", 1)
    if not _LINKEDIN.fullmatch(domain) or local.startswith("jobalerts"):
        return False
    return bool(_RECRUITER_LOCAL.match(local))


def _subject(value):
    return " ".join(
        str(
            email.header.make_header(
                email.header.decode_header(value or "")
            )
        ).split()
    )[:MAX_SUBJECT]


def _received(meta, today):
    try:
        parsed = email.utils.parsedate_to_datetime(meta.get("date") or "")
        return parsed.date().isoformat() if parsed else today
    except (TypeError, ValueError):
        return today


def parse_subject(subject):
    """-> (title, company) hints from the subject, folded only where needed; either may be "". Never a guess from
    the body, a link or the sender."""
    clean = " ".join((subject or "").split())
    clean = re.sub(r"^(?:(?:re|rv|fw|fwd):\s*)+", "", clean, flags=re.I).strip()
    if not clean:
        return "", ""
    contact = _CONTACT.match(clean)
    if contact and len(contact.group(1).split()) <= 4:
        company = contact.group(1).strip(" .!?¡¿")
        return "", company if len(
            re.sub(r"[^a-z0-9]", "", company.lower())
        ) >= 2 else ""
    found = _AT.search(clean)
    if found:
        title = found.group(1).strip(" -–—|.!?¡¿")
        title = re.sub(
            r"\s+(?:opportunity|oportunidad|vacante|role|position|puesto)$",
            "",
            title,
            flags=re.I,
        ).strip()
        company = found.group(2).strip(" .!?¡¿")
        if title.lower() in _GENERIC_TITLE:
            title = ""
        return title, company
    parts = _SEPARATORS.split(clean)
    if len(parts) >= 2:
        first = parts[0].strip()
        if len(first.split()) <= 3 and not _ROLE_WORD.search(first):
            return " ".join(parts[1:]).strip(), first.strip(" .!?¡¿")
        if _ROLE_WORD.search(first):
            return ("" if first.lower() in _GENERIC_TITLE else first), ""
    if "_" in clean:
        parts = [p.strip() for p in clean.split("_") if p.strip()]
        if (
            len(parts) >= 2
            and len(parts[-1].split()) <= 3
            and not _ROLE_WORD.search(parts[-1])
        ):
            return " ".join(parts[:-1]).strip(), parts[-1].strip(" .!?¡¿")
    colon = _COLON.match(clean)
    if colon and not _ROLE_WORD.search(colon.group(1)):
        return colon.group(2).strip(), colon.group(1).strip(" .!?¡¿")
    return "", ""


def judge(msg_id, sender, fetch_meta, *, today=None):
    """One recruiter message -> a pending proposal, or None when the sender is not one or the message vanished.
    `fetch_meta()` returns Gmail's metadata headers (subject, date), never the raw message or its body."""
    if not is_recruiter(sender):
        return None
    meta = fetch_meta()
    if not meta:
        return None
    today = today or datetime.date.today().isoformat()
    subject = _subject(meta.get("subject"))
    title, company = parse_subject(subject)
    return {
        "id": msg_id,
        "kind": "opportunity",
        "state": STATE_PROPOSED,
        "at": _received(meta, today),
        "subject": subject,
        "company": company,
        "title": title,
    }


def load(path=None):
    """The proposal records for reading: an unreadable file shows as none. Writers use `_for_write`."""
    try:
        data = state_file.read(_file(path), [])
    except state_file.Unreadable:
        return []
    return [e for e in (data if isinstance(data, list) else []) if isinstance(e, dict)]


def _for_write(path=None):
    return [
        e for e in state_file.read_for_write(_file(path), []) if isinstance(e, dict)
    ]


def save(events, path=None):
    state_file.write(_file(path), json.dumps(events, ensure_ascii=False, indent=2))


def proposals(path=None):
    """Pending «¿Es una oportunidad?» records, newest first."""
    found = [
        e
        for e in load(path)
        if e.get("state", STATE_PROPOSED) == STATE_PROPOSED and e.get("id")
    ]
    return sorted(found, key=lambda e: str(e.get("at") or ""), reverse=True)


def find(msg_id, path=None):
    """The pending proposal for this message id, or None when it was answered or unknown."""
    return next((e for e in proposals(path) if e["id"] == msg_id), None)


def followed_keys(path=None):
    """Role keys created by following a recruiter message; `mail_replies.judge` links the company's mail to them."""
    return {
        e["key"]
        for e in load(path)
        if e.get("state") == STATE_FOLLOWED and e.get("key")
    }


def _answer(msg_id, changes, path=None, dropped=(), lock=None):
    """Update one pending proposal under `lock`; return it or None when it no longer waits."""
    with lock or contextlib.nullcontext():
        events = _for_write(path)
        found = next(
            (
                e
                for e in events
                if e.get("id") == msg_id
                and e.get("state", STATE_PROPOSED) == STATE_PROPOSED
            ),
            None,
        )
        if found is None:
            return None
        found.update(changes)
        for field in dropped:
            found.pop(field, None)
        save(events, path)
        return found


def follow(msg_id, key, path=None, lock=None):
    """Record that the person followed this recruiter message, linked to the captured role `key`."""
    return _answer(
        msg_id,
        {"state": STATE_FOLLOWED, "key": key},
        path,
        dropped=("subject", "company", "title"),
        lock=lock,
    )


def dismiss(msg_id, path=None, lock=None):
    """Record «No me interesa»: only the state stays, never the subject."""
    return _answer(
        msg_id,
        {"state": STATE_DISMISSED},
        path,
        dropped=("subject", "company", "title"),
        lock=lock,
    )


def with_reading(event, reading):
    """The proposal with the company and role title a model read and quoted (`mail_llm`), replacing the subject's hints;
    unchanged when it read neither."""
    found = {k: reading[k] for k in ("company", "title") if reading and reading.get(k)}
    return {**event, **found, "lectura": "modelo"} if found else event


def handler(*, path=None, today=None, lock=None, dry_run=False, reader=None):
    """The recruiter on_other callback gmail_alerts.sync uses: (msg_id, from, fetch_raw, fetch_meta) -> event|None.
    With a `reader` (`mail_llm.Reader`) the message's text is read in memory for its company and title."""
    seen = {e.get("id") for e in load(path)}

    def on_other(msg_id, sender, fetch_raw, fetch_meta):
        if msg_id in seen or not is_recruiter(sender):
            return None
        event = judge(msg_id, sender, fetch_meta, today=today)
        if event is None:
            return None
        if reader:
            raw = fetch_raw()
            event = with_reading(event, reader.read(raw, event["at"], ("company", "title")) if raw else None)
        if not dry_run:
            with lock or contextlib.nullcontext():
                events = _for_write(path)
                if any(e.get("id") == msg_id for e in events):
                    return None
                events.append(event)
                save(events, path)
        seen.add(msg_id)
        return event

    return on_other


def router(*, company=None, recruiter=None):
    """One on_other callback for Gmail sync: LinkedIn recruiter addresses go to `recruiter`; every other sender
    to the company-mail callback `company`. None when neither switch is on."""
    if not company and not recruiter:
        return None

    def on_other(msg_id, sender, fetch_raw, fetch_meta):
        if is_recruiter(sender):
            return recruiter(msg_id, sender, fetch_raw, fetch_meta) if recruiter else None
        return company(msg_id, sender, fetch_raw, fetch_meta) if company else None

    return on_other
