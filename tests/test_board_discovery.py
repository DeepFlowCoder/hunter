"""HTTP stays fake; the end-to-end measurement uses only the alert/ATS fixtures."""
import contextlib
from email.message import Message
import io
import json
from pathlib import Path
import sqlite3
import urllib.parse
import urllib.request
import urllib.response

import pytest

from tooling import board_discovery as boards
from tooling import discover, linkedin_alerts as li, triage
from tests.support_discover import FIXTURES, TODAY, fake_client
from tests.support_linkedin_alerts import _eml
from tests.support_triage import make_profile


def _response(payload):
    return 200, {}, json.dumps(payload).encode()


def _fixture_response(name):
    return 200, {}, (Path(FIXTURES) / name).read_bytes()


def _identity_responses():
    return {
        "https://boards-api.greenhouse.io/v1/boards/exampleco": _response({"name": "Example Co"}),
        "https://jobs.lever.co/samplecorp/": (200, {}, b"<title>SampleCorp</title>"),
        "https://jobs.ashbyhq.com/demoorg": (200, {}, b"<title>DemoOrg Jobs</title>"),
    }


@pytest.mark.parametrize("company,source,token", [
    ("Example Co", "greenhouse", "exampleco"),
    ("SampleCorp", "lever", "samplecorp"),
    ("DemoOrg S.L.", "ashby", "demoorg"),
])
def test_finds_and_caches_verified_boards_without_targets(company, source, token):
    calls = []
    resolver = li.Resolver([], fake_client(calls, overrides=_identity_responses()), today=TODAY)
    roles = resolver.roles_for(company)
    assert roles and all(r.source == source and r.board == token for r in roles)
    count = len(calls)
    assert resolver.roles_for(company) is roles
    assert len(calls) == count  # one company per run, including several cards

    # A new process/run fetches just the confirmed identity and board, not candidates.
    calls.clear()
    again = li.Resolver([], fake_client(calls, overrides=_identity_responses()), today=TODAY)
    assert again.roles_for(company)
    assert len(calls) == 2
    with contextlib.closing(sqlite3.connect(boards.CACHE_PATH)) as con:
        assert con.execute("SELECT ats,token FROM boards").fetchall() == [(source, token)]


@pytest.mark.parametrize("company,token", [("New Company", "new-company"),
                                            ("New Company", "new_company"),
                                            ("DemoOrg S.L.", "DemoOrg")])
def test_obvious_slug_variants_and_case_sensitive_ashby(company, token):
    overrides = {
        f"https://jobs.ashbyhq.com/{token}": (200, {}, f"<title>{company} Jobs</title>".encode()),
        discover.ashby_url(token): _fixture_response("ashby_job_board.json"),
    }
    resolver = li.Resolver([], fake_client(overrides=overrides), today=TODAY)
    assert resolver.roles_for(company)[0].board == token


@pytest.mark.parametrize("payload", [b"<title>Other Company Jobs</title>",
                                     b"<title>DemoOrg Partner Jobs</title>",
                                     b"<h1>DemoOrg</h1>", b"<title>Jobs</title>"])
def test_slug_or_body_mention_is_not_company_identity(payload):
    calls = []
    responses = {"https://jobs.ashbyhq.com/demoorg": (200, {}, payload)}
    assert li.Resolver([], fake_client(calls, overrides=responses), today=TODAY).roles_for("DemoOrg") is None
    assert discover.ashby_url("demoorg") not in calls


def test_greenhouse_identity_mismatch_is_rejected():
    calls = []
    responses = {"https://boards-api.greenhouse.io/v1/boards/exampleco": _response({"name": "Another Co"})}
    assert li.Resolver([], fake_client(calls, overrides=responses), today=TODAY).roles_for("Example Co") is None
    assert discover.greenhouse_url("exampleco") not in calls


def test_negative_result_is_retried_only_after_seven_days():
    calls = []
    assert li.Resolver([], fake_client(calls), today="2026-12-01").roles_for("Absent Co") is None
    assert calls
    calls.clear()
    assert li.Resolver([], fake_client(calls), today="2026-12-07").roles_for("Absent Co, Inc.") is None
    assert not calls  # same normalized name, six days later
    assert li.Resolver([], fake_client(calls), today="2026-12-08").roles_for("Absent Co") is None
    assert calls
    with contextlib.closing(sqlite3.connect(boards.CACHE_PATH)) as con:
        assert con.execute("SELECT ats,token,checked_on FROM boards").fetchone() == (None, None, "2026-12-08")


