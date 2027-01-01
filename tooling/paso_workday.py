"""The form window's identity for a Workday application step, which has no form of its own.

Workday's steps after sign-in (My Information through Review) draw their questions straight in the page and send them by
script with Save and Continue, so the window's usual identity (a form whose own action is the role's application address)
never holds there. `page` is what such a step is recognised by instead, on the server's side: the role's saved link names
the tenant's exact host and the posting's own path, and the window shows that path followed by /apply/<step>. The window adds
what only it can see before a standing answer is written or «Comprobar ahora» reads the step: the top frame, no password field
(a sign-in is never a step of the application) and no question inside a form. Sending keeps the form identity alone.
"""
import re
import urllib.parse

from tooling import career_sites, prefill

# A leading language such as en-US: the same posting in another language, never another posting.
LANGUAGE = re.compile(r"[a-z]{2}-[A-Z]{2}")


def _posting_path(segments):
    return segments[1:] if segments and LANGUAGE.fullmatch(segments[0]) else segments


def first_step(row):
    """Where a window that works ahead of the person starts the role's Workday application: its posting's /apply/applyManually,
    where Workday parses no CV into the answers and copies no earlier application, so every answer is the fill's, and each step
    ends in the «Save and Continue» the advance script presses. None for any other system, or when `page` would not name it the role's own."""
    try:
        url = prefill.apply_url(row)
        if not url or prefill.route(url)[0] != "workday":
            return None
    except (ValueError, OSError):
        return None
    parts = urllib.parse.urlsplit(url)
    segments = career_sites.strip_apply([x for x in parts.path.split("/") if x]) + ["apply", "applyManually"]
    step = urllib.parse.urlunsplit(("https", parts.hostname, "/" + "/".join(segments), "", ""))
    return step if page(row, step) else None


def page(row, url):
    """The step's address (as the window reports it, fragment dropped) when `url` is a Workday /apply/<step> page of the
    role's own posting, else None.

    Granted only when the page is a whole posting path plus /apply/<step> on the tenant's host, and one of the role's own
    links (its saved link or the official one) has exactly that host (no trailing dot) and that posting path, letter case
    included; a language segment before the site may differ. Another role's page, another tenant, another site and any
    other sub-page of the posting name nothing. The role's own file is read here, so a failed read only withholds the
    identity."""
    try:
        parts = urllib.parse.urlsplit(url or "")
        found = prefill.route(url)
        known = prefill.identities(row, deep=True)
    except (ValueError, OSError):
        return None
    host = parts.hostname or ""
    segments = [x for x in parts.path.split("/") if x]
    if (found[0] != "workday" or found not in known or host.endswith(".") or not prefill._is_posting_page(url)
            or len(segments) < 3 or segments[-2].lower() != "apply" or segments[-1].lower() not in career_sites.APPLY_STEPS):
        return None
    posting = _posting_path(segments[:-2])
    for mine in (row.get("url") or "", prefill._official(row)):
        try:
            own = urllib.parse.urlsplit(mine)
            same = mine and own.scheme == "https" and own.hostname == host and prefill.route(mine) == found
        except ValueError:
            continue
        if same and _posting_path(career_sites.strip_apply([x for x in own.path.split("/") if x])) == posting:
            return urllib.parse.urlunsplit(parts._replace(fragment=""))
    return None
