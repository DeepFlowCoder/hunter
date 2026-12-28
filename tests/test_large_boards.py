"""Large public boards must finish within the read limits or contribute nothing."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.support_discover import TODAY
from tooling import discover, large_boards, sources


# From Lever's public leverdemo example, projected to the fields used in this pagination test.
POSTS = [
    {"id": "120b5976-ee4e-4dc5-b31b-2b1ca124460c", "text": "Dentist", "location": "Houston, TX"},
    {"id": "1dbf02a6-d434-4e47-8d66-3aba2c17bed1", "text": "Director of Diversity, Equity, and Inclusion", "location": "London, UK"},
    {"id": "7e10ea46-98be-4bd1-a3ca-57d153b25c61", "text": "Sales Engineer", "location": "New York, New York"},
]


def board(env, ats, token):
    Path(env.targets).write_text(json.dumps([{"company": "Example", "ats": ats, "token": token}]))


def oversized():
    return 200, {}, b" " * (discover.MAX_RESPONSE_BYTES + 1)


@pytest.mark.parametrize("ending,error", [
    ("complete", None), ("overlap", "repeated Lever posting id"), ("refused", "HTTP 403"),
    ("bad shape", "invalid Lever page"), ("wrong board", "Lever posting URL"),
    ("time", "time budget reached"), ("budget", "page budget reached"),
])
def test_lever_requires_an_empty_page_before_ingesting(env, monkeypatch, ending, error):
    board(env, "lever", "leverdemo")
    offsets, clock = [], [0.0]
    if ending == "budget":
        monkeypatch.setattr(large_boards, "LEVER_PAGE_BUDGET", 2)

    def reply(url, timeout):
        query = parse_qs(urlsplit(url).query)
        if "skip" not in query:
            return oversized()
        offset = int(query["skip"][0])
        offsets.append(offset)
        assert 0 < int(query["limit"][0]) <= 20
        if offset == 2 and ending == "time":
            clock[0] += large_boards.READ_SECONDS
        if offset == 2 and ending == "refused":
            return 403, {}, b""
        if offset == 2 and ending == "bad shape":
            return 200, {}, b'{"error":"not a page"}'
        start = 1 if offset == 2 and ending == "overlap" else offset
        page = [{"id": j["id"], "text": j["text"], "categories": {"location": j["location"]},
                 "hostedUrl": "https://jobs.lever.co/leverdemo/" + j["id"]} for j in POSTS[start:start + 2]]
        if offset == 2 and ending == "wrong board":
            page[0]["hostedUrl"] = page[0]["hostedUrl"].replace("/leverdemo/", "/another/")
        return 200, {}, json.dumps(page).encode()

    client = discover.PoliteClient(opener=reply, min_interval=0, clock=lambda: clock[0])
    result = discover.run(env.targets, client=client, today=TODAY)
    with closing(sqlite3.connect(env.db)) as db:
        saved = db.execute("SELECT board, external_id FROM discovered ORDER BY rowid").fetchall()
    if error:
        assert error in result["failed"][0]["error"]
        assert not saved and not result["targets"] and not result["new"]
        assert offsets == [0, 2]
    else:
        assert saved == [("leverdemo", j["id"]) for j in POSTS]
        assert offsets == [0, 2, 3]
        assert [j["title"] for j in result["new"]] == [j["text"] for j in POSTS]
        again = discover.run(env.targets, client=client, today=TODAY)
        assert not again["new"] and again["dup_id"] == 3


def test_oversized_ashby_reports_why_only_the_public_api_was_read(env):
    board(env, "ashby", "example")
    calls = []

    def reply(url, timeout):
        calls.append(url)
        return oversized()

    result = discover.run(env.targets, client=discover.PoliteClient(opener=reply), today=TODAY)
    assert calls == [discover.ashby_url("example")]
    assert not result["targets"] and not result["new"]
    assert "Ashby" in sources.plain_failure(result["failed"][0]["error"])


@pytest.mark.parametrize("n,ids", [(2, [127817]), (2, [127817, 127817]), (1, [0])])
def test_greenhouse_rejects_an_inconsistent_index_before_details(env, n, ids):
    board(env, "greenhouse", "vaulttec")
    # Greenhouse's Job Board API example: preserve its fields, vary only the count or IDs.
    jobs = [{"id": i, "title": "Vault Designer", "location": {"name": "NYC"},
             "absolute_url": "https://boards.greenhouse.io/vaulttec/jobs/127817"} for i in ids]
    calls = []

    def reply(url, timeout):
        calls.append(url)
        if url == discover.greenhouse_url("vaulttec"):
            return oversized()
        return 200, {}, json.dumps({"jobs": jobs, "meta": {"total": n}}).encode()

    result = discover.run(env.targets, client=discover.PoliteClient(opener=reply, min_interval=0), today=TODAY)
    assert calls == [discover.greenhouse_url("vaulttec"), discover.greenhouse_list_url("vaulttec")]
    assert "source changed" in result["failed"][0]["error"] and not result["new"]
