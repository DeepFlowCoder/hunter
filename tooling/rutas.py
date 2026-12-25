"""Route declarations of the local app. Each screen lists its own routes with their marks; app.make_handler
only gathers them, and app's dispatch reads the marks from this table.

A route is either a session route (the default: answered after the session check, from the GET or POST table)
or a before-session route (before_session=True: answered before the session check, by the iPhone API, pairing,
Chrome extension and form window doors). A prefix route (prefix=True) matches every path under its path.

Marks, each read by the dispatch in app.py:
- lock "app" (default, session routes only): the request runs under the app lock; a GET also runs the workflow pass first.
- lock "own" (session routes only): the screen takes its own short scopes (Keychain, window program, model call); no app lock is held.
- upload (POST only): a raw-body POST (a file the person picked): CSRF comes in a header, the body is spooled before the lock
  and read at most `upload` bytes; upload_empty allows an empty body.
- mac_only (POST only, session routes only): a phone session answers 403 with this text before the handler runs.

A mark the dispatch does not read for a route's kind is refused here, so it cannot be silently ignored. Table
refuses a session route that a before-session route answers first, since it would never be reached.
"""
from dataclasses import dataclass
from typing import Callable, Optional

METHODS = ("GET", "POST", "ANY")
LOCKS = ("app", "own")


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    fn: Callable
    lock: str = "app"
    upload: Optional[int] = None
    upload_empty: bool = False
    mac_only: Optional[str] = None
    before_session: bool = False
    prefix: bool = False

    def __post_init__(self):
        if self.method not in METHODS or self.lock not in LOCKS or not self.path.startswith("/"):
            raise ValueError(f"route {self.method} {self.path}: bad method or lock")
        if self.method == "ANY" and not self.before_session:
            raise ValueError(f"route {self.path}: only a before-session route may take any method")
        if self.prefix and not self.before_session:
            raise ValueError(f"route {self.path}: a prefix route answers before the session check")
        if self.upload is not None and self.method != "POST":
            raise ValueError(f"route {self.path}: an upload is a POST")
        if self.mac_only is not None and self.method != "POST":
            raise ValueError(f"route {self.path}: a Mac-only route is a POST")
        if self.before_session and (self.lock != "app" or self.upload is not None or self.mac_only is not None):
            raise ValueError(f"route {self.path}: a before-session route takes no lock, upload or Mac-only mark; its door decides")
        if self.upload is not None and (self.lock != "app" or self.mac_only is not None):
            raise ValueError(f"route {self.path}: an upload takes the app lock and no Mac-only mark: its spool runs before the handler")


class Table:
    """The assembled routes. Session routes map path to fn for the GET and POST dicts the test pins; the
    marks stay on the Route objects, which the dispatch reads."""

    def __init__(self, declared):
        """declared: (screen name, routes) pairs, in the order the screens are listed in app.make_handler."""
        self._owner = {}
        self._session = {"GET": {}, "POST": {}}
        self._before = {}
        self._prefixes = []
        for screen, routes in declared:
            for r in routes:
                key = (r.method, r.path)
                if key in self._owner:
                    raise ValueError(f"route {r.method} {r.path} is declared by {self._owner[key]} and by {screen}")
                self._owner[key] = screen
                if r.before_session:
                    if r.prefix:
                        self._prefixes.append(r)
                    else:
                        self._before[key] = r
                else:
                    if r.method == "ANY":
                        raise ValueError(f"route {r.path} from {screen} takes any method but is not before the session")
                    self._session[r.method][r.path] = r
        self._prefixes.sort(key=lambda r: -len(r.path))  # longest prefix first
        for method, routes in self._session.items():
            for path in routes:
                hidden_by = self.before(method, path)
                if hidden_by is not None:
                    raise ValueError(f"route {method} {path} from {self._owner[(method, path)]} is answered first by "
                                     f"{hidden_by.method} {hidden_by.path}, from {self._owner[(hidden_by.method, hidden_by.path)]}")

    def session(self, method, path):
        """The route answered after the session check, or None."""
        return self._session.get(method, {}).get(path)

    def before(self, method, path):
        """The route answered before the session check, or None."""
        r = self._before.get((method, path)) or self._before.get(("ANY", path))
        if r is not None:
            return r
        for p in self._prefixes:
            if p.method in (method, "ANY") and path.startswith(p.path):
                return p
        return None

    def pages(self, method):
        """path -> fn for the session routes of one method: what app.Handler serves as GET or POST."""
        return {path: r.fn for path, r in self._session[method].items()}

    def marks(self):
        """(method, path) -> Route for every route, before-session ones included."""
        out = {}
        for r in list(self._before.values()) + self._prefixes:
            out[(r.method, r.path)] = r
        for method, routes in self._session.items():
            for path, r in routes.items():
                out[(method, path)] = r
        return out

    def owner(self, method, path):
        return self._owner.get((method, path))
