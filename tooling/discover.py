#!/usr/bin/env python3
"""
discover.py — automated discovery that feeds the deterministic triage gate.

Discovery is the cheap end of the funnel (docs/methodology.md §1): this module
only *finds* roles. It never scores, never applies, never logs in anywhere. It
reads the public, unauthenticated job-board APIs of a private list of target
companies, normalizes every posting to one small contract, drops the ones the
pipeline already knows, and writes each new role as an opportunity folder with
a JD.md so `triage.py daily` scores it unchanged.

Sources (public posting APIs, no credentials):
  greenhouse  https://boards-api.greenhouse.io/v1/boards/<token>/jobs?content=true, or for a
              filtered or oversized board the list without content plus /jobs/<id> for kept roles
  lever       https://api.lever.co/v0/postings/<token>?mode=json
  ashby       https://api.ashbyhq.com/posting-api/job-board/<token>?includeCompensation=true
  own-site    Amazon, Google, Microsoft; verified Workday, Eightfold, BambooHR,
              Teamtailor and existing-board routes in career_sites.py
  getonboard  Get on Board's public API (tooling/getonboard.py): category + country only
  linkedin    job-alert emails only (tooling/linkedin_alerts.py); linkedin.com is never fetched

Targets: a PRIVATE YAML file (default data/targets.yaml, gitignored; --targets or
DISCOVER_TARGETS overrides). See templates/targets.example.yaml for the shape.

Dedup, in order: (source, board, external_id) in the `discovered` table; the
posting URL already in `opportunities`; normalized company+title already in
`opportunities` or the folder map. The first role of a company+title wins.

CLI:
  python3 -m tooling.discover run [--targets PATH] [--dry-run] [--json]
"""
import os
import re
import sys
import json
import time
import html
import argparse
import datetime
import contextlib
import urllib.error, urllib.parse, urllib.request
from dataclasses import dataclass, asdict, field
from html.parser import HTMLParser
from typing import Any

if __name__ == "__main__":
    # Run as `python3 -m tooling.discover`, this file is __main__; the company readers import it as
    # tooling.discover. Register it under that name, or Role and FetchError load twice and stop matching.
    sys.modules.setdefault("tooling.discover", sys.modules[__name__])

from tooling import geography, large_boards, pipeline_db, source_reports, source_waits, state_file
from tooling.large_boards import FetchError, ResponseTooLarge
from tooling.role_render import render_jd, render_readme
from tooling.geography import CITY_ALIASES, COUNTRIES, fold as _fold, has as _has, in_geo as _in_geo  # noqa: F401 (reached as d.CITY_ALIASES, d._fold, d._has by career_sites and referrals.fingerprint)

ROOT = os.environ.get("PIPELINE_ROOT") or os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OPPS_DIR = os.environ.get("OPPORTUNITIES_DIR") or os.path.join(ROOT, "Opportunities")
TARGETS_PATH = os.environ.get("DISCOVER_TARGETS") or os.path.join(ROOT, "data", "targets.yaml")
REPORTS_DIR = os.environ.get("REPORTS_DIR") or os.path.join(ROOT, "data", "reports")

USER_AGENT = ("job-search-as-a-process-discover/1.0 "
              "(personal job search; reads public job-board APIs only; no login)")
TIMEOUT = 20.0          # seconds per request
MIN_INTERVAL = 1.0      # seconds between requests to the same host
RETRIES = 3             # retries after the first attempt (429 / 5xx / network)
BACKOFF = 2.0           # first backoff in seconds, doubled per retry
MAX_RETRY_AFTER = 60.0  # never sleep longer than this on a Retry-After header
DEFERRED_WAIT = 60.0    # pause before a rate-limited source's one end-of-run retry
MAX_DEFERRED_WAIT = 120.0  # a longer Retry-After waits for the next run instead
MAX_RESPONSE_BYTES = 2_000_000  # same ceiling as manual capture
RETRY_STATUS = {429, 500, 502, 503, 504}
# LinkedIn forbids automated access (robots.txt) and alert links carry one-click
# login tokens, so no code path may request a linkedin.com URL, ever.
NEVER_FETCH = ("linkedin.com", "lnkd.in")

BOARD_RX = re.compile(r"^[A-Za-z0-9._-]+$")
MICROSOFT_HOST = "apply.careers.microsoft.com"
MICROSOFT_INTERVAL = 5.0
MICROSOFT_REQUEST_CAP = 40  # includes retries and detail requests, across this run's targets
MAX_SEARCH_PAGES = 100
GREENHOUSE_DETAIL_CAP = 200  # per board: detail requests for roles that pass the filters


# ---------- the adapter contract ----------
@dataclass
class Role:
    """One posting, normalized. Every adapter returns a list of these."""
    source: str                 # greenhouse | lever | ashby | own-site | linkedin
    company: str                # display name from the targets file
    board: str                  # the ATS board token (stable company identity at that ATS)
    external_id: str            # the ATS's own posting id
    title: str
    location: str = ""
    remote: object = None       # True / False / None (unknown)
    workplace: str = ""         # remote | hybrid | on-site | "" (as published)
    comp: object = None         # dict(currency, min, max, interval, text) or None
    url: str = ""
    posted_at: str = ""         # YYYY-MM-DD
    description: str = ""       # plain text
    meta: dict = field(default_factory=dict)  # target annotations (bucket, geos, why)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------- polite HTTP ----------
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A public board must answer directly. In particular a redirect must
        # never bypass is_never_fetch or send probes to an unrelated domain.
        return None


