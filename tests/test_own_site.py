"""Offline contract tests. Recorded excerpts are documented in fixtures/README.md."""
import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from tooling import discover
from tests.test_discover import env, fake_client  # shared isolated pipeline fixture

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


def target(board, geos=None, **filters):
    return {"company": board.title(), "ats": "own-site", "board": board,
            "meta": {"geos": geos or ["Madrid", "Remote Spain"]},
            "title_include": [], "title_exclude": [], "location_include": [], **filters}


def client_for(responses):
    calls, sleeps, clock = [], [], [0.0]

    def opener(url, timeout):
        calls.append(url)
        assert url in responses, f"unexpected GET: {url}"
        body = responses[url]
        if isinstance(body, tuple):
            return body
        return 200, {}, (body if isinstance(body, str) else json.dumps(body)).encode()

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    client = discover.PoliteClient(opener=opener, sleep=sleep, clock=lambda: clock[0])
    return client, calls, sleeps


def amazon_responses():
    page = fixture("amazon_search.json")
    # Keep the recorded count, then emulate the final page of this trimmed capture.
    return {discover.amazon_url("ES"): page,
            discover.amazon_url("ES", 2): {"error": None, "hits": 2, "jobs": []}}


def microsoft_responses():
    return {discover.microsoft_url("ES"): fixture("microsoft_search.json"),
            discover.microsoft_url("ES", 6): {"status": 200, "data": {"positions": []}},
            discover.microsoft_detail_url("1970393557044635"): fixture("microsoft_position.json")}


def test_own_site_targets_need_no_token_and_preserve_metadata(tmp_path):
    path = tmp_path / "targets.yaml"
    path.write_text("""
- {company: Amazon, ats: own-site, token: null, geos: [CDMX], bucket: global}
- {company: GOOGLE, ats: own-site, geos: [Madrid]}
- {company: Microsoft, ats: own-site, geos: [Remote Spain]}
- {company: Display Label, ats: own-site, token: amazon}
- {company: Other, ats: own-site}
""")
    targets, skipped = discover.load_targets(str(path))
    assert [t["board"] for t in targets] == ["amazon", "google", "microsoft", "amazon"]
    assert all(t["ats"] == "own-site" for t in targets)
    assert targets[0]["meta"] == {"geos": ["CDMX"], "bucket": "global"}
    assert [t["company"] for t in skipped] == ["Other"]


def test_amazon_country_filter_params_and_pagination():
    query = parse_qs(urlsplit(discover.amazon_url("MX", 100)).query, keep_blank_values=True)
    assert query == {"base_query": [""], "loc_query": ["Mexico"], "country": ["MEX"],
                     "offset": ["100"], "result_limit": ["100"]}
    client, calls, sleeps = client_for(amazon_responses())
    roles = discover.fetch_target(client, target("amazon", ["Madrid"]))
    assert len(roles) == 1  # Getafe is outside the requested city
    role = roles[0]
    assert (role.source, role.board, role.external_id) == ("own-site", "amazon", "10614131")
    assert role.location == "Madrid, Community of Madrid, ESP"
    assert role.posted_at == "2026-11-25" and role.remote is False
    assert role.description.startswith("At Amazon") and role.comp is None
    assert role.url.startswith("https://amazon.jobs/en/jobs/10614131/")
    assert role.meta == {"geos": ["Madrid"]}
    assert calls == list(amazon_responses()) and sleeps == [discover.MIN_INTERVAL]


def test_google_recorded_html_decodes_description_locations_remote_and_dates():
    page = (FIXTURES / "google_jobs.html").read_text()
    client, calls, _ = client_for({discover.google_url("ES"): page})
    roles = discover.fetch_target(client, target("google"))
    assert [r.external_id for r in roles] == ["130549360248136390", "133559797315183302"]
    assert roles[0].remote is None and roles[0].posted_at == "2026-11-23"
    assert "Conduct technical discovery" in roles[0].description
    assert "Bachelor's degree" in roles[0].description and "<ul>" not in roles[0].description
    assert roles[1].remote is True and roles[1].workplace == "remote"
    assert "Spain" in roles[1].location and roles[1].posted_at == "2026-11-20"
    assert roles[1].url.endswith("/133559797315183302")
    assert calls == [discover.google_url("ES")]


