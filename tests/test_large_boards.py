"""Large public boards must finish within the read limits or contribute nothing."""
import http.client
import json
import socket
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.support_discover import FIXTURES, TODAY, fake_client
from tooling import discover, large_boards, linkedin_alerts, sources, targets_edit


# From Lever's public leverdemo example, projected to the fields used in this pagination test.
POSTS = [
    {"id": "ad208490-4052-4f91-a57e-433f2d1e484b", "text": "Customer Success Manager",
     "categories": {"location": "Atlanta, Georgia"}, "description": "You'll serve as an advisor"},
    {"id": "120b5976-ee4e-4dc5-b31b-2b1ca124460c", "text": "Dentist", "categories": {"location": "Houston, TX"},
     "lists": [{"text": "Key Responsibilities", "content": "<li>Perform comprehensive dental examinations, evaluations, and treatment planning.</li>"}]},
    {"id": "7e10ea46-98be-4bd1-a3ca-57d153b25c61", "text": "Sales Engineer", "categories": {"location": "New York, New York"},
     "description": "We believe Sales Engineers at Lever are involved in all stages of the customer’s development lifecycle"},
]


def lever_page(rows):
    return [{**j, "hostedUrl": "https://jobs.lever.co/leverdemo/" + j["id"]} for j in rows]


def board(env, ats, token):
    Path(env.targets).write_text(json.dumps([{"company": "Example", "ats": ats, "token": token}]))


def oversized():
    return 200, {}, b" " * (discover.MAX_RESPONSE_BYTES + 1)


@pytest.mark.parametrize("ending,error", [
    ("complete", None), ("smaller", None), ("single too large", "size limit"),
    ("no description", "missing Lever description"), ("overlap", "repeated Lever posting id"), ("refused", "HTTP 403"),
    ("bad shape", "invalid Lever page"), ("wrong board", "Lever posting URL"),
    ("time", "time budget reached"), ("budget", "page budget reached"),
])
def test_lever_requires_an_empty_page_before_ingesting(env, monkeypatch, ending, error):
    board(env, "lever", "leverdemo")
    pages, clock = [], [0.0]
    if ending == "budget":
        monkeypatch.setattr(large_boards, "LEVER_PAGE_BUDGET", 2)

    def reply(url, timeout):
        query = parse_qs(urlsplit(url).query)
        if "skip" not in query:
            return oversized()
        offset = int(query["skip"][0])
        limit = int(query["limit"][0])
        pages.append((offset, limit))
        if offset == 2 and (ending == "single too large" or (ending == "smaller" and limit > 1)):
            return oversized()
        if offset == 2 and ending == "time":
            clock[0] += large_boards.READ_SECONDS
        if offset == 2 and ending == "refused":
            return 403, {}, b""
        if offset == 2 and ending == "bad shape":
            return 200, {}, b'{"error":"not a page"}'
        start = 1 if offset == 2 and ending == "overlap" else offset
        page = lever_page(POSTS[start:start + min(2, limit)])
        if offset == 2 and ending == "no description":
            page[0]["description"] = "<p></p>"
        if offset == 2 and ending == "wrong board":
            page[0]["hostedUrl"] = page[0]["hostedUrl"].replace("/leverdemo/", "/another/")
        return 200, {}, json.dumps(page).encode()

    client = discover.PoliteClient(opener=reply, min_interval=0, clock=lambda: clock[0])
    result = discover.run(env.targets, client=client, today=TODAY)
    with closing(sqlite3.connect(env.db)) as db:
        saved = db.execute("SELECT board, external_id FROM discovered ORDER BY rowid").fetchall()
    offsets = [offset for offset, _ in pages]
    if ending in {"smaller", "single too large"}:
        sizes = [size for offset, size in pages if offset == 2]
        assert sizes[-1] == 1 and len(sizes) > 1 and sizes == sorted(set(sizes), reverse=True)
    if error:
        assert error in result["failed"][0]["error"]
        assert not saved and not result["targets"] and not result["new"]
        assert list(dict.fromkeys(offsets)) == [0, 2]
    else:
        assert saved == [("leverdemo", j["id"]) for j in POSTS]
        assert list(dict.fromkeys(offsets)) == [0, 2, 3]
        assert [j["title"] for j in result["new"]] == [j["text"] for j in POSTS]
        jd = (env.opps / result["new"][1]["folder"] / "JD.md").read_text()
        assert "Perform comprehensive dental examinations" in jd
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


@pytest.mark.parametrize("ats,token,fixture", [("greenhouse", "exampleco", "greenhouse_jobs.json"),
                                              ("lever", "samplecorp", "lever_postings.json")])
