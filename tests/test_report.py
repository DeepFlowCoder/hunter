import os

import yaml

from tooling import discover
from tooling import report
from tooling import triage
from tests.test_discover import TODAY, env, fake_client  # noqa: F401 (env is a fixture)
from tests.test_role_fit import EVAL, JD, profile as fit_profile
from tests.test_triage import make_profile
from tooling import role_fit


def _daily(env):
    discover.run(env.targets, client=fake_client(), today=TODAY)
    return triage.run_daily(make_profile(), n=10)


def test_report_lists_only_apply_and_consider_by_score(env, monkeypatch):
    summary = _daily(env)

    rows = report.todays_roles(summary)

    assert rows and {r["rec"] for r in rows} <= {"APPLY", "CONSIDER"}
    scores = [r["score"] for r in rows]
    assert scores == sorted(scores, reverse=True)
    assert "Customer Service Representative" not in [r["title"] for r in rows]


def test_publish_writes_static_html_and_terminal_summary(env, monkeypatch, capsys):
    summary = _daily(env)
    profile_path = str(env.tmp_path / "profile.yaml")
    capsys.readouterr()  # drop discovery/batch chatter

    path = report.publish(summary, profile=make_profile(), profile_path=profile_path,
                          date=TODAY, reports_dir=str(env.reports))

    assert path == str(env.reports / f"{TODAY}.html")
    page = open(path, encoding="utf-8").read()
    # self-contained: no scripts, no external stylesheets or fonts
    assert "<script" not in page and "<link" not in page and "@import" not in page
    assert "Senior Program Manager, Operations" in page
    for dim in triage.DIMENSIONS:
        assert f"<td class=d>{dim}<div" in page
    assert 'href="https://job-boards.greenhouse.io/exampleco/jobs/4001001"' in page
    assert (env.opps / "Example-Co_Senior-Program-Manager-Operations").as_uri() in page
    assert "<span class=new>NEW</span>" in page
    assert "Last discovery run today:</b> 6 new roles" in page and "Needs own-site adapter: OwnSite Inc" in page
    assert "example</b> profile" not in page

    out = capsys.readouterr().out
    assert out.startswith(f"report {TODAY}: ")
    assert "APPLY" in out and "title 25/25" in out and "NEW" in out
    assert "https://job-boards.greenhouse.io/exampleco/jobs/4001001" in out


def test_report_warns_when_scored_with_the_example_profile(env, monkeypatch):
    summary = _daily(env)

    page = report.render_html(summary, date=TODAY, dim_max=triage._dim_maxes({}),
                              profile_path=triage.EXAMPLE_PROFILE)
    term = report.render_terminal(summary, date=TODAY, dim_max=triage._dim_maxes({}),
                                  profile_path=triage.EXAMPLE_PROFILE)

    assert "example</b> profile" in page
    assert "WARNING: scored with the tracked EXAMPLE profile" in term


def test_report_escapes_untrusted_posting_data():
    result = triage.score_jd("x", profile={})
    summary = {"scored": [{"company": "<script>alert(1)</script>", "title": "T & <b>",
                           "url": "javascript:alert(1)", "score": 70, "rec": "CONSIDER",
                           "lane": None, "folder": "", "date_added": TODAY, "result": result}],
               "needs_jd": []}

    page = report.render_html(summary, date=TODAY, dim_max=triage._dim_maxes({}), profile_path="p")

    assert "<script>" not in page and "&lt;script&gt;" in page
    assert "javascript:" not in page


def test_empty_day_still_renders():
    page = report.render_html({"scored": [], "needs_jd": []}, date=TODAY,
                              dim_max=triage._dim_maxes({}), profile_path="p")

    assert "No APPLY or CONSIDER roles" in page


# ---- private profile resolution ----