def test_microsoft_uses_detail_work_site_instead_of_broken_list_flag():
    client, calls, sleeps = client_for(microsoft_responses())
    roles = discover.fetch_target(client, target("microsoft", ["Remote Spain"], title_include=["software"]))
    assert len(roles) == 1
    role = roles[0]
    assert role.remote is True and role.workplace == "remote"
    assert role.external_id == "1970393557044635" and role.posted_at == "2026-11-25"
    assert role.location == "; ".join(fixture("microsoft_position.json")["data"]["locations"])
    assert role.url == "https://apply.careers.microsoft.com/careers/job/1970393557044635"
    assert role.description.split()[:3] == ["Overview", "Be", "part"] and role.comp is None
    assert calls == [discover.microsoft_url("ES"), discover.microsoft_detail_url(role.external_id),
                     discover.microsoft_url("ES", 6)]
    assert sleeps == [discover.MICROSOFT_INTERVAL] * 2
    assert parse_qs(urlsplit(calls[0]).query)["num"] == ["2"]


@pytest.mark.parametrize("geos,location,remote,expected", [
    (["CDMX"], "Ciudad de México, Mexico", None, True),
    (["Mexico City"], "MX, DIF, Mexico City", False, True),
    (["CDMX"], "Monterrey, Mexico", True, False),
    (["Monterrey"], "Monterrey, Nuevo León, MEX", None, True),
    (["Madrid/Barcelona"], "Barcelona, Spain", None, True),
    (["Madrid"], "New Madrid, Missouri, USA", None, False),
    (["Remote Spain/Mexico"], "Mexico", True, True),
    (["España (remoto)"], "Spain; Germany", True, True),
    (["Remote Mexico"], "Mexico City, Mexico", False, False),
    (["Remote Spain"], "Spain", None, False),
    (["Remote"], "Remote - United States", True, False),
    (["Remote Colombia"], "Bogotá, Colombia", True, True),
    (["Bogotá, Colombia"], "Bogotá, D.C., Colombia", None, True),
    (["Bogotá, Colombia"], "Medellín, Colombia", None, False),
    (["Remote Estados Unidos"], "Remote - United States", True, True),
    (["Remote Spain"], "London, UK", True, False),
    (["Remote Mexico"], "New Mexico, USA", True, False),
])
def test_geos_match_country_and_published_remote(geos, location, remote, expected):
    role = discover.Role("own-site", "C", "google", "1", "T", location=location, remote=remote)
    assert discover.keep_role(role, {**target("google", geos), "home": {"country": "MX"}}) is expected


def test_a_bare_remote_means_remote_in_your_country_and_needs_one():
    role = discover.Role("own-site", "C", "google", "1", "T", location="Remote - Chile", remote=True)
    chile = {**target("google", ["Remote"]), "home": {"country": "CL", "cities": ["Santiago"]}}
    assert discover.keep_role(role, chile) is True
    assert discover.keep_role(role, {**chile, "home": {"country": "PE"}}) is False
    with pytest.raises(discover.FetchError, match="unsupported geos"):
        discover.keep_role(role, target("google", ["Remote"]))


def test_no_geos_use_your_own_country_and_cities_and_never_a_default_city():
    role = discover.Role("own-site", "C", "google", "1", "T", location="Lima, Peru", remote=False)
    home = {"country": "PE", "cities": ["Lima"]}
    bare = {**target("google"), "meta": {}}
    assert discover.keep_role(role, {**bare, "home": home}) is True
    assert discover.keep_role(discover.Role("own-site", "C", "google", "2", "T", location="Madrid, Spain", remote=False),
                              {**bare, "home": home}) is False
    with pytest.raises(discover.FetchError, match="no geography"):
        discover.keep_role(role, bare)


def test_unknown_geography_fails_without_fetching():
    client, calls, _ = client_for({})
    with pytest.raises(discover.FetchError, match="unsupported geos"):
        discover.fetch_target(client, target("amazon", ["Atlantis"]))
    assert calls == []


def test_multicountry_search_deduplicates_ids_and_uses_all_locations():
    page = fixture("amazon_search.json")
    page["hits"] = 2
    page["jobs"][0]["locations"].append(json.dumps({"normalizedLocation": "Mexico City, MEX", "type": "ONSITE"}))
    client, calls, _ = client_for({discover.amazon_url("MX"): page, discover.amazon_url("ES"): page})
    roles = discover.fetch_target(client, target("amazon", ["CDMX", "Madrid"]))
    assert len(roles) == 2 and len(calls) == 2
    assert "Mexico City" in roles[0].location


