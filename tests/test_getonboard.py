"""Get on Board as a daily source (tooling/getonboard.py), offline.

Intent: the official keyless API is read with only category and
country in the query; the fine filter runs here (geography.in_geo and the entry's filters);
each role goes through the same triage gate and never duplicates one that already arrives
by its ATS; failures reach the report and `on_error` through PoliteClient's limit and retry.
Responses are synthetic but shaped like the official OpenAPI reference
(https://www.getonbrd.com/api-doc.html), with `expand[]=company&expand[]=location_cities`.
"""
import json
import os
import sqlite3

import pytest

from tooling import app_core, discover, getonboard, triage, workflow
from tests.support_discover import fixture_opener
from tests.support_triage import make_profile

TODAY = "2026-12-08"
ROOT = "https://www.getonbrd.com/api/v0"
EXPAND = "expand%5B%5D=company&expand%5B%5D=location_cities"
CATEGORIES = f"{ROOT}/categories"
PROGRAMMING_1 = f"{ROOT}/categories/programming/jobs?country_code=MX&per_page=120&page=1&{EXPAND}"
PROGRAMMING_2 = f"{ROOT}/categories/programming/jobs?country_code=MX&per_page=120&page=2&{EXPAND}"
DATA_1 = f"{ROOT}/categories/data-science-analytics/jobs?country_code=MX&per_page=120&page=1&{EXPAND}"

TARGETS = """
location: {country: MX, cities: [CDMX]}
targets:
  - {company: "Example Co", ats: greenhouse, token: exampleco}
  - {company: "Get on Board", ats: getonboard, title_exclude: [becario]}
"""
ONLY_GOB = """
location: {country: MX, cities: [CDMX]}
targets:
  - {company: "Get on Board", ats: getonboard}
"""


def job(slug, title, company, *, countries, cities=(), modality="hybrid", salary=(None, None), description="<p>x</p>"):
    return {"id": slug, "type": "job", "attributes": {
        "title": title, "description_headline": "Requisitos", "description": description, "projects": "",
        "functions_headline": "", "functions": "", "benefits_headline": "", "benefits": "",
        "desirable_headline": "", "desirable": "", "remote": modality in ("remote_local", "fully_remote"),
        "remote_modality": modality, "remote_zone": None, "countries": list(countries),
        "min_salary": salary[0], "max_salary": salary[1], "published_at": 1796765896,
        "location_cities": {"data": [{"id": str(i), "type": "tenant_city", "attributes": {"name": n, "country": c}}
                                     for i, (n, c) in enumerate(cities)]},
        "company": {"data": {"id": company.lower(), "type": "company", "attributes": {"name": company}}}},
        "links": {"public_url": f"https://www.getonbrd.com/jobs/{slug}"}}


def page(jobs, total_pages=1):
    return {"data": jobs, "meta": {"page": 1, "per_page": 120, "total_pages": total_pages}}


CDMX = ("Ciudad de México", "Mexico")
FULLSTACK = job("fullstack-boosmap", "Full-Stack Engineer – Cloud & AI", "Boosmap",
                countries=["Chile", "Mexico"], cities=[CDMX, ("Santiago", "Chile")],
                description="<ul><li>Experiencia con Go y React.</li></ul>")
GOLANG = job("golang-23people-remote", "Semi Senior Developer Back-end Golang", "23people",
             countries=["Remote"], modality="remote_local", salary=(2300, 2500))
GUADALAJARA = job("backend-gdl", "Backend Developer", "Tapatio", countries=["Mexico"], cities=[("Guadalajara", "Mexico")])
BECARIO = job("becario-datos", "Becario de datos", "Alluxi", countries=["Mexico"], cities=[CDMX])
COVERED = job("pm-exampleco", "Senior Program Manager, Operations", "ExampleCo", countries=["Mexico"], cities=[CDMX])
VUE = job("vue-alluxi-remote", "Desarrollador Semi Senior Vue", "Alluxi", countries=["Remote"], modality="fully_remote")
CHILE = job("data-chile", "Data Analyst", "Andes", countries=["Chile"], cities=[("Santiago", "Chile")])

CATEGORY_LIST = {"data": [{"id": "programming", "type": "category", "attributes": {"name": "Programming"}},
                          {"id": "data-science-analytics", "type": "category",
                           "attributes": {"name": "Data Science / Analytics"}}],
                 "meta": {"page": 1, "per_page": 120, "total_pages": 1}}


