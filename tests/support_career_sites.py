"""Helpers and fixtures of test_career_sites.py that other test files share; imported from here, never from the test file."""
import json
from tooling import discover


def http_client(responses):
    calls, sleeps, clock = [], [], [0.0]

    def opener(url, timeout, *, data=None):
        body = json.loads(data) if data is not None else None
        calls.append((url, body, timeout))
        value = responses(url, body)
        if isinstance(value, Exception):
            raise value
        if isinstance(value, tuple):
            return value
        return 200, {}, (value.encode() if isinstance(value, str) else json.dumps(value).encode())

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    return discover.PoliteClient(opener=opener, sleep=sleep, clock=lambda: clock[0]), calls, sleeps
