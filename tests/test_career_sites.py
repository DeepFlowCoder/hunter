"""Public search contract tests: all HTTP and waits are injected, never live."""
from datetime import datetime, timezone
import json

import pytest
import yaml

from tooling import career_sites as sites, discover, sources
from tests.support_own_site import target, client_for
from tests.support_career_sites import http_client


PATH = "/job/Madrid/AI-Consultant_R123"
FACETS = [{"facetParameter": "locationMainGroup", "values": [
    {"facetParameter": "locationCountry", "descriptor": "Country", "values": [
        {"descriptor": "Spain", "id": "es"}, {"descriptor": "Mexico", "id": "mx"},
        {"descriptor": "United States", "id": "us"}]}]}]


def wd_page(paths=(PATH,), total=None, facets=FACETS):
    return {"total": len(paths) if total is None else total, "facets": facets,
            "jobPostings": [{"title": "AI Consultant", "externalPath": p, "locationsText": "2 Locations"}
                            for p in paths]}


def wd_detail(**overrides):
    return {"jobPostingInfo": {"jobReqId": "R123", "title": "AI Consultant",
            "location": "Spain - Madrid", "additionalLocations": ["Mexico City"],
            "country": {"descriptor": "Spain"}, "remoteType": "Hybrid",
            "startDate": "2026-12-01", "jobDescription": "<p>Build AI solutions.</p>", **overrides}}


@pytest.mark.parametrize("board", [b for b in sites.WORKDAY if b != "banamex"])
def test_workday_country_facets_post_details_and_normalization(board):
    base = sites.workday_base(board)

    def respond(url, body):
        if body is not None:
            assert url == base + "/jobs"
            assert body == {"limit": 20, "offset": 0, "searchText": "",
                            "appliedFacets": {} if len(calls) == 1 else {"locationCountry": ["es", "mx"]}}
            return wd_page()
        assert url == base + PATH
        return wd_detail()

    client, calls, sleeps = http_client(respond)
    t = target(board, ["Madrid", "CDMX"], location_include=["Madrid"])
    roles = discover.fetch_target(client, t)
    assert len(roles) == 1
    r = roles[0]
    assert (r.source, r.board, r.external_id) == ("own-site", board, "R123")
    assert r.description == "Build AI solutions." and r.posted_at == "2026-12-01"
    assert r.remote is False and r.workplace == "hybrid" and r.comp is None
    assert r.url == f"https://{sites.WORKDAY[board][0]}/en-US/{sites.WORKDAY[board][2]}{PATH}"
    assert "Mexico City" in r.location and r.meta == t["meta"]
    assert sleeps == [1, 1] and all(c[2] == discover.TIMEOUT for c in calls)


def test_workday_pages_actual_offsets_dedup_and_secondary_locations():
    path2 = "/job/Mexico/AI-Consultant_R124"
    def respond(url, body):
        if body is not None:
            return wd_page([PATH] if body["offset"] == 0 else [PATH, path2], total=3, facets=[])
        return wd_detail(jobReqId="R124" if url.endswith(path2) else "R123",
                         location="London, UK", country={"descriptor": "United Kingdom"},
                         additionalLocations=["Mexico City, Mexico"])
    client, calls, _ = http_client(respond)
    roles = discover.fetch_target(client, target("bbva", ["CDMX"]))
    assert [r.external_id for r in roles] == ["R123", "R124"]
    assert [body["offset"] for _, body, _ in calls if body is not None] == [0, 1]


def test_banamex_shared_workday_tenant_requires_employer_in_title():
    paths = [PATH, "/job/Madrid/Citi-AI_R124"]
    def respond(url, body):
        if body is not None:
            assert body["searchText"] == "Banamex"
            payload = wd_page(paths, facets=[])
            payload["jobPostings"][0]["title"] = "Banamex AI Consultant"
            return payload
        assert url.endswith(PATH)
        return wd_detail(title="Banamex AI Consultant")
    client, calls, _ = http_client(respond)
    roles = discover.fetch_target(client, target("banamex", ["Madrid"]))
    assert len(roles) == 1 and roles[0].board == "banamex" and len(calls) == 2


