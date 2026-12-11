"""Get on Board (getonbrd.com) as a daily source, through its public keyless API.

The contract is the official OpenAPI reference (https://www.getonbrd.com/api-doc.html) and its
Terms, section 7.1 on the public API. What this module does about each rule:

- Credit and link: every role has source `getonboard` (shown as «Get on Board» next to it) and
  the `public_url` the API returns as its URL; the posting is kept as the API returned it.
- No applicant data: only published postings are read; nothing is sent to or collected from
  applicants, and nothing is applied through this module.
- The request carries only the category and the person's country (`country_code`, which the API
  answers with that country's postings and its remote ones). Titles, profiles, cities and
  every other filter run on this Mac, after the answer (`discover.keep_role`, `geography.in_geo`).
- Refresh and removal: one read per daily search. A posting the API stops listing and the person
  has not decided on is closed as «Caducada» after that search (`retire`), which takes it out of
  Decidir; one the person acted on keeps its folder and state.
- The API publishes no numeric rate limit, so the per-host interval and per-run request cap
  below stay conservative.
"""
import datetime
import os
import re
import urllib.parse

try:
    import discover
    import geography
    import pipeline_db
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, geography, pipeline_db, workflow

HOST = "www.getonbrd.com"
API = f"https://{HOST}/api/v0"
BOARD = "getonboard"
INTERVAL = 2.0          # seconds between requests to the host
MAX_REQUESTS = 60       # per run, retries included; the whole read is about 17 requests
MAX_PAGES = 10          # per category; each page holds up to 120 postings
PER_PAGE = 120          # the documented maximum
SLUG_RX = re.compile(r"^[a-z0-9-]{1,80}$")
WORKPLACE = {"fully_remote": "remote", "remote_local": "remote", "hybrid": "hybrid", "no_remote": "on-site"}
EXPAND = ("company", "location_cities")


def categories_url():
    return f"{API}/categories"


def jobs_url(category, country, page=1):
    query = [("country_code", country), ("per_page", PER_PAGE), ("page", page)]
    query += [("expand[]", name) for name in EXPAND]
    return f"{API}/categories/{category}/jobs?" + urllib.parse.urlencode(query)


def _norm(company):
    return re.sub(r"[^a-z0-9]+", "", discover._fold(company or ""))


def cover(targets):
    """Tell each Get on Board target which companies another source already reads.

    A company the person follows through its own board has their filters there; the
    same posting on Get on Board is a duplicate even when its title is spelled differently.
    """
    names = {_norm(t["company"]) for t in targets if t["ats"] != BOARD}
    for t in targets:
        if t["ats"] == BOARD:
            t["covered"] = names


def _section(headline, body):
    text = discover.html_to_text(body or "")
    return f"{headline.strip()}\n{text}" if text and headline else text


def _location(attrs, country_name):
    cities = ((attrs.get("location_cities") or {}).get("data")) or []
    placed = [f"{c['attributes']['name']}, {c['attributes']['country']}" for c in cities]
    named = {c["attributes"]["country"] for c in cities}
    # The API filtered by this country, so a posting open to "Remote" is open from it.
    rest = [f"Remote {country_name}" if c == "Remote" else c for c in attrs.get("countries") or [] if c not in named]
    return "; ".join(placed + rest)


