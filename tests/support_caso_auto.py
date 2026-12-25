"""Helpers and fixtures of test_caso_auto.py that other test files share; imported from here, never from the test file."""
import sqlite3
import pytest
from tests import eval_caso as ev
from tooling import (app_core, pipeline_db, triage)


SECRET = "synthetic-test-credential"


DAY = ev.TODAY


@pytest.fixture
def caso_world(monkeypatch):
    keys = ev.build_world()
    monkeypatch.setattr(triage, "load_profiles", lambda path=None: [])
    return keys


@pytest.fixture
def scores(monkeypatch):
    """The verdict and score of each role, by key; a role not named is an APPLY at 95. The result carries what the
    harness reads of a scored role (profile, lane, variant), as the recording was made with."""
    table = {}

    def fake(row, profiles, caller=None, **memo):
        verdict, score = table.get(row["key"], ("APPLY", 95))
        return "", {**ev.world()["result"], "recommendation": verdict, "final_score": score, "deltas": []}
    monkeypatch.setattr(app_core, "score_row", fake)
    return table


def set_status(key, status):
    con = sqlite3.connect(pipeline_db.DB)
    try:
        con.execute("UPDATE opportunities SET status=? WHERE key=?", (status, key))
        con.commit()
    finally:
        con.close()


def undecided(keys, *ids):
    for rid in ids:
        set_status(keys[rid], None)