@pytest.mark.parametrize("filters,expected", [
    ({"title_include": ["designer"]}, 0), ({"title_exclude": ["consultant"]}, 0),
    ({"location_include": ["Barcelona"]}, 1), ({}, 1),
])
def test_workday_filters_and_unknown_remote(filters, expected):
    client, calls, _ = http_client(lambda u, b: wd_page(facets=[]) if b is not None else wd_detail())
    assert discover.fetch_target(client, target("sanofi", ["Remote Spain"], **filters)) == []
    assert sum(body is None for _, body, _ in calls) == expected


@pytest.mark.parametrize("body,reason", [
    ({}, "jobPostings"), (wd_page(total="1"), "count"),
    (wd_page(paths=["https://www.linkedin.com/jobs/1"]), "path"),
    (wd_page(paths=["/job/%2e%2e/private"]), "path"),
    (wd_page(paths=["//other.example/job/1"]), "path"),
])
def test_workday_changed_or_unsafe_search_never_reads_detail(body, reason):
    client, calls, _ = http_client(lambda u, b: body)
    with pytest.raises(discover.FetchError, match="source changed:.*" + reason):
        discover.fetch_target(client, target("bbva"))
    assert all(b is not None for _, b, _ in calls)


def test_workday_repeated_and_truncated_pages_abort_without_ingestion(env):
    for second in (wd_page(total=2, facets=[]), wd_page(paths=[], total=2, facets=[])):
        count = [0]
        def respond(url, body):
            if body is None:
                return wd_detail()
            count[0] += 1
            return wd_page(total=2, facets=[]) if count[0] == 1 else second
        client, _, _ = http_client(respond)
        with pytest.raises(discover.FetchError, match="source changed"):
            discover.fetch_target(client, target("bbva"))
        assert not env.opps.exists()


def test_workday_failure_does_not_ingest_partial_target(env):
    with open(env.targets, "w") as stream:
        stream.write("- {company: Salesforce, ats: own-site, geos: [Madrid]}\n")
    def respond(url, body):
        if body is not None:
            return wd_page([PATH, "/job/Madrid/AI_R124"], facets=[])
        return wd_detail() if url.endswith(PATH) else {}
    client, _, _ = http_client(respond)
    summary = discover.run(env.targets, client=client)
    assert summary["new"] == [] and "source changed" in summary["failed"][0]["error"]


def test_workday_empty_board_and_search_page_cap(monkeypatch):
    client, _, _ = http_client(lambda u, b: wd_page([], facets=[]))
    assert discover.fetch_target(client, target("bbva")) == []
    monkeypatch.setattr(discover, "MAX_SEARCH_PAGES", 1)
    client, calls, _ = http_client(lambda u, b: wd_page(total=2, facets=[]) if b is not None else wd_detail())
    with pytest.raises(discover.FetchError, match="page cap"):
        discover.fetch_target(client, target("bbva"))
    assert len(calls) == 2  # first search + its detail; never fetch page 2


@pytest.mark.parametrize("board", list(sites.EIGHTFOLD))
def test_eightfold_contract_detail_geo_and_pagination(board):
    def respond(url, body):
        assert body is None
        if "position_details" in url:
            return {"status": 200, "data": {"id": 42, "name": "AI Consultant", "postedTs": 1796083200,
                    "locations": ["Madrid, Spain", "London, UK"], "jobDescription": "<p>AI delivery</p>",
                    "workLocationOption": "remote"}}
        return {"status": 200, "data": {"count": 1, "positions": [
            {"id": 42, "name": "AI Consultant", "locations": ["Spain"]}]}}
    client, calls, sleeps = http_client(respond)
    roles = discover.fetch_target(client, target(board, ["Remote Spain"]))
    assert len(roles) == 1 and roles[0].board == board and roles[0].remote is True
    assert roles[0].description == "AI delivery" and roles[0].url == f"https://{sites.EIGHTFOLD[board][0]}/careers/job/42"
    assert len(calls) == 2 and sleeps == [1]
    assert client._limits[sites.EIGHTFOLD[board][0]][1] == sites.REQUEST_CAP


