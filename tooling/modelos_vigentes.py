"""Weekly check that providers.CATALOG lists every current Anthropic model (workflow `modelos`, never a pull request).

It reads the "Claude API ID" row of the official models page and fails, naming the ids, when one is missing from the
catalog. It never changes anything: adding a model stays a reviewed change with its price and verification date.
"""
import re
import sys
import urllib.request

from tooling import providers

PAGE = "https://platform.claude.com/docs/en/about-claude/models/overview.md"
MAX_BYTES = 2_000_000
_ID = re.compile(r"`(claude-[a-z0-9-]+)`")


def fetch(opener=None):
    """The page text. `opener(request, timeout)` is injected by tests; no redirect leaves the fixed address."""
    request = urllib.request.Request(PAGE, headers={"User-Agent": "model-catalog-check"})
    with (opener or urllib.request.urlopen)(request, timeout=30) as response:
        return response.read(MAX_BYTES).decode("utf-8", "replace")


def current(page):
    """The API ids of the page's latest models, from its «Claude API ID» row; empty when the row is absent."""
    for line in page.splitlines():
        if line.lstrip().startswith("| Claude API ID"):
            return list(dict.fromkeys(_ID.findall(line)))
    return []


def missing(page):
    """Current ids the catalog does not list."""
    return [model for model in current(page) if model not in providers.CATALOG]


def main(opener=None):
    page = fetch(opener)
    ids = current(page)
    if not ids:
        print("The models page has no «Claude API ID» row: the check cannot read it.", file=sys.stderr)
        return 2
    absent = missing(page)
    if absent:
        print("Missing from providers.CATALOG: " + ", ".join(absent), file=sys.stderr)
        return 1
    print("providers.CATALOG lists every current model: " + ", ".join(ids))
    return 0


if __name__ == "__main__":
    sys.exit(main())
