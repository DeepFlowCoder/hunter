import sqlite3

import pytest

from tooling import workflow as w
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401


def seed(pipeline, status="Applied", since="2026-11-01"):
    pipeline.module.op_append([{"URL": "https://fictional.example/job", "Company": "Fictional",
                                "Title": "Engineer", "Status": status, "Date": "2026-10-01"}])
    with sqlite3.connect(pipeline.db) as con:
        con.execute("UPDATE status_history SET snapshot_date=?", (since,))
    return "https://fictional.example/job"


def test_clock_uses_stage_history_and_business_days():
    row = {"key": "a", "status": "Applied", "date_added": "2000-01-01", "updated_at": "2026-12-01"}
    hist = [{"key": "a", "status": "Applied", "snapshot_date": "2026-11-20"}]
    c = w.clock(row, hist, "2026-12-04")
    assert c["due"] == "2026-12-04" and c["state"] == "waiting"
    assert w.clock(row, hist, "2026-12-05")["state"] == "stuck"
    assert w.clock({**row, "date_added": "bad"}, [], "2026-12-05")["due"] == ""


@pytest.mark.parametrize("status,closed", [("Applied", True), ("Phone Screen", True), ("Technical", True),
                                          ("Onsite", True), ("Offer", False), ("To Apply", False), ("Hold", False)])
def test_auto_close_boundary_and_idempotence(pipeline, status, closed):
    key = seed(pipeline, status)
    assert w.auto_close("2026-11-30") == 0
    assert w.auto_close("2026-12-01") == int(closed)
    assert w.auto_close("2026-12-01") == 0
    with sqlite3.connect(pipeline.db) as con:
        row = con.execute("SELECT status,date_added FROM opportunities WHERE key=?", (key,)).fetchone()
        assert row == ("Ghosted" if closed else status, "2026-10-01")


def test_stage_change_starts_fresh_clock_duplicate_and_stale_taps_do_not(pipeline):
    key = seed(pipeline)
    assert w.transition(key, "Phone Screen", "Applied", "2026-11-29")
    assert not w.transition(key, "Phone Screen", "Applied", "2026-12-01")
    with pytest.raises(ValueError, match="ya cambió"):
        w.transition(key, "Technical", "Applied", "2026-12-01")
    assert w.auto_close("2026-12-01") == 0
    assert w.history()[-1]["snapshot_date"] == "2026-11-29"


def test_cli_dates_are_stage_dates_and_discovery_date_survives(pipeline):
    key = seed(pipeline)
    pipeline.module.op_set_status(key, "Phone Screen", date="2026-11-29")
    assert w.history()[-1]["snapshot_date"] == "2026-11-29"
    assert w.auto_close("2026-12-01") == 0


def test_more_than_three_decisions_same_day_preserve_history_and_reject_repeats(pipeline):
    pipeline.module.op_append([{"URL": f"https://fictional.example/{n}", "Company": "Fictional",
                                "Title": f"Role {n}"} for n in range(6)])
    for n in range(5):
        w.decide(f"https://fictional.example/{n}", "Skipped", "2026-12-01", "nivel")
    w.decide("https://fictional.example/5", "To Apply", "2026-12-01")
    with pytest.raises(ValueError, match="ya tiene una decisión"):
        w.decide("https://fictional.example/5", "To Apply", "2026-12-01")
    with sqlite3.connect(pipeline.db) as con:
        assert con.execute("SELECT COUNT(*) FROM app_decisions WHERE reason='nivel'").fetchone()[0] == 5
        assert con.execute("SELECT COUNT(*) FROM app_decisions WHERE day='2026-12-01'").fetchone()[0] == 6
        assert con.execute("SELECT COUNT(*) FROM status_history WHERE run_id IN "
                           "(SELECT run_id FROM runs WHERE op='app-decision')").fetchone()[0] == 6


def test_snooze_returns_after_seven_days_and_second_snooze_archives(pipeline):
    key = seed(pipeline, "")
    w.decide(key, "Hold", "2026-12-01")
    w.return_holds("2026-12-07")
    assert w.history()[-1]["status"] == "Hold"
    w.return_holds("2026-12-08")
    assert w.history()[-1]["status"] == ""
    w.decide(key, "Hold", "2026-12-08")
    w.return_holds("2026-12-15")
    assert w.history()[-1]["status"] == "Skipped"


def test_a_dated_snooze_returns_on_the_day_the_person_chose(pipeline):
    """Intent (approved plan «Hunter como usuario», part tarjetas-de-decision): «Después pide fecha»."""
    key = seed(pipeline, "")
    w.decide(key, "Hold", "2026-12-01", return_on="2026-12-11")
    assert w.hold_return({"key": key, "hold_since": "2026-12-01"}, w.history()).isoformat() == "2026-12-11"
    w.return_holds("2026-12-10")  # past the usual seven days, before the chosen one
    assert w.history()[-1]["status"] == "Hold"
    w.return_holds("2026-12-11")
    assert w.history()[-1]["status"] == ""
    w.decide(key, "Hold", "2026-12-11")  # a second pause without a date goes back to seven days
    assert w.hold_return({"key": key, "hold_since": "2026-12-11"}, w.history()).isoformat() == "2026-12-18"