def softtek_responses():
    # Two excerpts from Softtek's public Mexico listing and details; count and locations are trimmed.
    site = sites.EIGHTFOLD["softtek"]
    positions = [
        {"id": 893398295028, "name": "Fullstack Engineer Proficient", "locations": ["Mexico"], "postedTs": 1794825480},
        {"id": 893391118908, "name": "Arquitecto de soluciones SAP", "locations": ["Mexico"], "postedTs": 0.0},
    ]
    responses = {sites.eightfold_url(site, "MX"): {"status": 200, "data": {"count": 2, "positions": positions}}}
    for row, excerpt in zip(positions, ["Required – Technical Skills", "Arquitecto de Soluciones Preventa SAP"]):
        responses[sites.eightfold_url(site, None, detail=row["id"])] = {
            "status": 200, "data": {**row, "jobDescription": excerpt}}
    return responses


def test_softtek_keeps_the_whole_page_when_a_position_has_no_posting_date():
    client, _, _ = client_for(softtek_responses())
    dated, undated = discover.fetch_target(client, target("softtek", ["Mexico"]))
    assert (dated.external_id, dated.posted_at) == ("893398295028", "2026-11-16")
    assert (undated.external_id, undated.title, undated.location, undated.posted_at, undated.description) == (
        "893391118908", "Arquitecto de soluciones SAP", "Mexico", "", "Arquitecto de Soluciones Preventa SAP")


@pytest.mark.parametrize("override,reason", [
    ({"id": 893398295028}, "detail id changed"), ({"name": ""}, "invalid Microsoft job"),
    ({"locations": []}, "invalid Microsoft job"), ({"jobDescription": ""}, "missing Microsoft description"),
    ({"postedTs": False}, "invalid Microsoft date"), ({"postedTs": 1.5}, "invalid Microsoft date"),
])
def test_softtek_invalid_second_detail_rejects_the_whole_target(env, override, reason):
    responses = softtek_responses()
    second_detail = sites.eightfold_url(sites.EIGHTFOLD["softtek"], None, detail=893391118908)
    responses[second_detail]["data"].update(override)
    client, calls, _ = client_for(responses)
    with open(env.targets, "w") as stream:
        stream.write("- {company: Softtek, ats: own-site, geos: [Mexico]}\n")
    summary = discover.run(env.targets, client=client)
    assert calls[-1] == second_detail
    assert reason in summary["failed"][0]["error"]
    assert summary["new"] == [] and not env.opps.exists()


@pytest.mark.parametrize("board", ["microsoft", "mercadolibre"])
def test_other_pcsx_boards_still_reject_a_float_zero(board):
    responses = softtek_responses()
    row = responses[sites.eightfold_url(sites.EIGHTFOLD["softtek"], None, detail=893391118908)]["data"]
    client, _, _ = http_client(lambda url, _: {"status": 200, "data":
                               row if "position_details" in url else {"positions": [row], "count": 1}})
    with pytest.raises(discover.FetchError, match="invalid Microsoft date"):
        discover.fetch_target(client, target(board, ["Mexico"]))


def test_eightfold_changed_detail_and_other_cities_fail_closed():
    for detail in ({}, {"status": 200, "data": {"id": 1, "name": "AI", "locations": ["London, UK"],
                                              "jobDescription": "Build", "workLocationOption": "onsite"}}):
        client, _, _ = http_client(lambda u, b: detail if "position_details" in u else
                                   {"status": 200, "data": {"count": 1, "positions": [
                                    {"id": 1, "name": "AI", "locations": ["Spain"]}]}})
        if detail:
            assert discover.fetch_target(client, target("softtek")) == []
        else:
            with pytest.raises(discover.FetchError, match="source changed"):
                discover.fetch_target(client, target("softtek"))


