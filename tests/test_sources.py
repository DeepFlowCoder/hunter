"""Adding a source by link: detection, bounded preview, plain status. Synthetic HTTP only."""
import json

import pytest
import yaml

from tooling import career_sites as sites, discover, source_reports, sources
from tooling.app import PORT
from tests.support_career_sites import http_client
from tests.support_discover import TODAY


def no_network(url, body):
    raise AssertionError(f"unexpected request: {url}")


@pytest.mark.parametrize("url, system, entry, company", [
    ("https://boards.greenhouse.io/acmeco", "greenhouse", {"ats": "greenhouse", "token": "acmeco"}, "Acmeco"),
    ("job-boards.greenhouse.io/acme-co/jobs/123?gh_src=x", "greenhouse", {"ats": "greenhouse", "token": "acme-co"}, "Acme Co"),
    ("https://boards.greenhouse.io/embed/job_board?for=acme", "greenhouse", {"ats": "greenhouse", "token": "acme"}, "Acme"),
    ("https://jobs.lever.co/acme/abc-123/apply", "lever", {"ats": "lever", "token": "acme"}, "Acme"),
    ("https://jobs.ashbyhq.com/Acme_Labs", "ashby", {"ats": "ashby", "token": "Acme_Labs"}, "Acme Labs"),
    ("https://www.google.com/about/careers/applications/jobs/results/?q=pm", "google",
     {"ats": "own-site", "token": "google"}, "Google"),
    ("https://www.amazon.jobs/en/search?base_query=ops", "amazon", {"ats": "own-site", "token": "amazon"}, "Amazon"),
    ("https://jobs.careers.microsoft.com/global/en/search", "microsoft",
     {"ats": "own-site", "token": "microsoft"}, "Microsoft"),
    ("https://acme.wd5.myworkdayjobs.com/en-US/Acme_Careers/job/Madrid/PM_R1", "workday",
     {"ats": "own-site", "token": "workday-acme-acme_careers", "url": "https://acme.wd5.myworkdayjobs.com/Acme_Careers"},
     "Acme"),
    ("https://salesforce.wd12.myworkdayjobs.com/External_Career_Site", "workday",
     {"ats": "own-site", "token": "salesforce", "url": "https://salesforce.wd12.myworkdayjobs.com/External_Career_Site"},
     "Salesforce"),
    ("https://acme.eightfold.ai/careers?domain=acme.com&query=pm", "eightfold",
     {"ats": "own-site", "token": "eightfold-acme", "url": "https://acme.eightfold.ai/careers?domain=acme.com"}, "Acme"),
    ("https://jobs.softtek.com/careers", "eightfold",
     {"ats": "own-site", "token": "softtek", "url": "https://jobs.softtek.com/careers?domain=softtek.com"}, "Softtek"),
    ("https://acme.teamtailor.com/jobs/123-pm", "teamtailor",
     {"ats": "own-site", "token": "teamtailor-acme", "url": "https://acme.teamtailor.com/jobs"}, "Acme"),
    ("https://careers.innovamat.com/jobs", "teamtailor",
     {"ats": "own-site", "token": "innovamat", "url": "https://careers.innovamat.com/jobs"}, "Innovamat"),
    ("https://acme.bamboohr.com/careers/42", "bamboohr",
     {"ats": "own-site", "token": "bamboohr-acme", "url": "https://acme.bamboohr.com/careers"}, "Acme"),
])
def test_links_that_name_their_system_need_no_request(url, system, entry, company):
    client, calls, _ = http_client(no_network)
    found = sources.detect(url, client)
    assert (found.system, found.entry, found.company, found.via_page) == (system, entry, company, False)
    assert calls == []
    # What is saved loads as a readable target with the same board.
    target = discover.make_target({"company": company, **entry})
    assert "reason" not in target and target["board"] == entry["token"]


def test_vendor_hosts_are_strict_and_custom_domains_never_become_targets():
    for url in ("https://acme.wd5.myworkdayjobs.com.evil.example/Acme", "https://evil.example/acme.bamboohr.com",
                "https://acme.wd5.myworkdayjobs.com:8443/Acme", "https://user@acme.bamboohr.com/careers",
                "ftp://acme.teamtailor.com/jobs", "https://acme.eightfold.ai/careers",
                "https://acme.wd5.myworkdayjobs.com/", "https://careers.acme.example/jobs"):
        assert sites.parse_url(url) is None, url
    # A target whose stored url does not parse is reported, never fetched.
    entry = {"company": "Acme", "ats": "own-site", "token": "workday-acme-x", "url": "https://acme.example/x"}
    assert "reason" in discover.make_target(entry)