@pytest.mark.parametrize("day", ["2026-12-01", "2026-11-30", "2026-12-29", "pronto"])
def test_a_snooze_date_outside_tomorrow_to_twenty_seven_days_is_refused(pipeline, day):
    key = seed(pipeline, "")
    with pytest.raises(ValueError, match="entre mañana y 27 días"):
        w.decide(key, "Hold", "2026-12-01", return_on=day)
    assert w.history()[-1]["status"] == ""
    w.decide(key, "Hold", "2026-12-01", return_on="2026-12-28")  # the last day the pause allows


@pytest.mark.parametrize("status", ["To Apply", "Skipped"])
def test_a_return_date_is_refused_outside_a_snooze(pipeline, status):
    key = seed(pipeline, "")
    with pytest.raises(ValueError, match="entre mañana y 27 días"):
        w.decide(key, status, "2026-12-01", return_on="2026-12-05")


def test_referral_reason_only_for_to_apply_single_line_and_never_in_notes(pipeline):
    key = seed(pipeline, "")
    w.decide(key, "To Apply", "2026-12-01", referral_reason="Me refirió\nalguien   de adentro")
    with sqlite3.connect(pipeline.db) as con:
        assert con.execute("SELECT reason FROM app_decisions").fetchone() == \
            ("Me refirió alguien de adentro",)
        (notes,) = con.execute("SELECT notes_raw FROM opportunities").fetchone()
    assert "Me refirió" not in (notes or "")  # never fakes a warm-path bonus


@pytest.mark.parametrize("status", ["Hold", "Skipped"])
def test_referral_reason_is_rejected_outside_to_apply(pipeline, status):
    key = seed(pipeline, "")
    with pytest.raises(ValueError, match="inválida"):
        w.decide(key, status, "2026-12-01", referral_reason="x")


def test_scheduled_interview_is_neither_stuck_nor_auto_closed(prepared):
    """UX review 2 reproduction: a final booked for Dec 20 closed itself as Ghosted on Dec 16."""
    from tooling import prep, pipeline_db as db
    env, row, _ = prepared
    db.op_set_status(row["key"], "Onsite", date="2026-11-15")
    row = {**row, "status": "Onsite"}
    assert w.clock(row, w.history(), "2026-12-16")["state"] == "stuck"
    prep.set_agenda(row, "Onsite", "2026-12-20", "11:00", "America/Mexico_City")
    c = w.clock(row, w.history(), "2026-12-16")
    assert c["state"] != "stuck" and c["interview"] == "2026-12-20" and c["due"] >= "2026-12-20"
    assert w.auto_close("2026-12-16") == 0
    assert w.history()[-1]["status"] == "Onsite"
    # Recent: the stage's own five days restart on the interview date, then it needs a nudge.
    assert w.clock(row, w.history(), "2026-12-25")["state"] != "stuck"
    assert w.clock(row, w.history(), "2026-12-26")["state"] == "stuck"
    # Silence counts 30 days from the interview, not from entering the stage.
    assert w.auto_close("2027-01-18") == 0
    assert w.auto_close("2027-01-19") == 1


def test_booking_from_before_the_current_stage_event_is_ignored(prepared):
    from tooling import prep, pipeline_db as db
    env, row, _ = prepared
    db.op_set_status(row["key"], "Phone Screen", date="2026-11-20")
    row = {**row, "status": "Phone Screen"}
    prep.set_agenda(row, "Phone Screen", "2026-11-18", "10:00", "America/Mexico_City")
    prep.set_agenda(row, "Onsite", "2026-12-20", "11:00", "America/Mexico_City")
    c = w.clock(row, w.history(), "2026-11-30")
    assert c["interview"] == "" and c["state"] == "stuck"


@pytest.mark.parametrize("status,moves", [("Phone Screen", True), ("Technical", True), ("Applied", True), ("To Apply", True),
                                          ("Offer", False), ("Rejected", True), ("Withdrawn", True), ("Ghosted", True)])
def test_keeping_an_offer_moves_any_role_to_oferta_closed_ones_included(pipeline, status, moves):
    key = seed(pipeline, status)
    assert w.offer_received(key, "2026-12-01") is moves
    with sqlite3.connect(pipeline.db) as con:
        assert con.execute("SELECT status FROM opportunities WHERE key=?", (key,)).fetchone() == (("Offer",) if moves or status == "Offer" else (status,))
    assert w.offer_received(key, "2026-12-01") is False
