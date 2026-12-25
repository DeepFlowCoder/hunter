#!/usr/bin/env python3
"""mail_link.py — which role of a company a message is about (mail_replies.py).

In order: the job id the mail names, the title it names, the company's one role in process (the only one with
process mail already, else the only one the person applied to).
Anything else stays unlinked, for the person to assign: a wrong role moves its stage and shows another role's
interview date, so a guess costs more than a mail waiting.
"""
import re

_ID = re.compile(r"(?<![a-z0-9])[a-z]{0,4}\d{5,}(?![a-z0-9])")
MIN_TITLE = 8  # characters of a folded title: shorter ones («manager») appear in any mail


def ids_in(text):
    """The job ids a folded text names: runs of five digits or more, with a short letter prefix."""
    return set(_ID.findall(text))


def token(company):
    return re.sub(r"[^a-z0-9]", "", company.lower())


def _alive(candidates, closed):
    """The roles still open, when any is; else all of them (a rejected role's later mail still belongs to it)."""
    return [r for r in candidates if r["status"] not in closed] or candidates


def by_id(text, candidates):
    named = ids_in(text)
    return [r for r in candidates if r["ids"] & named]


def by_title(text, candidates):
    """The roles whose title the mail names, narrowed to the longest title named: «Program Manager» does not
    beat «Senior Program Manager, Payments» when the mail names the latter."""
    found = [(len(t), r) for r in candidates
             if len(t := r["title"]) >= MIN_TITLE
             and re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text)]
    best = max((n for n, _ in found), default=0)
    return [r for n, r in found if n == best]


def link(company, roles, text, prior, closed, in_process):
    """-> the key of the role the folded `text` is about, or "".

    `prior` are the events already kept: the role is the company's only one in process when no id or title decides.
    `roles` are the company's: [{key, title (folded), status, ids (folded)}]. `closed` and `in_process` are the stage
    names of workflow.py, passed in so this module imports nothing of the project."""
    candidates = roles
    for step in (by_id, by_title):
        found = step(text, candidates)
        hit = _alive(found, closed) if found else []
        if len(hit) == 1:
            return hit[0]["key"]
        if hit:
            candidates = hit  # several share the id or title: only a narrower one may decide
    return only_with_mail(company, prior, candidates, in_process)


def only_with_mail(company, prior, candidates, in_process):
    """The company's one role the person is in process with: the only one that already has process mail, else the
    only one at a stage past applying."""
    kept = {r["key"] for r in candidates}
    keys = {e["key"] for e in prior if e.get("key") in kept and token(e.get("company") or "") == token(company)}
    if not keys:
        keys = {r["key"] for r in candidates if r["status"] in in_process}
    return keys.pop() if len(keys) == 1 else ""