def test_host_outage_does_not_multiply_retries_by_candidate_or_company():
    calls = []

    def opener(url, timeout):
        calls.append(url)
        return 503, {}, b""

    client = discover.PoliteClient(opener=opener, sleep=lambda s: None, min_interval=0)
    resolver = li.Resolver([], client, today=TODAY)
    assert resolver.roles_for("Unavailable Company") is None
    assert len(calls) == 3 * (discover.RETRIES + 1)
    count = len(calls)
    assert resolver.roles_for("Another Company") is None
    assert len(calls) == count


def test_oversized_identity_response_stops_speculative_probes_for_that_provider(monkeypatch):
    bodies = {urllib.parse.urlsplit(url).netloc: body for url, (_, _, body) in _identity_responses().items()}
    monkeypatch.setattr(discover, "MAX_RESPONSE_BYTES", min(map(len, bodies.values())) - 1)
    hosts = []

    def open_response(self, request, *, timeout):
        hosts.append(request.host)
        return urllib.response.addinfourl(io.BytesIO(bodies[request.host]), Message(), request.full_url, 200)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", open_response)
    resolver = li.Resolver([], discover.PoliteClient(min_interval=0), today=TODAY, dry_run=True)
    for company in ("Example Co", "DemoOrg S.L."):
        assert resolver.roles_for(company) is None
    assert sorted(hosts) == sorted(bodies)


def test_cached_identity_is_rechecked_and_outage_does_not_erase_board():
    good = _identity_responses()
    assert li.Resolver([], fake_client(overrides=good), today=TODAY).roles_for("SampleCorp")
    for responses in ({}, {**good, "https://jobs.lever.co/samplecorp/": (200, {}, b"<title>Other</title>")}):
        calls = []
        resolver = li.Resolver([], fake_client(calls, overrides=responses), today=TODAY)
        assert resolver.roles_for("SampleCorp") is None
        assert calls == ["https://jobs.lever.co/samplecorp/"]
    assert li.Resolver([], fake_client(overrides=good), today=TODAY).roles_for("SampleCorp")


def test_verified_board_is_cached_even_when_postings_temporarily_fail():
    responses = {**_identity_responses(), discover.lever_url("samplecorp"): (503, {}, b"")}
    resolver = li.Resolver([], fake_client(overrides=responses), today=TODAY)
    assert resolver.roles_for("SampleCorp") is None
    assert resolver.failed[0]["ats"] == "lever"
    calls = []
    assert li.Resolver([], fake_client(calls, overrides=_identity_responses()), today=TODAY).roles_for("SampleCorp")
    assert calls == ["https://jobs.lever.co/samplecorp/", discover.lever_url("samplecorp")]


def test_dry_run_never_creates_or_updates_the_cache():
    path = Path(boards.CACHE_PATH)
    assert li.Resolver([], fake_client(overrides=_identity_responses()), today=TODAY,
                       dry_run=True).roles_for("SampleCorp")
    assert not path.exists()
    assert li.Resolver([], fake_client(), today=TODAY).roles_for("Absent") is None
    before = path.read_bytes()
    assert li.Resolver([], fake_client(overrides=_identity_responses()), today=TODAY,
                       dry_run=True).roles_for("DemoOrg")
    assert path.read_bytes() == before


def test_ingest_discovers_unknown_company_and_keeps_the_score_gate(env, tmp_path):
    s = li.run([_eml()], targets_path=str(tmp_path / "missing.yaml"), today=TODAY,
               client=fake_client(overrides=_identity_responses()))
    assert s["resolved"] == 1  # DemoOrg; the regional SampleCorp spelling is not an alias
    assert s["needs_jd"] == 4
    assert (env.opps / "DemoOrg-S-L_Head-of-Operations" / "JD.md").is_file()
    with contextlib.closing(sqlite3.connect(env.db)) as con:
        assert con.execute("SELECT COUNT(*) FROM opportunities WHERE status='To Apply'").fetchone()[0] == 0


