import openpyxl

from tooling import funnel_metrics


def test_band_buckets_scores():
    assert funnel_metrics.band(80) == "APPLY 75+"
    assert funnel_metrics.band(65) == "CONSIDER 60-74"
    assert funnel_metrics.band(10) == "SKIP <60"
    assert funnel_metrics.band(None) == "no score (manual)"


def test_band_boundaries_and_string_scores():
    assert funnel_metrics.band(75) == "APPLY 75+"
    assert funnel_metrics.band(60) == "CONSIDER 60-74"
    assert funnel_metrics.band(59.9) == "SKIP <60"
    assert funnel_metrics.band("80") == "APPLY 75+"
    assert funnel_metrics.band("n/a") == "no score (manual)"


def test_is_submitted_recognizes_pipeline_statuses():
    assert funnel_metrics.is_submitted("Applied")
    assert funnel_metrics.is_submitted("Phone Screen")
    assert funnel_metrics.is_submitted("Rejected - no reply")
    assert not funnel_metrics.is_submitted("To Apply")
    assert not funnel_metrics.is_submitted("Skipped")


def test_is_submitted_matches_ghosted_and_reengagement_prefix():
    assert funnel_metrics.is_submitted("Ghosted")
    assert funnel_metrics.is_submitted("Re-engagement — awaiting recruiter ping")


def test_reached_screen_only_counts_screen_plus():
    assert funnel_metrics.reached_screen("Phone Screen")
    assert funnel_metrics.reached_screen("Technical")
    assert funnel_metrics.reached_screen("Onsite")
    assert funnel_metrics.reached_screen("Offer")
    assert not funnel_metrics.reached_screen("Applied")
    assert not funnel_metrics.reached_screen("Ghosted")


def test_reached_screen_is_case_insensitive():
    assert funnel_metrics.reached_screen("PHONE SCREEN")
    assert funnel_metrics.reached_screen("technical")