def test_a_company_page_is_read_once_for_a_known_system_link():
    page = ('<html><a href="https://example.org/blog">blog</a>'
            '<script>var u = "https:\\/\\/jobs.lever.co\\/acme-corp";</script>'
            '<a href="//jobs.lever.co/acme-corp/123">PM</a><a href="https://boards.greenhouse.io/other">x</a></html>')
    client, calls, _ = http_client(lambda url, body: page if url == "https://acme.example/careers" else
                                   no_network(url, body))
    found = sources.detect("https://acme.example/careers", client)
    assert found.entry == {"ats": "lever", "token": "acme-corp"} and found.via_page
    assert [c[0] for c in calls] == ["https://acme.example/careers"]


def test_redirects_are_followed_by_hand_and_checked_at_every_hop():
    def respond(url, body):
        return {"https://acme.example/jobs": (301, {"Location": "/careers"}, b""),
                "https://acme.example/careers": (302, {"location": "https://acme.wd3.myworkdayjobs.com/Ext"}, b"")}[url]
    client, calls, _ = http_client(respond)
    found = sources.detect("acme.example/jobs", client)
    assert found.system == "workday" and found.entry["url"] == "https://acme.wd3.myworkdayjobs.com/Ext"
    assert len(calls) == 2  # the Workday host itself is not fetched to detect it

    client, calls, _ = http_client(lambda url, body: (302, {"Location": f"http://127.0.0.1:{PORT}/ajustes"}, b""))
    with pytest.raises(sources.Unreadable, match="dirección privada"):
        sources.detect("https://acme.example/jobs", client)
    assert len(calls) == 1
    client, calls, _ = http_client(lambda url, body: (302, {"Location": "https://www.linkedin.com/jobs"}, b""))
    with pytest.raises(sources.Unreadable, match="LinkedIn"):
        sources.detect("https://acme.example/jobs", client)
    assert len(calls) == 1
    client, calls, _ = http_client(lambda url, body: (302, {"Location": url + "x"}, b""))
    with pytest.raises(sources.Unreadable, match="redirige demasiadas veces"):
        sources.detect("https://acme.example/j", client)
    assert len(calls) == sources.MAX_REDIRECTS + 1


@pytest.mark.parametrize("url, message", [
    ("", "Pega el enlace"), (f"http://localhost:{PORT}/", "dirección privada"), ("https://10.0.0.8/jobs", "dirección privada"),
    ("https://intranet/jobs", "dirección privada"), ("https://lnkd.in/abc", "LinkedIn"),
    ("javascript:alert(1)", "no parece un enlace"),
])
def test_refused_links_never_reach_the_network(url, message):
    client, calls, _ = http_client(no_network)
    with pytest.raises(sources.Unreadable, match=message):
        sources.detect(url, client)
    assert calls == []


def test_unreadable_pages_say_so_and_point_to_mandar_vacante():
    for response, message in (((200, {}, b"<html>Apply by email</html>"), "no reconoce el sistema"),
                              ((404, {}, b""), r"error \(404\)"),
                              (OSError("no route"), "No pude abrir esa página")):
        client, _, _ = http_client(lambda url, body: response)
        with pytest.raises(sources.Unreadable, match=message) as caught:
            sources.detect("https://acme.example/careers", client)
        if "404" not in message and "abrir" not in message:
            assert "Mandar vacante" in str(caught.value)


def test_preview_counts_with_the_proposed_filters_and_defaults():
    jobs = {"jobs": [{"id": 1, "title": "Operations Manager", "location": {"name": "Madrid, Spain"}},
                     {"id": 2, "title": "Operations Lead", "location": {"name": "Remote - US"}},
                     {"id": 3, "title": "Designer", "location": {"name": "Madrid, Spain"}}]}
    client, calls, _ = http_client(lambda url, body: jobs)
    pv = sources.preview({"ats": "greenhouse", "token": "acme"}, "Acme", client,
                         defaults={"title_include": ["operations"]})
    assert (pv.posted, pv.kept, pv.complete) == (3, 2, True)
    assert [c[0] for c in calls] == [discover.greenhouse_list_url("acme")]  # no detail reads to count

    client, _, _ = http_client(lambda url, body: jobs)
    pv = sources.preview({"ats": "greenhouse", "token": "acme", "cities": ["Madrid"]}, "Acme", client)
    assert (pv.kept, pv.titles) == (2, ["Operations Manager", "Designer"])


