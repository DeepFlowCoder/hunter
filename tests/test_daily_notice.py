import json

import pytest

from tooling import pipeline_db
from tooling import daily_notice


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


def test_summary_reads_health_decisions_interviews_and_mail(seeded, tmp_path):
    events = tmp_path / "events.json"
    events.write_text(json.dumps([
        {"key": "k-ok", "company": "Brezo", "kind": "reply", "at": "2026-12-01T08:00:00"},
        {"key": "k-x", "company": "Wren", "kind": "invite", "at": "2026-11-30T08:00:00"},
        {"key": "k-old", "company": "Yago", "kind": "reply", "at": "2020-01-01T08:00:00"},
    ]))
    text = daily_notice.summary("2026-12-01", events_path=str(events))
    assert text == "1 se atoraron · 2 decisiones · 1 respondió · invitación de Wren · Entrevista: Brezo"


def test_summary_is_empty_without_a_pipeline(pipeline):
    assert daily_notice.summary("2026-12-01", events_path="/absent.json") == ""


def test_summary_va_bien_when_nothing_is_stuck(seeded):
    con = pipeline_db.connect()
    con.execute("DELETE FROM status_history")
    con.execute("INSERT INTO status_history(key,company,title,status,score,snapshot_date,run_id) "
                "VALUES('k-stuck','Acme','Program Manager','Applied',80,'2099-01-01',1)")
    pipeline_db.commit_back(con)
    text = daily_notice.summary("2099-01-02", events_path="/absent.json")
    assert text.startswith("Va bien · 2 decisiones")


def test_send_once_a_day_never_on_weekends(seeded, tmp_path):
    state = str(tmp_path / "notice.json")
    calls = []

    def runner(args, **kwargs):
        calls.append((args, kwargs.get("input", "")))
        from types import SimpleNamespace
        return SimpleNamespace(returncode=0)

    assert daily_notice.send("2026-12-01", runner=runner, state_path=state, events_path="/absent.json")
    assert daily_notice.send("2026-12-01", runner=runner, state_path=state, events_path="/absent.json") is False
    assert len(calls) == 1
    args, script = calls[0]
    assert args[0] == "osascript" and "display notification" in script
    assert "1 se atoraron" in args[2]  # the text travels as an argv item, never interpolated
    # 2026-12-05 is a Saturday
    assert daily_notice.send("2026-12-05", runner=runner, state_path=state, events_path="/absent.json") is False
    assert len(calls) == 1
    assert daily_notice.send("2026-12-05", runner=runner, state_path=state, events_path="/absent.json",
                             force=True)
    assert len(calls) == 2


def test_a_failed_notification_is_not_marked_sent(seeded, tmp_path):
    from types import SimpleNamespace
    state = str(tmp_path / "notice.json")
    runner = lambda *a, **k: SimpleNamespace(returncode=1)
    assert daily_notice.send("2026-12-01", runner=runner, state_path=state, events_path="/x.json") is False
    assert not (tmp_path / "notice.json").exists()
    runner = lambda *a, **k: SimpleNamespace(returncode=0)
    assert daily_notice.send("2026-12-01", runner=runner, state_path=state, events_path="/x.json")


def _fake_window(tmp_path, exit_code):
    program = tmp_path / "busqueda"
    program.write_text("#!/bin/sh\nexit %d\n" % exit_code)
    program.chmod(0o755)
    return str(program)


def test_the_notice_goes_through_the_window_program_as_hunter_when_it_is_known(tmp_path, monkeypatch):
    """Hunter's name, icon and tap-to-Decidir come from `busqueda --aviso`; no AppleScript is run beside it."""
    from types import SimpleNamespace
    monkeypatch.setenv("BUSQUEDA_VENTANA", _fake_window(tmp_path, 0))
    calls = []

    def runner(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0)
    assert daily_notice._notify("Va bien · 2 decisiones", runner=runner)
    assert calls == [[str(tmp_path / "busqueda"), "--aviso", "Va bien · 2 decisiones"]]


def test_when_the_window_program_fails_or_is_absent_the_applescript_notice_of_before_goes_out(tmp_path, monkeypatch):
    from types import SimpleNamespace
    calls = []

    def runner(args, **kwargs):
        calls.append(args[0] if args[0] == "osascript" else args[1])
        return SimpleNamespace(returncode=1 if args[0] != "osascript" else 0)
    monkeypatch.setenv("BUSQUEDA_VENTANA", _fake_window(tmp_path, 1))
    assert daily_notice._notify("texto", runner=runner)
    monkeypatch.setenv("BUSQUEDA_VENTANA", str(tmp_path / "ausente"))  # a Hunter that moved: not executable, never run
    assert daily_notice._notify("texto", runner=runner)
    monkeypatch.delenv("BUSQUEDA_VENTANA")
    assert daily_notice._notify("texto", runner=runner)
    assert calls == ["--aviso", "osascript", "osascript", "osascript"]
