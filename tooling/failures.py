"""One recorder for every unexpected failure: the bounded private log beside the pipeline database."""
import os
import sys
import threading
import urllib.parse

try:
    import pipeline_db
    import search_log
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import pipeline_db, search_log

LOG_NAME = "search-errors.log"
# The app binds its own process lock; search_log.write asks its caller to serialize writes with it.
_lock = threading.RLock()


def bind(lock):
    global _lock
    _lock = lock


def route(handler):
    """Method and path of a request: never the query string, which can carry a token or a role's text."""
    return f"{handler.command} {urllib.parse.urlsplit(handler.path).path}"


def record(source, error):
    """Keep the traceback of `error` under `source`; never raises, so a full disk cannot hide the real failure.

    Returns True when the traceback reached the file. app.log (what Ayuda > Ver el registro opens) gets one
    line naming the source and the private file, never the traceback.
    """
    try:
        with _lock:
            search_log.write(os.path.join(os.path.dirname(pipeline_db.DB), LOG_NAME), source, error)
        print(f"app: falla en {source}; la traza está en {LOG_NAME}, junto a la base de datos", file=sys.stderr)
        return True
    except Exception as write_error:
        print(f"app: no pude guardar la traza de {source}: {write_error}", file=sys.stderr)
        return False


def install_thread_hook():
    """Record what ends a thread (once per process), then let the default hook print it as before."""
    if getattr(threading.excepthook, "recorder", False):
        return
    previous = threading.excepthook

    def hook(args):
        if args.exc_type is not SystemExit and args.exc_value is not None:
            record(f"thread {getattr(args.thread, 'name', '?')}", args.exc_value)
        previous(args)

    hook.recorder = True
    threading.excepthook = hook