def test_small_and_large_reads_keep_the_same_postings(ats, token, fixture):
    target = discover.make_target({"ats": ats, "token": token, "company": "Example"})
    url = discover.ADAPTERS[ats][0](token)
    calls = []
    healthy = discover.fetch_target(fake_client(calls), target)
    assert calls == [url]
    full = json.loads((Path(FIXTURES) / fixture).read_text())
    overrides = {url: oversized()}

    def ok(obj):
        return 200, {}, json.dumps(obj).encode()

    if ats == "greenhouse":
        light = [{k: v for k, v in j.items() if k != "content"} for j in full["jobs"]]
        overrides[discover.greenhouse_list_url(token)] = ok({**full, "jobs": light})
        for job in full["jobs"]:
            overrides[discover.greenhouse_job_url(token, job["id"])] = ok(job)
    else:
        page = f"{url}&limit={large_boards.LEVER_PAGE_SIZE}&skip="
        overrides[page + "0"] = ok(full)
        overrides[page + str(len(full))] = ok([])
    assert discover.fetch_target(fake_client(overrides=overrides), target) == healthy


@pytest.mark.parametrize("ats", ["greenhouse", "lever"])
def test_malformed_board_does_not_stop_the_next_alert(ats):
    bad = discover.make_target({"ats": ats, "token": "leverdemo", "company": "Malformed"})
    good = discover.make_target({"ats": "ashby", "token": "demoorg", "company": "Next"})
    url = discover.ADAPTERS[ats][0]("leverdemo")
    page = (discover.greenhouse_list_url("leverdemo") if ats == "greenhouse" else
            f"{url}&limit={large_boards.LEVER_PAGE_SIZE}&skip=0")
    data = ({"jobs": [{"id": 127817, "title": "Vault Designer", "location": "NYC"}]} if ats == "greenhouse" else
            [{**lever_page(POSTS[:1])[0], "categories": "Atlanta"}])
    client = fake_client(overrides={url: oversized(), page: (200, {}, json.dumps(data).encode())})
    resolver = linkedin_alerts.Resolver([bad, good], client)
    assert resolver.roles_for("Malformed") is None and "source changed" in resolver.failed[0]["error"]
    assert resolver.roles_for("Next")[0].title == "Head of Operations"


@pytest.mark.parametrize("fallback", [True, False])
def test_invalid_greenhouse_link_does_not_prevent_other_boards_from_saving(env, fallback):
    Path(env.targets).write_text(json.dumps([{"company": "Example Co", "ats": "greenhouse", "token": "exampleco"},
                                            {"company": "DemoOrg", "ats": "ashby", "token": "demoorg"}]))
    jobs = json.loads((Path(FIXTURES) / "greenhouse_jobs.json").read_text())["jobs"]
    jobs[-1]["absolute_url"] = {"href": jobs[-1]["absolute_url"]}
    response = 200, {}, json.dumps({"jobs": jobs}).encode()
    urls = {discover.greenhouse_url("exampleco"): oversized() if fallback else response,
            discover.greenhouse_list_url("exampleco"): response}
    for job in jobs:
        urls[discover.greenhouse_job_url("exampleco", job["id"])] = 200, {}, json.dumps(job).encode()
    result = discover.run(env.targets, client=fake_client(overrides=urls), today=TODAY)
    assert [(f["board"], f["error"]) for f in result["failed"]] == [
        ("exampleco", "source changed: invalid Greenhouse posting URL")]
    with closing(sqlite3.connect(env.db)) as db:
        assert db.execute("SELECT DISTINCT board FROM discovered").fetchall() == [("demoorg",)]
    assert any(role["title"] == "Head of Operations" for role in result["new"])


def test_board_deadline_interrupts_a_response_while_bytes_are_still_arriving(monkeypatch):
    # The board deadline covers an active transfer, not just idle sockets or the next retry.
    monkeypatch.setattr(large_boards, "READ_SECONDS", 0.25)
    target = discover.make_target({"ats": "greenhouse", "token": "exampleco", "company": "Example",
                                   "title_include": ["Manager"]})
    stop, finished = threading.Event(), threading.Event()
    reader, writer = socket.socketpair()
    with reader, writer:
        writer.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n")

        def transfer():
            for _ in range(60):
                if stop.wait(0.02):
                    return
                try:
                    writer.sendall(b" ")
                except BrokenPipeError:
                    return
            finished.set()
            writer.sendall(b'{"jobs":[]}')
            writer.shutdown(socket.SHUT_WR)

        def open_response(request, timeout):
            reader.settimeout(timeout)
            response = http.client.HTTPResponse(reader)
            response.begin()
            return response

        monkeypatch.setattr(discover.urllib.request, "build_opener", lambda *a: SimpleNamespace(open=open_response))
        sender = threading.Thread(target=transfer)
        sender.start()
        try:
            with pytest.raises(discover.FetchError, match="time budget reached"):
                discover.fetch_target(discover.PoliteClient(retries=0), target)
            assert not finished.is_set(), "waited for the whole response after the board deadline"
        finally:
            stop.set()
            sender.join()


