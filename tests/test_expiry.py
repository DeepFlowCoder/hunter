"""Intent (the person's ask: opportunities expire, which takes measuring the time and checking each opportunity's own
site): a role's cards say how long its posting has been up and, from a month on, that it may be closed; Hunter asks
the place each role was published whether it still lists it, and a role whose site says it is gone leaves Por decidir
as «Caducada», or, while being prepared, its case asks the person. An answer that says neither changes nothing.

The boards are the recorded Greenhouse, Lever and Ashby answers of the discovery tests; each per-posting answer is
shaped as those public APIs answer: the posting itself while listed, and once gone Greenhouse's
404 {"status":404,"error":"Job not found"} and Lever's 404 {"ok":false,"error":"Document not found"}. No network."""
import io
import json
import os
import sqlite3
import urllib.parse

import pytest

from tooling import app_core, discover, expiry, workflow
from tests.support_app import _db, _key
from tests.support_decision_cards import ROLE, card, cards_of, press
from tests.support_discover import FIXTURES, TODAY, fake_client
from tests.support_inicio import _search

NEXT = "2026-11-26"  # the day after the boards were read
GH_GONE = b'{"status":404,"error":"Job not found"}'
LEVER_GONE = b'{"ok":false,"error":"Document not found"}'
LEVER_1, LEVER_2 = "0b6f2c1e-1111-4a2b-9c3d-000000000001", "0b6f2c1e-1111-4a2b-9c3d-000000000002"
ASHBY_1 = "7d9e1a2b-2222-4c3d-8e9f-000000000001"


