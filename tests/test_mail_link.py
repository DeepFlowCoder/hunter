"""Which role a mail is about: its job id, then its title, then the company's one role in process; else none.

Source: the task's words (link by job id, then title, then the single role with process mail; otherwise leave the
event unlinked, never guess; recognise recruiting senders by domain; classify from the subject first; read an
interview date only from a calendar part or a sentence that sets it)."""
import pytest

from tooling import mail_domains as md
from tooling import mail_replies as mr
from tests.support_mail_process import EXPECTED, JOB_ID, NOISE, PROCESS, mail, sqlite_rows


def _judge(frm_raw, **kw):
    frm, raw = frm_raw
    return mr.judge("x", frm, lambda: raw, companies=mr.pipeline_companies(), today="2026-12-25", **kw)


def test_the_eleven_mails_of_one_process_land_on_its_role_with_the_phone_interview_date(process_env):
    kept = {i: _judge(m) for i, m in PROCESS.items()}
    assert {i: e["key"] for i, e in kept.items()} == {i: process_env.role_key for i in PROCESS}
    assert {i: e["kind"] for i, e in kept.items()} == {i: v["kind"] for i, v in EXPECTED.items()}
    phone = kept["p10"]
    assert (phone["date"], phone["time"], phone["on"]) == ("2027-01-04", "14:00 America/Monterrey", "interview")
    assert {i for i, e in kept.items() if e.get("on") == "interview"} == {"p10"}  # no other mail names an interview day
    assert (kept["p04"]["date"], kept["p04"]["on"]) == ("2026-12-22", "deadline")


def test_noise_of_the_same_company_stays_out(process_env):
    assert [i for i, m in NOISE.items() if _judge(m)] == []


def test_the_applied_role_is_not_taken_for_the_one_the_mail_names(process_env):
    # the company's most advanced role is the applied one; the mail names another
    assert _judge(PROCESS["p01"])["key"] != process_env.advanced_key


def test_the_only_role_applied_to_is_not_taken_for_a_mail_that_names_none(process_env):
    # applying to a role is no evidence that this mail is about it
    anonymous = ("no-reply@exampleco.jobs", mail("no-reply@exampleco.jobs", "Update on your application",
                                                  "Thank you for your application.", "Mon, 21 Dec"))
    assert _judge(anonymous)["key"] == ""


def test_an_invite_naming_no_role_is_stored_unlinked_and_moves_no_stage(process_env):
    frm, raw = ("no-reply@exampleco.jobs", mail("no-reply@exampleco.jobs", "Invitation to interview",
                                                "We would like to invite you to a phone interview.", "Mon, 21 Dec"))
    stage = lambda: sqlite_rows(process_env, "SELECT key, status FROM opportunities WHERE company='Example Co'")
    before = stage()
    stored = mr.process("x1", frm, lambda: raw, companies=mr.pipeline_companies(),
                        events_path=str(process_env.events), today="2026-12-25")
    assert stored["kind"] == "invite" and stored["key"] == ""
    assert [(e["id"], e["key"]) for e in mr.load_events(str(process_env.events))] == [("x1", "")]
    assert stage() == before


def test_the_company_s_one_role_with_process_mail_takes_a_mail_naming_nothing(process_env):
    from tooling import workflow
    workflow.apply_mail(process_env.advanced_key, "rejection", "2026-11-26")
    anonymous = ("no-reply@exampleco.jobs", mail("no-reply@exampleco.jobs", "Update on your application",
                                                  "Thank you for your application.", "Mon, 21 Dec"))
    named = _judge(PROCESS["p02"])
    assert _judge(anonymous, prior=[named])["key"] == process_env.role_key


def test_a_title_the_mail_names_decides_between_the_companys_roles(process_env):
    applied = ("maria.lopez@exampleco.com.mx", mail("maria.lopez@exampleco.com.mx", "Your application",
                                                   "About the Senior Program Manager, Operations role at Example Co.", "Mon, 21 Dec"))
    assert _judge(applied)["key"] == process_env.advanced_key
    assert _judge(PROCESS["p05"])["key"] == process_env.role_key


