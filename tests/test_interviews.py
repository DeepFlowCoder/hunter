import sqlite3

import pytest

from tooling import interviews, workflow
from tests.support_workflow import seed


def save(key, **kwargs):
    args = dict(key=key, stage="Phone Screen", since="2026-11-01", mood="Bien", question="Caso práctico",
                weakness="SQL en vivo", next_step="next", days="7", today="2026-11-03")
    return interviews.save(**{**args, **kwargs})


def test_debrief_updates_stage_clock_and_preserves_previous_lesson(pipeline):
    key = seed(pipeline, "Phone Screen")
    assert save(key)
    assert not save(key)
    with sqlite3.connect(pipeline.db) as con:
        con.row_factory = sqlite3.Row
        row = dict(con.execute("SELECT * FROM opportunities").fetchone())
    assert row["status"] == "Technical"
    assert row["date_added"] == "2026-10-01"
    c = workflow.clock(row, workflow.history(), "2026-11-09")
    assert c["due"] == "2026-11-10" and c["state"] == "waiting"
    assert workflow.clock(row, workflow.history(), "2026-11-11")["state"] == "stuck"
    saved = interviews.records(key)
    assert len(saved) == 1 and saved[0]["stage"] == "Phone Screen"
    assert "Practica SQL" in interviews.LESSONS[saved[0]["weakness"]]


@pytest.mark.parametrize("step,status", [("wait", "Phone Screen"), ("rejected", "Rejected"), ("close", "Withdrawn")])
def test_debrief_records_real_outcome_in_one_transaction(pipeline, step, status):
    key = seed(pipeline, "Phone Screen")
    save(key, next_step=step)
    assert workflow.history()[-1]["status"] == status
    assert bool(interviews.records(key)[0]["due_on"]) == (step == "wait")


@pytest.mark.parametrize("bad", [{"mood": "wrong"}, {"question": ""}, {"weakness": ""},
                                 {"next_step": "Offer"}, {"days": "-1"}, {"since": "wrong"}])
def test_invalid_or_stale_debrief_does_not_change_anything(pipeline, bad):
    key = seed(pipeline, "Phone Screen")
    before = workflow.history()
    with pytest.raises(ValueError):
        save(key, **bad)
    assert workflow.history() == before and interviews.records(key) == []


def test_non_interview_stage_cannot_get_a_debrief(pipeline):
    key = seed(pipeline, "Applied")
    with pytest.raises(ValueError):
        save(key)