def test_amazon_remote_eligibility_is_scoped_to_each_location():
    page = fixture("amazon_search.json")
    page["jobs"] = [page["jobs"][0]]
    page["hits"] = 1
    page["jobs"][0]["locations"] = [
        json.dumps({"normalizedLocation": "Spain, ESP", "type": "REMOTE"}),
        json.dumps({"normalizedLocation": "Mexico City, MEX", "type": "ONSITE"})]
    client, _, _ = client_for({discover.amazon_url("MX"): page})
    assert discover.fetch_target(client, target("amazon", ["Remote Mexico"])) == []
    client, _, _ = client_for({discover.amazon_url("ES"): page})
    roles = discover.fetch_target(client, target("amazon", ["Remote Spain"]))
    assert len(roles) == 1 and roles[0].remote is True
    assert "Spain, ESP (remote)" in roles[0].location


def test_google_pagination_follows_page_number_and_deduplicates():
    text = (FIXTURES / "google_jobs.html").read_text()
    prefix, rest = text.split("data:", 1)
    data, _ = json.JSONDecoder().raw_decode(rest)
    first, second = copy.deepcopy(data), copy.deepcopy(data)
    first[0], first[2] = [data[0][0]], 2
    second[0], second[2] = [data[0][1]], 2
    wrap = lambda d: prefix + "data:" + json.dumps(d) + ", sideChannel: {}});</script>"
    client, calls, _ = client_for({discover.google_url("ES"): wrap(first), discover.google_url("ES", 2): wrap(second)})
    assert len(discover.fetch_target(client, target("google"))) == 2
    assert len(calls) == 2


@pytest.mark.parametrize("board,body", [
    ("amazon", {}), ("amazon", {"jobs": [None], "hits": 1}),
    ("amazon", {"jobs": [], "hits": "0"}),
    ("google", "<html>Consent or changed page</html>"),
    ("google", "AF_initDataCallback({key: 'ds:1', hash: '2', data:[null,null,2,20]});"),
    ("google", "AF_initDataCallback({key: 'ds:1', hash: '2', data:[[[]],null,1,20]});"),
    ("microsoft", {"status": 200, "data": {"jobs": []}}),
    ("microsoft", {"status": 200, "data": {"positions": [None]}}),
    ("microsoft", {"status": 500, "data": {"positions": []}}),
])
def test_changed_shapes_raise_clear_fetch_error(board, body):
    url = {"amazon": discover.amazon_url, "google": discover.google_url, "microsoft": discover.microsoft_url}[board]("ES")
    client, _, _ = client_for({url: body})
    with pytest.raises(discover.FetchError, match="source changed"):
        discover.fetch_target(client, target(board))


def test_google_empty_is_distinct_from_changed_shape():
    page = "AF_initDataCallback({key: 'ds:1', hash: '2', data:[null,null,0,20]});"
    client, _, _ = client_for({discover.google_url("ES"): page})
    assert discover.fetch_target(client, target("google")) == []


def test_invalid_json_is_reported_as_source_changed():
    client, _, _ = client_for({discover.amazon_url("ES"): "<html>changed</html>"})
    with pytest.raises(discover.FetchError, match="source changed: invalid JSON"):
        discover.fetch_target(client, target("amazon"))


def test_microsoft_published_count_avoids_an_extra_search_page():
    responses = microsoft_responses()
    responses[discover.microsoft_url("ES")]["data"]["count"] = 6
    client, calls, _ = client_for(responses)
    assert len(discover.fetch_target(client, target("microsoft", title_include=["software"]))) == 1
    assert len(calls) == 2


def test_repeated_search_page_is_reported_instead_of_looping():
    page = fixture("amazon_search.json")
    client, calls, _ = client_for({discover.amazon_url("ES"): page, discover.amazon_url("ES", 2): page})
    with pytest.raises(discover.FetchError, match="source changed: pagination repeated"):
        discover.fetch_target(client, target("amazon"))
    assert len(calls) == 2


def test_microsoft_429_defers_host_for_the_whole_run_without_retrying():
    first, second = discover.microsoft_url("ES"), discover.microsoft_url("MX")
    client, calls, sleeps = client_for({first: (429, {"Retry-After": "600"}, b"")})
    for url in (first, second):
        with pytest.raises(discover.FetchError, match="try later.*Retry-After 600s"):
            client.get_json(url)
    assert calls == [first] and sleeps == []


def test_microsoft_request_cap_counts_retries_and_detail_requests(monkeypatch):
    monkeypatch.setattr(discover, "MICROSOFT_REQUEST_CAP", 2)
    url = discover.microsoft_detail_url("1970393557044635")
    client, calls, sleeps = client_for({url: (503, {}, b"")})
    with pytest.raises(discover.FetchError, match="per-run request cap"):
        client.get_json(url)
    assert calls == [url, url]
    assert sum(sleeps[:2]) >= discover.MICROSOFT_INTERVAL


