import re
import sqlite3

import pytest

from tooling import outreach, workflow
from tests.support_workflow import seed


def row(pipeline):
    with sqlite3.connect(pipeline.db) as con:
        con.row_factory = sqlite3.Row
        return dict(con.execute("SELECT * FROM opportunities").fetchone())


def test_receipts_are_manual_idempotent_and_do_not_touch_notes(pipeline):
    key = seed(pipeline)
    r = row(pipeline)
    before = r["notes_raw"]
    assert "¿Me podrías referir" in outreach.draft(r, "referral")
    assert outreach.records() == []
    assert outreach.confirm(key, "referral", "", "", today="2026-11-02")
    assert not outreach.confirm(key, "referral", "", "", today="2026-11-04")
    assert outreach.records()[0]["sent_on"] == "2026-11-02"
    assert outreach.records()[0]["confirmed_on"] is None
    assert not outreach.allowed(r, "referral_followup", workflow.history(), "2026-11-06")
    assert outreach.allowed(r, "referral_followup", workflow.history(), "2026-11-07")
    outreach.confirm(key, "referral", "", "", "confirmed", "2026-11-07")
    assert outreach.records()[0]["confirmed_on"] == "2026-11-07"
    assert not outreach.allowed(r, "referral_followup", workflow.history(), "2026-11-08")
    assert row(pipeline)["notes_raw"] == before


def test_response_requires_request_and_followup_checks_stage(pipeline):
    key = seed(pipeline)
    with pytest.raises(ValueError, match="Primero confirma"):
        outreach.confirm(key, "referral", "", "", "confirmed")
    outreach.confirm(key, "followup", "Applied", "2026-11-01", today="2026-11-15")
    assert outreach.due(row(pipeline), "followup", workflow.history()) == "2026-11-20"
    workflow.transition(key, "Phone Screen", "Applied", "2026-11-16")
    with pytest.raises(ValueError, match="ya cambió"):
        outreach.confirm(key, "followup", "Applied", "2026-11-01", today="2026-11-17")
    assert outreach.receipt(row(pipeline), "followup", workflow.history()) is None
    with pytest.raises(ValueError):
        outreach.confirm(key, "send-mail", "", "")


def test_declined_and_closed_requests_are_not_confirmed(pipeline):
    key = seed(pipeline)
    outreach.confirm(key, "referral", "", "", today="2026-11-02")
    outreach.confirm(key, "referral", "", "", "declined", "2026-11-03")
    assert outreach.records()[0]["confirmed_on"] is None
    with pytest.raises(ValueError, match="ya estaba"):
        outreach.confirm(key, "referral", "", "", "confirmed", "2026-11-04")
    workflow.transition(key, "Withdrawn", "Applied", "2026-11-05")
    with pytest.raises(ValueError, match="ya cambió"):
        outreach.confirm(key, "followup", "Withdrawn", "2026-11-05")


def test_fingerprint_is_stored_and_state_reads_latest(pipeline):
    key = seed(pipeline)
    assert outreach.confirm(key, "referral", "", "", today="2026-11-02", fp="fp-abc123")
    rec = outreach.records()[0]
    assert rec["contact_fp"] == "fp-abc123"
    assert outreach.referral_state(outreach.records(), key) == "sent"
    outreach.confirm(key, "referral", "", "", "confirmed", "2026-11-03")
    assert outreach.referral_state(outreach.records(), key) == "confirmed"
    assert outreach.referral_state(outreach.records(), "otra") == ""


def test_fingerprint_column_is_migrated_into_older_dbs(pipeline, tmp_path):
    from tooling import pipeline_db
    old = tmp_path / "old.sqlite"
    with sqlite3.connect(old) as con:
        con.execute("CREATE TABLE outreach(key TEXT, kind TEXT, stage TEXT, since TEXT,"
                    " state TEXT, sent_on TEXT, confirmed_on TEXT,"
                    " PRIMARY KEY(key,kind,stage,since))")
    with sqlite3.connect(old) as con:
        pipeline_db.ensure_schema(con)
        cols = [c[1] for c in con.execute("PRAGMA table_info(outreach)")]
    assert "contact_fp" in cols


def test_templates_never_assume_the_senders_gender():
    r = {"title": "Analista de Operaciones", "company": "Ejemplo", "contacts": [{"name": "Alex"}]}
    texts = {kind: outreach.draft(r, kind) for kind in outreach.KINDS}
    for kind, text in texts.items():
        found = re.findall(r"\b(?:interesad|agradecid|encantad|dispuest|emocionad|atent|segur|list)[oa]s?\b", text, re.I)
        assert not found, (kind, found)
    assert "El puesto me sigue interesando y me gustaría saber si hay novedades" in texts["followup"]
    assert "El puesto me sigue interesando y quedo pendiente" in texts["reply"]
