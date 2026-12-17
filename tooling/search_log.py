"""Bounded, private failure log (searches, screens, jobs and threads); traceback frames never capture locals."""
import datetime
import os
import re
from pathlib import Path
import tempfile
import traceback

MAX_BYTES = 256 * 1024
# A library's message can echo a request header or a key; these shapes never reach the file.
SECRET = re.compile(r"sk-[A-Za-z0-9_-]{12,}|(?i:bearer)\s+[A-Za-z0-9._~+/=-]{12,}|(?i:x-api-key[\"']?\s*[:=]\s*)[\"']?[A-Za-z0-9._-]{12,}")


def write(path, source, error):
    """Keep the latest tracebacks in one 0600 file (including chained errors).

    A single oversized diagnostic is explicitly clipped. No request bodies,
    mail contents or local variables are collected by this logger.
    The caller serializes writes with the app's process/thread lock.
    """
    path = Path(path)
    trace = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    trace = SECRET.sub("[secret removed]", trace)
    entry = (f"\n{datetime.datetime.now().isoformat(timespec='seconds')} [{source}]\n" + trace).encode("utf-8")
    if len(entry) > MAX_BYTES:
        marker = b"[oversized traceback clipped]\n"
        entry = marker + entry[-(MAX_BYTES - len(marker)):].decode("utf-8", errors="ignore").encode("utf-8")
    try:
        with path.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            stream.seek(max(0, stream.tell() - (MAX_BYTES - len(entry))))
            previous = stream.read(MAX_BYTES - len(entry)).decode("utf-8", errors="ignore").encode("utf-8")
    except FileNotFoundError:
        previous = b""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".search-errors-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(previous + entry)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
