import datetime as dt
import json
import os
import sqlite3

import pytest

from tooling import discover
from tooling import linkedin_alerts as li
from tooling import triage
from tests.test_discover import FIXTURES, TODAY, env, fake_client  # noqa: F401 (env is a fixture)
from tests.test_state_file import unreadable
from tests.test_triage import make_profile

TOKEN_MARKERS = ("otpToken", "midToken", "midSig", "trackingId", "trk=", "refId", "FAKE")

TARGETS_YAML = """
linkedin:
  title_exclude: ["engineer"]
targets:
  - {company: "Example Co", ats: greenhouse, token: "exampleco"}
  - {company: "SampleCorp", ats: lever, token: "samplecorp", aliases: ["SampleCorp México"]}
  - {company: "DemoOrg", ats: ashby, token: "demoorg"}
"""


def _eml():
    with open(os.path.join(FIXTURES, "linkedin_alert.eml"), "rb") as f:
        return f.read()


@pytest.fixture
def li_env(env, tmp_path):
    p = tmp_path / "targets-li.yaml"
    p.write_text(TARGETS_YAML, encoding="utf-8")
    env.targets = str(p)
    return env


def _rows(env, sql, params=()):
    con = sqlite3.connect(env.db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _no_tokens(text):
    return not any(m in text for m in TOKEN_MARKERS)


# ---- parsing ----

def test_parses_the_alert_email_into_token_free_cards():
    cards, skipped = li.parse(_eml())

    assert [c["job_id"] for c in cards] == [f"410000000{i}" for i in range(1, 6)]
    assert skipped == 1  # the "View job" block without a job id is dropped, not guessed
    c = cards[0]
    assert (c["title"], c["company"], c["location"], c["workplace"]) == (
        "Head of Operations", "DemoOrg S.L.", "Madrid, Community of Madrid, Spain", "hybrid")
    assert c["url"] == "https://www.linkedin.com/jobs/view/4100000001/"
    assert c["badges"] == ["2 company alumni"] and c["signals"] == ["2 company alumni"]
    assert c["alert"] == "program manager in Mexico City"
    assert cards[1]["company"] == "SampleCorp México"  # quoted-printable decoded
    assert cards[2]["workplace"] == "remote" and cards[2]["location"] == "United States"
    assert cards[3]["badges"] == ["Top applicant", "Easy Apply"] and cards[3]["signals"] == []
    assert _no_tokens(json.dumps(cards))


def test_pasted_raw_message_and_plain_body_parse_the_same():
    raw = _eml().decode("ascii")
    body = li.body_text(_eml())

    assert li.parse(raw) == li.parse(_eml())
    assert li.parse(body.replace("\n", "\r\n")) == li.parse(_eml())


def test_message_without_plain_part_yields_nothing():
    raw = (b"From: jobalerts-noreply@linkedin.com\r\nMIME-Version: 1.0\r\n"
           b"Content-Type: text/html; charset=utf-8\r\n\r\n<p>View job: x</p>\r\n")

    assert li.parse(raw) == ([], 0)


# Regression: 2026-12-01 report, 8 of 37 ingested rows carried the alert header
# as the title and the real title as the company. Synthetic fixtures only.
def test_a_card_prefixed_with_the_job_alert_header_keeps_its_real_fields():
    with open(os.path.join(FIXTURES, "linkedin_alert_header_card.eml"), "rb") as f:
        cards, skipped = li.parse(f.read())

    assert [(c["title"], c["company"], c["location"]) for c in cards] == [
        ("Principal - Consulting", "Invented Partners S.A.", "Mexico City, Mexico"),
        ("Senior Manager, Strategy & Operations", "Placeholder Group Ltd.", "Madrid, Spain")]
    assert cards[0]["job_id"] == "4200000001"
    assert cards[0]["alert"] == "program manager in Mexico City"
    assert cards[1]["workplace"] == "hybrid" and cards[1]["badges"] == ["Actively recruiting"]
    assert skipped == 1  # the header-only block with a bare link is not a card
    assert _no_tokens(json.dumps(cards))


def test_a_card_prefixed_with_the_personal_update_header_keeps_its_real_fields():
    with open(os.path.join(FIXTURES, "linkedin_alert_personal_update.eml"), "rb") as f:
        cards, skipped = li.parse(f.read())

    assert [(c["title"], c["company"], c["location"]) for c in cards] == [
        ("AI Program Manager (m/f/d)", "Synthetic Labs GmbH", "Berlin, Germany")]
    assert cards[0]["workplace"] == "remote" and cards[0]["signals"] == ["2 company alumni"]
    assert cards[0]["alert"] == "AI program manager"
    assert skipped == 1  # header plus a link without a job id stays dropped
    assert _no_tokens(json.dumps(cards))


@pytest.mark.parametrize("url,job_id", [
    ("https://www.linkedin.com/comm/jobs/view/4100000001/?otpToken=x", "4100000001"),
    ("https://www.linkedin.com/jobs/view/program-manager-at-acme-4100000009?trk=a", "4100000009"),
    ("https://www.linkedin.com/jobs/search/?currentJobId=4100000007&otpToken=y", "4100000007"),
    ("https://www.linkedin.com/comm/x?trk=eml-job_card-jobcard_body_jobid_4100000008", "4100000008"),
    ("https://www.linkedin.com/comm/jobs/search?otpToken=nope", None),
])
def test_job_id_comes_from_the_path_or_tracking(url, job_id):
    assert li.job_id_from_url(url) == job_id


@pytest.mark.parametrize("name,norm", [
    ("DemoOrg S.L.", "demoorg"), ("Acme, Inc.", "acme"), ("Kavak S.A.P.I. de C.V.", "kavak"),
    ("Grupo Bimbo, S.A.B. de C.V.", "grupo bimbo"), ("Ernst & Young", "ernst and young"),
    ("Accenture México", "accenture mexico"),
])
def test_company_names_normalize_legal_forms_and_accents(name, norm):
    assert li.norm_company(name) == norm


# ---- never touch linkedin.com ----

@pytest.mark.parametrize("url", ["https://www.linkedin.com/jobs/view/1/", "http://linkedin.com/x",
                                 "https://mx.linkedin.com/jobs", "https://lnkd.in/abc"])
def test_polite_client_refuses_linkedin_without_a_request(url):
    calls = []
    client = fake_client(calls)

    with pytest.raises(discover.FetchError, match="never fetched"):
        client.get_text(url)
    assert calls == []


def test_lookalike_hosts_are_not_refused():
    assert not discover.is_never_fetch("https://notlinkedin.com/x")
    assert not discover.is_never_fetch("https://boards-api.greenhouse.io/v1/boards/x/jobs")


# ---- run: resolve from boards, else needs JD ----

def test_run_resolves_known_targets_and_marks_the_rest_needs_jd(li_env):
    calls = []

    s = li.run([_eml()], targets_path=li_env.targets, client=fake_client(calls), today=TODAY)

    assert all("linkedin" not in u for u in calls)
    # Known boards once each, plus identity probes for the unknown company.
    assert sorted(u for u in calls if "?" in u) == sorted([
        discover.greenhouse_url("exampleco"), discover.lever_url("samplecorp"), discover.ashby_url("demoorg")])
    assert any("fictionalstartup" in u for u in calls)
    assert (s["cards"], s["filtered"], s["resolved"], s["needs_jd"], s["unparsed"]) == (5, 1, 2, 2, 1)
    new = {(r["company"], r["title"]): r for r in s["new"]}
    assert set(new) == {("DemoOrg", "Head of Operations"), ("SampleCorp", "Operations Manager"),
                        ("Example Co", "Senior Program Manager, Operations"),
                        ("Fictional Startup", "Program Manager, Marketplace")}

    demo = li_env.opps / new[("DemoOrg", "Head of Operations")]["folder"]
    jd = (demo / "JD.md").read_text(encoding="utf-8")
    assert "- **Source:** linkedin (board `alert`, id `4100000001`)" in jd
    assert "- **LinkedIn:** https://www.linkedin.com/jobs/view/4100000001/" in jd
    assert "- **JD resolved from:** ashby board demoorg" in jd
    assert "Build the operations function" in jd  # the board's full JD
    assert "alumni" not in jd and "program manager in Mexico City" not in jd  # unscored metadata
    meta = json.loads((demo / "linkedin.json").read_text(encoding="utf-8"))
    assert meta["signals"] == ["2 company alumni"] and meta["company_as_posted"] == "DemoOrg S.L."

    # Example Co posts two same-titled roles: ambiguous, so no guess
    ex = li_env.opps / new[("Example Co", "Senior Program Manager, Operations")]["folder"]
    assert not (ex / "JD.md").exists() and new[("Example Co", "Senior Program Manager, Operations")]["needs_jd"]
    readme = (ex / "README.md").read_text(encoding="utf-8")
    assert "needs JD (paste it in the app)" in readme
    assert "Application: https://www.linkedin.com/jobs/view/4100000003/" in readme

    for p in li_env.opps.rglob("*"):
        if p.is_file():
            assert _no_tokens(p.read_text(encoding="utf-8")), p
    urls = {u for (u,) in _rows(li_env, "SELECT url FROM opportunities")}
    assert "https://www.linkedin.com/jobs/view/4100000004/" in urls
    assert all(_no_tokens(u) for u in urls)
    notes = [n for (n,) in _rows(li_env, "SELECT notes_raw FROM opportunities")]
    assert notes and not any(triage._detect_warm(n) for n in notes)
    assert _rows(li_env, "SELECT source, board, external_id FROM discovered WHERE external_id='4100000004'") == [
        ("linkedin", "alert", "4100000004")]


def test_triage_scores_resolved_roles_and_lists_needs_jd(li_env):
    li.run([_eml()], targets_path=li_env.targets, client=fake_client(), today=TODAY)

    d = triage.run_daily(make_profile(), n=10)

    assert {r["title"] for r in d["scored"]} == {"Head of Operations", "Operations Manager"}
    assert {r["url"] for r in d["needs_jd"]} == {"https://www.linkedin.com/jobs/view/4100000003/",
                                                 "https://www.linkedin.com/jobs/view/4100000004/"}


def test_a_repeated_alert_costs_no_request(li_env):
    li.run([_eml()], targets_path=li_env.targets, client=fake_client(), today=TODAY)
    calls = []

    s = li.run([_eml()], targets_path=li_env.targets, client=fake_client(calls), today=TODAY)

    assert calls == [] and s["new"] == [] and s["known"] == 4


def test_roles_the_ats_already_brought_are_duplicates(li_env):
    discover.run(li_env.targets, client=fake_client(), today=TODAY)
    calls = []

    s = li.run([_eml()], targets_path=li_env.targets, client=fake_client(calls), today=TODAY)

    titles = {r["title"] for r in s["new"]}
    assert "Head of Operations" not in titles and "Operations Manager" not in titles
    assert discover.ashby_url("demoorg") not in calls and discover.lever_url("samplecorp") not in calls


def test_a_failed_board_leaves_the_role_needing_jd(li_env):
    fail = {discover.ashby_url("demoorg"): (404, {}, b"{}")}

    s = li.run([_eml()], targets_path=li_env.targets, client=fake_client(overrides=fail), today=TODAY)

    assert s["board_failed"] == [{"company": "DemoOrg", "ats": "ashby", "board": "demoorg", "error": "HTTP 404"}]
    demo = [r for r in s["new"] if r["company"] == "DemoOrg"]
    assert demo and demo[0]["needs_jd"]


def test_without_targets_unverified_boards_leave_every_card_needing_jd(env, tmp_path):
    calls = []

    s = li.run([_eml()], targets_path=str(tmp_path / "absent.yaml"), client=fake_client(calls), today=TODAY)

    assert calls and all(not discover.is_never_fetch(u) for u in calls)
    assert s["resolved"] == 0 and s["needs_jd"] == 5


def test_dry_run_writes_nothing(li_env):
    s = li.run([_eml()], targets_path=li_env.targets, client=fake_client(), today=TODAY, dry_run=True)

    assert len(s["new"]) == 4
    assert not li_env.opps.exists()
    assert not (li_env.reports / f"{TODAY}-linkedin.json").exists()


def test_inbox_reads_eml_and_txt(tmp_path):
    (tmp_path / "a.eml").write_bytes(_eml())
    (tmp_path / "b.txt").write_text(li.body_text(_eml()), encoding="utf-8")
    (tmp_path / "ignored.pdf").write_bytes(b"%PDF")

    cards, skipped = li.cards_from_raws(li.read_inputs(inbox=str(tmp_path)))

    assert len(cards) == 5 and skipped == 2


def test_triage_score_refuses_a_linkedin_url(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(triage.urllib.request, "urlopen", boom)

    with pytest.raises(SystemExit, match="never fetched"):
        triage.fetch_url("https://www.linkedin.com/jobs/view/4100000001/")


# ---- resolve: retry JD resolution for roles already in "needs JD" ----

def _set_status(env, url, status):
    con = sqlite3.connect(env.db)
    try:
        con.execute("UPDATE opportunities SET status=? WHERE url=?", (status, url))
        con.commit()
    finally:
        con.close()


def test_resolve_attaches_the_jd_once_the_board_recovers(li_env):
    fail = {discover.ashby_url("demoorg"): (404, {}, b"{}")}
    li.run([_eml()], targets_path=li_env.targets, client=fake_client(overrides=fail), today=TODAY)
    folder = li_env.opps / "DemoOrg_Head-of-Operations"
    assert not (folder / "JD.md").exists()

    calls = []
    s = li.resolve_pending(targets_path=li_env.targets, client=fake_client(calls), today=TODAY)

    assert all("linkedin" not in u for u in calls)
    # only boards of pending rows whose company is a target are fetched
    assert sorted(calls) == sorted([discover.ashby_url("demoorg"), discover.greenhouse_url("exampleco")])
    assert s["pending"] == 3 and s["still_needs_jd"] == 2
    assert s["resolved"] == [{"company": "DemoOrg", "title": "Head of Operations",
                              "url": "https://www.linkedin.com/jobs/view/4100000001/",
                              "resolved_from": "ashby board demoorg, id 7d9e1a2b-2222-4c3d-8e9f-000000000001"}]
    jd = (folder / "JD.md").read_text(encoding="utf-8")
    assert "Build the operations function" in jd and _no_tokens(jd)
    assert "- **JD resolved from:** ashby board demoorg" in jd
    assert "- **LinkedIn:** https://www.linkedin.com/jobs/view/4100000001/" in jd
    meta = json.loads((folder / "linkedin.json").read_text(encoding="utf-8"))
    assert meta["resolved_from"].startswith("ashby board demoorg")
    assert meta["signals"] == ["2 company alumni"]  # the rest of the metadata is kept
    assert "JD resolved from ashby board demoorg" in (folder / "README.md").read_text(encoding="utf-8")

    d = triage.run_daily(make_profile(), n=10)  # the triage pass that follows scores it
    assert "Head of Operations" in {r["title"] for r in d["scored"]}

    calls = []
    s = li.resolve_pending(targets_path=li_env.targets, client=fake_client(calls), today=TODAY)
    assert s["resolved"] == [] and s["pending"] == 2
    assert discover.ashby_url("demoorg") not in calls  # resolved rows are not re-fetched


def test_resolve_never_merges_over_unreadable_alert_facts_and_sets_a_corrupt_file_aside(li_env):
    """The private-file rule (`state_file`): an unreadable linkedin.json is never overwritten and its
    role stays pending; a corrupt one is kept beside it with its date before the resolved facts are saved."""
    fail = {discover.ashby_url("demoorg"): (404, {}, b"{}")}
    li.run([_eml()], targets_path=li_env.targets, client=fake_client(overrides=fail), today=TODAY)
    folder = li_env.opps / "DemoOrg_Head-of-Operations"
    meta = folder / "linkedin.json"
    earlier = meta.read_bytes()

    with unreadable(meta):
        s = li.resolve_pending(targets_path=li_env.targets, client=fake_client(), today=TODAY)
    assert s["resolved"] == [] and s["still_needs_jd"] == 3
    assert not (folder / "JD.md").exists() and meta.read_bytes() == earlier

    meta.write_text('{"signals": ', encoding="utf-8")
    s = li.resolve_pending(targets_path=li_env.targets, client=fake_client(), today=TODAY)
    assert [r["company"] for r in s["resolved"]] == ["DemoOrg"]
    assert (folder / f"linkedin.json.corrupt-{dt.date.today().isoformat()}").read_text(encoding="utf-8") == '{"signals": '
    assert json.loads(meta.read_text(encoding="utf-8"))["resolved_from"].startswith("ashby board demoorg")
    assert (meta.stat().st_mode & 0o777) == 0o600 and (folder / "JD.md").exists()


def test_resolve_never_guesses_on_an_ambiguous_or_unknown_company(li_env):
    li.run([_eml()], targets_path=li_env.targets, client=fake_client(), today=TODAY)

    calls = []
    s = li.resolve_pending(targets_path=li_env.targets, client=fake_client(calls), today=TODAY)

    # Example Co posts two same-titled roles: ambiguous. Fictional Startup is not a target.
    assert calls == [discover.greenhouse_url("exampleco")]
    assert s["pending"] == 2 and s["resolved"] == [] and s["still_needs_jd"] == 2
    assert not (li_env.opps / "Example-Co_Senior-Program-Manager-Operations" / "JD.md").exists()
    assert not (li_env.opps / "Fictional-Startup_Program-Manager-Marketplace" / "JD.md").exists()


def test_resolve_skips_rows_already_decided(li_env):
    fail = {discover.ashby_url("demoorg"): (404, {}, b"{}")}
    li.run([_eml()], targets_path=li_env.targets, client=fake_client(overrides=fail), today=TODAY)
    _set_status(li_env, "https://www.linkedin.com/jobs/view/4100000001/", "Skipped")

    calls = []
    s = li.resolve_pending(targets_path=li_env.targets, client=fake_client(calls), today=TODAY)

    assert discover.ashby_url("demoorg") not in calls  # a decided row is not retried
    assert s["pending"] == 2 and s["resolved"] == []
    assert not (li_env.opps / "DemoOrg_Head-of-Operations" / "JD.md").exists()


def test_resolve_dry_run_writes_nothing(li_env):
    fail = {discover.ashby_url("demoorg"): (404, {}, b"{}")}
    li.run([_eml()], targets_path=li_env.targets, client=fake_client(overrides=fail), today=TODAY)

    s = li.resolve_pending(targets_path=li_env.targets, client=fake_client(), today=TODAY, dry_run=True)

    assert len(s["resolved"]) == 1
    assert not (li_env.opps / "DemoOrg_Head-of-Operations" / "JD.md").exists()


def test_resolve_without_targets_probes_boards_without_guessing(li_env, tmp_path):
    li.run([_eml()], targets_path=li_env.targets, client=fake_client(), today=TODAY)
    calls = []

    s = li.resolve_pending(targets_path=str(tmp_path / "absent.yaml"), client=fake_client(calls), today=TODAY)

    assert calls and all(not discover.is_never_fetch(u) for u in calls)
    assert s["resolved"] == [] and s["pending"] == 2
