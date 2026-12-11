"""Parse a YAML file once per content: every app screen re-reads the same small files.

PyYAML's pure-Python parser dominates a page view on profiles and targets, so
the parsed value is kept per path and reused while the file's bytes are
identical; any edit (by the app, an editor or another process) is a new parse.
Callers get their own deep copy, so mutating a result (Mi perfil edits the
profile dict) never leaks into the cache. Parse errors are not cached.
"""
import copy
import threading

_parsed = {}  # path -> (bytes, value)
_lock = threading.Lock()


def safe_load_file(path):
    """yaml.safe_load of the file at `path`; FileNotFoundError propagates as before."""
    import yaml
    with open(path, "rb") as f:
        raw = f.read()
    with _lock:
        hit = _parsed.get(path)
    if hit is None or hit[0] != raw:
        value = yaml.safe_load(raw.decode("utf-8"))
        hit = (raw, value)
        with _lock:
            _parsed[path] = hit
    return copy.deepcopy(hit[1])