def served(routes, calls):
    """An opener: `routes` maps a URL to a response or a callable; anything else is the ATS fixtures."""
    fixtures = fixture_opener()

    def opener(url, timeout):
        calls.append(url)
        route = routes.get(url)
        if route is None:
            return fixtures(url, timeout)
        route = route() if callable(route) else route
        status, body = route if isinstance(route, tuple) else (200, route)
        return status, {}, body if isinstance(body, bytes) else json.dumps(body).encode()
    return opener


def client_for(routes, calls, sleeps=None):
    clock = {"t": 0.0}

    def sleep(seconds):
        clock["t"] += seconds
        if sleeps is not None:
            sleeps.append(seconds)
    return discover.PoliteClient(opener=served(routes, calls), sleep=sleep, clock=lambda: clock["t"])


DAY_ROUTES = {CATEGORIES: CATEGORY_LIST,
              PROGRAMMING_1: page([FULLSTACK, GOLANG, GUADALAJARA, BECARIO, COVERED], total_pages=2),
              PROGRAMMING_2: page([VUE]),
              DATA_1: page([GOLANG, CHILE])}


@pytest.fixture
def env(pipeline, tmp_path, monkeypatch):
    opps, reports = tmp_path / "Opportunities", tmp_path / "reports"
    monkeypatch.setattr(discover, "OPPS_DIR", str(opps))
    monkeypatch.setattr(discover, "REPORTS_DIR", str(reports))
    monkeypatch.setattr(triage, "OPPS_DIR", str(opps))
    pipeline.opps, pipeline.targets = opps, str(tmp_path / "targets.yaml")
    return pipeline


def write_targets(env, text=TARGETS):
    with open(env.targets, "w", encoding="utf-8") as f:
        f.write(text)


def run(env, routes, text=TARGETS, calls=None, sleeps=None, errors=None):
    write_targets(env, text)
    return discover.run(env.targets, client=client_for(routes, [] if calls is None else calls, sleeps),
                        today=TODAY, on_error=None if errors is None else (lambda t, e: errors.append((t["company"], e))))


def gob(summary):
    return [t for t in summary["targets"] if t["ats"] == "getonboard"][0]


def test_the_query_carries_only_the_category_and_the_persons_country(env):
    calls = []
    run(env, DAY_ROUTES, calls=calls)

    # Typed in full: the profile's city (CDMX), the entry's title_exclude and any title never reach the URL.
    assert [c for c in calls if "getonbrd.com" in c] == [CATEGORIES, PROGRAMMING_1, PROGRAMMING_2, DATA_1]


def test_the_filter_runs_here_and_each_role_credits_get_on_board_with_its_original_link(env):
    summary = run(env, DAY_ROUTES)

    assert sorted(r["title"] for r in summary["new"] if r["source"] == "getonboard") == [
        "Desarrollador Semi Senior Vue", "Full-Stack Engineer – Cloud & AI", "Semi Senior Developer Back-end Golang"]
    assert (gob(summary)["found"], gob(summary)["kept"]) == (6, 3)  # Example Co's own role is not read twice
    golang = [r for r in summary["new"] if r["title"].startswith("Semi Senior")][0]
    assert golang["url"] == "https://www.getonbrd.com/jobs/golang-23people-remote"
    jd = open(os.path.join(env.opps, golang["folder"], "JD.md"), encoding="utf-8").read()
    assert "- **Source:** getonboard" in jd and "- **URL:** https://www.getonbrd.com/jobs/golang-23people-remote" in jd
    assert "- **Location:** Remote Mexico" in jd and "- **Workplace:** remote" in jd
    assert "2,300 - 2,500 (as published by Get on Board; currency and period not stated)" in jd
    fullstack = open(os.path.join(env.opps, [r for r in summary["new"] if r["title"].startswith("Full")][0]["folder"],
                                  "JD.md"), encoding="utf-8").read()
    assert "- **Location:** Ciudad de México, Mexico; Santiago, Chile" in fullstack
    assert "Requisitos\n- Experiencia con Go y React." in fullstack
    assert app_core._enrich({"key": "k"}, {}, {"k": {"source": "getonboard"}}, captured=set())["source_es"] == "Get on Board"


