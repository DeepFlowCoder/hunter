#!/usr/bin/env python3
"""mail_follow.py — companies the person says they are in a process with, whose mail Hunter follows.

A company enters the mail reads (`mail_replies.pipeline_companies`) when it has a role in the pipeline. A process
started outside Hunter has none, so the person adds the company from ＋ in one line. Only the name is kept, in
data/mail_companies.json beside the mail events, and nothing else changes: its mail is read by the same rules as
any pipeline company's, and a stage moves only on the person's tap.
"""
import json
import os
import re

try:
    import geography
    import state_file
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import geography, state_file

MIN_TOKEN = 4  # mail_replies.pipeline_companies ignores names whose domain-like token is shorter
MAX_NAME = 60


def path():
    events = os.environ.get("MAIL_EVENTS") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "mail_events.json")
    return os.path.join(os.path.dirname(events), "mail_companies.json")


def names():
    """The companies added, in the order they were added. A file that cannot be read shows as none."""
    try:
        found = state_file.read(path(), [])
    except state_file.Unreadable:
        return []
    return [n for n in found if isinstance(n, str) and n.strip()] if isinstance(found, list) else []


def add(name):
    """Keep one company name the person typed. -> the name as kept. ValueError, in Spanish, when it cannot be followed.

    Call under the app lock."""
    name = " ".join((name or "").split())
    if not name or len(name) > MAX_NAME:
        raise ValueError("Escribe el nombre de la empresa en una línea.")
    if len(re.sub(r"[^a-z0-9]", "", geography.fold(name))) < MIN_TOKEN:
        raise ValueError("Escribe el nombre completo de la empresa: Hunter lo compara con el dominio de sus correos.")
    kept = state_file.read_for_write(path(), [])
    kept = [n for n in kept if isinstance(n, str)]
    if name.casefold() not in {n.casefold() for n in kept}:
        state_file.write(path(), json.dumps(kept + [name], ensure_ascii=False, indent=2))
    return name