@pytest.mark.parametrize("ats", ["lever", "greenhouse"])
@pytest.mark.parametrize("wait", ["retry", "host interval"])
def test_no_http_attempt_starts_after_the_board_deadline(ats, wait):
    target = discover.make_target({"ats": ats, "token": "example", "company": "Example"})
    clock, calls = [0.0], []

    def reply(url, timeout):
        calls.append(clock[0])
        if len(calls) == 1:
            return oversized()
        clock[0] = large_boards.READ_SECONDS - 1
        return 503, {}, b""

    def sleep(seconds):
        clock[0] += seconds

    interval = 0 if wait == "retry" else large_boards.READ_SECONDS + 1
    client = discover.PoliteClient(opener=reply, min_interval=interval, clock=lambda: clock[0], sleep=sleep)
    with pytest.raises(discover.FetchError, match="time budget reached"):
        discover.fetch_target(client, target)
    assert calls == ([0.0, 0.0] if wait == "retry" else [0.0])


@pytest.mark.parametrize("ats", ["greenhouse", "lever"])
def test_add_large_board_distinguishes_a_known_limit_from_an_unfinished_count(running, monkeypatch, ats):
    b = running.browser
    targets_edit.write_location(running.targets, {"country": "ES", "cities": ["Madrid"]})
    link = ("https://job-boards.greenhouse.io/vaulttec" if ats == "greenhouse" else "https://jobs.lever.co/leverdemo")
    form = {"url": link, "company": "Large Board", "csrf": b.csrf("/fuentes")}
    jobs = [{"id": 127817, "title": "Vault Designer", "location": {"name": "Madrid, Spain"}},
            {"id": 4001001, "title": "Senior Program Manager", "location": {"name": "Madrid, Spain"}}]
    monkeypatch.setattr(discover, "GREENHOUSE_DETAIL_CAP", 1)
    monkeypatch.setattr(sources, "PREVIEW_REQUESTS", 2)
    base = discover.lever_url("leverdemo")
    overrides = {discover.greenhouse_list_url("vaulttec"): (200, {}, json.dumps({"jobs": jobs}).encode()),
                 base: oversized(), f"{base}&limit={large_boards.LEVER_PAGE_SIZE}&skip=0":
                 (200, {}, json.dumps(lever_page(POSTS[:1])).encode())}
    calls = []

    def client_factory():
        client = fake_client(calls=calls, overrides=overrides)
        opener = client.opener

        def unlocked(url, timeout):
            assert running.app.lock.owner != threading.get_ident(), "network under app lock"
            return opener(url, timeout)

        client.opener = unlocked
        return client

    running.app.client_factory = client_factory
    saved = Path(running.targets).read_bytes()
    if ats == "lever":
        entry = b.get("/fuentes")[2]
        assert "Revisar enlace" in entry and "verás cuántas vacantes traería" not in entry
    b.post("/fuentes/revisar", form)
    if ats == "greenhouse":
        unfiltered = b.get("/fuentes/nueva")[2]
        assert "Si la descarga completa supera el límite" in unfiltered and "Agregar empresa</button>" in unfiltered
        form["ciudad0"] = "1"
        b.post("/fuentes/revisar", {**form, "recontar": "1"})
        page = b.get("/fuentes/nueva")[2]
        assert "máximo 1" in page and "Volver a contar" in page and "Agregar empresa</button>" not in page
        b.post("/fuentes/agregar", form)
        assert Path(running.targets).read_bytes() == saved
        form["puestos"] = "Designer"
        b.post("/fuentes/revisar", {**form, "recontar": "1"})
        assert "Vault Designer" in b.get("/fuentes/nueva")[2]
        assert calls == [discover.greenhouse_list_url("vaulttec")] * 3
        b.post("/fuentes/agregar", {**form, "puestos": ""})
        assert Path(running.targets).read_bytes() == saved
        page = b.get("/fuentes/nueva")[2]
        assert "máximo 1" in page and 'name=puestos value=""' in page
        b.post("/fuentes/revisar", {**form, "recontar": "1"})
    else:
        page = b.get("/fuentes/nueva")[2]
        assert "La vista previa no terminó" in page and "Agregar empresa</button>" in page
        assert len(calls) == 2
    assert Path(running.targets).read_bytes() == saved
    b.post("/fuentes/agregar", form)
    assert "Large Board" in [t["company"] for t in targets_edit.read_targets(running.targets)]


@pytest.mark.parametrize("bad", ["total", "repeated"])
def test_preview_refuses_incomplete_greenhouse_index(bad):
    job = {"id": 127817, "title": "Vault Designer", "location": {"name": "NYC"}}
    payload = {"jobs": [job] if bad == "total" else [job, job], "meta": {"total": 2}}
    client = fake_client(overrides={discover.greenhouse_list_url("vaulttec"): (200, {}, json.dumps(payload).encode())})
    with pytest.raises(sources.Unreadable, match="cambió su formato"):
        sources.preview({"ats": "greenhouse", "token": "vaulttec"}, "Example", client)
