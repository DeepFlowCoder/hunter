#!/usr/bin/env python3
"""mail_process.py — what a company's mail says about a process Hunter does not have in motion.

`mail_replies` keeps each mail's state (reply, invite, rejection), company, day and, when it names one, an interview's
date. A role the person never decided, one still to apply to or one on hold gets that mail attached to it and moves
no stage: Hunter only moves a role that is already Applied. `asks` turns those mails into two questions for the
home, drawn by `decision_cards.build`:

- «¿Es tu proceso?» for a role the mail names: yes records the person's own choice through the apply gate
  (`correo_proceso_ui`), no is remembered on the mail (`process`: "no") so it never asks again;
- «¿De qué vacante es?» for a mail that names none of the company's roles, with the roles the person can pick.

Nothing here is ever marked applied without the person's tap. Write functions run under the app lock.
"""
import datetime
import os
import re
import zoneinfo

try:
    import mail_link
    import mail_replies
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import mail_link, mail_replies, workflow

NOT_IN_MOTION = ("", "To Apply", "Hold", "Expired")  # statuses a mail does not move; the role waits for the person's word (Expired: no description for days)
PROOF = ("reply", "invite")  # the mail states that show the person applied or was invited
ASK_DAYS = 60  # a process whose newest mail is older than this is not asked about again
CHOICES = 4  # roles offered to assign an unlinked mail to


def _day(event):
    return workflow.date(event.get("at"))


def _recent(event, today):
    at = _day(event)
    return at is not None and 0 <= (today - at).days <= ASK_DAYS


def _open(events):
    """The mails nobody answered yet: no «Es mío»/«No es mío» mark, and judged by today's rules. A mail stored by older
    rules (no stamp, or an older one) asks nothing until the next Gmail read judges it again: those rules linked mail
    to the wrong role and kept promotions, and a «No es mío» on such a card would hide the real process."""
    return [e for e in events if not e.get("process") and e.get("company") and e.get("rules") == mail_replies.RULES_VERSION]


def _process_card(row, mails):
    """The question for one role: its mails, oldest first, and what they show."""
    mails = sorted(mails, key=lambda e: str(e.get("at")))
    invites = [e for e in mails if e["kind"] == "invite"]
    dated = [e for e in invites if e.get("on") == "interview" and workflow.date(e.get("date"))]
    return {"id": "process:" + row["key"], "kind": "process", "row": row, "mail": mails[-1], "ids": [e["id"] for e in mails],
            "applied_on": str(mails[0]["at"])[:10], "invite": invites[-1] if invites else None,
            "interview": dated[-1] if dated else None, "stage": "Phone Screen" if invites else "Applied"}


def _assign_card(company, mails, rows):
    """The question for mail naming no role: the company's roles that are in motion first, then the best scored."""
    mine = [r for r in rows if mail_link.token(r.get("company") or "") == mail_link.token(company)]
    mine.sort(key=lambda r: ((r.get("status") or "") not in workflow.STAGES, -(r.get("score") or 0)))
    mails = sorted(mails, key=lambda e: str(e.get("at")))
    return {"id": "assign:" + mail_link.token(company), "kind": "assign", "company": company, "mail": mails[-1],
            "ids": [e["id"] for e in mails], "roles": mine[:CHOICES], "count": len(mine)}


def asks(mails, rows, today):
    """-> the «process» and «assign» cards, newest mail first.

    A role in `NOT_IN_MOTION` with a reply or invite asks unless its newest mail is a rejection (that process is
    over). Mail linked to no role asks once per company."""
    day, by_key = workflow.date(today), {r["key"]: r for r in rows}
    if day is None:
        return []
    live = [e for e in _open(mails) if e.get("kind") and _recent(e, day)]
    roles, loose = {}, {}
    for e in live:
        if e.get("key") in by_key:
            roles.setdefault(e["key"], []).append(e)
        elif not e.get("key"):
            loose.setdefault(mail_link.token(e["company"]), []).append(e)
    cards = []
    for key, found in roles.items():
        newest = max(found, key=lambda e: str(e["at"]))
        proof = [e for e in found if e["kind"] in PROOF]
        if (by_key[key].get("status") or "") in NOT_IN_MOTION and proof and newest["kind"] != "rejection":
            cards.append(_process_card(by_key[key], proof))
    cards += [_assign_card(found[0]["company"], found, rows) for found in loose.values()]
    return sorted(cards, key=lambda c: str(c["mail"]["at"]), reverse=True)


def decline(ids, path=None):
    """«No es mío»: these mails never ask again. Later mail of the same role does. -> how many were marked."""
    return len(mail_replies.update(ids, {"process": "no"}, path))


def assign(ids, row, today=None, path=None):
    """The person says these unlinked mails are about `row`. -> how many were linked.

    Each mail then moves the role's stage as it would have had it named the role (`workflow.apply_mail`: a rejection
    closes an applied role, an invitation moves an applied one to Phone Screen), in the order they came."""
    token = mail_link.token(row.get("company") or "")
    hit = mail_replies.update(ids, {"key": row["key"]}, path,
                              only=lambda e: not e.get("key") and mail_link.token(e.get("company") or "") == token)
    for e in hit:
        workflow.apply_mail(row["key"], e["kind"], today)
    return len(hit)


def local_zone():
    """This Mac's own zone name (America/Monterrey), or "" when it cannot be told."""
    name = os.environ.get("TZ", "").lstrip(":")
    if not name:
        try:
            name = os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1]
        except (OSError, IndexError):
            return ""
    return name if name in zoneinfo.available_timezones() else ""


_CLOCK = re.compile(r"^(\d{2}):(\d{2})(?: (\S+))?$")


def booking(event, local=None):
    """The interview a mail names as an agenda entry {date, time, zone}, or None when it names no hour or its zone cannot
    be told. A zone's name is used as written; an abbreviation («CST») only when this Mac's zone wears it that day."""
    m = _CLOCK.match(str(event.get("time") or ""))
    day = workflow.date(event.get("date"))
    if not (m and day):
        return None
    hour, minute, zone = int(m.group(1)), int(m.group(2)), m.group(3) or ""
    local = local_zone() if local is None else local
    if zone and zone in zoneinfo.available_timezones():
        pass
    elif zone.upper() == "UTC":
        zone = "UTC"
    elif zone and local and datetime.datetime(day.year, day.month, day.day, hour, minute,
                                              tzinfo=zoneinfo.ZoneInfo(local)).tzname() == zone.upper():
        zone = local
    elif not zone and local:
        zone = local  # an hour with no zone is read on the clock of the person who got the mail
    else:
        return None
    return {"date": day.isoformat(), "time": f"{hour:02d}:{minute:02d}", "zone": zone}