RSS = '''<rss xmlns:tt="https://teamtailor.com/locations"><channel><title>Innovamat</title>
<item><title>AI Operations</title><guid>stable-id</guid>
<link>https://careers.innovamat.com/jobs/123-ai</link><description>&lt;p&gt;Build AI&lt;/p&gt;</description>
<pubDate>Mon, 30 Nov 2026 21:47:24 +0100</pubDate><remoteStatus>fully</remoteStatus>
<tt:locations><tt:location><tt:city>Madrid</tt:city><tt:country>Spain</tt:country></tt:location>
<tt:location><tt:city>Mexico City</tt:city><tt:country>Mexico</tt:country></tt:location></tt:locations>
</item></channel></rss>'''


def test_teamtailor_rss_all_locations_dates_description_and_filters():
    client, calls, _ = client_for({"https://careers.innovamat.com/jobs.rss": RSS})
    roles = discover.fetch_target(client, target("innovamat", ["CDMX"], title_include=["operations"]))
    assert len(roles) == 1
    r = roles[0]
    assert r.external_id == "stable-id" and r.posted_at == "2026-11-30" and r.description == "Build AI"
    assert r.location == "Madrid, Spain; Mexico City, Mexico" and r.remote is True
    assert calls == ["https://careers.innovamat.com/jobs.rss"]


@pytest.mark.parametrize("page", ["<html>changed</html>", RSS.replace("<rss ", "<!DOCTYPE rss><rss "),
    RSS.replace("https://careers.innovamat.com/jobs/123-ai", "https://www.linkedin.com/jobs/123"),
    RSS.replace("<tt:locations>", "<other>").replace("</tt:locations>", "</other>")])
def test_teamtailor_changed_xml_locations_and_unsafe_links(page):
    client, _, _ = client_for({"https://careers.innovamat.com/jobs.rss": page})
    with pytest.raises(discover.FetchError, match="source changed"):
        discover.fetch_target(client, target("innovamat"))


def test_clara_reuses_verified_greenhouse_and_keeps_geography():
    payload = {"jobs": [{"id": 1, "title": "AI", "location": {"name": "Mexico City, Mexico"},
                          "content": "Build AI", "absolute_url": "https://job-boards.greenhouse.io/clara/jobs/1"},
                         {"id": 2, "title": "AI", "location": {"name": "Sao Paulo, Brazil"}}]}
    client, _, _ = client_for({discover.greenhouse_url("clara"): payload})
    roles = discover.fetch_target(client, target("clara", ["CDMX"]))
    assert [(r.source, r.board, r.external_id) for r in roles] == [("greenhouse", "clara", "1")]


@pytest.mark.parametrize("board", list(sites.BAMBOOHR))
def test_bamboohr_public_list_and_details_filter_geography(board):
    base = f"https://{sites.BAMBOOHR[board]}/careers"
    def respond(url, body):
        if url.endswith("/list"):
            return {"meta": {"totalCount": 2}, "result": [
                {"id": str(i), "jobOpeningName": "AI Operations", "isRemote": None} for i in (1, 2)]}
        return {"result": {"jobOpening": {"jobOpeningShareUrl": url.removesuffix("/detail"),
                "jobOpeningStatus": "Open", "jobOpeningName": "AI Operations",
                "description": "<p>Build AI</p>", "locationType": "2", "datePosted": "2026-12-01",
                "location": {"city": "Mexico City" if "/1/" in url else "London"},
                "atsLocation": {"country": "Mexico" if "/1/" in url else "United Kingdom"}}}}
    client, calls, sleeps = http_client(respond)
    roles = discover.fetch_target(client, target(board, ["CDMX"]))
    assert len(roles) == 1 and roles[0].external_id == "1" and roles[0].board == board
    assert roles[0].description == "Build AI" and roles[0].remote is None
    assert roles[0].url == base + "/1" and roles[0].posted_at == "2026-12-01"
    assert len(calls) == 3 and sleeps == [1, 1]
    client, _, _ = http_client(respond)
    assert discover.fetch_target(client, target(board, ["Remote Mexico"])) == []


@pytest.mark.parametrize("payload", [{}, {"meta": {"totalCount": 1}, "result": []},
    {"meta": {"totalCount": 1}, "result": [{"id": "//www.linkedin.com/jobs", "jobOpeningName": "AI"}]}])
