"""Helpers and fixtures of test_daily_notice.py that other test files share; imported from here, never from the test file."""
import pytest
from tooling import pipeline_db


@pytest.fixture
def seeded(pipeline):
    con = pipeline_db.connect()
    run_id = pipeline_db._new_run(con, "test")
    rows = [("k-stuck", "Acme", "Program Manager", "Applied", "2026-01-01"),
            ("k-ok", "Brezo", "Ops Lead", "Phone Screen", "2099-01-01"),
            ("k-new", "Ciprés", "Data Lead", "", "2099-01-01"),
            ("k-new2", "Dalia", "Data Lead", "", "2099-01-01")]
    for key, company, title, status, date in rows:
        rec = {"key": key, "slug": key, "company": company, "title": title, "role_slug": key,
               "location": "", "type": "", "url": "", "lane": "", "rec": "APPLY" if not status else "",
               "score": 80, "status": status, "outcome": pipeline_db.outcome(status),
               "strengths": "", "gaps": "", "comp_stated": "", "verification": "", "cv_path": "",
               "folder_path": "", "jd_path": "", "has_opp_folder": 0, "opp_folder": "", "cv_file": "",
               "has_jd": 0, "cl_file": "", "prep_count": 0, "date_added": date, "notes_raw": "",
               "cv_variant": ""}
        pipeline_db._upsert(con, rec, date + "T00:00:00", run_id)
    pipeline_db._finish_run(con, run_id, 4)
    pipeline_db.commit_back(con)
    return pipeline
