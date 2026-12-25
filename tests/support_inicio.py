"""Helpers and fixtures of test_inicio.py that other test files share; imported from here, never from the test file."""
import os
from tooling import discover
from tests.support_discover import TODAY


def _search(running):
    """«Buscar ahora», as the person presses it, to its end."""
    assert running.browser.post("/buscar", {"csrf": running.browser.csrf()})[0] == 303
    running.app.search.thread.join(30)


def _daily_search(running, failing=(), day=TODAY):
    """The daily search's board read as tooling/daily.sh runs it (`discover.py run`): another process, so nothing of
    it reaches the app's memory; only its report."""
    original = discover.fetch_target

    def fetch_board(client, target):
        if target["company"] in failing:
            raise discover.FetchError("https://boards.example.test/jobs", "HTTP 500")
        return original(client, target)

    discover.fetch_target = fetch_board
    try:
        discover.run(running.targets, client=running.app.client_factory(), today=day, log=open(os.devnull, "w"))
    finally:
        discover.fetch_target = original
