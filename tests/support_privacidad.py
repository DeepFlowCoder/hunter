"""What the window tests use to say that a fictitious password went nowhere it must not, without ever printing it.

Every check works over the ORIGINAL strings (a body's decoded values, a process's own arguments, a file's parsed contents), never
over a re-serialised copy, because a JSON dump escapes the quotes inside the value and hides it. Each `assert_*` helper decides
first and asserts a plain boolean, so a failure shows `assert False` and no value, body, argument or store."""
import base64
import json
from pathlib import Path
from urllib.parse import quote


def texts(node):
    """Every string inside a value: keys and values, at any depth."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, item in node.items():
            yield from texts(key)
            yield from texts(item)
    elif isinstance(node, (list, tuple)):
        for item in node:
            yield from texts(item)


def carries(text, value):
    """Whether a text holds the value in the clear, as base64 or percent-encoded: a boolean, never the text."""
    return any(form in text for form in (value, base64.b64encode(value.encode()).decode(), quote(value), quote(value, safe="")))


def leaks(things, value):
    """Whether any of the things (bodies, argument lists) holds the value, judged on their decoded strings and on their dump."""
    return any(carries(text, value) for thing in things for text in (*texts(thing), json.dumps(thing)))


def files_leak(paths, value):
    """Whether any file holds the value: a JSON file by its parsed strings, any file by its raw text."""
    for path in paths:
        raw = Path(path).read_text(errors="ignore")
        try:
            parsed = [json.loads(raw)]
        except ValueError:
            parsed = [json.loads(line) for line in raw.splitlines() if line.startswith(("{", "["))] if raw.startswith(("{", "[")) else []
        if carries(raw, value) or leaks(parsed, value):
            return True
    return False


def assert_no_leak(things, value, seen=True):
    """`seen`: at least one thing was observed (an observer that saw nothing proves nothing)."""
    clean = bool(things) or not seen
    clean = clean and not leaks(things, value)
    assert clean


def assert_files_clean(paths, value):
    clean = not files_leak(paths, value)
    assert clean
