import sqlite3

import openpyxl

from tooling import pipeline_db


def _row(url, *, company="Acme", title="PM", status="", rec="CONSIDER",
         score=30, lane="", notes="", date=""):
    """A row dict in the 13-column shape pipeline_db.op_append expects."""
    return {
        "Score": score, "Rec": rec, "Title": title, "Company": company,
        "Location": "", "Type": "", "URL": url, "Strengths": "", "Gaps": "",
        "Status": status, "Notes": notes, "Date": date, "Lane": lane,
    }


def _count(pipeline, sql="SELECT COUNT(*) FROM opportunities"):
    con = sqlite3.connect(pipeline.db)
    try:
        return con.execute(sql).fetchone()[0]
    finally:
        con.close()


def _one(pipeline, cols, where, params=()):
    con = sqlite3.connect(pipeline.db)
    try:
        return con.execute(f"SELECT {cols} FROM opportunities WHERE {where}", params).fetchone()
    finally:
        con.close()


# ---- append ----

def test_append_adds_one_opportunity(pipeline):
    pipeline.module.op_append([_row("https://a.example/job")])

    assert _count(pipeline) == 1
    assert _one(pipeline, "url,status", "url=?", ("https://a.example/job",)) == (
        "https://a.example/job", "")


# ---- dedupe by URL ----

def test_append_dedupes_by_url(pipeline):
    row = _row("https://a.example/job")

    pipeline.module.op_append([row, row])

    assert _count(pipeline) == 1


def test_append_rows_without_url_are_not_deduped(pipeline):
    pipeline.module.op_append([
        _row("", company="Acme", title="PM"),
        _row("", company="Beta", title="Eng"),
    ])

    assert _count(pipeline) == 2
    con = sqlite3.connect(pipeline.db)
    try:
        keys = [k for (k,) in con.execute("SELECT key FROM opportunities ORDER BY key").fetchall()]
    finally:
        con.close()
    assert len(set(keys)) == 2
    assert all(k.startswith("nourl::") for k in keys)


# ---- set-status ----

def test_set_status_updates_status_and_logs_history(pipeline):
    pipeline.module.op_append([_row("https://a.example/job")])
    pipeline.module.op_set_status("https://a.example/job", "Applied", note="emailed recruiter")

    assert _one(pipeline, "status,outcome,notes_raw", "url=?", ("https://a.example/job",)) == (
        "Applied", "active", "emailed recruiter")
    con = sqlite3.connect(pipeline.db)
    try:
        hist = con.execute(
            "SELECT status FROM status_history WHERE key=? ORDER BY id", ("https://a.example/job",)
        ).fetchall()
    finally:
        con.close()
    assert [h[0] for h in hist] == ["", "Applied"]


def test_set_status_hold_sets_hold_since(pipeline):
    pipeline.module.op_append([_row("https://a.example/job")])
    pipeline.module.op_set_status("https://a.example/job", "Hold", date="2020-01-01")

    assert _one(pipeline, "status,hold_since", "url=?", ("https://a.example/job",)) == (
        "Hold", "2020-01-01")


def test_set_status_leaving_hold_clears_hold_since(pipeline):
    pipeline.module.op_append([_row("https://a.example/job")])
    pipeline.module.op_set_status("https://a.example/job", "Hold")

    pipeline.module.op_set_status("https://a.example/job", "Applied")

    assert _one(pipeline, "status,hold_since", "url=?", ("https://a.example/job",)) == (
        "Applied", None)


# ---- hold-expire ----

def test_hold_expire_skips_hold_older_than_days(pipeline):
    pipeline.module.op_append([_row("https://a.example/job")])
    pipeline.module.op_set_status("https://a.example/job", "Hold", date="2020-01-01")

    expired = pipeline.module.op_hold_expire(days=28)

    assert expired == 1
    assert _one(pipeline, "status,outcome", "url=?", ("https://a.example/job",)) == (
        "Skipped", "dead")


