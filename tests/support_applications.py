"""Helpers and fixtures of test_applications.py that other test files share; imported from here, never from the test file."""
from pathlib import Path
import sqlite3
from tooling import pipeline_db as db


def row(env, folder=True):
    key = "https://fictional.example/fde"
    db.op_append([{"URL": key, "Company": "Fictional", "Title": "Senior Forward Deployed Engineer"}])
    con = sqlite3.connect(env.db)
    con.row_factory = sqlite3.Row
    r = dict(con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone())
    con.close()
    r["folder"] = str(env.opps / "Fictional") if folder else ""
    Path(r["folder"] or env.opps).mkdir(parents=True, exist_ok=True)
    return r


def saved_row(env, r):
    with sqlite3.connect(env.db) as con:
        r["application_path"], = con.execute("SELECT application_path FROM opportunities WHERE key=?", (r["key"],)).fetchone()
    return r