def _urllib_open(url, timeout, *, data=None, remaining=None):
    """Public GET or JSON search POST; no cookies, auth or redirects."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/json, text/html;q=0.9",
                                               **({"Content-Type": "application/json"} if data is not None else {})},
                                 data=data)
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            return r.status, dict(r.headers), large_boards.read_body(r, url, MAX_RESPONSE_BYTES, remaining)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, dict(e.headers or {}), b""


class PoliteClient:
    """Per-host rate limit, timeouts, retries with exponential backoff.

    `opener`, `sleep` and `clock` are injectable so tests never touch the network
    and never actually sleep.
    """

    def __init__(self, opener=None, sleep=time.sleep, clock=time.monotonic,
                 min_interval=MIN_INTERVAL, timeout=TIMEOUT, retries=RETRIES, backoff=BACKOFF, wall_clock=time.time):
        self.opener, self._uses_urllib = opener or _urllib_open, opener is None or opener is _urllib_open
        self.sleep, self.clock = sleep, clock
        self.min_interval, self.timeout = min_interval, timeout
        self.retries, self.backoff = retries, backoff
        self._last = {}
        self._requests = {}
        self._deferred = {}
        self._deferred_at = {}
        self.wall_clock = wall_clock
        self.waits = source_waits.HostWaits(REPORTS_DIR)
        # Re-reading a shared deadline must not restart its monotonic wait after a successful resume.
        self._seen_until = {}
        self._resumed = set()
        self._limits = {}

    def restrict_host(self, host, *, interval=MIN_INTERVAL, max_requests=200) -> None:
        """Limits persist across targets; retries count toward the same budget."""
        previous = self._limits.get(host, (0, max_requests))
        self._limits[host] = (max(interval, previous[0]), min(max_requests, previous[1]))

    def retry_later(self, host) -> bool:
        """One end-of-run retry for a deferred (rate-limited) host, after a bounded wait.

        False when the host was not deferred, is Microsoft (deferred for the whole
        run by design), already had its retry, or asks for more than MAX_DEFERRED_WAIT.
        """
        if host in self._resumed:
            return host not in self._deferred  # another target already spent the retry
        if host == MICROSOFT_HOST or host not in self._deferred:
            return False
        wait = self._deferred_at[host] - self.clock()
        if wait > MAX_DEFERRED_WAIT:
            return False
        if wait > 0:
            self.sleep(wait)
        self._resumed.add(host)
        del self._deferred[host]
        return True

    def _wait_for_host(self, host, url, deadline):
        last = self._last.get(host)
        if last is not None:
            gap = self.clock() - last
            interval = max(self.min_interval, self._limits.get(host, (0, 0))[0],
                           MICROSOFT_INTERVAL if host == MICROSOFT_HOST else 0)
            if gap < interval:
                large_boards.time_left(self.clock, url, deadline, wait=interval - gap)
                self.sleep(interval - gap)

    def get_json(self, url, *, deadline=None) -> Any:
        payload = self._json(url, self.get_text(url, deadline=deadline))
        large_boards.time_left(self.clock, url, deadline)
        return payload

    def post_json(self, url, payload) -> Any:
        """Workday's public search uses POST; share every GET transport limit."""
        return self._json(url, self.get_text(url, data=json.dumps(payload).encode("utf-8")))

    @staticmethod
    def _json(url, body):
        try:
            return json.loads(body)
        except ValueError as e:
            raise FetchError(url, f"invalid JSON: {e}")

    def get_text(self, url, *, data=None, deadline=None) -> str:
        """Shared bounded transport for public HTML, JSON and search POSTs."""
        host = urllib.parse.urlsplit(url).netloc
        if is_never_fetch(url):
            raise FetchError(url, "refused: linkedin.com is never fetched")
        delay = self.backoff
        for attempt in range(self.retries + 1):
            limited = host == MICROSOFT_HOST or host in self._limits
            if limited:
                until, published = self.waits.get(host)
                remaining = until - self.wall_clock()
                if remaining > 0 and until > self._seen_until.get(host, 0):
                    self._seen_until[host] = until
                    self._deferred_at[host] = self.clock() + remaining
                    self._deferred[host] = ("try later: HTTP 429 (source rate limited)", until if published else None)
            if host in self._deferred:
                reason, retry_at = self._deferred[host]
                raise FetchError(url, reason, 429, retry_at)
            if host == MICROSOFT_HOST and self._requests.get(host, 0) >= MICROSOFT_REQUEST_CAP:
                raise FetchError(url, "try later: Microsoft per-run request cap reached")
            if host in self._limits and self._requests.get(host, 0) >= self._limits[host][1]:
                raise FetchError(url, "try later: per-run request cap reached")
            self._wait_for_host(host, url, deadline)
            timeout = min(self.timeout, large_boards.time_left(self.clock, url, deadline))
            self._last[host] = self.clock()
            self._requests[host] = self._requests.get(host, 0) + 1
            retry_after = None
            try:
                options = {} if data is None else {"data": data}
                if deadline is not None and self._uses_urllib:
                    options["remaining"] = lambda: large_boards.time_left(self.clock, url, deadline)
                status, headers, body = self.opener(url, timeout, **options)
            except (urllib.error.URLError, OSError) as e:  # timeouts, DNS, resets
                reason, status = f"network error: {e}", None
            else:
                if 200 <= status < 300:
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise ResponseTooLarge(url, status)
                    try:
                        return body.decode("utf-8")
                    except UnicodeError as e:
                        raise FetchError(url, f"invalid UTF-8: {e}", status)
                reason = f"HTTP {status}"
                if status == 429 and limited:
                    # Only retry_later may resume the host, after every other source has had a turn.
                    now = self.wall_clock()
                    retry_after = source_waits.retry_after(headers, now)
                    reason = ("try later: HTTP 429 (Microsoft rate limited)" if host == MICROSOFT_HOST
                              else "try later: HTTP 429 (source rate limited)")
                    if retry_after is not None:
                        reason += f"; Retry-After {retry_after:g}s"
                    duration = DEFERRED_WAIT if retry_after is None else retry_after
                    retry_at = None if retry_after is None else now + retry_after
                    self._deferred[host] = reason, retry_at
                    self._deferred_at[host] = self.clock() + duration
                    if retry_at is not None or host != MICROSOFT_HOST:
                        self._seen_until[host] = now + duration
                        self.waits.remember(host, now + duration, retry_at is not None, now)
                    raise FetchError(url, reason, status, retry_at)
                if status not in RETRY_STATUS:
                    raise FetchError(url, reason, status)  # 404 etc: retrying won't help
                retry_after = source_waits.retry_after(headers, self.wall_clock())
            if attempt == self.retries:
                raise FetchError(url, f"{reason} after {self.retries + 1} attempts", status)
            pause = min(retry_after if retry_after is not None else delay, MAX_RETRY_AFTER)
            large_boards.time_left(self.clock, url, deadline, wait=pause)
            self.sleep(pause)
            delay *= 2
        raise AssertionError("unreachable")  # pragma: no cover