def test_discovered_roles_go_through_the_same_triage_gate(env):
    run(env, DAY_ROUTES)

    scored = triage.run_daily(make_profile(), n=10)["scored"]

    assert {"Full-Stack Engineer – Cloud & AI", "Semi Senior Developer Back-end Golang"} <= {r["title"] for r in scored}


def test_a_role_is_never_added_twice_across_runs(env):
    first = run(env, DAY_ROUTES)
    again = run(env, DAY_ROUTES)

    assert len([r for r in first["new"] if r["source"] == "getonboard"]) == 3
    assert again["new"] == [] and again["dup_id"] == len(first["new"])


def test_a_role_already_in_the_pipeline_from_another_source_is_a_title_duplicate(env):
    discover.ingest([discover.Role(source="manual", company="ALLUXI", title="Desarrollador semi senior Vue",
                                   board="app", external_id="m1")], today=TODAY)

    summary = run(env, DAY_ROUTES, text=ONLY_GOB)

    assert summary["dup_title"] == 1 and summary["dup_id"] == 0
    assert "Desarrollador Semi Senior Vue" not in [r["title"] for r in summary["new"]]
    assert len(summary["new"]) == gob(summary)["kept"] - 1


def test_a_rate_limit_is_retried_once_at_the_end_of_the_run(env):
    answers = iter([(429, b"")])

    def limited():
        return next(answers, (200, page([GOLANG])))
    sleeps, errors = [], []
    summary = run(env, {**DAY_ROUTES, PROGRAMMING_1: limited, PROGRAMMING_2: page([]), DATA_1: page([])},
                  text=ONLY_GOB, sleeps=sleeps, errors=errors)

    assert summary["failed"] == [] and errors == []
    assert [(r["company"], r["recovered"]) for r in summary["retried"]] == [("Get on Board", True)]
    assert discover.DEFERRED_WAIT in sleeps
    assert [r["title"] for r in summary["new"]] == ["Semi Senior Developer Back-end Golang"]


def test_a_server_error_backs_off_and_reads_the_same_page_again(env):
    answers = iter([(503, b"")])
    sleeps = []
    summary = run(env, {**DAY_ROUTES, CATEGORIES: lambda: next(answers, CATEGORY_LIST), PROGRAMMING_1: page([GOLANG]),
                        DATA_1: page([])}, text=ONLY_GOB, sleeps=sleeps)

    assert summary["failed"] == [] and len(summary["new"]) == 1
    assert sleeps == [2.0, 2.0, 2.0]  # the backoff, then the 2 s host interval before each of the two category pages


@pytest.mark.parametrize("routes, text, reason", [
    ({PROGRAMMING_1: (422, b"{}")}, ONLY_GOB, "HTTP 422"),
    ({PROGRAMMING_1: (200, b"<html>")}, ONLY_GOB, "invalid JSON"),
    ({PROGRAMMING_1: page([GOLANG, {**FULLSTACK, "attributes": {**FULLSTACK["attributes"], "company": {"data": None}}}])},
     ONLY_GOB, "source changed"),
    ({CATEGORIES: {"data": [{"id": "../private", "type": "category"}]}}, ONLY_GOB, "invalid category list"),
    ({PROGRAMMING_1: page([GOLANG], total_pages=500), **{f"{ROOT}/categories/programming/jobs?country_code=MX&per_page=120&page={n}&{EXPAND}": page([GOLANG], total_pages=500) for n in range(2, 11)}},
     ONLY_GOB, "category page cap reached"),
    ({}, "targets:\n  - {company: \"Get on Board\", ats: getonboard}\n", "no geography"),
])
def test_a_failed_read_ingests_nothing_and_reaches_the_report_and_the_log(env, routes, text, reason):
    errors = []
    summary = run(env, {**DAY_ROUTES, **routes}, text=text, errors=errors)

    assert summary["new"] == [] and len(summary["failed"]) == 1
    assert summary["failed"][0]["company"] == "Get on Board" and reason in summary["failed"][0]["error"]
    assert [company for company, _ in errors] == ["Get on Board"]
    assert not os.path.isdir(env.opps) or os.listdir(env.opps) == []


