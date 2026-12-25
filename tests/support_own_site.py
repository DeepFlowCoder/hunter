"""Helpers and fixtures of test_own_site.py that other test files share; imported from here, never from the test file."""
import json
from tooling import discover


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