def test_bamboohr_changed_incomplete_or_unsafe_list(payload):
    client, calls, _ = http_client(lambda u, b: payload)
    with pytest.raises(discover.FetchError, match="source changed"):
        discover.fetch_target(client, target("bitso"))
    assert len(calls) == 1


def test_bamboohr_title_filter_prevents_details():
    client, calls, _ = http_client(lambda u, b: {"meta": {"totalCount": 1}, "result": [
        {"id": "1", "jobOpeningName": "Designer"}]})
    assert discover.fetch_target(client, target("bitso", title_include=["AI"])) == []
    assert len(calls) == 1


def test_workday_single_location_skips_other_city_but_multilocation_gets_detail():
    paths = ["/job/London/AI_R1", "/job/London/AI_R2"]
    def respond(url, body):
        if body is not None:
            payload = wd_page(paths, facets=[])
            payload["jobPostings"][0]["locationsText"] = "London, UK"
            return payload
        assert url.endswith(paths[1])
        return wd_detail(location="London, UK", additionalLocations=["Madrid"], country={})
    client, calls, _ = http_client(respond)
    roles = discover.fetch_target(client, target("bbva", ["Madrid"]))
    assert len(roles) == 1 and len(calls) == 2


def test_post_wire_contract_has_json_no_auth_or_redirects(monkeypatch):
    class Reply:
        status, headers = 200, {}
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, limit):
            assert limit == discover.MAX_RESPONSE_BYTES + 1
            return b'{}'
    class Opener:
        def open(self, req, timeout):
            assert req.get_method() == "POST" and json.loads(req.data) == {"offset": 0}
            assert req.get_header("Content-type") == "application/json"
            assert req.get_header("Authorization") is None and req.get_header("Cookie") is None
            assert timeout == discover.TIMEOUT
            return Reply()
    def build(handler):
        assert handler is discover._NoRedirect
        assert handler().redirect_request(None, None, 302, "", {}, "https://www.linkedin.com") is None
        return Opener()
    monkeypatch.setattr(discover.urllib.request, "build_opener", build)
    assert discover.PoliteClient().post_json("https://example.com/search", {"offset": 0}) == {}


@pytest.mark.parametrize("post", [False, True])
def test_shared_transport_limits_retries_timeouts_and_no_linkedin(post):
    responses = [(503, {}, b""), (200, {}, b'{}')]
    client, calls, sleeps = http_client(lambda u, b: responses.pop(0))
    client.restrict_host("example.com", max_requests=2)
    request = (lambda u: client.post_json(u, {"offset": 0})) if post else client.get_json
    assert request("https://example.com/search") == {}
    with pytest.raises(discover.FetchError, match="request cap"):
        request("https://example.com/detail")
    with pytest.raises(discover.FetchError, match="linkedin.com is never fetched"):
        request("https://www.linkedin.com/jobs")
    assert len(calls) == 2 and sleeps == [2]


@pytest.mark.parametrize("status", [301, 302, 307, 308, 429])
def test_post_never_follows_redirects_and_defers_rate_limited_host(status):
    client, calls, sleeps = http_client(lambda u, b: (status, {"Location": "https://www.linkedin.com/jobs",
                                                              "Retry-After": "600"}, b""))
    client.restrict_host("example.com")
    with pytest.raises(discover.FetchError, match=f"HTTP {status}"):
        client.post_json("https://example.com/search", {})
    if status == 429:
        with pytest.raises(discover.FetchError, match="Retry-After 600"):
            client.get_json("https://example.com/detail")
    assert len(calls) == 1 and sleeps == []


def test_post_size_limit():
    client, _, _ = http_client(lambda u, b: (200, {}, b"x" * (discover.MAX_RESPONSE_BYTES + 1)))
    with pytest.raises(discover.FetchError, match="size limit"):
        client.post_json("https://example.com/search", {})