def is_never_fetch(url) -> bool:
    host = (urllib.parse.urlsplit(url or "").hostname or "").lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in NEVER_FETCH)


# ---------- text helpers ----------
class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
             "tr", "section", "article", "header", "footer"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "li":
            self.parts.append("\n- ")
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.BLOCK or tag == "li":
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(s) -> str:
    """HTML (possibly entity-escaped, as Greenhouse sends it) -> readable plain text."""
    if not s:
        return ""
    if "&lt;" in s and "<" not in s:
        s = html.unescape(s)
    p = _TextExtractor()
    p.feed(s)
    p.close()
    text = "".join(p.parts).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    out, blank = [], False
    for ln in lines:
        if not ln:
            if out and not blank:
                out.append("")
            blank = True
        else:
            out.append(ln)
            blank = False
    return "\n".join(out).strip()


def _date(v):
    """ISO string or epoch milliseconds -> YYYY-MM-DD ('' when absent)."""
    if v in (None, ""):
        return ""
    if isinstance(v, (int, float)):
        return datetime.datetime.fromtimestamp(v / 1000, tz=datetime.timezone.utc).date().isoformat()
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(v))
    return m.group(1) if m else ""


def _workplace(v):
    w = re.sub(r"[^a-z]", "", (v or "").lower())
    return {"remote": "remote", "hybrid": "hybrid", "onsite": "on-site", "inoffice": "on-site"}.get(w, "")


def _comp(currency, lo, hi, interval):
    """Normalized comp dict, with a text form triage._extract_comp can parse."""
    if lo is None and hi is None:
        return None
    cur = (currency or "").upper()
    hourly = "hour" in (interval or "").lower()
    period = "per hour" if hourly else "per year" if re.search(r"year|annual|salary", interval or "", re.I) else (interval or "")

    def amt(x):
        return f"{cur} {x:,.0f}".strip() if x is not None else ""

    rng = " - ".join(a for a in (amt(lo), amt(hi)) if a)
    return {"currency": cur, "min": lo, "max": hi, "interval": interval or "",
            "text": f"{rng} {period}".strip()}


# ---------- adapters ----------
def greenhouse_url(board) -> str:
    return f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"


def greenhouse_list_url(board) -> str:
    return f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"


def greenhouse_job_url(board, job_id) -> str:
    return f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}"


def parse_greenhouse(payload, company, board) -> list[Role]:
    roles = []
    for j in (payload or {}).get("jobs") or []:
        loc = ((j.get("location") or {}).get("name") or "").strip()
        remote = True if "remote" in loc.lower() else None
        url = j.get("absolute_url")
        if url is not None and not isinstance(url, str):
            raise FetchError(greenhouse_list_url(board), "source changed: invalid Greenhouse posting URL")
        roles.append(Role(
            source="greenhouse", company=company, board=board,
            external_id=str(j.get("id") or ""), title=(j.get("title") or "").strip(),
            location=loc, remote=remote, workplace="remote" if remote else "",
            comp=None,  # the list endpoint publishes no pay fields; pay text stays in the JD
            url=url or "",
            posted_at=_date(j.get("first_published") or j.get("updated_at")),
            description=html_to_text(j.get("content") or "")))
    return roles


def lever_url(board) -> str:
    return f"https://api.lever.co/v0/postings/{board}?mode=json"


def parse_lever(payload, company, board) -> list[Role]:
    roles = []
    for j in payload if isinstance(payload, list) else []:
        cats = j.get("categories") or {}
        locs = [cats.get("location") or ""] + [x for x in (cats.get("allLocations") or [])
                                                if x and x != cats.get("location")]
        workplace = _workplace(j.get("workplaceType"))
        parts = [j.get("description") or ""]
        for lst in j.get("lists") or []:
            parts.append(f"<h3>{html.escape(lst.get('text') or '')}</h3><ul>{lst.get('content') or ''}</ul>")
        parts.append(j.get("additional") or "")
        sr = j.get("salaryRange") or {}
        roles.append(Role(
            source="lever", company=company, board=board,
            external_id=str(j.get("id") or ""), title=(j.get("text") or "").strip(),
            location="; ".join(x for x in locs if x), remote=(workplace == "remote") if workplace else None,
            workplace=workplace,
            comp=_comp(sr.get("currency"), sr.get("min"), sr.get("max"), sr.get("interval")) if sr else None,
            url=j.get("hostedUrl") or "", posted_at=_date(j.get("createdAt")),
            description=html_to_text("\n".join(parts))))
    return roles


def ashby_url(board) -> str:
    return f"https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true"