def recorded(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return json.load(f)


def greenhouse_job(job_id):
    return discover.greenhouse_job_url("exampleco", job_id)


def lever_job(posting_id):
    return f"https://api.lever.co/v0/postings/samplecorp/{posting_id}"


def listed_greenhouse(job_id):
    job = next(j for j in recorded("greenhouse_jobs.json")["jobs"] if j["id"] == job_id)
    return 200, {}, json.dumps(job).encode()


def listed_lever(posting_id):
    return 200, {}, json.dumps(next(p for p in recorded("lever_postings.json") if p["id"] == posting_id)).encode()


def ashby_without(*ids):
    board = recorded("ashby_job_board.json")
    board["jobs"] = [j for j in board["jobs"] if j["id"] not in ids]
    return 200, {}, json.dumps(board).encode()


def statuses(env):
    return dict(_db(env, "SELECT title, COALESCE(status, '') FROM opportunities"))


def check(answers, today, calls=None):
    return expiry.run(client=fake_client(calls, answers), page=fake_client(calls, answers), today=today, log=io.StringIO())


def test_undecided_roles_their_site_stopped_publishing_close_as_caducada_with_a_line_in_their_log(env):
    folders = {r["title"]: r["folder"] for r in discover.run(env.targets, client=fake_client(), today=TODAY)["new"]}
    calls = []

    summary = check({greenhouse_job(4001001): (404, {}, GH_GONE), greenhouse_job(4001002): listed_greenhouse(4001002),
                     lever_job(LEVER_1): (404, {}, LEVER_GONE), lever_job(LEVER_2): listed_lever(LEVER_2),
                     discover.ashby_url("demoorg"): ashby_without(ASHBY_1)}, NEXT, calls)

    assert statuses(env) == {"Senior Program Manager, Operations": "Expired", "Backend Engineer": "",
                             "Operations Manager": "Expired", "Customer Service Representative": "",
                             "Head of Operations": "Expired", "Product Designer": ""}
    assert sorted(r["title"] for r in summary["closed"]) == ["Head of Operations", "Operations Manager",
                                                             "Senior Program Manager, Operations"]
    assert calls.count(discover.ashby_url("demoorg")) == 1  # one board read for both of its roles
    readme = open(os.path.join(env.opps, folders["Operations Manager"], "README.md"), encoding="utf-8").read()
    assert f"- {NEXT} — Expired — su sitio ya no la publica" in readme
    assert "Expired" not in open(os.path.join(env.opps, folders["Backend Engineer"], "README.md"), encoding="utf-8").read()
    assert sorted((h["title"], h["status"], h["op"]) for h in workflow.history() if h["op"] != "discover") == [
        (title, "Expired", "app-posting-gone") for title in sorted(r["title"] for r in summary["closed"])]
    assert {r["title"] for r in app_core.undispositioned()} == {"Backend Engineer", "Customer Service Representative",
                                                                "Product Designer"}


@pytest.mark.parametrize("failing, detail", [((503, {}, b"upstream connect error"), "HTTP 503"),
                                             (OSError("connection reset by peer"), "no answer")])
def test_an_answer_that_says_neither_changes_nothing_and_a_host_that_failed_is_not_asked_again(env, failing, detail):
    discover.run(env.targets, client=fake_client(), today=TODAY)
    before, calls = statuses(env), []
    client = fake_client(calls, {lever_job(LEVER_1): listed_lever(LEVER_1), lever_job(LEVER_2): listed_lever(LEVER_2),
                                 discover.ashby_url("demoorg"): (200, {}, b'{"jobs": []}')})
    recorded_answers = client.opener

    def opener(url, timeout):
        if url != greenhouse_job(4001001):
            return recorded_answers(url, timeout)
        if isinstance(failing, Exception):
            raise failing
        return failing

    client.opener = opener

    summary = expiry.run(client=client, page=client, today=NEXT, log=io.StringIO())

    assert statuses(env) == before and summary["closed"] == []
    assert greenhouse_job(4001002) not in calls  # its host failed a moment ago
    assert dict(_db(env, "SELECT detail, COUNT(*) FROM posting_checks WHERE state = 'unknown' GROUP BY detail")) == \
        {"empty board": 2, detail: 1}


def test_a_site_is_asked_at_most_once_a_day_and_never_the_day_the_role_was_found(env):
    discover.run(env.targets, client=fake_client(), today=TODAY)
    calls = []

    found_today = check({}, TODAY, calls)
    assert (found_today["checked"], calls) == (0, [])

    assert check({}, NEXT)["checked"] == 6
    assert (check({}, NEXT, calls)["checked"], calls) == (0, [])


OWN_PAGE = "https://careers.example.org/jobs/operations-lead"


def posting_page(valid_through):
    ld = {"@context": "https://schema.org", "@type": "JobPosting", "title": "Operations Lead",
          "datePosted": "2026-11-02", "validThrough": valid_through,
          "hiringOrganization": {"@type": "Organization", "name": "Example Org"}}
    return (200, {"Content-Type": "text/html; charset=utf-8"},
            f'<html><head><script type="application/ld+json">{json.dumps(ld)}</script></head>'
            '<body><h1>Operations Lead</h1></body></html>'.encode())


@pytest.mark.parametrize("answer, reading", [
    ((404, {}, b"<h1>Not found</h1>"), ("closed", "HTTP 404", "")),
    ((410, {}, b""), ("closed", "HTTP 410", "")),
    (posting_page("2026-11-20T23:59:59-06:00"), ("closed", "validThrough", "2026-11-20")),
    (posting_page("2026-12-15"), ("open", "validThrough", "2026-12-15")),
    ((200, {}, b"<html><body><h1>Operations Lead</h1><p>Apply now</p></body></html>"), ("unknown", "page answered", "")),
])
def test_a_page_of_its_own_says_gone_by_its_answer_or_its_job_postings_last_day(answer, reading):
    row = {"source": "own-site", "url": OWN_PAGE, "external_id": ""}
    client = fake_client(overrides={OWN_PAGE: answer})

    assert expiry.read(row, client, client, {}, workflow.date(NEXT)) == reading


def test_linkedin_is_never_asked(running):
    keys = [k for k, in _db(running, "SELECT o.key FROM opportunities o JOIN discovered d ON d.key = o.key "
                                    "WHERE d.source = 'linkedin'")]
    assert keys  # the recorded alert brought roles in
    calls = []

    check({}, NEXT, calls)

    assert calls and not [u for u in calls if "linkedin.com" in (urllib.parse.urlsplit(u).hostname or "")]
    assert not _db(running, f"SELECT key FROM posting_checks WHERE key IN ({','.join('?' * len(keys))})", keys)


DAY = workflow.date("2026-12-25")


@pytest.mark.parametrize("row, said", [
    ({"posted_at": "2026-11-26"}, {"text": "Publicada hace 29 días", "warn": False}),
    ({"posted_at": "2026-11-25"}, {"text": "Puede estar cerrada: publicada hace 30 días", "warn": True}),
    ({"posted_at": "2026-12-25"}, {"text": "Publicada hoy", "warn": False}),
    ({"date_added": "2026-12-24"}, None),  # found yesterday with no published day: its «Nueva» says it
    ({"date_added": "2026-12-23"}, {"text": "Encontrada hace 2 días", "warn": False}),
    ({"date_added": "2026-11-01"}, {"text": "Puede estar cerrada: encontrada hace 54 días", "warn": True}),
    ({"posted_at": "2026-11-25", "check": {"state": "open", "checked_on": "2026-12-23"}},
     {"text": "Publicada hace 30 días, sigue en su sitio", "warn": False}),
    ({"posted_at": "2026-11-25", "check": {"state": "open", "checked_on": "2026-12-22"}},
     {"text": "Puede estar cerrada: publicada hace 30 días", "warn": True}),
    ({"posted_at": "2026-11-25", "check": {"state": "open", "checked_on": "2026-12-20", "until": "2026-12-31"}},
     {"text": "Publicada hace 30 días, cierra el 31 dic 2026", "warn": False}),
    ({"posted_at": "2026-12-20", "check": {"state": "closed", "checked_on": "2026-12-24"}},
     {"text": "Su sitio ya no la publica", "warn": True}),
    ({"posted_at": "2026-10-01", "status": "Applied"}, None),  # once sent, a closed posting is the process moving on
])
def test_a_roles_cards_say_how_long_its_posting_has_been_up_and_from_a_month_that_it_may_be_closed(row, said):
    assert expiry.status({"status": "", "date_added": "2026-11-01", **row}, DAY) == said


def test_the_deck_decidir_and_the_role_say_a_month_old_posting_may_be_closed(running):
    b, key = running.browser, _key(running, ROLE)
    con = sqlite3.connect(running.db)
    con.execute("UPDATE discovered SET posted_at = '2026-10-16' WHERE key = ?", (key,))  # 40 days before TODAY
    con.commit()
    con.close()
    chip = '<span class="chip is-warn">Puede estar cerrada: publicada hace 40 días</span>'

    assert chip in b.get("/?carril=decidir")[2]
    assert chip in b.get("/decidir?vista=todas")[2]
    assert chip in b.get("/vacante?k=" + urllib.parse.quote(key, safe=""))[2]
    assert '<span class="chip">Publicada hoy</span>' in b.get("/?carril=decidir")[2]  # the deck's next card, Operations Manager


def test_a_role_being_prepared_keeps_its_stage_and_its_case_asks_to_close_it(running, monkeypatch):
    b, key = running.browser, _key(running, ROLE)
    workflow.decide(key, "To Apply", TODAY)
    monkeypatch.setattr(app_core, "_today", lambda: NEXT)

    check({greenhouse_job(4001001): (404, {}, GH_GONE)}, NEXT)

    assert _db(running, "SELECT status FROM opportunities WHERE key = ?", (key,))[0][0] == "To Apply"
    back = "/?carril=curso&k=" + urllib.parse.quote(key, safe="")
    page = b.get(back)[2]
    gone = card(page, f"Ya no está publicada: {ROLE} en Example Co")
    assert "Hunter revisó su sitio hoy y la vacante ya no aparece." in gone["text"]
    assert not [c for c in cards_of(page) if c["kind"] == "sent"]  # one card per role
    assert press(b, gone, "Cerrar")[1]["Location"] == back
    assert _db(running, "SELECT status FROM opportunities WHERE key = ?", (key,))[0][0] == "Withdrawn"


def test_buscar_ahora_asks_each_roles_site_after_reading_the_boards(running, monkeypatch):
    monkeypatch.setattr(app_core, "_today", lambda: NEXT)

    _search(running)  # the recorded boards answer; no recorded posting does, so Greenhouse and Lever say 404

    assert ("Vigencia", "6 revisadas en su sitio, 4 caducadas", True) in running.app.search.status["lines"]
    assert statuses(running)[ROLE] == "Expired"
