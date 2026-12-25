"""One hiring process in made-up mail shaped like a real one, a pipeline with several roles of the company, and a
mailbox that serves it: shared by the tests of mail linking, replay and recheck; imported from here, never from a test."""
import json
import sqlite3
import urllib.parse

import pytest

from tooling import discover, workflow
from tests.support_discover import TODAY, fake_client
from tests.support_gmail_alerts import FakeGoogle

TITLE = "Backend Engineer"
JOB_ID = "4001002"  # the id of that role in tests/fixtures/greenhouse_jobs.json
CAL = ("BEGIN:VCALENDAR\r\nMETHOD:REQUEST\r\nBEGIN:VEVENT\r\nDTSTART;TZID=America/Monterrey:20270104T140000\r\n"
       "DTEND;TZID=America/Monterrey:20270104T143000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")


def mail(frm, subject, body, day, *, extra="", calendar=""):
    parts = (f"--b\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n{body}\r\n"
             + (f"--b\r\nContent-Type: text/calendar; method=REQUEST\r\n\r\n{calendar}\r\n" if calendar else "") + "--b--\r\n")
    return (f"From: {frm}\r\nTo: person@example.test\r\nSubject: {subject}\r\nDate: {day} 2026 10:00:00 -0600\r\n{extra}"
            f"MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=\"b\"\r\n\r\n{parts}").encode()


JOBS, PERSON = "no-reply@exampleco.jobs", "maria.lopez@exampleco.com.mx"
# id -> (From address, raw): the eleven mails of one process, then what must stay out.
PROCESS = {
    "p01": (JOBS, mail(JOBS, "A colleague referred you to Example Co", f"Ana referred you for {TITLE} (job ID {JOB_ID}).", "Wed, 25 Nov")),
    "p02": (JOBS, mail(JOBS, "Following up on your application", f"We are reviewing your application, job ID {JOB_ID}.", "Wed, 25 Nov")),
    "p03": (JOBS, mail(JOBS, "Application received - Example Co",
                       f"Thank you for applying (job ID {JOB_ID}). If selected we will schedule an interview with you.", "Wed, 25 Nov")),
    "p04": (JOBS, mail(JOBS, "Your Example Co online assessment",
                       f"You advanced. Take the assessment for job ID {JOB_ID}; the deadline is December 22, 2026.", "Wed, 16 Dec")),
    "p05": (PERSON, mail(PERSON, f"Next steps - {TITLE}", "Hi, I am a recruiter at Example Co and I will guide your process.", "Thu, 17 Dec")),
    "p06": (JOBS, mail(JOBS, "Reminder: your online assessment", f"Your assessment for job ID {JOB_ID} is still open.", "Sat, 19 Dec")),
    "p07": (JOBS, mail(JOBS, "Thanks for completing your assessment", f"We received your assessment for job ID {JOB_ID}.", "Sun, 20 Dec")),
    "p08": (PERSON, mail(PERSON, "We would like to interview you", f"We would like to interview you for job ID {JOB_ID}.", "Mon, 21 Dec")),
    "p09": (JOBS, mail(JOBS, "We received your availability",
                       f"We have received your availability: December 29, 2026 at 8:00 AM, job ID {JOB_ID}.", "Mon, 21 Dec")),
    "p10": (PERSON, mail(PERSON, "Phone interview confirmed",
                         f"Your phone interview for {TITLE} is confirmed for Monday, January 4, 2027 at 2:00 PM CST.", "Tue, 22 Dec",
                         calendar=CAL)),
    "p11": (PERSON, mail(PERSON, "Preparing for MX Payments",
                         f"I am your recruiter. To prepare for the interview for the position of {TITLE}, read the guide.", "Thu, 24 Dec")),
}
NOISE = {
    "n01": ("auto-confirm@exampleco.com.mx", mail("auto-confirm@exampleco.com.mx", "Your order has shipped", "Order 112-998 is on its way.", "Tue, 15 Dec")),
    "n02": ("no-reply@aws.exampleco.com", mail("no-reply@aws.exampleco.com", "Your cloud bill is ready", "Your invoice for the position of storage is ready.", "Tue, 15 Dec")),
    "n03": ("news@exampleco.com", mail("news@exampleco.com", "Hiring news this week", "Our candidates and our recruiting team.", "Tue, 15 Dec",
                                       extra="List-Unsubscribe: <mailto:u@exampleco.com>\r\n")),
    "n04": ("payments@exampleco.com", mail("payments@exampleco.com", "Payments statement", "Your statement is attached.", "Tue, 15 Dec")),
}
EXPECTED = {i: {"kind": k} for i, k in {
    "p01": "reply", "p02": "reply", "p03": "reply", "p04": "reply", "p05": "reply", "p06": "reply", "p07": "reply",
    "p08": "invite", "p09": "reply", "p10": "invite", "p11": "invite"}.items()}


class MailboxGoogle(FakeGoogle):
    """The OAuth and Gmail endpoints with `messages` {id: (From, raw)} listed newest first, 100 to a page."""

    def __init__(self, messages, history=None):
        super().__init__(history_expired=history is None)
        self.messages = dict(messages)
        self.history = history or []

    def __call__(self, method, url, headers, body, timeout):
        u = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        path = u.path.replace("/gmail/v1/users/me", "")
        if path == "/messages" and not q.get("q", "").startswith("from:"):
            self.calls.append((method, path, q, {}, headers.get("Authorization", "")))
            ids, start = list(self.messages), int(q.get("pageToken") or 0)
            page = {"messages": [{"id": i} for i in ids[start:start + 100]]}
            if start + 100 < len(ids):
                page["nextPageToken"] = str(start + 100)
            return 200, json.dumps(page).encode()
        if path == "/history" and not self.history_expired:
            self.calls.append((method, path, q, {}, headers.get("Authorization", "")))
            return 200, json.dumps({"history": [{"messagesAdded": [{"message": {"id": i}} for i in self.history]}],
                                    "historyId": "2000"}).encode()
        if path.startswith("/messages/") and path.rsplit("/", 1)[-1] not in self.messages:
            return 404, b"{}"
        return super().__call__(method, url, headers, body, timeout)


def sqlite_rows(env, sql, params=()):
    con = sqlite3.connect(env.db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


@pytest.fixture
def process_env(env, monkeypatch, tmp_path):
    """Example Co's two roles, the first one applied to and further along than the one the process is for."""
    discover.run(env.targets, client=fake_client(), today=TODAY)
    keys = dict(sqlite_rows(env, "SELECT title, key FROM opportunities WHERE company='Example Co'"))
    advanced = keys["Senior Program Manager, Operations"]
    workflow.decide(advanced, "To Apply", TODAY)
    workflow.transition(advanced, "Applied", "To Apply", TODAY)
    from tooling import mail_replies as mr
    monkeypatch.setattr(mr, "EVENTS_PATH", str(tmp_path / "mail_events.json"))
    env.advanced_key, env.role_key, env.events = advanced, keys[TITLE], tmp_path / "mail_events.json"
    return env
