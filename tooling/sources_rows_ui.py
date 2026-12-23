"""Fuentes › «Más fuentes»: each other way into Hunter's vacancies (Gmail, Get on Board, LinkedIn connections, a pasted
alert) as one row with its state as a chip; the row opens to its small form in place, with no script."""
try:
    from ui_base import _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling.ui_base import _e


def rows(items):
    """`items` are (id, name, chip text, connected, open, body HTML); connected is True, False or None (no state)."""
    out = []
    for ident, name, text, connected, opened, body in items:
        chip = f"<span class=\"chip{' is-ok' if connected else ''}\">{_e(text)}</span>"
        out.append(f"<details class=srow id={ident}{' open' if opened else ''}><summary><b>{_e(name)}</b>{chip}</summary>"
                   f"<div class=srow-body>{body}</div></details>")
    return f"<section class=box aria-label=\"Más fuentes\">{''.join(out)}</section>"