def test_hold_expire_keeps_recent_hold(pipeline):
    pipeline.module.op_append([_row("https://a.example/job")])
    pipeline.module.op_set_status("https://a.example/job", "Hold", date="2099-01-01")

    expired = pipeline.module.op_hold_expire(days=28)

    assert expired == 0
    assert _one(pipeline, "status", "url=?", ("https://a.example/job",)) == ("Hold",)


def test_hold_expire_uses_history_date_when_hold_since_missing(pipeline):
    pipeline.module.op_append([_row("https://a.example/job")])
    pipeline.module.op_set_status("https://a.example/job", "Hold")
    con = sqlite3.connect(pipeline.db)
    try:
        con.execute("UPDATE opportunities SET hold_since=NULL WHERE url=?", ("https://a.example/job",))
        con.execute("UPDATE status_history SET snapshot_date='2020-01-01' WHERE key=?", ("https://a.example/job",))
        con.commit()
    finally:
        con.close()

    expired = pipeline.module.op_hold_expire(days=28)

    assert expired == 1
    assert _one(pipeline, "status,hold_since", "url=?", ("https://a.example/job",)) == (
        "Skipped", None)


# ---- dispose ----

def test_dispose_skips_below_floor(pipeline):
    pipeline.module.op_append([_row("https://a.example/job", score=30)])

    skipped = pipeline.module.op_dispose(floor=50)

    assert skipped == 1
    row = _one(pipeline, "status,outcome,notes_raw", "url=?", ("https://a.example/job",))
    assert row[:2] == ("Skipped", "dead")
    assert row[2].startswith("auto-skip: below-floor 50")


def test_dispose_ignores_score_at_or_above_floor(pipeline):
    pipeline.module.op_append([
        _row("https://at-floor.example/job", score=50),
        _row("https://above-floor.example/job", score=70),
    ])

    skipped = pipeline.module.op_dispose(floor=50)

    assert skipped == 0
    assert _one(pipeline, "status", "url=?", ("https://at-floor.example/job",)) == ("",)
    assert _one(pipeline, "status", "url=?", ("https://above-floor.example/job",)) == ("",)


def test_dispose_ignores_rows_with_existing_status(pipeline):
    pipeline.module.op_append([_row("https://a.example/job", score=30, status="Applied")])

    skipped = pipeline.module.op_dispose(floor=50)

    assert skipped == 0
    assert _one(pipeline, "status", "url=?", ("https://a.example/job",)) == ("Applied",)


def test_dispose_handles_apply_overridden_rec(pipeline):
    pipeline.module.op_append([_row("https://a.example/job", score=30, rec="APPLY (overridden)")])

    skipped = pipeline.module.op_dispose(floor=50)

    assert skipped == 1
    assert _one(pipeline, "status,outcome", "url=?", ("https://a.example/job",)) == (
        "Skipped", "dead")


# ---- batch ----

def test_batch_surfaces_top_n_by_score_then_only_unsurfaced_rows(pipeline):
    for score, url in [(10, "https://low"), (50, "https://mid"), (90, "https://top")]:
        pipeline.module.op_append([_row(url, score=score)])

    first = pipeline.module.op_batch(n=2)
    con = sqlite3.connect(pipeline.db)
    try:
        surfaced = {url: date for url, date in con.execute(
            "SELECT url, surfaced_at FROM opportunities").fetchall()}
    finally:
        con.close()
    assert first == 2
    assert surfaced["https://top"] is not None
    assert surfaced["https://mid"] is not None
    assert surfaced["https://low"] is None

    second = pipeline.module.op_batch(n=2)
    con = sqlite3.connect(pipeline.db)
    try:
        surfaced = {url: date for url, date in con.execute(
            "SELECT url, surfaced_at FROM opportunities").fetchall()}
    finally:
        con.close()
    assert second == 1
    assert surfaced["https://low"] is not None


# ---- score bucketing ----

def test_aggregate_score_buckets(pipeline):
    recs = [
        {"score": 55, "lane": "A", "location": "Remote", "rec": "CONSIDER",
         "status": "", "outcome": "undispositioned"},
        {"score": 60, "lane": "A", "location": "Remote", "rec": "CONSIDER",
         "status": "", "outcome": "undispositioned"},
        {"score": 75, "lane": "B", "location": "Mexico", "rec": "APPLY",
         "status": "", "outcome": "undispositioned"},
        {"score": 85, "lane": "B", "location": "Spain", "rec": "APPLY",
         "status": "", "outcome": "undispositioned"},
    ]

    buckets = pipeline.module.aggregate(recs)["score_buckets"]

    assert buckets == {"<60": 1, "60-74": 1, "75-84": 1, "85+": 1}