def parse_ashby(payload, company, board) -> list[Role]:
    roles = []
    for j in (payload or {}).get("jobs") or []:
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [(x or {}).get("location") or ""
                                            for x in j.get("secondaryLocations") or []]
        comp = None
        c = j.get("compensation") or {}
        for comp_part in c.get("summaryComponents") or []:
            if comp_part.get("compensationType") == "Salary":
                comp = _comp(comp_part.get("currencyCode"), comp_part.get("minValue"),
                             comp_part.get("maxValue"), comp_part.get("interval"))
                break
        remote = j.get("isRemote")
        roles.append(Role(
            source="ashby", company=company, board=board,
            external_id=str(j.get("id") or ""), title=(j.get("title") or "").strip(),
            location="; ".join(x for x in locs if x),
            remote=bool(remote) if remote is not None else None,
            workplace=_workplace(j.get("workplaceType")),
            comp=comp, url=j.get("jobUrl") or "", posted_at=_date(j.get("publishedAt")),
            description=html_to_text(j.get("descriptionHtml") or "") or (j.get("descriptionPlain") or "")))
    return roles


ADAPTERS = {
    "greenhouse": (greenhouse_url, parse_greenhouse),
    "lever": (lever_url, parse_lever),
    "ashby": (ashby_url, parse_ashby),
}
NO_ADAPTER = {"own-site"}  # other company careers sites remain recognized/skipped


# ---------- original company careers sites (public GET) ----------
OWN_SITES = {"amazon", "google", "microsoft"}


def geo_rules(geos, home=None) -> list[tuple[str, str, bool]]:
    try:
        return geography.geo_rules(geos, home)
    except geography.GeoError as exc:
        raise FetchError("own-site", str(exc)) from exc


def target_geos(target) -> Any:
    """A target's own city filter (`cities`) wins; own-site falls back to its `geos`, then the person's own."""
    return target.get("cities") or (target.get("meta") or {}).get("geos")


def amazon_url(country, offset=0) -> str:
    return "https://amazon.jobs/en/search.json?" + urllib.parse.urlencode({
        "base_query": "", "loc_query": COUNTRIES[country][0], "offset": offset,
        "result_limit": 100, "country": COUNTRIES[country][1]})


def google_url(country, page=1) -> str:
    return "https://www.google.com/about/careers/applications/jobs/results/?" + urllib.parse.urlencode({
        "location": COUNTRIES[country][0], "page": page, "hl": "en"})


def microsoft_url(country, offset=0) -> str:
    return f"https://{MICROSOFT_HOST}/api/pcsx/search?" + urllib.parse.urlencode({
        "domain": "microsoft.com", "location": COUNTRIES[country][0],
        "start": offset, "num": 2})


def microsoft_detail_url(external_id) -> str:
    return f"https://{MICROSOFT_HOST}/api/pcsx/position_details?" + urllib.parse.urlencode({
        "position_id": external_id, "domain": "microsoft.com"})


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _count(value):
    _require(type(value) is int and value >= 0, "invalid result count")
    return value


def _posting_date(value):
    result = _date(value)
    if not result and value:
        try:
            result = datetime.datetime.strptime(value, "%B %d, %Y").date().isoformat()
        except ValueError:
            pass
    return result


def _amazon_page(payload, company):
    _require(isinstance(payload, dict) and isinstance(payload.get("jobs"), list), "missing jobs list")
    _require(not payload.get("error"), "search returned an error")
    total = _count(payload.get("hits"))
    roles = []
    for job in payload["jobs"]:
        _require(isinstance(job, dict) and job.get("id_icims") and job.get("title")
                 and isinstance(job.get("description"), str) and job.get("job_path"), "invalid Amazon job")
        locations, types = [], []
        for entry in job.get("locations") or []:
            loc = json.loads(entry) if isinstance(entry, str) else entry
            _require(isinstance(loc, dict), "invalid Amazon location")
            label = loc.get("normalizedLocation") or loc.get("location") or ""
            _require(isinstance(label, str) and label, "missing Amazon location label")
            locations.append(label + (" (remote)" if loc.get("type") == "REMOTE" else ""))
            types.append(loc.get("type"))
        remote = True if "REMOTE" in types else False if types and all(t == "ONSITE" for t in types) else None
        location = "; ".join(filter(None, locations)) or job.get("normalized_location") or job.get("location") or ""
        _require(isinstance(location, str) and location, "missing Amazon location")
        description = "\n\n".join(job.get(k) or "" for k in (
            "description", "basic_qualifications", "preferred_qualifications"))
        roles.append(Role("own-site", company, "amazon", str(job["id_icims"]), job["title"].strip(),
                          location=location, remote=remote,
                          workplace="remote" if remote else "on-site" if remote is False else "",
                          url=urllib.parse.urljoin("https://amazon.jobs", job["job_path"]),
                          posted_at=_posting_date(job.get("posted_date")), description=html_to_text(description)))
    return roles, total


def _google_page(page, company):
    # Decode JSON only; never evaluate the surrounding JavaScript. Refuse changed
    # wrappers/field positions rather than guessing at a different data block.
    match = re.search(r"AF_initDataCallback\(\{key:\s*'ds:1',\s*hash:\s*'[^']*',\s*data:", page)
    _require(match is not None, "missing Google jobs data block")
    assert match is not None  # _require raised otherwise; this narrows the type
    data, _ = json.JSONDecoder().raw_decode(page[match.end():].lstrip())
    _require(isinstance(data, list) and len(data) == 4, "invalid Google search envelope")
    total = _count(data[2])
    _require(type(data[3]) is int and data[3] > 0, "invalid Google page size")
    jobs = data[0]
    _require(isinstance(jobs, list) or (jobs is None and total == 0), "missing Google jobs list")
    roles = []
    for job in jobs or []:
        _require(isinstance(job, list) and len(job) >= 21 and isinstance(job[0], str)
                 and job[0].isdigit() and isinstance(job[1], str) and job[1]
                 and job[7] == "Google" and isinstance(job[9], list), "invalid Google job")
        locations = []
        for loc in job[9]:
            _require(isinstance(loc, list) and len(loc) >= 6 and isinstance(loc[0], str)
                     and isinstance(loc[5], str), "invalid Google location")
            locations.append(loc[0])
        _require(locations, "missing Google locations")
        parts = []
        for index in (18, 10, 19, 3, 4):
            section = job[index]
            _require(isinstance(section, list) and len(section) == 2
                     and isinstance(section[1], str), "invalid Google description section")
            parts.append(section[1])
        _require(job[16] in (None, 1), "unknown Google remote flag")
        remote = True if job[16] == 1 else None
        stamp = job[12]
        _require(isinstance(stamp, list) and stamp and type(stamp[0]) is int, "invalid Google date")
        roles.append(Role("own-site", company, "google", job[0], job[1].strip(),
                          location="; ".join(locations), remote=remote, workplace="remote" if remote else "",
                          url="https://www.google.com/about/careers/applications/jobs/results/" + job[0],
                          posted_at=_date(stamp[0] * 1000), description=html_to_text("\n".join(parts))))
    return roles, total