def test_profile_resolution_prefers_private_then_example(tmp_path, monkeypatch):
    private = tmp_path / "data" / "targeting_profile.yaml"
    monkeypatch.setattr(triage, "PRIVATE_PROFILE", str(private))

    assert triage.resolve_profile_path() == triage.EXAMPLE_PROFILE
    private.parent.mkdir()
    private.write_text(yaml.safe_dump({"aim": {"title_points": {"private role": 25}}}), encoding="utf-8")
    assert triage.resolve_profile_path() == str(private)
    assert triage.load_profile()["aim"]["title_points"] == {"private role": 25}
    assert triage.resolve_profile_path("explicit.yaml") == "explicit.yaml"


def test_daily_cli_report_flag_writes_the_page(env, monkeypatch, capsys):
    discover.run(env.targets, client=fake_client(), today=TODAY)
    profile = env.tmp_path / "p.yaml"
    profile.write_text(yaml.safe_dump(make_profile()), encoding="utf-8")
    monkeypatch.setattr(report, "REPORTS_DIR", str(env.reports))

    triage.main(["daily", "--profile", str(profile), "--report"])

    import datetime
    assert os.path.isfile(env.reports / f"{datetime.date.today().isoformat()}.html")
    assert "daily triage:" in capsys.readouterr().out


def test_report_shows_the_winning_profile_and_lane(env):
    discover.run(env.targets, client=fake_client(), today=TODAY)
    fde = dict(make_profile(), name="ai-fde")
    summary = triage.run_daily([("ai-fde", fde), ("program-strategy-ops", make_profile())], n=10)

    rows = report.todays_roles(summary)
    assert rows and all(r["profile"] for r in rows)
    term = report.render_terminal(summary, date=TODAY, dim_max=triage._dim_maxes({}), profile_path="p")
    page = report.render_html(summary, date=TODAY, dim_max=triage._dim_maxes({}), profile_path="p")

    winner = rows[0]["profile"]
    assert f"profile {winner} · lane" in term
    assert f"profile <b>{winner}</b> · lane" in page


def test_example_warning_only_when_every_profile_is_an_example():
    summary = {"scored": [], "needs_jd": []}
    dim_max = triage._dim_maxes({})

    term = report.render_terminal(summary, date=TODAY, dim_max=dim_max,
                                  profile_path=[triage.EXAMPLE_PROFILE])
    assert "WARNING: scored with the tracked EXAMPLE profile" in term

    mixed = report.render_terminal(summary, date=TODAY, dim_max=dim_max,
                                   profile_path=[triage.EXAMPLE_PROFILE, "data/profiles/mine.yaml"])
    assert "WARNING" not in mixed


def test_report_renders_an_evaluator_reading_with_its_points_and_the_rules_score_beside_it():
    """Review round 3: `daily --report` runs after scoring and must not fail on the evaluator's fit, which has no
    novelty share and no `current` verdict."""
    strong = {"profiles": [{**EVAL["profiles"][0], "criteria": [
        {**c, "points": 25.0} if c["criterion"] == "strengths" else c for c in EVAL["profiles"][0]["criteria"]]}]}
    res = triage.score_jd_multi(JD, company="Fictional Co", title="Program Manager", location="Remote US",
                                profiles=[("test", fit_profile())], role_key="role-1", caller=role_fit.Recorded(strong))
    row = {"key": "k", "url": "", "company": "Fictional Co", "title": "Program Manager", "location": "Remote US",
           "date_added": TODAY, "folder": "", "score": res["final_score"], "rec": res["recommendation"],
           "lane": res["lane"], "profile": res["profile"], "result": res}
    summary = {"scored": [row], "needs_jd": []}

    page = report.render_html(summary, date=TODAY, dim_max=triage._dim_maxes({}), profile_path="p")

    assert res["final_score"] == 70.0 and res["recommendation"] == "CONSIDER"
    assert ("<b>Evaluation:</b> 70 (role 30/30 · strengths 25/25 · level 15/15 · learning 0/15 · sector 0/15), "
            f"replacing the rules score {report._fmt(res['rules_score'])} below.") in page
    unread = dict(res, fit={"status": "pending", "source": "evaluator", "filters": []})
    assert "unavailable (pending); the rules score" in report.fit_html(unread)
