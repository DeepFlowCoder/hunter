"""Private state files: a missing file is a new store, an unreadable one is never overwritten.

`read` returns the default only when the file does not exist. Any other failure raises
`Unreadable`; a file whose text cannot be parsed raises `Corrupt`, an `Unreadable` that
`read_for_write` and `update` move aside with its date (`set_aside`) before a fresh one
starts, so damaged bytes are kept. `write` (text) and `write_bytes` are the one private
atomic write: a unique temporary file beside the target, mode 0600, its bytes read back
before and after the rename.
"""
import datetime as dt
import json
import os
import tempfile
from pathlib import Path


class Unreadable(OSError):
    """An existing state file could not be read; its bytes stay where they are."""

    def __init__(self, path):
        self.target = Path(path)
        super().__init__(f"No pude leer {self.target.name}; no lo sobrescribí.")


class Corrupt(Unreadable):
    """The file exists but its text is not valid JSON of the expected shape."""


def read(path, default):
    """Parse `path`, or return `default` only when it does not exist yet.

    Any other failure (permissions, too many open files, invalid or undecodable JSON,
    or a parsed value of another shape) raises `Unreadable`; the file is never changed.
    """
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return default
    except UnicodeDecodeError as exc:
        raise Corrupt(path) from exc
    except OSError as exc:
        raise Unreadable(path) from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise Corrupt(path) from exc
    if default is not None and not isinstance(data, type(default)):
        raise Corrupt(path)
    return data


def write(path, text):
    """Write `text` as UTF-8, atomically and privately (see `write_bytes`)."""
    write_bytes(path, text.encode("utf-8"))


def write_bytes(path, data):
    """Write `data` atomically and privately: a unique temporary file, 0600, verified.

    The check compares bytes: a text-mode read back would turn CRLF into LF and refuse a
    file such as a CSV export whose lines end in CRLF."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(dir=target.parent, prefix=".private-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        if Path(temporary).read_bytes() != data:
            raise OSError("No pude verificar el archivo privado.")
        os.replace(temporary, target)
        if target.read_bytes() != data:
            raise OSError("No pude verificar el archivo guardado.")
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def set_aside(path):
    """Move an existing damaged file to a dated sibling; -> the new path, or None if missing."""
    path = Path(path)
    if not path.exists():
        return None
    base = path.with_name(f"{path.name}.corrupt-{dt.date.today().isoformat()}")
    aside, n = base, 1
    while aside.exists():
        aside = base.with_name(f"{base.name}.{n}")
        n += 1
    os.replace(path, aside)
    return aside


def read_for_write(path, default):
    """Read for a write path: a missing file returns `default`; a file that fails to parse
    is moved aside with its date and `default` is returned, so a fresh one can start; a
    transient read failure still raises `Unreadable` and leaves the bytes where they are."""
    try:
        return read(path, default)
    except Corrupt:
        set_aside(path)
        return default


def update(path, changes, **json_args):
    """Merge `changes` over the file's JSON object.

    A transient read failure raises `Unreadable` and leaves the file untouched. A file that
    fails to parse is moved aside with the date before a fresh one is written, so nothing
    is destroyed. Callers hold whatever lock serializes writers of `path`.
    """
    path = Path(path)
    current = read_for_write(path, {})
    json_args.setdefault("ensure_ascii", False)
    json_args.setdefault("indent", 2)
    write(path, json.dumps({**current, **changes}, **json_args))
