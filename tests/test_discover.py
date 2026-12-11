import json
import os
import sqlite3
import urllib.error

import pytest

from tooling import discover
from tooling import triage
from tests.test_triage import make_profile

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
TODAY = "2026-11-25"

URLS = {
    discover.greenhouse_url("exampleco"): "greenhouse_jobs.json",
    discover.lever_url("samplecorp"): "lever_postings.json",
    discover.ashby_url("demoorg"): "ashby_job_board.json",
}


def _fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return json.load(f)


def fixture_opener(calls=None, overrides=None):
    """A fake transport: serves recorded fixtures, records every URL asked for."""
    def opener(url, timeout):
        if calls is not None:
            calls.append(url)
        if overrides and url in overrides:
            return overrides[url]
        name = URLS.get(url)
        if name is None:
            return 404, {}, b'{"error":"not found"}'
        with open(os.path.join(FIXTURES, name), "rb") as f:
            return 200, {}, f.read()
    return opener


def fake_client(calls=None, overrides=None, sleeps=None):
    clock = {"t": 0.0}

    def sleep(s):
        if sleeps is not None:
            sleeps.append(s)
        clock["t"] += s

    return discover.PoliteClient(opener=fixture_opener(calls, overrides), sleep=sleep,
                                 clock=lambda: clock["t"])


TARGETS_YAML = """
- {company: "Example Co", bucket: global, ats: greenhouse, token: "exampleco", geos: ["Remote"], why: "test board"}
- {company: "SampleCorp", bucket: local, ats: lever, token: "samplecorp", geos: ["CDMX"], why: "test board"}
- {company: "DemoOrg", bucket: global, ats: ashby, token: "demoorg", geos: ["Madrid"], why: "test board"}
- {company: "OwnSite Inc", bucket: local, ats: own-site, token: null, geos: ["CDMX"], why: "no adapter"}
"""


@pytest.fixture
def env(pipeline, tmp_path, monkeypatch):
    opps = tmp_path / "Opportunities"
    reports = tmp_path / "reports"
    monkeypatch.setattr(discover, "OPPS_DIR", str(opps))
    monkeypatch.setattr(discover, "REPORTS_DIR", str(reports))
    monkeypatch.setattr(triage, "OPPS_DIR", str(opps))
    targets = tmp_path / "targets.yaml"
    targets.write_text(TARGETS_YAML, encoding="utf-8")
    pipeline.opps, pipeline.reports, pipeline.targets = opps, reports, str(targets)
    return pipeline