# ---- export ----

def test_export_writes_xlsx_and_js(pipeline):
    pipeline.module.op_append([_row("https://a.example/job", score=80, status="Applied")])

    pipeline.module.op_export()

    assert pipeline.tmp_path.joinpath("pipeline.xlsx").exists()
    assert pipeline.tmp_path.joinpath("pipeline_data.js").exists()

    wb = openpyxl.load_workbook(pipeline.xlsx)
    ws = wb["Job Pipeline"]
    assert ws.max_row >= 2

    js = pipeline.tmp_path.joinpath("pipeline_data.js").read_text()
    assert "window.PIPELINE_DB" in js
    assert "https://a.example/job" in js
    assert '"score_buckets"' in js


# ---- safe save and daily backup ----

import datetime
import os

import pytest


def _seed(pipeline, n=2):
    pipeline.module.op_append([_row(f"https://seed.example/{i}") for i in range(n)])


def test_failed_save_leaves_previous_database_readable(pipeline, monkeypatch):
    """Failure case: a disk-full save truncated the DB to 'malformed'."""
    _seed(pipeline)
    con = pipeline.module.connect()
    con.execute("DELETE FROM opportunities")

    real_copy = pipeline.module.shutil.copyfileobj

    def half_then_full_disk(src, dst, *a):
        dst.write(src.read(4096))
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(pipeline.module.shutil, "copyfileobj", half_then_full_disk)
    with pytest.raises(OSError):
        pipeline.module.commit_back(con)
    monkeypatch.setattr(pipeline.module.shutil, "copyfileobj", real_copy)

    assert _count(pipeline) == 2
    assert sqlite3.connect(pipeline.db).execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert not os.path.exists(pipeline.db + ".saving")


def test_save_persists_change_and_creates_db_when_missing(pipeline):
    con = pipeline.module.connect()
    con.execute("INSERT INTO opportunities(key,url,company) VALUES('k','https://n.example','Acme')")
    pipeline.module.commit_back(con)

    assert _count(pipeline) == 1
    assert sqlite3.connect(pipeline.db).execute("PRAGMA integrity_check").fetchone() == ("ok",)


def test_daily_backup_one_per_day_holds_state_before_first_save(pipeline, monkeypatch):
    _seed(pipeline, 2)
    bdir = pipeline.tmp_path / "respaldos"

    con = pipeline.module.connect()
    con.execute("DELETE FROM opportunities WHERE url='https://seed.example/0'")
    pipeline.module.commit_back(con)
    con = pipeline.module.connect()
    con.execute("DELETE FROM opportunities")
    pipeline.module.commit_back(con)

    files = [f.name for f in bdir.iterdir()]
    assert files == [f"pipeline_{datetime.date.today().isoformat()}.sqlite"]
    backed = sqlite3.connect(str(bdir / files[0]))
    assert backed.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0] == 2
    assert _count(pipeline) == 0


def test_daily_backup_keeps_last_fourteen_days(pipeline, monkeypatch):
    _seed(pipeline)
    start = datetime.date(2026, 1, 1)
    for i in range(16):
        pipeline.module.backup_daily(start + datetime.timedelta(days=i))

    names = sorted(os.listdir(pipeline.tmp_path / "respaldos"))
    assert names[0] == "pipeline_2026-01-03.sqlite"
    assert names[-1] == "pipeline_2026-01-16.sqlite"
    assert len(names) == 14


def test_unreadable_database_gives_no_backup_and_reports_it(pipeline, monkeypatch, capsys):
    open(pipeline.db, "wb").write(b"not a database" * 100)

    assert pipeline.module.backup_daily() is None

    assert "respaldo" in capsys.readouterr().err
    assert os.listdir(pipeline.tmp_path / "respaldos") == []
