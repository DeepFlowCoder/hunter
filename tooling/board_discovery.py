"""Conservative public ATS discovery, independent of the followed targets.

Only generated tokens on three fixed ATS hosts are probed. A token is never
proof of company identity: Greenhouse's board name or the hosted board's title
must match the company's normalized name before its postings can be used.
"""
import datetime
import contextlib
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import sqlite3
import unicodedata

try:
    import discover
except ImportError:
    from tooling import discover

CACHE_PATH = os.environ.get("BOARD_DISCOVERY_CACHE") or os.path.join(
    discover.ROOT, "data", "board_discovery.sqlite")
RETRY_DAYS = 7


def candidate_tokens(company, normalize):
    """Compact, hyphenated and underscored spellings; preserve case for Ashby."""
    words = normalize(company).split()
    if not words:
        return []
    original = "".join(c for c in unicodedata.normalize("NFKD", company)
                       if not unicodedata.combining(c)).replace("&", " and ")
    original_words = re.findall(r"[A-Za-z0-9]+", original)
    tokens = []
    # The full spelling also covers a legal suffix used in the board token.
    for parts in (words, [w.lower() for w in original_words],
                  original_words[:len(words)], original_words):
        for separator in ("", "-", "_"):
            token = separator.join(parts)
            if token and len(token) <= 100 and token not in tokens:
                tokens.append(token)
    return tokens


class _Title(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.inside = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.inside = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.inside = False

    def handle_data(self, data):
        if self.inside:
            self.parts.append(data)


class BoardDiscovery:
    def __init__(self, client, normalize, *, today=None, write_cache=True):
        self.client, self.normalize = client, normalize
        self.today = datetime.date.fromisoformat(today) if today else datetime.date.today()
        self.write_cache = write_cache
        self.roles = {}
        self.failed = []
        self.deferred = set()

    def _cached(self, name):
        path = Path(CACHE_PATH)
        if not path.is_file():
            return None
        # Reading a dry run never creates a DB, journal or table.
        with contextlib.closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            row = con.execute("SELECT ats, token, checked_on FROM boards WHERE company=?",
                              (name,)).fetchone()
        if row is None:
            return None
        ats, token, checked_on = row
        if ats is not None:
            if ats in discover.ADAPTERS and token and discover.BOARD_RX.fullmatch(token):
                return ats, token
            return None
        if self.today - datetime.date.fromisoformat(checked_on) < datetime.timedelta(days=RETRY_DAYS):
            return ()  # confirmed negative, still within its weekly cooldown
        return None

    def _save(self, name, board):
        if not self.write_cache:
            return
        Path(CACHE_PATH).parent.mkdir(parents=True, exist_ok=True)
        with contextlib.closing(sqlite3.connect(CACHE_PATH)) as con, con:
            con.execute("""CREATE TABLE IF NOT EXISTS boards (
                company TEXT PRIMARY KEY, ats TEXT, token TEXT, checked_on TEXT NOT NULL)""")
            ats, token = board if board else (None, None)
            con.execute("INSERT OR REPLACE INTO boards VALUES (?, ?, ?, ?)",
                        (name, ats, token, self.today.isoformat()))

    def _verify(self, company, ats, token):
        if ats == "greenhouse":
            url = f"https://boards-api.greenhouse.io/v1/boards/{token}"
            payload = self.client.get_json(url)
            name = payload.get("name") if isinstance(payload, dict) else ""
        else:
            host = "jobs.lever.co" if ats == "lever" else "jobs.ashbyhq.com"
            title = _Title()
            suffix = "/" if ats == "lever" else ""
            title.feed(self.client.get_text(f"https://{host}/{token}{suffix}"))
            name = "".join(title.parts).strip()
            if ats == "ashby":
                name = re.sub(r"\s+Jobs$", "", name, flags=re.I)
        return isinstance(name, str) and self.normalize(name) == self.normalize(company)

    def _fetch(self, company, ats, token):
        try:
            return discover.fetch_target(self.client, {"company": company, "ats": ats,
                                                       "board": token})
        except discover.FetchError as exc:
            self.failed.append({"company": company, "ats": ats, "board": token,
                                "error": exc.reason})
            return None

    def roles_for(self, company):
        name = self.normalize(company)
        if not name:
            return None
        if name in self.roles:
            return self.roles[name]
        cached = self._cached(name)
        self.roles[name] = None
        if cached == ():
            return None
        if cached:
            # Recheck identity: a token can be renamed or reassigned. Never
            # replace a confirmed board with a negative on a temporary outage.
            ats, token = cached
            try:
                if self._verify(company, ats, token):
                    self.roles[name] = self._fetch(company, ats, token)
            except (discover.FetchError, ValueError, TypeError, KeyError):
                pass
            return self.roles[name]
        for token in candidate_tokens(company, self.normalize):
            for ats in discover.ADAPTERS:
                if ats in self.deferred:
                    continue
                try:
                    if not self._verify(company, ats, token):
                        continue
                except discover.FetchError as exc:
                    # The polite client's retries are enough for an unavailable
                    # host. Do not multiply them by every speculative token.
                    if exc.status is None or exc.status in discover.RETRY_STATUS:
                        self.deferred.add(ats)
                    continue
                except (ValueError, TypeError, KeyError):
                    continue
                self._save(name, (ats, token))
                try:
                    self.roles[name] = self._fetch(company, ats, token)
                except (ValueError, TypeError, KeyError):
                    pass
                return self.roles[name]
        self._save(name, None)
        return None
