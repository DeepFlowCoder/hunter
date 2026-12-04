import contextlib
import json
from pathlib import Path
import sqlite3
import urllib.parse

import pytest

from tooling import app, capture, discover
from tooling import app_core
from tests.test_discover import env, fake_client, TODAY  # noqa: F401
from tests.test_app import running, _db  # noqa: F401
from tests.test_triage import make_two_profiles


@pytest.mark.parametrize("url,source,board,job", [
    ("https://job-boards.greenhouse.io/exampleco/jobs/4001001?utm=test", "greenhouse", "exampleco", "4001001"),
    ("https://jobs.lever.co/samplecorp/0b6f2c1e-1111-4a2b-9c3d-000000000001", "lever", "samplecorp", "0b6f2c1e-1111-4a2b-9c3d-000000000001"),
    ("https://jobs.ashbyhq.com/demoorg/7d9e1a2b-2222-4c3d-8e9f-000000000001", "ashby", "demoorg", "7d9e1a2b-2222-4c3d-8e9f-000000000001"),
])
def test_ats_api_matches_exact_id(env, url, source, board, job):
    calls = []
    role, path = capture.resolve(url, targets_path=env.targets, http=fake_client(calls))
    assert (path, role.source, role.board, role.external_id) == (source, source, board, job)
    assert role.description and len(calls) == 1
    assert calls[0] == discover.ADAPTERS[source][0](board)


@pytest.mark.parametrize("board,url", [
    ("amazon", "https://amazon.jobs/en/jobs/12345/a-role"),
    ("google", "https://www.google.com/about/careers/applications/jobs/results/12345-a-role"),
    ("microsoft", f"https://{discover.MICROSOFT_HOST}/careers/job/12345"),
])
def test_own_site_uses_reader_and_only_exact_id(env, monkeypatch, board, url):
    calls = []
    role = discover.Role("own-site", board.title(), board, "12345", "Synthetic", description="Synthetic JD")
    def reader(http, target):
        calls.append(target)
        return [discover.Role("own-site", "Wrong", board, "999", "Wrong"), role]
    monkeypatch.setattr(discover, "fetch_own_site", reader)
    result, path = capture.resolve(url, targets_path=env.targets, http=fake_client())
    assert result is role and path == "own-site" and calls[0]["board"] == board


def test_other_page_single_get_structured_data_and_failure(env):
    url = "https://fictional.example/careers/fde"
    body = '<script type="application/ld+json">' + json.dumps({
        "@type": "JobPosting", "title": "Senior Forward Deployed Engineer",
        "hiringOrganization": {"name": "Fictional"},
        "jobLocation": {"address": {"addressLocality": "Madrid"}},
        "description": "<p>Build LLM evaluation and Python deployments for a SaaS team. Own delivery and partner with customers.</p>"}) + '</script>'
    calls = []
    role, path = capture.resolve(url, targets_path=env.targets,
                                 http=fake_client(calls, {url: (200, {}, body.encode())}))
    assert calls == [url] and path == "page" and role.company == "Fictional" and role.location == "Madrid"
    calls.clear()
    role, _ = capture.resolve(url, title="FDE", company="Fictional", targets_path=env.targets, http=fake_client(calls))
    assert calls == [url] and role.meta["needs_jd"]


def test_linkedin_only_resolves_official_board_and_dedups(env):
    calls, http = [], None
    http = fake_client(calls)
    form = {"texto": "https://www.linkedin.com/jobs/view/555555/?token=synthetic · Backend Engineer at Example Co"}
    key = app_core.capture_one(form, make_two_profiles(), targets_path=env.targets, http=http,
                          lock=contextlib.nullcontext(), today=TODAY)
    row = app_core.find_row(key, env.targets)
    assert row["captured"] and row["jd_path"] and row["url"] == "https://www.linkedin.com/jobs/view/555555/"
    assert "token=" not in Path(row["jd_path"]).read_text()
    assert calls == [discover.greenhouse_url("exampleco")]
    assert len(app_core.score_row(row, make_two_profiles())[1]["profile_scores"]) == 2
    app_core.capture_one(form, make_two_profiles(), targets_path=env.targets, http=http,
                    lock=contextlib.nullcontext(), today=TODAY)
    with sqlite3.connect(env.db) as con:
        assert con.execute("SELECT COUNT(*) FROM opportunities").fetchone() == (1,)
        assert con.execute("SELECT COUNT(*) FROM captured_roles").fetchone() == (1,)


