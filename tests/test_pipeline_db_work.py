"""Each pipeline connection works on its own temp copy and removes it."""
import gc
import glob
import os
import sqlite3

import pytest

from tooling import pipeline_db


@pytest.fixture
def shared_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline_db, "WORK", str(tmp_path / "pipeline_work.db"))
    monkeypatch.setattr(pipeline_db, "BACKUP_DIR", str(tmp_path / "respaldos"))
    return tmp_path


def _use(monkeypatch, path):
    monkeypatch.setattr(pipeline_db, "DB", str(path))


def _leftovers(folder):
    return glob.glob(os.path.join(str(folder), "pipeline_work*"))


def _add(con, n, tag):
    for i in range(n):
        con.execute("INSERT INTO captured_mail VALUES (?, ?)", (tag, f"{tag}{i}"))


def _count(path):
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT count(*) FROM captured_mail").fetchone()[0]
    finally:
        con.close()


def test_two_databases_in_one_temp_folder_keep_their_own_rows(shared_tmp, monkeypatch):
    db_a, db_b = shared_tmp / "a.sqlite", shared_tmp / "b.sqlite"
    _use(monkeypatch, db_a)
    con_a = pipeline_db.connect()
    _use(monkeypatch, db_b)
    con_b = pipeline_db.connect()
    _add(con_a, 5, "A")
    _add(con_b, 6, "B")
    _use(monkeypatch, db_a)
    pipeline_db.commit_back(con_a)
    _use(monkeypatch, db_b)
    pipeline_db.commit_back(con_b)
    assert (_count(db_a), _count(db_b)) == (5, 6)
    assert _leftovers(shared_tmp) == []


def test_work_file_is_removed_on_close_and_when_a_caller_drops_it(shared_tmp, monkeypatch):
    _use(monkeypatch, shared_tmp / "a.sqlite")
    con = pipeline_db.connect()
    assert len(_leftovers(shared_tmp)) == 1
    con.close()
    assert _leftovers(shared_tmp) == []

    def drop_connection():
        con = pipeline_db.connect()
        assert con.execute("SELECT 1").fetchone() == (1,)
        raise ZeroDivisionError

    with pytest.raises(ZeroDivisionError):
        drop_connection()
    gc.collect()
    assert _leftovers(shared_tmp) == []


def test_failed_save_still_removes_the_work_file_and_keeps_the_old_database(shared_tmp, monkeypatch):
    db = shared_tmp / "a.sqlite"
    _use(monkeypatch, db)
    con = pipeline_db.connect()
    _add(con, 2, "A")
    pipeline_db.commit_back(con)
    con = pipeline_db.connect()
    _add(con, 3, "X")
    monkeypatch.setattr(pipeline_db.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        pipeline_db.commit_back(con)
    assert _count(db) == 2
    assert _leftovers(shared_tmp) == []


def test_connect_refuses_the_default_database_under_pytest(shared_tmp, monkeypatch):
    monkeypatch.setattr(pipeline_db, "DB", os.path.join(pipeline_db.ROOT, "data", "pipeline.sqlite"))
    with pytest.raises(RuntimeError):
        pipeline_db.connect()
    assert _leftovers(shared_tmp) == []


def test_connect_removes_its_work_file_when_setup_fails(shared_tmp, monkeypatch):
    _use(monkeypatch, shared_tmp / "a.sqlite")

    def boom(con):
        raise RuntimeError("schema failed")

    monkeypatch.setattr(pipeline_db, "ensure_schema", boom)
    with pytest.raises(RuntimeError):
        pipeline_db.connect()
    assert _leftovers(shared_tmp) == []
