"""Long lists show 25 at a time: «25 de 374» and «Ver 25 más», always the same order, only longer.

The next page is the same list asked for `n` rows (`?n=50`); nothing is stored. The helpers take
a prefix of the already ordered items, so what you saw stays where it was.
"""
import urllib.parse

STEP = 25
MAX = 5000


def limit(q):
    """The number of rows asked for: at least one step, in whole steps, never beyond MAX."""
    try:
        n = int(q.get("n") or STEP)
    except (TypeError, ValueError):
        n = STEP
    return min(max(n, STEP), MAX) // STEP * STEP


def take(items, n, size=lambda item: 1, shrink=None):
    """The first `n` rows' worth of `items` (each item may hold several rows) -> (items, rows shown).

    The item that crosses the line is cut with `shrink(item, room)`, so the count is exact.
    """
    out, used = [], 0
    for item in items:
        if used >= n:
            break
        s = size(item)
        if used + s <= n or shrink is None:
            out.append(item)
            used += s
        else:
            out.append(shrink(item, n - used))
            used = n
    return out, used


def marker(start, size=1):
    """Anchors for the rows [start, start+size): «Ver más» lands on the item holding row 25, 50, ..."""
    first = -(-start // STEP) * STEP
    return "".join(f"<span id=desde-{i}></span>" for i in range(max(first, STEP), start + size, STEP))


def footer(path, params, shown, total, n):
    """«25 de 374» and the link to 25 more, or just the count when everything is shown."""
    if total <= STEP:
        return ""
    text = f"<p class=count role=status>{shown} de {total}</p>"
    if shown >= total:
        return f"<nav class=more-rows aria-label=\"Más filas\">{text}</nav>"
    step = min(STEP, total - shown)
    query = urllib.parse.urlencode({**params, "n": n + STEP}).replace("&", "&amp;")
    return (f"<nav class=more-rows aria-label=\"Más filas\">{text}<a class=\"btn t\" "
            f"href=\"{path}?{query}#desde-{n}\">Ver {step} más</a></nav>")
