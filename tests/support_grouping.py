"""Helpers and fixtures of test_grouping.py that other test files share; imported from here, never from the test file."""
import sqlite3


TODAY = "2026-12-02"


def _row(key, company, score=80, rec="APPLY", **extra):
    return {"key": key, "company": company, "title": f"Role {key}", "source_es": "Bolsa oficial",
            "result": {"final_score": score, "recommendation": rec, "profile": "ai-fde"}, **extra}


# ---------- in the app ----------
def _apply_elsewhere(env, company, status="Applied", day="2026-11-20"):
    con = sqlite3.connect(env.db)
    try:
        con.execute("INSERT INTO opportunities(key, company, title, status, date_added) VALUES(?,?,?,?,?)",
                    ("synthetic-earlier", company, "Earlier Role", status, day))
        con.execute("INSERT INTO status_history(key, company, title, status, snapshot_date) VALUES(?,?,?,?,?)",
                    ("synthetic-earlier", company, "Earlier Role", "Applied", day))
        con.commit()
    finally:
        con.close()