def test_unresolved_linkedin_probes_only_official_boards_and_can_take_pasted_jd(env):
    calls = []
    form = {"texto": "https://linkedin.com/jobs/view/555556/ · Senior FDE at Fictional"}
    key = app_core.capture_one(form, make_two_profiles(), targets_path=env.targets, http=fake_client(calls),
                          lock=contextlib.nullcontext(), today=TODAY)
    assert app_core.find_row(key, env.targets)["jd_path"] == "" and calls
    assert all(not discover.is_never_fetch(u) for u in calls)
    calls.clear()
    form["jd"] = "Build Python and SQL LLM evaluation and forward deployed solutions for a SaaS team. " * 2
    app_core.capture_one(form, make_two_profiles(), targets_path=env.targets, http=fake_client(calls),
                    lock=contextlib.nullcontext(), today=TODAY)
    assert app_core.find_row(key, env.targets)["jd_path"] and not calls


def test_bookmarklet_prefill_is_authenticated_csrf_gated_and_escaped(running):
    b, e = running.browser, running
    text = 'https://linkedin.com/jobs/view/555557/ · FDE at Fictional <script>alert(1)</script>'
    path = "/capturar?texto=" + urllib.parse.quote(text, safe="")
    before = _db(e, "SELECT COUNT(*) FROM opportunities")
    assert b.get(path, cookie=False)[0] == 403
    page = b.get(path)[2]
    assert "javascript:" in page and "encodeURIComponent(location.href" in page
    assert "&lt;script&gt;" in page and "Fictional <script>" not in page
    assert _db(e, "SELECT COUNT(*) FROM opportunities") == before and e.calls == []
    assert b.post("/capturar", {"texto": text})[0] == 403
    assert b.post("/capturar", {"texto": "short", "csrf": b.csrf()})[0] == 303
    assert "short" in b.get("/capturar")[2]  # preserve failed input


def test_self_submitted_skip_stays_visible_after_decisions_and_cannot_apply(running):
    b, e = running.browser, running
    token = b.csrf()
    for (key,) in _db(e, "SELECT key FROM opportunities LIMIT 3"):
        b.post("/disposicion", dict(csrf=token, k=key, d="descartar"))
    form = dict(csrf=token, texto="Synthetic unrelated role in a restricted location. " * 4,
                title="Junior Baker", company="Fictional Bakery", location="Chicago")
    _, headers, _ = b.post("/capturar", form)
    page = b.get(headers["Location"])[2]
    assert "la mandaste tú" in page and "¿Seguirla?" in page and "NO PASA" in page
    assert "value=aplicar" not in page and "Abrir página oficial" not in page
    key = _db(e, "SELECT key FROM opportunities WHERE company='Fictional Bakery'")[0][0]
    b.post("/disposicion", dict(csrf=token, k=key, d="aplicar"))
    assert _db(e, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("",)]
    assert "Fictional Bakery" in b.get("/decidir")[2]
    b.post("/disposicion", dict(csrf=token, k=key, d="descartar"))
    assert _db(e, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("Skipped",)]


def test_transport_rejects_local_destinations_and_redirects_without_a_request(monkeypatch):
    monkeypatch.setattr(capture.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 80))])
    with pytest.raises(discover.FetchError, match="públicas"):
        capture._open("http://localhost/path", 1)
    with pytest.raises(discover.FetchError, match="LinkedIn"):
        capture._open("https://www.linkedin.com/jobs/view/1/", 1)
    assert capture._NoRedirect().redirect_request(None, None, 302, "", {}, "https://linkedin.com") is None
    with pytest.raises(ValueError):
        capture.route("https://name:synthetic@example.com/path")
    assert capture.route("https://jobs.lever.co.evil.example/co/id")[0] == "page"