def test_changed_microsoft_detail_aborts_target(env):
    responses = microsoft_responses()
    responses[discover.microsoft_detail_url("1970393557044635")] = {"status": 200, "data": {"id": 1}}
    client, _, _ = client_for(responses)
    with pytest.raises(discover.FetchError, match="source changed"):
        discover.fetch_target(client, target("microsoft", title_include=["software"]))
    assert not Path(env.db).exists()


def test_run_ingests_all_three_and_deduplicates_offline(env):
    Path(env.targets).write_text("""
- {company: Amazon, ats: own-site, geos: [Madrid]}
- {company: Google, ats: own-site, geos: [Madrid, Remote Spain]}
- {company: Microsoft, ats: own-site, geos: [Remote Spain], title_include: [software]}
""")
    responses = {**amazon_responses(), **microsoft_responses(),
                 discover.google_url("ES"): (FIXTURES / "google_jobs.html").read_text()}
    client, _, _ = client_for(responses)
    summary = discover.run(env.targets, client=client, today="2026-11-25")
    assert summary["failed"] == [] and summary["skipped"] == []
    assert len(summary["new"]) == 4
    for record in summary["new"]:
        jd = (env.opps / record["folder"] / "JD.md").read_text()
        assert "Source:** own-site" in jd and "Captured:** 2026-11-25" in jd
    client, _, _ = client_for(responses)
    again = discover.run(env.targets, client=client, today="2026-11-25")
    assert again["new"] == [] and again["dup_id"] == 4


def test_changed_source_reports_failure_and_other_boards_continue(env):
    with open(env.targets, "a") as stream:
        stream.write("- {company: Google, ats: own-site, geos: [Madrid]}\n")
    client = fake_client(overrides={discover.google_url("ES"): (200, {}, b"<html>changed</html>")})
    summary = discover.run(env.targets, client=client)
    assert len(summary["new"]) == 6 and len(summary["failed"]) == 1
    assert summary["failed"][0]["error"].startswith("source changed:")


def test_microsoft_429_reports_try_later_and_other_boards_continue(env):
    with open(env.targets, "a") as stream:
        stream.write("- {company: Microsoft, ats: own-site, geos: [Madrid]}\n")
    calls = []
    url = discover.microsoft_url("ES")
    client = fake_client(calls=calls, overrides={url: (429, {"Retry-After": "120"}, b"")})
    summary = discover.run(env.targets, client=client)
    assert len(summary["new"]) == 6 and len(summary["failed"]) == 1
    assert summary["failed"][0]["error"].startswith("try later: HTTP 429")
    assert calls.count(url) == 1


def test_http_transport_uses_only_unauthenticated_get(monkeypatch):
    requests = []

    class Response:
        status, headers = 200, {}
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, limit):
            assert limit == discover.MAX_RESPONSE_BYTES + 1
            return b"{}"

    def urlopen(request, timeout):
        requests.append(request)
        return Response()

    class Opener:
        open = staticmethod(urlopen)

    monkeypatch.setattr(discover.urllib.request, "build_opener", lambda *handlers: Opener())
    discover._urllib_open(discover.microsoft_url("ES"), discover.TIMEOUT)
    assert requests[0].get_method() == "GET" and requests[0].data is None
    headers = {k.lower(): v for k, v in requests[0].header_items()}
    assert headers["user-agent"] == discover.USER_AGENT
    assert "cookie" not in headers and "authorization" not in headers


def test_own_site_search_asks_for_the_country_the_person_chose(tmp_path):
    path = tmp_path / "targets.yaml"
    path.write_text("""
location: {country: CO, cities: [Bogotá]}
targets:
- {company: Amazon, ats: own-site}
""")
    (target,), _ = discover.load_targets(str(path))
    client, calls, _ = client_for({discover.amazon_url("CO"): {"error": None, "hits": 0, "jobs": []}})
    assert discover.fetch_target(client, target) == []
    assert calls == [discover.amazon_url("CO")]
    query = parse_qs(urlsplit(calls[0]).query)
    assert (query["loc_query"], query["country"]) == (["Colombia"], ["COL"])


def test_a_location_without_a_known_country_is_refused(tmp_path):
    path = tmp_path / "targets.yaml"
    path.write_text("location: {country: ZZ}\ntargets: []\n")
    with pytest.raises(SystemExit, match="location needs a country"):
        discover.load_targets(str(path))