@pytest.mark.parametrize("domain,name,suffix", [
    ("exampleco.com.mx", "exampleco", "com.mx"), ("mail.exampleco.com", "exampleco", "com"),
    ("exampleco.co.uk", "exampleco", "co.uk"), ("exampleco.jobs", "exampleco", "jobs")])
def test_the_registrable_name_ignores_subdomains_and_country_suffixes(domain, name, suffix):
    assert md.registrable(domain) == (name, suffix)


def test_a_com_mx_domain_is_its_company_and_a_lookalike_is_not():
    companies = {"exampleco": "Example Co"}
    assert mr.sender_company("maria.lopez@exampleco.com.mx", companies) == "Example Co"
    assert mr.sender_company("x@exampleco.com.evil.net", companies) == ""


def test_careers_domains_and_ats_hosts_are_recruiting_senders_and_stores_are_not():
    assert md.is_careers("exampleco.jobs") and md.is_careers("careers.exampleco.com")
    assert md.is_careers("exampleco.wd5.myworkdayjobs.com") and not md.is_careers("exampleco.com")
    assert md.is_retail("aws.exampleco.com") and md.is_retail("payments.exampleco.com.mx")
    assert not md.is_retail("exampleco.com.mx")


def test_a_confirmation_of_an_application_is_a_reply_and_an_availability_note_has_no_date(process_env):
    assert _judge(PROCESS["p03"])["kind"] == "reply"
    note = _judge(PROCESS["p09"])
    assert note["kind"] == "reply" and "date" not in note


@pytest.mark.parametrize("text,expected", [
    ("Your interview is confirmed for Monday, January 4, 2027 at 2:00 PM CST.",
     {"date": "2027-01-04", "time": "14:00 CST", "on": "interview"}),
    ("To schedule the interview, send your availability: January 5, 2027 at 9:00 AM or January 6.", None),
    ("We received your application for the interview round on December 20.", None),
])
def test_an_interview_date_is_read_only_from_a_sentence_that_sets_it(text, expected):
    assert mr.read_date(mr._fold(text), "invite", "2026-12-22") == expected


VEVENT = "BEGIN:VEVENT\r\nDTSTART{}\r\nEND:VEVENT\r\n"
VTIMEZONE = ("BEGIN:VTIMEZONE\r\nTZID:Central Standard Time (Mexico)\r\nBEGIN:STANDARD\r\nDTSTART:16010101T000000\r\n"
             "END:STANDARD\r\nEND:VTIMEZONE\r\n")


def test_a_cancelled_calendar_invitation_gives_no_date():
    assert mr._calendar_start("METHOD:CANCEL\r\n" + VEVENT.format(":20270104T140000Z")) is None
    assert mr._calendar_start(VEVENT.format(":20270104T200000Z")) == {"date": "2027-01-04", "time": "20:00 UTC"}


def test_the_start_is_the_events_not_the_one_of_the_timezone_block_before_it():
    cal = "BEGIN:VCALENDAR\r\n" + VTIMEZONE + VEVENT.format(";TZID=America/Monterrey:20270104T140000") + "END:VCALENDAR\r\n"
    assert mr._calendar_start(cal) == {"date": "2027-01-04", "time": "14:00 America/Monterrey"}


def test_only_an_invite_carries_an_interview_date_and_only_its_subject_confirms_an_application():
    text = mr._fold("Your interview is confirmed for Monday, January 4, 2027 at 2:00 PM CST.")
    assert mr.read_date(text, "reply", "2026-12-22") is None
    thanks = mr._fold("Thank you for applying. We would like to schedule an interview next week.")
    assert mr.classify(thanks, mr._fold("Next step")) == "invite"


def test_a_mail_with_only_an_html_part_is_read_as_its_text():
    raw = (b"From: a@exampleco.com\r\nSubject: Interview\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
           b"<style>p{}</style><p>Your <b>interview</b> is on <i>January 4</i></p>")
    assert "your interview is on january 4" in mr._text(raw).replace("  ", " ")


def test_the_job_id_of_a_role_is_the_ats_s_own_id(process_env):
    assert {r["key"] for r in mr._roles("Example Co") if JOB_ID in r["ids"]} == {process_env.role_key}