def test_routes_and_reasons_need_no_private_target_changes(tmp_path):
    names = ["Amazon / AWS", "Salesforce", "BBVA", "Banco Santander", "Sanofi", "Accenture",
             "Softtek", "Mercado Libre", "Clara", "Innovamat", "Banamex/Citi", "Factorial", "Unknown"]
    path = tmp_path / "targets.yaml"
    path.write_text(yaml.safe_dump([{"company": name, "ats": "own-site"} for name in names]))
    before = path.read_bytes()
    targets, skipped = discover.load_targets(str(path))
    assert len(targets) == 11 and [s["company"] for s in skipped] == ["Factorial", "Unknown"]
    assert "Factorial ATS" in skipped[0]["reason"]
    assert "sitio propio" in skipped[1]["reason"]
    assert path.read_bytes() == before
    assert sites.board_for({"company": "Display label", "token": "bbva"}) == "bbva"


def test_teamtailor_posting_without_published_location_keeps_the_board():
    # Seen 2026-12-01: one Innovamat item had an empty <tt:locations>, failing the board.
    unlocated = ('<item><title>Sales Strategy - CDMX</title><guid>no-place</guid>'
                 '<link>https://careers.innovamat.com/jobs/124-sales</link><description>Sell</description>'
                 '<remoteStatus>none</remoteStatus><tt:locations>\n      </tt:locations></item>')
    named = ('<item><title>Operations Lead</title><guid>named</guid>'
             '<link>https://careers.innovamat.com/jobs/125-ops</link><description>Run ops</description>'
             '<remoteStatus>hybrid</remoteStatus><tt:locations><tt:location><tt:name>Barcelona, Spain</tt:name>'
             '<tt:address/><tt:zip/></tt:location></tt:locations></item>')
    feed = RSS.replace("</channel>", unlocated + named + "</channel>")
    client, calls, _ = client_for({"https://careers.innovamat.com/jobs.rss": feed})
    roles = discover.fetch_target(client, target("innovamat", ["CDMX", "Barcelona"]))
    assert [(r.external_id, r.location, r.workplace) for r in roles] == [
        ("stable-id", "Madrid, Spain; Mexico City, Mexico", "remote"),
        ("named", "Barcelona, Spain", "hybrid")]
    assert calls == ["https://careers.innovamat.com/jobs.rss"]
    empty = RSS.replace("<tt:city>Madrid</tt:city><tt:country>Spain</tt:country>", "<tt:name/>")
    client, _, _ = client_for({"https://careers.innovamat.com/jobs.rss": empty})
    with pytest.raises(discover.FetchError, match="source changed: missing Teamtailor location"):
        discover.fetch_target(client, target("innovamat"))


SANOFI = sites.workday_base("sanofi")


def sanofi_run(env, search_answers, retry_after="30"):
    """Sanofi first, Salesforce second; Sanofi's searches answer from the list."""
    with open(env.targets, "w") as stream:
        stream.write("- {company: Sanofi, ats: own-site, geos: [Madrid]}\n"
                     "- {company: Salesforce, ats: own-site, geos: [Madrid]}\n")
    answers = list(search_answers)

    def respond(url, body):
        if url.startswith(SANOFI) and body is not None:
            if answers.pop(0) == 429:
                return 429, {"Retry-After": retry_after}, b""
            return wd_page(facets=[])
        if body is not None:
            return wd_page(facets=[])
        return wd_detail(jobReqId="S1" if url.startswith(SANOFI) else "R123")

    client, calls, sleeps = http_client(respond)
    errors = []
    summary = discover.run(env.targets, client=client, on_error=lambda t, e: errors.append(t["company"]))
    searches = [i for i, (u, b, _) in enumerate(calls) if u.startswith(SANOFI) and b is not None]
    return summary, calls, sleeps, errors, searches


def test_workday_429_waits_then_retries_once_after_other_targets(env, capsys):
    summary, calls, sleeps, errors, searches = sanofi_run(env, [429, 200])
    assert summary["failed"] == [] and errors == [] and len(summary["new"]) == 2
    assert summary["retried"] == [{"company": "Sanofi", "ats": "own-site", "board": "sanofi",
                                   "error": "try later: HTTP 429 (source rate limited); Retry-After 30s",
                                   "recovered": True}]
    # The retry runs after Salesforce, and only once Retry-After has elapsed.
    assert len(searches) == 2 and any("salesforce" in u for u, _, _ in calls[:searches[1]])
    assert sum(sleeps) >= 30 and max(sleeps) <= discover.MAX_DEFERRED_WAIT
    discover._print_summary(summary)
    assert "RETRY Sanofi (own-site/sanofi): read on a deferred retry after: try later: HTTP 429" in capsys.readouterr().out


