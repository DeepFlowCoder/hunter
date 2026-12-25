"""Helpers and fixtures of test_workflow.py that other test files share; imported from here, never from the test file."""
import sqlite3


def seed(pipeline, status="Applied", since="2026-11-01"):
    pipeline.module.op_append([{"URL": "https://fictional.example/job", "Company": "Fictional",
                                "Title": "Engineer", "Status": status, "Date": "2026-10-01"}])
    with sqlite3.connect(pipeline.db) as con:
        con.execute("UPDATE status_history SET snapshot_date=?", (since,))
    return "https://fictional.example/job"