def test_preview_stops_at_its_budget_instead_of_reading_a_huge_portal():
    def respond(url, body):
        if url.endswith("/jobs"):
            start = body["offset"]
            return {"total": 400, "facets": [], "jobPostings": [
                {"externalPath": f"/job/Madrid/PM_{i}", "title": "PM", "locationsText": "2 Locations"}
                for i in range(start, start + 20)]}
        return {"jobPostingInfo": {"jobReqId": url.rsplit("_", 1)[1], "title": "PM", "jobDescription": "x",
                                   "location": "Madrid", "country": {"descriptor": "Spain"}}}
    client, calls, _ = http_client(respond)
    entry = {"ats": "own-site", "token": "workday-acme-ext", "url": "https://acme.wd1.myworkdayjobs.com/Ext"}
    pv = sources.preview(entry, "Acme", client, home={"country": "ES", "cities": ["Madrid"]})
    assert pv.complete is False and len(calls) == sources.PREVIEW_REQUESTS
    assert all(c[0].startswith("https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/Ext") for c in calls)


def test_preview_failures_are_plain():
    client, _, _ = http_client(lambda url, body: (404, {}, b""))
    with pytest.raises(sources.Unreadable, match="ya no existe") as caught:
        sources.preview({"ats": "lever", "token": "gone"}, "Gone", client)
    assert "Mandar vacante" in str(caught.value)


def test_a_workday_tenant_added_by_link_is_read_from_its_own_vendor_host(env):
    host = "acme.wd1.myworkdayjobs.com"
    base = f"https://{host}/wday/cxs/acme/Ext"
    info = {"jobPostingInfo": {"jobReqId": "R1", "title": "Program Manager", "jobDescription": "<p>Ops</p>",
                               "location": "Madrid", "country": {"descriptor": "Spain"}}}

    def respond(url, body):
        if url == base + "/jobs":
            return {"total": 1, "facets": [], "jobPostings": [
                {"externalPath": "/job/Madrid/PM_R1", "title": "Program Manager", "locationsText": "Madrid"}]}
        assert url == base + "/job/Madrid/PM_R1"
        return info
    client, calls, _ = http_client(respond)
    with open(env.targets, "w") as f:
        yaml.safe_dump([{"company": "Acme", "ats": "own-site", "token": "workday-acme-ext",
                         "url": f"https://{host}/Ext", "cities": ["Madrid"]}], f)
    (target,), skipped = discover.load_targets(env.targets)
    roles = discover.fetch_target(client, target)
    assert [(r.board, r.title, r.url) for r in roles] == [
        ("workday-acme-ext", "Program Manager", f"https://{host}/en-US/Ext/job/Madrid/PM_R1")]
    assert client._limits[host][1] == sites.REQUEST_CAP


def test_cities_filter_any_board_and_unknown_cities_fail_the_entry(env):
    role = discover.Role("lever", "Acme", "acme", "1", "PM", location="Austin, US")
    madrid = discover.Role("lever", "Acme", "acme", "2", "PM", location="Madrid, Spain")
    remote_mx = discover.Role("lever", "Acme", "acme", "3", "PM", location="Remote - Mexico", remote=True)
    target = discover.make_target({"company": "Acme", "ats": "lever", "token": "acme",
                                   "cities": ["Madrid", "Remote Mexico"]})
    assert [discover.keep_role(r, target) for r in (role, madrid, remote_mx)] == [False, True, True]
    plain = discover.make_target({"company": "Acme", "ats": "lever", "token": "acme", "geos": ["New York"]})
    assert discover.keep_role(role, plain)  # geos on a board stays an annotation
    with pytest.raises(ValueError, match="unsupported geos"):
        discover.make_target({"company": "Acme", "ats": "lever", "token": "acme", "cities": ["Atlantis"]})
    # cities replaces own-site geos as the reader's geography.
    own = discover.make_target({"company": "Google", "ats": "own-site", "geos": ["CDMX"], "cities": ["Madrid"]})
    assert discover.target_geos(own) == ["Madrid"]


@pytest.mark.parametrize("reason, words", [
    ("try later: HTTP 429 (source rate limited); Retry-After 30s", "pidió esperar"),
    ("HTTP 404", "ya no existe"), ("HTTP 403", "sin entrar"), ("HTTP 503 after 4 attempts", "falló de su lado"),
    ("network error: <urlopen error timed out>", "No hubo conexión"),
    ("source changed: missing Workday title", "cambió su formato"),
    ("try later: per-run request cap reached", "demasiadas vacantes"),
    ("250 roles pass the filters (cap 200); narrow title_include", "demasiadas vacantes"),
    ("response exceeds size limit", "demasiado grande"), ("something new", "No se pudo leer."),
])
def test_failures_read_in_plain_spanish(reason, words):
    text = sources.plain_failure(reason)
    assert words in text and "HTTP" not in text and "try later" not in text