def test_workday_429_twice_reports_try_later_once_with_bounded_calls(env):
    summary, _, _, errors, searches = sanofi_run(env, [429, 429])
    assert len(searches) == 2 and errors == ["Sanofi"] and len(summary["new"]) == 1
    failure, = summary["failed"]
    assert failure["retry_at"] > 0
    assert {k: v for k, v in failure.items() if k != "retry_at"} == {
        "company": "Sanofi", "outcome": "deferred", "ats": "own-site", "board": "sanofi",
        "error": "try later: HTTP 429 (source rate limited); Retry-After 30s (after one deferred retry)"}
    assert summary["retried"][0]["recovered"] is False


def test_workday_429_with_long_retry_after_waits_for_the_next_run(env):
    summary, _, sleeps, errors, searches = sanofi_run(env, [429], retry_after="600")
    assert len(searches) == 1 and errors == ["Sanofi"] and summary["retried"] == []
    assert summary["failed"][0]["error"] == "try later: HTTP 429 (source rate limited); Retry-After 600s"
    assert max(sleeps) < 600


def test_deferred_retry_is_one_per_host_and_never_microsoft():
    client, _, sleeps = http_client(lambda u, b: (429, {}, b""))
    host = sites.WORKDAY["citi"][0]
    client.restrict_host(host)
    with pytest.raises(discover.FetchError, match="HTTP 429"):
        client.get_json(f"https://{host}/a")
    assert client.retry_later("unrelated.example") is False
    assert client.retry_later(host) is True and sleeps == [discover.DEFERRED_WAIT]
    with pytest.raises(discover.FetchError, match="HTTP 429"):
        client.get_json(f"https://{host}/b")
    assert client.retry_later(host) is False  # Banamex shares Citi's tenant: no second retry
    with pytest.raises(discover.FetchError, match="Microsoft rate limited"):
        client.get_json(discover.microsoft_url("ES"))
    assert client.retry_later(discover.MICROSOFT_HOST) is False


@pytest.mark.parametrize('header', ['600', 'Mon, 28 Dec 2026 12:10:00 GMT'])
def test_a_new_search_honors_the_remaining_host_pause_and_keeps_last_read(env, header):
    """An interrupted Workday board must not become an empty read or start early after restarting Hunter."""
    url = SANOFI + "/jobs"
    now = datetime(2026, 12, 28, 12, tzinfo=timezone.utc).timestamp()
    entry = {'company': 'Sanofi', 'ats': 'own-site', 'geos': ['Madrid']}
    with open(env.targets, 'w') as stream:
        yaml.safe_dump([entry], stream)

    def search(offset, response):
        client, calls, sleeps = http_client(lambda u, b: response if b is not None else wd_detail())
        client.wall_clock = lambda: now + offset + client.clock()
        report = discover.run(env.targets, client=client, today='2026-12-28')
        return report, [u for u, _, _ in calls], sleeps

    first, _, _ = search(0, wd_page(facets=[]))
    assert len(first['new']) == 1
    paused, calls, sleeps = search(0, (429, {'Retry-After': header}, b''))
    assert calls == [url] and not sleeps and not paused['targets']
    status = sources.statuses([entry], env.reports, str)['Sanofi']
    assert status.kind == 'wait' and status.last_read == '2026-12-28'
    early, calls, sleeps = search(479, wd_page(facets=[]))
    assert not calls and not sleeps and early['failed'][0]['retry_at'] == now + 600
    resumed, calls, sleeps = search(480, wd_page(facets=[]))
    assert calls.count(url) == 1 and sleeps[0] == 120
    assert resumed['retried'][0]['recovered'] and not resumed['failed']
    assert not resumed['new'] and resumed['dup_id'] == 1
    assert sources.statuses([entry], env.reports, str)['Sanofi'].kind == 'ok'