def test_a_page_that_keeps_failing_stops_the_read_after_its_attempts(env):
    calls = []
    run(env, {**DAY_ROUTES, PROGRAMMING_1: (503, b"")}, text=ONLY_GOB, calls=calls)

    # One category read, four attempts, then the run stops: far under the per-run cap.
    assert len([c for c in calls if "getonbrd.com" in c]) == 1 + 4


def test_the_per_run_request_cap_stops_the_read(env, monkeypatch):
    monkeypatch.setattr(getonboard, "MAX_REQUESTS", 3)
    calls = []
    summary = run(env, {**DAY_ROUTES, PROGRAMMING_1: page([GOLANG], total_pages=3)}, text=ONLY_GOB, calls=calls)

    assert len([c for c in calls if "getonbrd.com" in c]) == 3  # categories and two pages; the third page is refused
    assert summary["new"] == [] and "per-run request cap reached" in summary["failed"][0]["error"]


# Terms of the public API, section 7.1: a posting it stops listing must leave the person's open list.
DAY2_ROUTES = {**DAY_ROUTES, PROGRAMMING_1: page([FULLSTACK, GUADALAJARA], total_pages=2),
               PROGRAMMING_2: page([]), DATA_1: page([])}


def statuses(env):
    con = sqlite3.connect(env.db)
    try:
        return dict(con.execute("SELECT title, COALESCE(status, '') FROM opportunities WHERE company IN "
                                "('Boosmap', '23people', 'Alluxi')"))
    finally:
        con.close()


def test_undecided_roles_the_api_stops_listing_leave_decidir_and_decided_ones_stay(env):
    first = run(env, DAY_ROUTES, text=ONLY_GOB)
    keys = {r["title"]: r["folder"] for r in first["new"]}
    con = sqlite3.connect(env.db)
    vue_key = con.execute("SELECT key FROM opportunities WHERE title = ?", ("Desarrollador Semi Senior Vue",)).fetchone()[0]
    con.close()
    workflow.decide(vue_key, "Hold", TODAY)

    second = run(env, DAY2_ROUTES, text=ONLY_GOB)

    assert second["retired"] == 3  # Golang, Becario and the Example Co role: undecided and no longer listed
    assert statuses(env) == {"Full-Stack Engineer – Cloud & AI": "",  # still listed
                             "Semi Senior Developer Back-end Golang": "Expired",
                             "Becario de datos": "Expired",
                             "Desarrollador Semi Senior Vue": "Hold"}  # the person acted on it
    log = open(os.path.join(env.opps, keys["Semi Senior Developer Back-end Golang"], "README.md"), encoding="utf-8").read()
    assert f"- {TODAY} — Expired — Get on Board ya no lo publica" in log
    assert "Expired" not in open(os.path.join(env.opps, keys["Full-Stack Engineer – Cloud & AI"], "README.md"), encoding="utf-8").read()
    assert [r["title"] for r in app_core.undispositioned()
            if r["source"] == "getonboard"] == ["Full-Stack Engineer – Cloud & AI"]


@pytest.mark.parametrize("second_day", [
    {**DAY2_ROUTES, DATA_1: (503, b"")},  # the first pages list fewer roles; the last page then fails
    {PROGRAMMING_1: page([]), PROGRAMMING_2: page([]), DATA_1: page([])},
])
def test_a_failed_or_empty_read_retires_nothing(env, second_day):
    run(env, DAY_ROUTES, text=ONLY_GOB)
    before = statuses(env)

    second = run(env, {**DAY_ROUTES, **second_day}, text=ONLY_GOB)

    assert second["retired"] == 0 and statuses(env) == before


def test_a_dry_run_retires_nothing(env):
    run(env, DAY_ROUTES, text=ONLY_GOB)
    write_targets(env, ONLY_GOB)

    discover.run(env.targets, client=client_for(DAY2_ROUTES, []), today=TODAY, dry_run=True)

    assert "Expired" not in statuses(env).values()


def test_a_numeric_posting_id_is_compared_in_the_form_it_was_stored(env):
    numeric = {**GOLANG, "id": 4321}
    routes = {CATEGORIES: CATEGORY_LIST, PROGRAMMING_1: page([numeric]), DATA_1: page([])}

    first = run(env, routes, text=ONLY_GOB)
    second = run(env, routes, text=ONLY_GOB)

    assert (first["retired"], second["retired"], second["dup_id"]) == (0, 0, 1)
    assert statuses(env) == {"Semi Senior Developer Back-end Golang": ""}
