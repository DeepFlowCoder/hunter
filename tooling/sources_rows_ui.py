"""Fuentes › «Más fuentes»: each other way into Hunter's vacancies (Gmail, Get on Board, LinkedIn connections, a pasted
alert) as one row (name, a line on what it does, state chip, ›) that opens its own page at /fuentes?fuente=<id>."""
import urllib.parse
try:
    from ui_base import _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling.ui_base import _e

# A source's page is always this address, so a form's redirect and the guide's link agree on it.
def url(ident):
    return "/fuentes?fuente=" + urllib.parse.quote(ident, safe="")


def chip(text, connected):
    return f"<span class=\"chip{' is-ok' if connected else ''}\">{_e(text)}</span>"


def rows(items):
    """`items` are (id, name, line, chip text, connected, body HTML); connected is True, False or None (no state)."""
    out = "".join(
        f"<a class=srow id={ident} href=\"{url(ident)}\"><span class=srow-t><b>{_e(name)}</b>"
        f"<span class=hint>{_e(line)}</span></span>{chip(text, connected)}<span class=srow-go aria-hidden=true>›</span></a>"
        for ident, name, line, text, connected, _ in items)
    return f"<section class=box aria-label=\"Más fuentes\">{out}</section>"


def page_body(item):
    """One source's page: its name and state, the line on what it does, then its steps (one filled button at most)."""
    _, name, line, text, connected, body = item
    return (f"<h1>{_e(name)}</h1><p class=sub>{_e(line)} {chip(text, connected)}</p>"
            f"<section class=box aria-label=\"{_e(name)}\">{body}</section>")