def test_status_uses_recent_reports_and_ignores_dry_runs(tmp_path):
    def report(day, **data):
        (tmp_path / f"{day}-discovery.json").write_text(json.dumps({"date": day, **data}))
    report("2026-11-20", targets=[{"company": "Acme", "kept": 5}])
    report("2026-11-21", dry_run=True, failed=[{"company": "Acme", "error": "HTTP 404"}])
    report("2026-11-22", targets=[{"company": "Acme", "kept": 1}], new=[{"company": "Acme"}])
    (tmp_path / "2026-11-23-discovery.json").write_text("{not json")
    st = sources.statuses([{"company": "Acme", "ats": "lever", "token": "acme"},
                           {"company": "Nuevo", "ats": "lever", "token": "nuevo"}], str(tmp_path), str)
    assert st["Acme"].kind == "ok" and st["Acme"].text == "Leída el 2026-11-22 · 1 vacante con tus filtros, 1 nueva"
    assert st["Nuevo"].kind == "new"


def test_public_links_are_rebuilt_from_fixed_patterns():
    assert sources.public_link({"ats": "lever", "token": "acme"}) == "https://jobs.lever.co/acme"
    assert sources.public_link({"company": "Clara", "ats": "own-site"}) == "https://job-boards.greenhouse.io/clara"
    assert sources.public_link({"company": "Acme", "ats": "own-site", "token": "bamboohr-acme",
                                "url": "https://acme.bamboohr.com/careers?ref=x"}) == "https://acme.bamboohr.com/careers"
    assert sources.public_link({"company": "Oracle", "ats": "own-site"}) == ""


def test_a_preview_without_a_place_says_what_is_missing_instead_of_guessing_a_city():
    client, calls, _ = http_client(lambda url, body: {})
    entry = {"ats": "own-site", "token": "workday-acme-ext", "url": "https://acme.wd1.myworkdayjobs.com/Ext"}
    with pytest.raises(sources.Unreadable, match="Falta tu país y tus ciudades"):
        sources.preview(entry, "Acme", client)
    assert calls == []


def test_filter_choices_are_the_persons_cities_plus_what_the_entry_already_stores():
    home = {"country": "CO", "cities": ["Bogotá", "Medellín"]}
    assert sources.city_choices(home) == (("Bogotá", "Bogotá"), ("Medellín", "Medellín"),
                                          ("Remote Colombia", "Remoto desde Colombia"))
    kept = sources.city_choices(home, {"cities": ["Remote Colombia", "CDMX", "Remote Spain"]})
    assert [label for _, label in kept][3:] == ["Ciudad de México", "Remoto desde España"]
    assert sources.city_choices(None) == ()


def test_five_source_groups_count_current_companies_and_home_names_the_actual_failure(running):
    """A pause, a manual source and a pending first read are neither failed nor successfully read boards."""
    names = ('East', 'West', 'North', 'South')
    entries = [{'company': name, 'ats': 'lever', 'token': name.lower()} for name in names]
    with open(running.targets, 'w') as stream:
        yaml.safe_dump(entries + [{'company': 'Moon', 'ats': 'own-site'}], stream)
    browser = running.browser
    assert 'Aún no leídas (4)' in browser.get('/fuentes')[2]
    report = {'time': '10:00:00', 'targets': [{'company': 'East', 'kept': 0}, {'company': 'West'}],
              'retried': [{'company': 'East', 'recovered': True}],
              'failed': [{'company': 'North', 'outcome': 'deferred', 'error': 'rate limit'},
                         {'company': 'South', 'outcome': 'error', 'error': 'source changed: field 429'}]}
    (running.reports / f'{TODAY}-discovery.json').write_text(json.dumps(report))
    page = browser.get('/fuentes')[2]
    for heading in ('Leídas', 'En espera', 'No se pudieron leer', 'Solo manuales', 'Aún no leídas'):
        assert f'{heading} (1)' in page
    assert 'Tus empresas (5)' in page and '0 vacantes con tus filtros' in page
    assert 'Leída al reintentar' in page and 'en una próxima búsqueda' in page
    assert 'Mandar vacante</a>' in browser.get('/fuentes/empresa?c=Moon')[2]
    assert 'Guardar filtros' in browser.get('/fuentes/empresa?c=South')[2]
    assert 'no pudo leer Bolsa · South y dejó en espera Bolsa · North' in browser.get('/')[2]


def test_legacy_failure_carries_an_earlier_success_beyond_the_report_window(env):
    """The last good read survives upgrading with an old failed report already on disk."""
    row = {'company': 'Acme', 'ats': 'lever', 'board': 'acme'}
    env.reports.mkdir()
    for day, report in [(1, {'targets': [{**row, 'kept': 0}]}), (2, {'failed': [{**row, 'error': 'HTTP 429'}]})]:
        (env.reports / f'2026-11-{day:02}-discovery.json').write_text(json.dumps(report))
    for day in range(3, 18):
        source_reports.save(env.reports, {'date': f'2026-11-{day:02}', 'failed': [{**row, 'outcome': 'deferred'}]})
    status = sources.statuses([row], env.reports, str)['Acme']
    assert status.kind == 'wait' and status.last_read == '2026-11-01'