def _microsoft_data(payload):
    _require(isinstance(payload, dict) and payload.get("status") == 200
             and isinstance(payload.get("data"), dict), "invalid Microsoft envelope")
    return payload["data"]


def _microsoft_role(job, company, *, board="microsoft", detail=False):
    _require(isinstance(job, dict) and job.get("id") and isinstance(job.get("name"), str)
             and job["name"] and isinstance(job.get("locations"), list)
             and job["locations"] and all(isinstance(x, str) for x in job["locations"]), "invalid Microsoft job")
    description, workplace, remote = "", "", None
    if detail:
        _require(isinstance(job.get("jobDescription"), str) and job["jobDescription"], "missing Microsoft description")
        description = html_to_text(job["jobDescription"])
        worksite = job.get("efcustomTextWorkSite") or []
        _require(isinstance(worksite, list) and all(isinstance(x, str) for x in worksite), "invalid Microsoft work site")
        worksite = " ".join(worksite).lower()
        if "remote" in worksite:
            workplace, remote = "remote", True
        elif re.search(r"[1-4] days? / week", worksite):
            workplace, remote = "hybrid", False
        elif "fully on-site" in worksite:
            workplace, remote = "on-site", False
    # workLocationOption on search results incorrectly says onsite for remote jobs.
    stamp = job.get("postedTs")
    if board == "softtek" and type(stamp) in (int, float) and stamp == 0:
        stamp = None  # Softtek uses numeric zero for an unpublished date in both search and detail.
    _require(stamp is None or type(stamp) is int, "invalid Microsoft date")
    return Role("own-site", company, board, str(job["id"]), job["name"].strip(),
                location="; ".join(job["locations"]), remote=remote, workplace=workplace,
                url=f"https://{MICROSOFT_HOST}/careers/job/{job['id']}",
                posted_at=_date(stamp * 1000) if stamp is not None else "", description=description)


def _microsoft_page(payload, company, *, board="microsoft"):
    data = _microsoft_data(payload)
    _require(isinstance(data.get("positions"), list), "missing Microsoft positions list")
    # Permit omitted count by continuing to an empty page, with a page guard.
    total = _count(data["count"]) if "count" in data else None
    return [_microsoft_role(job, company, board=board) for job in data["positions"]], total


def fetch_own_site(client, target) -> list[Role]:
    board, company = target["board"], target["company"]
    if board not in OWN_SITES:
        return _career_sites().fetch(client, target)
    rules = geo_rules(target_geos(target), target.get("home"))
    roles, seen = [], set()
    url = board
    try:
        for country in dict.fromkeys(rule[0] for rule in rules):
            offset, page_seen = 0, set()
            for page in range(1, MAX_SEARCH_PAGES + 1):
                if board == "amazon":
                    url = amazon_url(country, offset)
                    found, total = _amazon_page(client.get_json(url), company)
                elif board == "google":
                    url = google_url(country, page)
                    found, total = _google_page(client.get_text(url), company)
                else:
                    url = microsoft_url(country, offset)
                    found, total = _microsoft_page(client.get_json(url), company)
                ids = {role.external_id for role in found}
                if not found:
                    _require(total is None or offset >= total, "search ended before its published count")
                    break
                _require(ids - page_seen, "pagination repeated a page")
                page_seen.update(ids)
                for role in found:
                    if role.external_id in seen:
                        continue
                    seen.add(role.external_id)
                    if not keep_role(role, target, filter_geos=False) or not _in_geo(
                            role, rules, pending_detail=board == "microsoft"):
                        continue
                    if board == "microsoft":
                        url = microsoft_detail_url(role.external_id)
                        detail = _microsoft_role(_microsoft_data(client.get_json(url)), company, detail=True)
                        _require(detail.external_id == role.external_id, "Microsoft detail id changed")
                        role = detail
                    if _in_geo(role, rules):
                        roles.append(role)
                offset += len(found)  # use actual response size, not the requested size
                if total is not None and offset >= total:
                    break
            else:
                raise FetchError(url, "try later: own-site search page cap reached")
    except FetchError as exc:
        if exc.reason.startswith(("invalid JSON", "invalid UTF-8")):
            raise FetchError(url, "source changed: " + exc.reason) from exc
        raise
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError) as exc:
        raise FetchError(url, f"source changed: {exc}") from exc
    # Return only a fully fetched target. A failed page/detail never ingests a partial board.
    return roles


# ---------- targets ----------
def _career_sites():
    from tooling import career_sites
    return career_sites


def _getonboard():
    from tooling import getonboard
    return getonboard


def own_site_board(entry) -> Any:
    return _career_sites().board_for(entry)


def own_site_reason(entry) -> str:
    """Configuration coverage, independent of whether a daily report exists."""
    return _career_sites().unsupported_reason(entry)


def _as_list(v):
    if v is None:
        return []
    return [str(x) for x in (v if isinstance(v, list) else [v]) if str(x).strip()]


