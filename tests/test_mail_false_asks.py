"""Intent (the person's report that the home asked «¿Es tu proceso?» about the wrong Amazon role, about a
promotion and a newsletter, and showed no interview date): the home asks only about the role the interview mail names,
with the date it names. Six rules cause the false asks: a mail judged by older rules asks at once, «puesto» matches
inside «impuestos», an automated sender is told only by the start of its name, a careers mailbox's job suggestion
counts as a process, «you will not move forward» inside a warning reads as a rejection, and the interview's day on the
line after «talk to you on:» is not read.

The mails are made up in the shape of the real ones; the replay is `mail_replay.replay`, the tool that reads the
mailbox as the reader would."""
import pytest

from tooling import decision_cards, mail_process, mail_replay, mail_replies
from tooling import gmail_alerts as gm
from tests.support_gmail_alerts import _connected
from tests.support_mail_process import JOB_ID, TITLE, MailboxGoogle, mail

RECRUITER = "maria.lopez@exampleco.com.mx"
COMPANIES = {"exampleco": "Example Co", "ridecab": "Ridecab", "searchco": "Searchco", "marketco": "Marketco"}

ASSESSMENT = mail("no-reply@exampleco.jobs", "Your online assessment invitation",
                  f"Take the assessment for job ID {JOB_ID}. If you do not complete it by December 22, you will not "
                  "move forward in the process.", "Wed, 16 Dec")
PHONE = mail(RECRUITER, "Phone interview confirmed",
             f"Hi, I am your recruiter. Your phone interview for {TITLE} (job ID {JOB_ID}) is set.\r\n\r\n"
             "We look forward to talking to you on:\r\nJanuary 4, 2027 at 2:00PM\r\n\r\nSee you then.", "Tue, 22 Dec")
PROMOTION = mail("uber@ridecab.com", "Viaja más barato esta semana", "Precios sin impuestos incluidos, solo hoy.", "Mon, 21 Dec")
STUDIO = mail("googleaistudio-noreply@searchco.com", "What is new in Studio",
              "Your application is live and developers applied our new models.", "Mon, 21 Dec")
JOB_ALERT = mail("careers@marketco.com", "Jobs picked for you", "This job is a match for your application profile: Data Scientist.", "Tue, 22 Dec")

MAILBOX = {"a1": ("no-reply@exampleco.jobs", ASSESSMENT), "a2": (RECRUITER, PHONE), "u1": ("uber@ridecab.com", PROMOTION),
           "g1": ("googleaistudio-noreply@searchco.com", STUDIO), "m1": ("careers@marketco.com", JOB_ALERT)}


def _replayed(process_env, tmp_path):
    google = MailboxGoogle(MAILBOX)
    state = str(tmp_path / "gmail.json")
    http = gm.Http(google)
    return mail_replay.replay(http, gm.access_token(_connected(google, state), http), companies=COMPANIES)


def test_the_replayed_mailbox_keeps_the_assessment_as_a_reply_and_reads_the_interview_on_its_own_line(process_env, tmp_path):
    kept = {e["id"]: e for e in _replayed(process_env, tmp_path)}
    assert sorted(kept) == ["a1", "a2"]  # the promotion, the studio newsletter and the job suggestion are noise
    assert kept["a1"]["kind"] == "reply"
    assert (kept["a2"]["kind"], kept["a2"]["date"], kept["a2"]["time"]) == ("invite", "2027-01-04", "14:00")


def test_the_home_asks_only_about_the_role_the_interview_names_with_its_date(process_env, tmp_path):
    events = _replayed(process_env, tmp_path)
    rows = [{"key": process_env.role_key, "company": "Example Co", "title": TITLE, "status": "", "score": 50},
            {"key": process_env.advanced_key, "company": "Example Co", "title": "Senior Program Manager, Operations",
             "status": "To Apply", "score": 80}]
    sit = {"today": "2026-12-25", "interviews": [], "stuck": []}
    asked = [c for c in decision_cards.build(sit, rows, [], events) if c["kind"] in ("process", "assign")]
    (card,) = asked
    assert (card["id"], card["interview"]["date"], card["interview"]["time"]) == (
        "process:" + process_env.role_key, "2027-01-04", "14:00")


def test_mail_stored_by_older_rules_asks_nothing_until_it_is_judged_again():
    event = {"id": "o1", "company": "Example Co", "kind": "reply", "at": "2026-12-22", "key": "r"}
    rows = [{"key": "r", "company": "Example Co", "title": TITLE, "status": "To Apply", "score": 50}]
    assert mail_process.asks([event], rows, "2026-12-25") == []
    assert mail_process.asks([{**event, "rules": mail_replies.RULES_VERSION - 1}], rows, "2026-12-25") == []
    assert len(mail_process.asks([{**event, "rules": mail_replies.RULES_VERSION}], rows, "2026-12-25")) == 1


@pytest.mark.parametrize("text,words", [
    ("precios sin impuestos incluidos", set()),
    ("el puesto de analista", {"puesto"}),
    ("your applications and the open positions", {"application", "positions"}),
])
def test_recruiting_words_are_whole_words(text, words):
    assert mail_replies.recruiting_words(text) == words


def test_a_warning_inside_an_invitation_is_no_rejection_but_a_decision_with_a_condition_after_it_is():
    warning = "take the assessment. if you do not complete it by friday, you will not move forward."
    assert mail_replies.classify(warning, "your assessment invitation") == "reply"
    decision = "unfortunately we will not move forward with your application. if you want feedback, write to us."
    assert mail_replies.classify(decision) == "rejection"


def test_a_date_on_the_line_after_a_colon_is_the_interviews_but_an_unrelated_line_is_not():
    text = "your phone interview is set. we look forward to talking to you on:\njanuary 4, 2027 at 2:00pm"
    assert mail_replies.read_date(text, "invite", "2026-12-22") == {"date": "2027-01-04", "time": "14:00", "on": "interview"}
    assert mail_replies.read_date("your phone interview is set.\njanuary 4, 2027 at 2:00pm", "invite", "2026-12-22") is None