def _write_tracker(path, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Job Pipeline"
    ws.append(["Score", "Rec", "Title", "Company", "Location", "Type", "URL",
               "Strengths", "Gaps", "Status", "Notes", "Date", "Lane"])
    for row in rows:
        ws.append(row)
    wb.save(path)


def test_main_reports_funnel_from_tracker(tmp_path, monkeypatch, capsys):
    tracker = tmp_path / "pipeline.xlsx"
    _write_tracker(tracker, [
        [80, "APPLY", "PM", "Acme", "", "", "https://a", "", "", "Phone Screen", "", "", "A"],
        [40, "SKIP", "Eng", "Beta", "", "", "https://b", "", "", "Skipped", "", "", "B"],
    ])
    monkeypatch.setattr(funnel_metrics, "TRACKER", str(tracker))

    funnel_metrics.main()

    out = capsys.readouterr().out
    assert "Scored postings (discovery):   2" in out
    assert "Actually submitted:" in out
    assert "Reached a screen+:" in out
    assert "Acme" in out


def test_main_skips_blank_tracker_rows(tmp_path, monkeypatch, capsys):
    tracker = tmp_path / "pipeline.xlsx"
    _write_tracker(tracker, [
        [80, "APPLY", "PM", "Acme", "", "", "https://a", "", "", "Phone Screen", "", "", "A"],
        [None, None, None, None, None, None, None, None, None, None, None, None, None],
    ])
    monkeypatch.setattr(funnel_metrics, "TRACKER", str(tracker))

    funnel_metrics.main()

    out = capsys.readouterr().out
    assert "Scored postings (discovery):   1" in out


def test_a_status_cell_that_is_not_text_does_not_stop_the_report(tmp_path, monkeypatch):
    # Intent: a status cell the spreadsheet stores as a number (typed by hand or pasted) must not
    # crash the funnel report; the row still counts as scored.
    tracker = tmp_path / "pipeline.xlsx"
    _write_tracker(tracker, [
        [80, "APPLY", "PM", "Acme", "", "", "https://a", "", "", 2024, "", "", "A"],
    ])
    monkeypatch.setattr(funnel_metrics, "TRACKER", str(tracker))

    rows = funnel_metrics._load_rows()

    assert rows[0]["status"] == "2024"


def test_stage_places_each_status_exactly_once():
    assert funnel_metrics.stage("Applied") == "applied"
    assert funnel_metrics.stage("Submitted") == "applied"
    assert funnel_metrics.stage("Phone Screen") == "interview"
    assert funnel_metrics.stage("Technical") == "interview"
    assert funnel_metrics.stage("Onsite") == "interview"
    assert funnel_metrics.stage("Offer") == "offer"
    assert funnel_metrics.stage("Rejected - no reply") == "closed"
    assert funnel_metrics.stage("Rejected — after onsite") == "closed"
    assert funnel_metrics.stage("Ghosted") == "closed"
    assert funnel_metrics.stage("Expired") == "closed"
    assert funnel_metrics.stage("To Apply") is None
    assert funnel_metrics.stage("Skipped") is None
    assert funnel_metrics.stage("") is None and funnel_metrics.stage(None) is None


def test_summarize_counts_stages_and_lane_screen_rates():
    rows = [
        {"score": 80, "title": "a", "company": "X", "status": "Phone Screen", "lane": "A"},
        {"score": 70, "title": "b", "company": "X", "status": "Applied", "lane": "A"},
        {"score": 90, "title": "c", "company": "Y", "status": "Offer", "lane": "B"},
        {"score": 65, "title": "d", "company": "Y", "status": "Rejected - no reply", "lane": "A"},
        {"score": 20, "title": "e", "company": "Z", "status": "Skipped", "lane": "A"},
        {"score": None, "title": "f", "company": "Z", "status": None, "lane": ""},
    ]

    s = funnel_metrics.summarize(rows)

    assert (s["discovered"], s["submitted"], s["screened"]) == (6, 4, 2)
    assert s["stages"] == {"applied": 1, "interview": 1, "offer": 1, "closed": 1}
    assert s["by_lane"] == {"A": [3, 1], "B": [1, 1]}
    assert s["by_band"]["APPLY 75+"] == [2, 2] and s["by_band"]["CONSIDER 60-74"] == [2, 0]
    assert {r["title"] for r in s["notable"]} == {"a", "c"}


def event(key, status, day):
    return dict(key=key, status=status, snapshot_date=day)


def test_weekly_cohorts_keep_screens_after_closure_and_ignore_future_events():
    rows = [dict(key=k, status=status, lane=lane, date_added="2020-01-01") for k, status, lane in
            [("a", "Rejected", "A"), ("b", "Technical", "A"), ("c", "Applied", "B"),
             ("future", "Applied", "A"), ("legacy", "Phone Screen", "B"), ("undecided", "", "B")]]
    history = [event("a", "Applied", "2026-11-16"), event("a", "Phone Screen", "2026-11-20"),
               event("a", "Rejected", "2026-11-21"), event("b", "Submitted", "2026-11-17"),
               event("b", "Technical", "2026-11-23"), event("c", "Applied", "2026-11-09"),
               event("future", "Applied", "2026-11-23"), event("legacy", "Phone Screen", "bad")]
    receipts = [dict(key="a", kind="referral", state="confirmed", confirmed_on="2026-11-15"),
                dict(key="b", kind="referral", state="sent", confirmed_on=None),
                dict(key="c", kind="referral", state="confirmed", confirmed_on="2026-11-10")]
    decisions = [dict(choice="Skipped", day="2026-11-16", reason="nivel"),
                 dict(choice="Skipped", day="2026-11-22", reason=""),
                 dict(choice="Skipped", day="2026-11-23", reason="sector"),
                 dict(choice="Hold", day="2026-11-20", reason="sector")]
    s = funnel_metrics.weekly(rows, history, receipts, decisions, "2026-11-22")
    assert s["start"] == "2026-11-16" and s["cutoff"] == "2026-11-22"
    assert s["by_lane"] == {"A": [2, 1], "B": [1, 0]}
    assert s["by_referral"] == {True: [1, 1], False: [2, 0]}
    assert s["by_week"][("2026-11-16", "A")] == {True: [1, 1], False: [1, 0]}
    assert s["by_week"][("2026-11-09", "B")] == {True: [0, 0], False: [1, 0]}
    assert s["undated"] == 1 and s["applied_this_week"] == 2
    assert s["discard_reasons"] == {"nivel": 1, "Sin indicar": 1}
    assert "mismos criterios" in s["suggestion"]
    assert funnel_metrics.summarize(rows, history)["by_lane"]["A"] == [3, 2]


def test_sunday_boundaries_and_empty_history():
    assert str(funnel_metrics.sunday("2026-11-22")) == "2026-11-22"
    assert str(funnel_metrics.sunday("2026-11-23")) == "2026-11-22"
    assert str(funnel_metrics.sunday("2027-01-01")) == "2026-12-27"
    s = funnel_metrics.weekly([], [], as_of="2026-11-22")
    assert s["by_lane"] == {} and s["by_referral"] == {True: [0, 0], False: [0, 0]}


def test_weekly_lists_referral_gate_reasons_inside_the_window():
    rows = [dict(key="a", company="Alpha", status="Applied", lane="A"),
            dict(key="b", company="Beta", status="Applied", lane="A")]
    decisions = [dict(key="a", choice="To Apply", day="2026-11-18", reason="Me refirió mi ex jefa"),
                 dict(key="b", choice="To Apply", day="2026-11-09", reason="fuera de la semana"),
                 dict(key="a", choice="To Apply", day="2026-11-19", reason=""),
                 dict(key="b", choice="Skipped", day="2026-11-18", reason="nivel")]
    s = funnel_metrics.weekly(rows, [], decisions=decisions, as_of="2026-11-22")
    assert s["referral_reasons"] == [
        {"day": "2026-11-18", "company": "Alpha", "reason": "Me refirió mi ex jefa"}]


def test_weekly_suggestion_is_one_evidence_based_action():
    rows, history, receipts = [], [], []
    for n in range(10):
        key = str(n)
        rows.append(dict(key=key, status="Applied", lane="A"))
        history.append(event(key, "Applied", "2026-11-16"))
        if n < 5:
            history.append(event(key, "Phone Screen", "2026-11-20"))
            receipts.append(dict(key=key, kind="referral", state="confirmed", confirmed_on="2026-11-15"))
    s = funnel_metrics.weekly(rows, history, receipts, as_of="2026-11-22")
    assert "pedir referencia antes de postular" in s["suggestion"]
    for n, row in enumerate(rows):
        row["lane"] = "A" if n < 5 else "B"
    s = funnel_metrics.weekly(rows, history, as_of="2026-11-22")
    assert "a los puestos de A" in s["suggestion"]
    decisions = [dict(choice="Skipped", day="2026-11-20", reason="nivel") for _ in range(3)]
    s = funnel_metrics.weekly([], [], decisions=decisions, as_of="2026-11-22")
    assert "«nivel»" in s["suggestion"]