def _rows(env, sql, params=()):
    con = sqlite3.connect(env.db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


# ---- adapters: each ATS normalizes to the one contract ----

def test_greenhouse_adapter_normalizes_recorded_fixture():
    roles = discover.parse_greenhouse(_fixture("greenhouse_jobs.json"), "Example Co", "exampleco")

    assert len(roles) == 3
    r = roles[0]
    assert (r.source, r.company, r.board, r.external_id) == ("greenhouse", "Example Co", "exampleco", "4001001")
    assert r.title == "Senior Program Manager, Operations"
    assert r.location == "Remote - US" and r.remote is True
    assert r.url == "https://job-boards.greenhouse.io/exampleco/jobs/4001001"
    assert r.posted_at == "2026-11-20"
    assert r.comp is None
    # entity-escaped HTML becomes readable text, list items kept
    assert "<" not in r.description and "&lt;" not in r.description
    assert "- Lead continuous improvement across operations" in r.description
    assert "What you'll do" in r.description
    # first_published missing -> falls back to updated_at
    assert roles[1].posted_at == "2026-11-22" and roles[1].remote is None


def test_lever_adapter_normalizes_recorded_fixture():
    roles = discover.parse_lever(_fixture("lever_postings.json"), "SampleCorp", "samplecorp")

    assert len(roles) == 2
    r = roles[0]
    assert (r.source, r.external_id) == ("lever", "0b6f2c1e-1111-4a2b-9c3d-000000000001")
    assert r.title == "Operations Manager"
    assert r.location == "Mexico City; Remote, Mexico"
    assert r.remote is True and r.workplace == "remote"
    assert r.comp["min"] == 90000 and r.comp["max"] == 110000
    assert r.comp["text"] == "USD 90,000 - USD 110,000 per year"
    assert r.posted_at == "2026-11-25"  # epoch ms, read as UTC
    assert "What you'll do" in r.description and "- Own the operations roadmap" in r.description
    assert "Benefits include health coverage." in r.description
    assert roles[1].workplace == "on-site" and roles[1].remote is False
    assert roles[1].comp["text"] == "USD 22 - USD 28 per hour"


def test_ashby_adapter_normalizes_and_skips_unlisted():
    roles = discover.parse_ashby(_fixture("ashby_job_board.json"), "DemoOrg", "demoorg")

    assert [r.title for r in roles] == ["Head of Operations", "Product Designer"]
    r = roles[0]
    assert r.location == "Madrid; Remote (Spain)"
    assert r.remote is True and r.workplace == "hybrid"
    assert r.comp == {"currency": "EUR", "min": 90000, "max": 120000, "interval": "1 YEAR",
                      "text": "EUR 90,000 - EUR 120,000 per year"}
    assert r.posted_at == "2026-11-21"
    assert "- Build the operations function" in r.description
    # empty descriptionHtml falls back to descriptionPlain
    assert roles[1].description == "Design things."


def test_published_comp_text_is_readable_by_the_triage_comp_extractor():
    lever = discover.parse_lever(_fixture("lever_postings.json"), "S", "s")

    assert triage._extract_comp(lever[0].comp["text"]) == [90000.0, 110000.0]
    assert triage._extract_comp(lever[1].comp["text"]) == [22 * 2080.0, 28 * 2080.0]


def test_jd_never_writes_a_false_remote_line():
    role = discover.Role(source="lever", company="C", board="c", external_id="1", title="T",
                         remote=False, workplace="")
    jd = discover.render_jd(role, TODAY)

    assert "remote" not in jd.lower()


# ---- polite HTTP ----

def test_client_rate_limits_per_host_and_sends_user_agent(monkeypatch):
    sleeps = []
    client = fake_client(sleeps=sleeps)
    client.get_json(discover.greenhouse_url("exampleco"))
    client.get_json(discover.lever_url("samplecorp"))  # different host: no wait
    client.get_json(discover.greenhouse_url("exampleco"))  # same host again: waits

    assert sleeps == [pytest.approx(discover.MIN_INTERVAL)]
    assert "no login" in discover.USER_AGENT


def test_client_retries_with_backoff_then_succeeds():
    url = discover.greenhouse_url("exampleco")
    responses = [(503, {}, b""), (429, {"Retry-After": "5"}, b""), (200, {}, b'{"jobs": []}')]
    sleeps = []

    def opener(u, timeout):
        return responses.pop(0)

    client = discover.PoliteClient(opener=opener, sleep=sleeps.append, clock=lambda: 1000.0, min_interval=0)

    assert client.get_json(url) == {"jobs": []}
    assert sleeps == [discover.BACKOFF, 5.0]  # exponential first, then the server's Retry-After


def test_client_does_not_retry_a_404():
    calls = []
    client = fake_client(calls=calls)

    with pytest.raises(discover.FetchError) as e:
        client.get_json(discover.greenhouse_url("nosuchboard"))
    assert e.value.status == 404 and len(calls) == 1


def test_client_gives_up_after_retries_on_network_errors():
    attempts = []

    def opener(u, timeout):
        attempts.append(timeout)
        raise urllib.error.URLError("timed out")

    client = discover.PoliteClient(opener=opener, sleep=lambda s: None, clock=lambda: 0.0, retries=2)

    with pytest.raises(discover.FetchError, match="after 3 attempts"):
        client.get_json(discover.lever_url("x"))
    assert attempts == [discover.TIMEOUT] * 3


# ---- targets ----

def test_targets_accept_the_list_shape_and_skip_own_site(tmp_path):
    p = tmp_path / "t.yaml"
    p.write_text(TARGETS_YAML, encoding="utf-8")

    targets, skipped = discover.load_targets(str(p))

    assert [(t["company"], t["ats"], t["board"]) for t in targets] == [
        ("Example Co", "greenhouse", "exampleco"), ("SampleCorp", "lever", "samplecorp"),
        ("DemoOrg", "ashby", "demoorg")]
    assert targets[1]["meta"] == {"bucket": "local", "geos": ["CDMX"], "why": "test board"}
    assert skipped == [{"company": "OwnSite Inc", "ats": "own-site",
                        "reason": "sitio propio: falta un lector público verificado"}]


def test_targets_mapping_shape_applies_defaults_unless_overridden(tmp_path):
    p = tmp_path / "t.yaml"
    p.write_text("""
defaults:
  title_include: ["operations"]
targets:
  - {company: A, ats: greenhouse, board: a}
  - {company: B, ats: lever, token: b, title_include: ["designer"]}
""", encoding="utf-8")

    targets, _ = discover.load_targets(str(p))

    assert targets[0]["title_include"] == ["operations"]
    assert targets[1]["title_include"] == ["designer"]


@pytest.mark.parametrize("body,msg", [
    ("- {company: A, ats: workday, token: a}", "unknown ats"),
    ("- {company: A, ats: lever, token: '../x?y'}", "invalid or missing token"),
    ("- {company: A, ats: lever}", "invalid or missing token"),
    ("- {ats: lever, token: a}", "no company"),
])
def test_targets_reject_invalid_entries(tmp_path, body, msg):
    p = tmp_path / "t.yaml"
    p.write_text(body, encoding="utf-8")

    with pytest.raises(SystemExit, match=msg):
        discover.load_targets(str(p))


def test_missing_targets_file_explains_where_to_start(tmp_path):
    with pytest.raises(SystemExit, match="targets.example.yaml"):
        discover.load_targets(str(tmp_path / "nope.yaml"))


def test_title_and_location_filters():
    role = discover.Role(source="lever", company="C", board="c", external_id="1",
                         title="Senior Operations Manager", location="Mexico City")
    t = {"title_include": [], "title_exclude": [], "location_include": []}

    assert discover.keep_role(role, t)
    assert discover.keep_role(role, {**t, "title_include": ["operations"]})
    assert not discover.keep_role(role, {**t, "title_include": ["designer"]})
    assert not discover.keep_role(role, {**t, "title_exclude": ["senior"]})
    assert discover.keep_role(role, {**t, "location_include": ["mexico"]})
    assert not discover.keep_role(role, {**t, "location_include": ["madrid"]})


# ---- run: dedup + opportunity folders ----

def test_run_writes_folders_rows_and_dedups_same_title(env):
    s = discover.run(env.targets, client=fake_client(), today=TODAY)

    # 3 greenhouse (one is a same-title duplicate) + 2 lever + 2 listed ashby
    assert len(s["new"]) == 6 and s["dup_title"] == 1
    assert s["skipped"][0]["reason"] == "sitio propio: falta un lector público verificado"
    assert s["failed"] == []
    assert _rows(env, "SELECT COUNT(*) FROM opportunities") == [(6,)]
    assert _rows(env, "SELECT COUNT(*) FROM discovered") == [(6,)]
    row = _rows(env, """SELECT company, title, location, type, status, date_added, notes_raw, comp_stated
                        FROM opportunities WHERE url=?""",
                ("https://jobs.lever.co/samplecorp/0b6f2c1e-1111-4a2b-9c3d-000000000001",))[0]
    assert row[:6] == ("SampleCorp", "Operations Manager", "Mexico City; Remote, Mexico", "remote", "", TODAY)
    assert row[6].startswith("discovered: lever 0b6f2c1e")
    assert row[7] == "comp published: USD 90,000 - USD 110,000 per year"

    fmap = json.loads(open(env.fmap).read())
    folder = fmap["samplecorp-operations-manager"]
    assert folder == "SampleCorp_Operations-Manager"
    jd = (env.opps / folder / "JD.md").read_text()
    assert jd.startswith("# Operations Manager — SampleCorp")
    assert "**Compensation (published):** USD 90,000 - USD 110,000 per year" in jd
    readme = (env.opps / folder / "README.md").read_text()
    assert "**Stage:** discovery" in readme and "**Why this company:** test board" in readme

    # the discovery summary lands next to the report for the morning page
    assert json.loads((env.reports / f"{TODAY}-discovery.json").read_text())["new"] == s["new"]


def test_second_run_adds_nothing(env):
    discover.run(env.targets, client=fake_client(), today=TODAY)
    s = discover.run(env.targets, client=fake_client(), today="2026-11-26")

    assert s["new"] == [] and s["dup_id"] == 6 and s["dup_title"] == 1
    assert _rows(env, "SELECT COUNT(*) FROM opportunities") == [(6,)]


def test_dedup_against_rows_the_pipeline_already_had(env):
    # a role tracked by hand (different URL, slightly different title spelling)
    env.module.op_append([{"Score": 80, "Rec": "APPLY", "Title": "Operations Manager (Remote)",
                           "Company": "SampleCorp", "Location": "", "Type": "",
                           "URL": "https://samplecorp.example/careers/ops", "Strengths": "", "Gaps": "",
                           "Status": "Applied", "Notes": "", "Date": "2026-11-01", "Lane": ""}])
    # and one whose posting URL is already in the DB
    env.module.op_append([{"Score": None, "Rec": "", "Title": "Something else", "Company": "DemoOrg",
                           "Location": "", "Type": "",
                           "URL": "https://jobs.ashbyhq.com/demoorg/7d9e1a2b-2222-4c3d-8e9f-000000000003",
                           "Strengths": "", "Gaps": "", "Status": "", "Notes": "", "Date": "", "Lane": ""}])

    s = discover.run(env.targets, client=fake_client(), today=TODAY)

    assert s["dup_title"] == 2 and s["dup_url"] == 1
    assert "Operations Manager" not in [r["title"] for r in s["new"]]


def test_failed_board_is_reported_and_others_still_ingested(env):
    broken = {discover.lever_url("samplecorp"): (404, {}, b"")}

    s = discover.run(env.targets, client=fake_client(overrides=broken), today=TODAY)

    assert s["failed"] == [{"company": "SampleCorp", "ats": "lever", "board": "samplecorp", "error": "HTTP 404"}]
    assert len(s["new"]) == 4


def test_dry_run_writes_nothing(env):
    s = discover.run(env.targets, client=fake_client(), today=TODAY, dry_run=True)

    assert len(s["new"]) == 6
    assert not os.path.exists(env.db) and not env.opps.exists() and not env.reports.exists()


def test_same_folder_name_for_a_different_role_gets_a_suffix(env):
    (env.opps / "SampleCorp_Operations-Manager").mkdir(parents=True)

    discover.run(env.targets, client=fake_client(), today=TODAY)

    fmap = json.loads(open(env.fmap).read())
    assert fmap["samplecorp-operations-manager"] == "SampleCorp_Operations-Manager_0b6f2c1e-111"


# ---- the handoff: triage.py daily scores discovered roles unchanged ----

def test_triage_daily_scores_discovered_roles(env):
    discover.run(env.targets, client=fake_client(), today=TODAY)

    summary = triage.run_daily(make_profile(), n=10)

    assert summary["needs_jd"] == []
    by_title = {r["title"]: r for r in summary["scored"]}
    assert len(by_title) == 6
    pm = by_title["Senior Program Manager, Operations"]
    assert pm["rec"] == "APPLY" and pm["result"]["fractions"]["comp"] == 15.0
    assert pm["folder"] == str(env.opps / "Example-Co_Senior-Program-Manager-Operations")
    csr = by_title["Customer Service Representative"]
    assert csr["rec"] == "SKIP" and csr["result"]["disqualifiers"] == ["customer service representative"]
    # discovery notes never trip the warm-path detector
    assert all(not any(d["name"] == "warm_path_bonus" for d in r["result"]["deltas"])
               for r in summary["scored"])


def test_discovered_notes_never_look_warm():
    assert not triage._detect_warm("discovered: lever 0b6f2c1e-1111-4a2b-9c3d-000000000001 (2026-11-25)"
                                   " | comp published: USD 90,000 - USD 110,000 per year")


# ---- large Greenhouse boards: list without content, details only for kept roles ----

def _greenhouse_light(env, calls, targets_yaml, details=None):
    """content=true answers like MongoDB/Fever did on 2026-12-01: over the size limit."""
    full = _fixture("greenhouse_jobs.json")
    light = {"jobs": [{k: v for k, v in j.items() if k != "content"} for j in full["jobs"]]}
    details = details if details is not None else {str(j["id"]): j for j in full["jobs"]}
    overrides = {
        discover.greenhouse_url("exampleco"): (200, {}, b"x" * (discover.MAX_RESPONSE_BYTES + 1)),
        discover.greenhouse_list_url("exampleco"): (200, {}, json.dumps(light).encode()),
        **{discover.greenhouse_job_url("exampleco", i): (200, {}, json.dumps(j).encode())
           for i, j in details.items()},
    }
    with open(env.targets, "w", encoding="utf-8") as f:
        f.write(targets_yaml)
    return fake_client(calls=calls, overrides=overrides)


def test_oversized_greenhouse_board_reads_details_only_for_filtered_roles(env):
    calls = []
    client = _greenhouse_light(env, calls, '- {company: "Example Co", ats: greenhouse, token: "exampleco", '
                                           'title_include: ["program manager"]}\n')
    summary = discover.run(env.targets, client=client, today=TODAY)
    assert summary["failed"] == []
    assert summary["targets"] == [{"company": "Example Co", "ats": "greenhouse", "board": "exampleco",
                                   "found": 3, "kept": 2}]
    assert discover.greenhouse_url("exampleco") not in calls
    assert calls == [discover.greenhouse_list_url("exampleco"),
                     discover.greenhouse_job_url("exampleco", "4001001"),
                     discover.greenhouse_job_url("exampleco", "4001003")]
    assert summary["dup_title"] == 1  # 4001003 repeats 4001001's title
    jd = (env.opps / summary["new"][0]["folder"] / "JD.md").read_text(encoding="utf-8")
    assert "Lead continuous improvement across operations" in jd


def test_unfiltered_greenhouse_target_keeps_one_content_request():
    calls = []
    t = {"company": "Example Co", "ats": "greenhouse", "board": "exampleco"}  # board discovery shape
    roles = discover.fetch_target(fake_client(calls=calls), t)
    assert calls == [discover.greenhouse_url("exampleco")] and all(r.description for r in roles)


def test_unfiltered_oversized_greenhouse_board_still_reports_the_size_limit(env):
    client = _greenhouse_light(env, [], '- {company: "Example Co", ats: greenhouse, token: "exampleco"}\n')
    summary = discover.run(env.targets, client=client, today=TODAY)
    assert summary["failed"][0]["error"] == "response exceeds size limit"


@pytest.mark.parametrize("details,reason", [
    ({"4001001": {"id": 999, "content": "other"}}, "detail id changed"),
    ({"4001001": ["not", "a", "job"]}, "detail id changed"),
])
def test_greenhouse_changed_detail_fails_the_board_without_ingesting(env, details, reason):
    client = _greenhouse_light(env, [], '- {company: "Example Co", ats: greenhouse, token: "exampleco", '
                                        'title_include: ["program manager"]}\n', details=details)
    summary = discover.run(env.targets, client=client, today=TODAY)
    assert summary["new"] == [] and summary["failed"][0]["error"] == "source changed: Greenhouse " + reason


def test_greenhouse_detail_cap_names_the_fix(env, monkeypatch):
    monkeypatch.setattr(discover, "GREENHOUSE_DETAIL_CAP", 1)
    calls = []
    client = _greenhouse_light(env, calls, '- {company: "Example Co", ats: greenhouse, token: "exampleco", '
                                           'title_include: ["program manager"]}\n')
    summary = discover.run(env.targets, client=client, today=TODAY)
    assert summary["failed"][0]["error"] == "2 roles pass the filters (cap 1); narrow title_include"
    assert calls == [discover.greenhouse_list_url("exampleco")]