def test_fixture_database_before_after_measurement(env, tmp_path):
    # Four real fixture cards, saved without JDs as the old unknown-company path did.
    cards, _ = li.parse(_eml())
    discover.ingest([li.card_role(c, c["company"]) for c in cards[:4]], today=TODAY)
    before = triage.run_daily(make_profile())
    assert (len(before["needs_jd"]), len(before["scored"])) == (4, 0)
    targets = tmp_path / "missing.yaml"
    responses = {
        **_identity_responses(),
        "https://jobs.lever.co/samplecorpmexico/": (200, {}, "<title>SampleCorp México</title>".encode()),
        discover.lever_url("samplecorpmexico"): _fixture_response("lever_postings.json"),
    }
    dry = li.resolve_pending(targets_path=str(targets), today=TODAY, dry_run=True,
                             client=fake_client(overrides=responses))
    assert len(dry["resolved"]) == 2
    assert not Path(boards.CACHE_PATH).exists()
    assert len(triage.run_daily(make_profile())["needs_jd"]) == 4

    calls = []
    result = li.resolve_pending(targets_path=str(targets), today=TODAY,
                                client=fake_client(calls, overrides=responses))
    assert len(result["resolved"]) == 2 and result["still_needs_jd"] == 2
    after = triage.run_daily(make_profile())
    assert len(after["needs_jd"]) == 2 and len(after["scored"]) == 2
    assert {r["company"] for r in after["needs_jd"]} == {"Example Co", "Fictional Startup"}
    assert not targets.exists()  # discovery never follows the company for the person
    assert all(not discover.is_never_fetch(url) for url in calls)
    assert not li.resolve_pending(targets_path=str(targets), today=TODAY,
                                  client=fake_client(overrides=responses))["resolved"]
    print(f"fixture measurement: needs_jd {len(before['needs_jd'])} -> {len(after['needs_jd'])}; "
          f"scored {len(before['scored'])} -> {len(after['scored'])}; resolved {len(result['resolved'])}")


def test_discovered_postings_use_the_existing_location_disambiguation():
    responses = _identity_responses()
    resolver = li.Resolver([], fake_client(overrides=responses), today=TODAY)
    roles = resolver.roles_for("SampleCorp")
    # Two postings of the same title, only one shares the alert's location.
    duplicate = discover.Role("lever", "SampleCorp", "samplecorp", "different", "Operations Manager",
                              location="Madrid, Spain", description="Different office.")
    assert li.find_posting({"title": "Operations Manager", "location": "Mexico City"},
                           roles + [duplicate]).external_id != "different"
    duplicate.location = "Mexico City"
    assert li.find_posting({"title": "Operations Manager", "location": "Mexico City"},
                           roles + [duplicate]) is None


def test_pending_manual_role_resolves_without_inventing_linkedin_metadata(env, tmp_path):
    role = discover.Role("manual", "SampleCorp", "capture", "manual-1", "Operations Manager",
                         location="Mexico City", url="https://careers.example/role", meta={"needs_jd": True})
    discover.ingest([role], today=TODAY)
    result = li.resolve_pending(targets_path=str(tmp_path / "missing.yaml"), today=TODAY,
                                client=fake_client(overrides=_identity_responses()))
    assert len(result["resolved"]) == 1 and result["still_needs_jd"] == 0
    folder = env.opps / "SampleCorp_Operations-Manager"
    assert "Own the operations roadmap" in (folder / "JD.md").read_text()
    assert "LinkedIn" not in (folder / "JD.md").read_text()
    assert not (folder / "linkedin.json").exists()
    assert "JD resolved from lever board samplecorp" in (folder / "README.md").read_text()


def test_jd_pasted_while_board_is_loading_is_preserved(env, tmp_path):
    card = li.parse(_eml())[0][0]
    discover.ingest([li.card_role(card, card["company"])], today=TODAY)
    folder = env.opps / "DemoOrg-S-L_Head-of-Operations"
    http = fake_client(overrides=_identity_responses())
    fetch = http.get_json

    def get_json(url):
        if url == discover.ashby_url("demoorg"):
            (folder / "JD.md").write_text("Human supplied description during the fetch.")
        return fetch(url)

    http.get_json = get_json
    result = li.resolve_pending(targets_path=str(tmp_path / "missing.yaml"), today=TODAY, client=http)
    assert result["resolved"] == []
    assert (folder / "JD.md").read_text() == "Human supplied description during the fetch."


@pytest.mark.parametrize("destination", ["https://www.linkedin.com/jobs/view/123/",
                                         "https://unrelated.example/jobs",
                                         "https://jobs.lever.co/other/"])
def test_real_transport_does_not_follow_redirects(monkeypatch, destination):
    calls = []
    build = urllib.request.build_opener

    class FakeHTTPS(urllib.request.HTTPSHandler):
        def https_open(self, req):
            calls.append(req.full_url)
            headers = Message()
            headers["Location"] = destination
            response = urllib.response.addinfourl(io.BytesIO(b""), headers, req.full_url, 302)
            response.msg = "Found"
            return response

    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: build(*handlers, FakeHTTPS()))
    client = discover.PoliteClient(retries=0)
    with pytest.raises(discover.FetchError, match="HTTP 302"):
        client.get_text("https://jobs.lever.co/samplecorp/")
    assert calls == ["https://jobs.lever.co/samplecorp/"]


def test_shared_client_limits_response_size_with_fake_http():
    client = discover.PoliteClient(opener=lambda url, timeout: (200, {}, b"x" * (discover.MAX_RESPONSE_BYTES + 1)))
    with pytest.raises(discover.FetchError, match="size limit"):
        client.get_text("https://jobs.ashbyhq.com/Example")