def parse_job(job, country_name):
    """One API posting as a Role. A shape the API does not document raises, never guesses."""
    attrs = job["attributes"]
    company = attrs["company"]["data"]["attributes"]["name"].strip()
    lo, hi = attrs.get("min_salary"), attrs.get("max_salary")
    comp = None
    if lo is not None or hi is not None:
        # The API states no currency or period, so the text claims neither.
        rng = " - ".join(f"{x:,}" for x in (lo, hi) if x is not None)
        comp = {"currency": "", "min": lo, "max": hi, "interval": "",
                "text": f"{rng} (as published by Get on Board; currency and period not stated)"}
    description = "\n\n".join(p for p in (
        _section(attrs.get("description_headline"), attrs.get("description")),
        discover.html_to_text(attrs.get("projects")),
        _section(attrs.get("functions_headline"), attrs.get("functions")),
        _section(attrs.get("benefits_headline"), attrs.get("benefits")),
        _section(attrs.get("desirable_headline"), attrs.get("desirable"))) if p)
    stamp = attrs.get("published_at")
    return discover.Role(
        source=BOARD, company=company, board=BOARD, external_id=str(job["id"]), title=(attrs["title"] or "").strip(),
        location=_location(attrs, country_name), remote=bool(attrs["remote"]),
        workplace=WORKPLACE.get(attrs.get("remote_modality"), ""), comp=comp,
        url=job["links"]["public_url"],
        posted_at=(datetime.datetime.fromtimestamp(stamp, tz=datetime.timezone.utc).date().isoformat()
                   if isinstance(stamp, int) else ""),
        description=description)


def _data(payload, url):
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise discover.FetchError(url, "source changed: no data list")
    return payload


def fetch(client, target):
    """Every posting the API lists for the person's country, across all categories.

    A page that fails fails the whole target: nothing partial is ingested.
    """
    code = geography.home_country(target.get("home"))
    if not code:
        raise discover.FetchError(API, "no geography: set your country and cities")
    country_name = geography.COUNTRIES[code][0]
    client.restrict_host(HOST, interval=INTERVAL, max_requests=MAX_REQUESTS)
    url = categories_url()
    try:
        slugs = [c["id"] for c in _data(client.get_json(url), url)["data"]]
        if not slugs or not all(isinstance(s, str) and SLUG_RX.match(s) for s in slugs):
            raise discover.FetchError(url, "source changed: invalid category list")
        roles, seen = [], set()
        for slug in slugs:
            for page in range(1, MAX_PAGES + 1):
                url = jobs_url(slug, code, page)
                payload = _data(client.get_json(url), url)
                for job in payload["data"]:
                    ident = str(job["id"])  # the form stored as external_id, which `retire` compares
                    if ident not in seen:  # a posting can sit in two categories
                        seen.add(ident)
                        roles.append(parse_job(job, country_name))
                if page >= int((payload.get("meta") or {}).get("total_pages") or 1):
                    break
            else:
                raise discover.FetchError(url, "try later: category page cap reached")
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise discover.FetchError(url, f"source changed: {exc!r}") from exc
    target["listed"] = seen  # set only by a complete read: a failed one retires nothing
    covered = target.get("covered") or set()
    return [r for r in roles if _norm(r.company) not in covered]


def retire(targets, today):
    """Close undecided roles of a Get on Board target whose complete read no longer lists them.

    Roles with any decision or stage stay as they are. An empty listing retires nothing: it is
    more likely an outage than every posting gone. -> how many were closed.
    """
    listed = set().union(*(t.get("listed") or set() for t in targets if t["ats"] == BOARD))
    if not listed:
        return 0
    con = pipeline_db.connect()
    try:
        con.row_factory = pipeline_db.sqlite3.Row
        rows = [dict(r) for r in con.execute(
            """SELECT o.*, d.external_id FROM discovered d JOIN opportunities o ON o.key = d.key
               WHERE d.source = ? AND d.board = ? AND (o.status IS NULL OR o.status = '')""", (BOARD, BOARD))]
    finally:
        con.close()
    gone = [r for r in rows if r["external_id"] not in listed]
    fmap = pipeline_db.load_fmap()
    for r in gone:
        folder = fmap.get(pipeline_db.slugkey(r["company"], r["title"]))
        if folder:
            discover.append_decision(os.path.join(discover.OPPS_DIR, folder),
                                     f"{today} — Expired — Get on Board ya no lo publica")
    return workflow.expire(gone, datetime.date.fromisoformat(today), "discover-getonboard-retired")