def load_targets(path=None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read the private targets file.

    Accepts either a top-level list of entries, or a mapping with `targets:` and
    optional `defaults:` (filters applied to every target unless it sets its own).
    Entry fields: company, ats, token (alias: board); optional title_include,
    title_exclude, location_include, cities (geography for any board; see
    target_geos) and url (a careers link added from the app; own-site tenants
    read through career_sites.parse_url); anything else (bucket, geos, why) is
    kept as annotation. Returns (targets, skipped) where skipped lists entries
    without an adapter. Raises SystemExit on a missing file or an invalid entry.
    """
    import yaml
    path = path or TARGETS_PATH
    if not os.path.isfile(path):
        raise SystemExit(f"discover: no targets file at {path} "
                         f"(copy templates/targets.example.yaml to data/targets.yaml)")
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    defaults, home = {}, None
    if isinstance(data, dict):
        defaults = data.get("defaults") or {}
        home = data.get("location") or None
        data = data.get("targets")
    if home is not None and not geography.home_country(home):
        raise SystemExit(f"discover: {path} location needs a country code (one of {', '.join(sorted(COUNTRIES))})")
    if not isinstance(data, list):
        raise SystemExit(f"discover: {path} must be a list of targets (or a mapping with 'targets:')")
    targets, skipped = [], []
    for i, e in enumerate(data, 1):
        if not isinstance(e, dict):
            raise SystemExit(f"discover: {path} entry {i} is not a mapping")
        try:
            t = make_target(e, defaults, home)
        except ValueError as exc:
            raise SystemExit(f"discover: {path} entry {i}{exc}") from exc
        if "reason" in t:
            skipped.append(t)
        else:
            targets.append(t)
    return targets, skipped


def make_target(e, defaults=None, home=None) -> dict[str, Any]:
    """One validated target (or a skipped own-site entry, with its `reason`).

    Raises ValueError with a message that follows "entry N" in load_targets.
    """
    defaults = defaults or {}
    company = str(e.get("company") or "").strip()
    ats = str(e.get("ats") or "").strip().lower()
    board = str(e.get("token") or e.get("board") or "").strip()
    if not company:
        raise ValueError(" has no company")
    if ats == "own-site":
        own_board = own_site_board(e)
        if not own_board:
            return {"company": company, "ats": ats, "reason": own_site_reason(e)}
        board = own_board
    board = "getonboard" if ats == "getonboard" else board
    if ats not in ADAPTERS and ats not in ("own-site", "getonboard"):
        raise ValueError(f" ({company}): unknown ats '{ats}' "
                         f"(expected one of {sorted(ADAPTERS) + sorted(NO_ADAPTER) + ['getonboard']})")
    if not BOARD_RX.match(board):
        raise ValueError(f" ({company}): invalid or missing token '{board}'")
    t = {"company": company, "ats": ats, "board": board,
         "meta": {k: v for k, v in e.items()
                  if k in ("bucket", "geos", "why")}}
    for k in ("title_include", "title_exclude", "location_include"):
        t[k] = _as_list(e[k] if k in e else defaults.get(k))
    cities = _as_list(e.get("cities"))
    if cities:
        try:
            geo_rules(cities, home)  # unknown geography fails the entry, never broadens it
        except FetchError as exc:
            raise ValueError(f" ({company}): {exc.reason}") from exc
        t["cities"] = cities
    if home:
        t["home"] = home
    if e.get("url"):
        t["url"] = str(e["url"])
    return t


def _kw_hit(text, kws):
    t = (text or "").lower()
    return any(re.search(r"(?<![a-z0-9])" + re.escape(k.lower()) + r"(?![a-z0-9])", t) for k in kws)


def keep_role(role, target, *, filter_geos=True) -> bool:
    """Optional per-target filters: title include/exclude, location include."""
    if target["title_include"] and not _kw_hit(role.title, target["title_include"]):
        return False
    if target["title_exclude"] and _kw_hit(role.title, target["title_exclude"]):
        return False
    if target["location_include"]:
        loc = role.location.lower()
        if not any(k.lower() in loc for k in target["location_include"]):
            return False
    if filter_geos and (target.get("ats") in ("own-site", "getonboard") or target.get("cities")):
        return _in_geo(role, geo_rules(target_geos(target), target.get("home")))
    return True


# ---------- dedup + write ----------
def norm_title(title) -> str:
    """Lowercase, drop parentheticals and trailing ' - Remote'-style suffixes, collapse."""
    t = (title or "").lower()
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", t)
    t = re.sub(r"\s+[-–|]\s+(remote|hybrid|on-?site)\b.*$", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def norm_key(company, title) -> str:
    return f"{re.sub(r'[^a-z0-9]+', ' ', (company or '').lower()).strip()}::{norm_title(title)}"


def _safe(s, n):
    return re.sub(r"[^A-Za-z0-9]+", "-", s or "").strip("-")[:n].strip("-") or "x"


def folder_name(role, taken) -> str:
    base = f"{_safe(role.company, 40)}_{_safe(role.title, 60)}"
    name = base
    if name in taken or os.path.exists(os.path.join(OPPS_DIR, name)):
        name = f"{base}_{_safe(role.external_id, 12)}"
    return name


def append_decision(folder, line) -> None:
    """Append one line to a folder README's decision log (append-only by convention)."""
    path = os.path.join(folder, "README.md")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return
    m = re.search(r"^## Decision log.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        text = text.rstrip("\n") + f"\n\n## Decision log (append-only)\n\n- {line}\n"
    else:
        body = m.group(1).rstrip("\n")
        text = text[:m.start(1)] + body + f"\n- {line}\n\n" + text[m.end(1):].lstrip("\n")
    state_file.write(path, text)


class Known:
    """What the pipeline already knows, as the three dedup sets ingest checks."""

    def __init__(self, con, fmap):
        self.ids = {tuple(r) for r in con.execute("SELECT source, board, external_id FROM discovered")}
        self.urls = {r[0] for r in con.execute("SELECT url FROM opportunities WHERE url IS NOT NULL AND url!=''")}
        self.keys = {norm_key(c, t) for c, t in con.execute("SELECT company, title FROM opportunities")}
        self.slugs = set(fmap)

    @classmethod
    def load(cls):
        con = pipeline_db.connect()
        try:
            return cls(con, pipeline_db.load_fmap())
        finally:
            con.close()

    def reason(self, role) -> str | None:
        """'dup_id' | 'dup_url' | 'dup_title' | None, in the documented rule order."""
        if (role.source, role.board, role.external_id) in self.ids:
            return "dup_id"
        if role.url and role.url in self.urls:
            return "dup_url"
        if (norm_key(role.company, role.title) in self.keys
                or pipeline_db.slugkey(role.company, role.title) in self.slugs):
            return "dup_title"
        return None

    def add(self, role) -> None:
        self.ids.add((role.source, role.board, role.external_id))
        self.urls.add(role.url)
        self.keys.add(norm_key(role.company, role.title))
        self.slugs.add(pipeline_db.slugkey(role.company, role.title))


def ingest(roles, today=None, dry_run=False) -> dict[str, Any]:
    """Dedup roles against the pipeline and write the new ones. -> stats dict.

    Folders are written before the DB commit. If a run dies in between, the next
    run sees no DB row and re-adds the role into a suffixed folder; the orphan
    folder is harmless (no folder-map entry points at it) and safe to delete.

    A role with meta["needs_jd"] gets no JD.md, so triage lists it as "needs JD"
    instead of scoring an empty posting; a LinkedIn role also gets linkedin.json.
    """
    today = today or datetime.date.today().isoformat()
    os.makedirs(os.path.dirname(pipeline_db.DB) or ".", exist_ok=True)
    fmap = pipeline_db.load_fmap()
    con = pipeline_db.connect()
    known = Known(con, fmap)
    stats = {"new": [], "dup_id": 0, "dup_url": 0, "dup_title": 0}
    now = datetime.datetime.now().isoformat(timespec="seconds")
    run_id = None if dry_run else pipeline_db._new_run(con, "discover")
    trans = 0
    for role in roles:
        slug = pipeline_db.slugkey(role.company, role.title)
        dup = known.reason(role)
        if dup:
            stats[dup] += 1
            continue
        known.add(role)
        meta = role.meta or {}
        folder = folder_name(role, set(fmap.values()))
        stats["new"].append({"company": role.company, "title": role.title, "url": role.url,
                             "source": role.source, "folder": folder,
                             "needs_jd": bool(meta.get("needs_jd"))})
        if dry_run:
            continue
        base = os.path.join(OPPS_DIR, folder)
        if not meta.get("needs_jd"):
            state_file.write(os.path.join(base, "JD.md"), render_jd(role, today))
        if meta.get("linkedin"):
            state_file.write(os.path.join(base, "linkedin.json"),
                             json.dumps(meta["linkedin"], ensure_ascii=False, indent=2, sort_keys=True))
        state_file.write(os.path.join(base, "README.md"), render_readme(role, today))
        fmap[slug] = folder
        notes = f"discovered: {role.source} {role.external_id} ({today})"
        if role.comp:
            notes += f" | comp published: {role.comp['text']}"
        row = {"Score": None, "Rec": "", "Title": role.title, "Company": role.company,
               "Location": role.location, "Type": role.workplace, "URL": role.url,
               "Strengths": "", "Gaps": "", "Status": "", "Notes": notes, "Date": today, "Lane": ""}
        rec = pipeline_db._record(row, fmap)
        trans += pipeline_db._upsert(con, rec, now, run_id)
        con.execute("""INSERT OR IGNORE INTO discovered
            (source, board, external_id, key, company, title, url, posted_at, first_seen)
            VALUES(?,?,?,?,?,?,?,?,?)""",
                    (role.source, role.board, role.external_id, rec["key"], role.company,
                     role.title, role.url, role.posted_at, today))
    if dry_run:
        con.close()
        return stats
    state_file.write(pipeline_db.FMAP_PATH, json.dumps(fmap, ensure_ascii=False, indent=2, sort_keys=True))
    pipeline_db._finish_run(con, run_id, trans)
    pipeline_db.commit_back(con)
    return stats


def greenhouse_summaries(read, company, board) -> list[Role]:
    url = greenhouse_list_url(board)
    payload = large_boards.greenhouse_index(read, url)
    with large_boards.posting_shape(url):
        return parse_greenhouse(payload, company, board)


def fetch_greenhouse(client, target) -> list[Role]:
    """Use the light index before details when filters or the response ceiling require it."""
    board, company = target["board"], target["company"]
    filtered = large_boards.greenhouse_filtered(target)
    if not filtered:
        try:
            return parse_greenhouse(client.get_json(greenhouse_url(board)), company, board)
        except ResponseTooLarge:
            pass
    url = greenhouse_list_url(board)
    read = large_boards.bounded_reader(client)
    roles = greenhouse_summaries(read, company, board)
    if not filtered and not roles:
        raise FetchError(url, "source changed: oversized Greenhouse board returned no postings")
    kept = [r for r in roles if keep_role(r, target)] if filtered else roles
    if len(kept) > GREENHOUSE_DETAIL_CAP:
        raise FetchError(url, f"{len(kept)} roles pass the filters (cap {GREENHOUSE_DETAIL_CAP}); "
                              "narrow title_include")
    for role in kept:
        url = greenhouse_job_url(board, role.external_id)
        detail = read(url)
        if not isinstance(detail, dict) or str(detail.get("id")) != role.external_id:
            raise FetchError(url, "source changed: Greenhouse detail id changed")
        content = detail.get("content")
        with large_boards.posting_shape(url):
            role.description = html_to_text(content) if isinstance(content, str) else ""
        if not role.description:
            raise FetchError(url, "source changed: Greenhouse missing detail content")
    return roles


# ---------- the run ----------
def fetch_target(client, target) -> list[Role]:
    if target["ats"] == "own-site":
        roles = fetch_own_site(client, target)
    elif target["ats"] == "getonboard":
        roles = _getonboard().fetch(client, target)
    elif target["ats"] == "greenhouse":
        roles = fetch_greenhouse(client, target)
    else:
        url_for, parse = ADAPTERS[target["ats"]]
        url = url_for(target["board"])
        try:
            payload = client.get_json(url)
        except ResponseTooLarge as exc:
            if target["ats"] == "ashby":
                raise FetchError(url, "Ashby size limit: no verified public paginated feed") from exc
            if target["ats"] != "lever":
                raise
            roles = large_boards.lever_roles(client, url, target["board"], target["company"], parse)
        else:
            roles = parse(payload, target["company"], target["board"])
    for r in roles:
        r.meta = dict(target.get("meta") or {})
    return roles


def run(targets_path=None, client=None, today=None, dry_run=False, log=sys.stderr, lock=None,
        on_error=None) -> dict[str, Any]:
    """Fetch every target, then ingest. `lock` (e.g. the app's) guards only the
    DB part: boards are fetched without holding it."""
    today = today or datetime.date.today().isoformat()
    targets, skipped = load_targets(targets_path)
    client = client or PoliteClient()
    _getonboard().cover(targets)
    roles, per_target, failed, retried, later = [], [], [], [], []

    def fail(t, e, note=""):
        reason = (e.reason if isinstance(e, FetchError) else f"{type(e).__name__}: {e}") + note
        failed.append({"company": t["company"], "ats": t["ats"], "board": t["board"],
                       "error": reason, "outcome": "deferred" if isinstance(e, FetchError) and e.status == 429 else "error",
                       **({"retry_at": e.retry_at} if isinstance(e, FetchError) and e.retry_at is not None else {})})
        print(f"discover: {t['company']} ({t['ats']}/{t['board']}) FAILED: {reason}", file=log)
        if on_error is not None:
            on_error(t, e)

    def fetch(t):
        found = fetch_target(client, t)
        kept = [r for r in found if r.title and r.external_id and keep_role(r, t)]
        per_target.append({"company": t["company"], "ats": t["ats"], "board": t["board"],
                           "found": len(found), "kept": len(kept)})
        print(f"discover: {t['company']} ({t['ats']}/{t['board']}): "
              f"{len(found)} posted, {len(kept)} after filters", file=log)
        roles.extend(kept)

    for t in targets:
        try:
            fetch(t)
        except Exception as e:
            if isinstance(e, FetchError) and e.status == 429 and hasattr(client, "retry_later"):
                later.append((t, e))  # rate limited: one retry after every other target
            else:
                fail(t, e)
    for t, first in later:
        host = urllib.parse.urlsplit(first.url).netloc
        if not client.retry_later(host):
            fail(t, first)
            continue
        entry = {"company": t["company"], "ats": t["ats"], "board": t["board"],
                 "error": first.reason, "recovered": True}
        retried.append(entry)
        try:
            fetch(t)
        except Exception as e:
            entry["recovered"] = False
            fail(t, e, " (after one deferred retry)")
        else:
            print(f"discover: {t['company']} read on a deferred retry after: {first.reason}", file=log)
    for s in skipped:
        print(f"discover: {s['company']} skipped: {s['reason']}", file=log)
    with lock or contextlib.nullcontext():
        stats = ingest(roles, today=today, dry_run=dry_run)
        retired = 0 if dry_run else _getonboard().retire(targets, today)
        summary = {"date": today, "time": datetime.datetime.now().strftime("%H:%M:%S"), "dry_run": dry_run,
                   "targets": per_target, "failed": failed, "retried": retried, "skipped": skipped, "new": stats["new"],
                   "dup_id": stats["dup_id"], "dup_url": stats["dup_url"], "dup_title": stats["dup_title"], "retired": retired}
        if not dry_run:
            source_reports.save(REPORTS_DIR, summary)
    return summary


def _print_summary(s):
    tag = " (dry run: no results saved)" if s["dry_run"] else ""
    print(f"discover {s['date']}{tag}: {len(s['new'])} new, "
          f"{s['dup_id'] + s['dup_url'] + s['dup_title']} already known "
          f"(id {s['dup_id']}, url {s['dup_url']}, title {s['dup_title']}), "
          f"{len(s['failed'])} board(s) failed, {len(s['skipped'])} target(s) without adapter")
    for r in s["new"]:
        print(f"  NEW  {r['company']} — {r['title']}  -> Opportunities/{r['folder']}/")
    for f in s["failed"]:
        print(f"  FAIL {f['company']} ({f['ats']}/{f['board']}): {f['error']}")
    for r in s.get("retried") or []:
        if r["recovered"]:
            print(f"  RETRY {r['company']} ({r['ats']}/{r['board']}): read on a deferred retry after: {r['error']}")


def main(argv=None) -> int | None:
    ap = argparse.ArgumentParser(prog="discover.py",
                                 description="Discover roles from public ATS boards and feed the triage gate.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="fetch every target board and write new roles as opportunity folders")
    r.add_argument("--targets", help="targets YAML (default: data/targets.yaml or $DISCOVER_TARGETS)")
    r.add_argument("--dry-run", action="store_true", help="fetch and dedup without saving results; server pauses still apply")
    r.add_argument("--json", action="store_true", help="emit the run summary as JSON")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        s = run(a.targets, dry_run=a.dry_run, lock=pipeline_db.lock())  # beside the app: only its saves wait
        if a.json:
            print(json.dumps(s, ensure_ascii=False, indent=2))
        else:
            _print_summary(s)
        # every board failing usually means no network: say so with the exit code
        return 1 if s["failed"] and not s["targets"] else 0


if __name__ == "__main__":
    sys.exit(main())
