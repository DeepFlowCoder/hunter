"""Verified company routes for own-site targets; see docs/discovery.md.

Never derive a network host from a returned posting URL. A target's host comes
from the fixed tables below or, for a tenant added by link, from `parse_url`:
only the vendor's own domain pattern, re-checked every time the target loads.
These are public search contracts, not credentialed ATS integrations.
"""
import email.utils
import re
import urllib.parse
import xml.etree.ElementTree as ET

from tooling import discover as d


WORKDAY = {
    "salesforce": ("salesforce.wd12.myworkdayjobs.com", "salesforce", "External_Career_Site"),
    "bbva": ("bbva.wd3.myworkdayjobs.com", "bbva", "BBVA"),
    "santander": ("santander.wd3.myworkdayjobs.com", "santander", "SantanderCareers"),
    "sanofi": ("sanofi.wd3.myworkdayjobs.com", "sanofi", "SanofiCareers"),
    "accenture": ("accenture.wd103.myworkdayjobs.com", "accenture", "AccentureCareers"),
    "citi": ("citi.wd5.myworkdayjobs.com", "citi", "2"),
    "banamex": ("citi.wd5.myworkdayjobs.com", "citi", "2"),
}
EIGHTFOLD = {
    "softtek": ("jobs.softtek.com", "softtek.com"),
    "mercadolibre": ("mercadolibre.eightfold.ai", "mercadolibre.com"),
}
TEAMTAILOR = {"innovamat": "careers.innovamat.com"}
BAMBOOHR = {"bitso": "bitso.bamboohr.com", "konfio": "konfio.bamboohr.com"}
EXISTING_ATS = {"clara": ("greenhouse", "clara")}
ALIASES = {
    "amazon / aws": "amazon", "amazon": "amazon", "google": "google", "microsoft": "microsoft",
    "banco santander": "santander", "santander mexico": "santander",
    "mercado libre": "mercadolibre", "banamex/citi": "citi",
}
SYSTEMS = {
    "oracle": "Oracle Cloud HCM", "uber": "Oracle Cloud HCM / portal propio",
    "ibm": "portal IBM Careers", "sap": "SuccessFactors / portal SAP",
    "telefonica": "SuccessFactors", "bain & company": "portal Bain",
    "factorial": "Factorial ATS", "bitso": "BambooHR", "konfio": "BambooHR",
    "clip": "portal Clip", "stori": "portal Stori", "glovo": "portal Glovo",
    "travelperk": "portal Perk (antes TravelPerk)",
}
SUPPORTED = set(WORKDAY) | set(EIGHTFOLD) | set(TEAMTAILOR) | set(BAMBOOHR) | set(EXISTING_ATS) | d.OWN_SITES
REQUEST_CAP = 200
TT = "{https://teamtailor.com/locations}"
TABLES = {"workday": WORKDAY, "eightfold": EIGHTFOLD, "teamtailor": TEAMTAILOR, "bamboohr": BAMBOOHR}
# Tenant hosts added by link: the vendor's own domain only, never a custom domain.
VENDOR_HOSTS = {
    "workday": re.compile(r"([a-z0-9][a-z0-9-]{0,62})\.wd[0-9]{1,3}\.myworkdayjobs\.com"),
    "eightfold": re.compile(r"([a-z0-9][a-z0-9-]{0,62})\.eightfold\.ai"),
    "teamtailor": re.compile(r"([a-z0-9][a-z0-9-]{0,62})\.teamtailor\.com"),
    "bamboohr": re.compile(r"([a-z0-9][a-z0-9-]{0,62})\.bamboohr\.com"),
}
NAME_RX = re.compile(r"[A-Za-z0-9_-]{1,80}")
DOMAIN_RX = re.compile(r"[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63})+")
LOCALE_RX = re.compile(r"[a-z]{2}-[A-Z]{2}")


def parse_url(url):
    """(system, site, board) for a Workday/Eightfold/Teamtailor/BambooHR careers URL.

    Pure: no network. `site` has the same shape as the tables' values; a URL
    for a table tenant returns that table's board so dedup keys stay stable.
    """
    try:
        parts = urllib.parse.urlsplit(str(url or "").strip())
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or parts.port or parts.username or parts.password:
        return None
    segments = [x for x in parts.path.split("/") if x]
    found = None
    for system, rx in VENDOR_HOSTS.items():
        match = rx.fullmatch(host)
        if not match:
            continue
        sub = match.group(1)
        if system == "workday":
            if segments and LOCALE_RX.fullmatch(segments[0]):
                segments = segments[1:]
            if segments and NAME_RX.fullmatch(segments[0]) and segments[0] not in ("wday", "job"):
                found = system, (host, sub, segments[0]), f"workday-{sub}-{segments[0].lower()}"
        elif system == "eightfold":
            domain = (urllib.parse.parse_qs(parts.query).get("domain") or [""])[0].lower()
            if DOMAIN_RX.fullmatch(domain):
                found = system, (host, domain), f"eightfold-{sub}"
        else:
            found = system, host, f"{system}-{sub}"
        break
    for system, table in TABLES.items():
        for board, site in table.items():
            site_host = site if isinstance(site, str) else site[0]
            if found and found[:2] == (system, site):
                return system, site, board
            if not found and host == site_host and system in ("eightfold", "teamtailor"):
                # A verified custom domain from the table, never a new one.
                return system, site, board
    return found


# The steps Workday's own application link adds after /apply; prefill.APPLY_TAIL builds on the same list.
APPLY_STEPS = ("applymanually", "autofillwithresume", "usemylastapplication")


def strip_apply(segments):
    """The path segments without a trailing /apply or /apply/<step>; anything else after /apply stays, so a
    contact sub-page or a longer path still names no application page."""
    rest = list(segments)
    if len(rest) >= 2 and rest[-2].lower() == "apply" and rest[-1].lower() in APPLY_STEPS:
        rest = rest[:-1]
    if rest and rest[-1].lower() == "apply":
        rest = rest[:-1]
    return rest


def canonical_url(system, site):
    """The stored link: host and the reader's own identifiers, nothing pasted."""
    if system == "workday":
        return f"https://{site[0]}/{site[2]}"
    if system == "eightfold":
        return f"https://{site[0]}/careers?" + urllib.parse.urlencode({"domain": site[1]})
    return f"https://{site}/" + ("jobs" if system == "teamtailor" else "careers")


def site_for(target):
    """(system, site) for an own-site board read by this module, else None."""
    board = target.get("board") or ""
    for system, table in TABLES.items():
        if board in table:
            return system, table[board]
    parsed = parse_url(target.get("url"))
    if parsed and parsed[2] == board:
        return parsed[:2]
    return None


def board_for(entry):
    parsed = parse_url(entry.get("url")) if entry.get("url") else None
    if parsed:
        return parsed[2]
    token = d._fold(str(entry.get("token") or entry.get("board") or "").strip())
    name = d._fold(str(entry.get("company") or "").strip())
    key = ALIASES.get(token, token) if token else ALIASES.get(name, name)
    return key if key in SUPPORTED else None


def unsupported_reason(entry):
    if str(entry.get("ats") or "").lower() != "own-site" or board_for(entry):
        return ""
    system = SYSTEMS.get(d._fold(str(entry.get("company") or "").strip()), "sitio propio")
    return f"{system}: falta un lector público verificado"


def workday_base(board):
    return _workday_base(WORKDAY[board])


def _workday_base(site):
    host, tenant, name = site
    return f"https://{host}/wday/cxs/{tenant}/{name}"


def _job_path(value):
    # Reject schemes, protocol-relative URLs, query/fragment tricks and traversal.
    d._require(isinstance(value, str) and re.fullmatch(r"/job/[A-Za-z0-9_/%.,~()+-]+", value),
               "invalid Workday posting path")
    decoded = urllib.parse.unquote(value)
    d._require(not any(p in (".", "..") for p in decoded.split("/"))
               and not any(c in decoded for c in "\\?#\r\n"), "unsafe Workday posting path")
    return value


def _countries(facets, wanted):
    """Country filters may be nested and have tenant-specific parameter names."""
    d._require(isinstance(facets, list), "missing Workday facets")
    for facet in facets:
        d._require(isinstance(facet, dict), "invalid Workday facet")
        values = facet.get("values") or []
        d._require(isinstance(values, list), "invalid Workday facet values")
        if str(facet.get("descriptor", "")).lower() == "country":
            param = facet.get("facetParameter")
            d._require(isinstance(param, str) and param, "missing country facet parameter")
            ids = [v["id"] for v in values if isinstance(v, dict)
                   and d._fold(str(v.get("descriptor", ""))) in wanted and isinstance(v.get("id"), str)]
            return {param: ids} if ids else None
        nested = _countries(values, wanted)
        if nested is not None:
            return nested
    return None


def _workday_page(payload):
    d._require(isinstance(payload, dict) and isinstance(payload.get("jobPostings"), list),
               "missing Workday jobPostings")
    return payload["jobPostings"], d._count(payload.get("total"))


def _dict_or_raise(value, message):
    if not isinstance(value, dict):
        raise ValueError(message)
    return value


def _texts_or_raise(values, message):
    d._require(all(isinstance(x, str) and x.strip() for x in values), message)
    return [x for x in values if isinstance(x, str)]


def _workday_role(payload, company, board, path, site):
    info = _dict_or_raise(payload.get("jobPostingInfo") if isinstance(payload, dict) else None,
                          "missing Workday jobPostingInfo")
    for key in ("jobReqId", "title", "jobDescription", "location"):
        d._require(isinstance(info.get(key), str) and info[key], f"missing Workday {key}")
    extra = info.get("additionalLocations") or []
    d._require(isinstance(extra, list) and all(isinstance(x, str) for x in extra),
               "invalid Workday additionalLocations")
    country = (info.get("country") or {}).get("descriptor") or ""
    locations = []
    for loc in [info["location"], *extra]:
        # Postal prefixes and country-before-city labels are common in Workday.
        text = d._fold(loc)
        city = next((city for city, (_, aliases) in d.CITY_ALIASES.items()
                     if d._has(text, aliases)), None)
        if city and text.strip() not in d.CITY_ALIASES[city][1]:
            loc = f"{city.title()}, {loc}"
        locations.append(loc)
    # Country belongs to the primary location only, not to every secondary site.
    if country:
        locations[0] += ", " + country
    work = d._workplace(info.get("remoteType"))
    host, _, name = site
    return d.Role("own-site", company, board, info["jobReqId"], info["title"].strip(),
                  location="; ".join(locations), remote=True if work == "remote" else False if work else None,
                  workplace=work, description=d.html_to_text(info["jobDescription"]),
                  posted_at=d._date(info.get("startDate")), url=f"https://{host}/en-US/{name}{path}")


def _workday(client, target, rules, site):
    board, company = target["board"], target["company"]
    base = _workday_base(site)
    url = base + "/jobs"
    body = {"limit": 20, "offset": 0, "searchText": "Banamex" if board == "banamex" else "", "appliedFacets": {}}
    first = client.post_json(url, body)
    jobs, total = _workday_page(first)
    wanted = {d.COUNTRIES[code][0].lower() for code, _, _ in rules}
    facets = _countries(first.get("facets"), wanted)
    if facets:
        body["appliedFacets"] = facets
        jobs, total = _workday_page(client.post_json(url, body))
    # A tenant without country facets can still be read in full within the same
    # page/request budgets. Never mistake an absent facet for an empty board.
    roles, seen = [], set()
    for page in range(d.MAX_SEARCH_PAGES):
        if not jobs:
            d._require(body["offset"] >= total, "Workday search ended before its published count")
            return roles
        paths = [_job_path(job.get("externalPath")) for job in jobs]
        d._require(set(paths) - seen, "Workday pagination repeated a page")
        for job, path in zip(jobs, paths):
            if path in seen:
                continue
            seen.add(path)
            title = job.get("title")
            d._require(isinstance(title, str) and title, "missing Workday title")
            if board == "banamex" and not d._kw_hit(title, ("banamex", "citibanamex")):
                continue  # the shared Citi tenant also contains other employers
            # "2 Locations" cannot establish a city; title filtering is safe first.
            if target["title_include"] and not d._kw_hit(title, target["title_include"]):
                continue
            if target["title_exclude"] and d._kw_hit(title, target["title_exclude"]):
                continue
            label = job.get("locationsText") or ""
            d._require(isinstance(label, str), "invalid Workday locationsText")
            folded = d._fold(label)
            # A named single location can reject a different city cheaply.
            # Country-only, remote or multi-location summaries need full detail.
            ambiguous = (not label or re.search(r"\b\d+ locations?\b", folded)
                         or d._has(folded, ("remote", "remoto"))
                         or any(folded in d.geography.country_words(code) for code in d.COUNTRIES))
            if (not ambiguous and all(city != "*" for _, city, _ in rules)
                    and not any(d._has(folded, d.geography.city_words(city)) for _, city, _ in rules)):
                continue
            role = _workday_role(client.get_json(base + path), company, board, path, site)
            if d.keep_role(role, target):
                roles.append(role)
        body["offset"] += len(jobs)
        if body["offset"] >= total:
            return roles
        if page + 1 >= d.MAX_SEARCH_PAGES:
            break
        jobs, total = _workday_page(client.post_json(url, body))
    raise d.FetchError(url, "try later: Workday search page cap reached")


def eightfold_url(site, country, offset=0, *, detail=None):
    host, domain = site
    if detail is not None:
        endpoint, params = "position_details", {"position_id": detail, "domain": domain}
    else:
        endpoint = "search"
        params = {"domain": domain, "location": d.COUNTRIES[country][0], "start": offset, "num": 20}
    return f"https://{host}/api/pcsx/{endpoint}?" + urllib.parse.urlencode(params)


def _eightfold_detail(client, site, company, board, position_id):
    info = d._microsoft_data(client.get_json(eightfold_url(site, None, detail=position_id)))
    detail = d._microsoft_role(info, company, board=board, detail=True)
    d._require(detail.external_id == position_id, "Eightfold detail id changed")
    detail.url = f"https://{site[0]}/careers/job/{detail.external_id}"
    # These tenants publish the field correctly; Microsoft's broken
    # flag remains ignored by its existing reader.
    detail.workplace = d._workplace(info.get("workLocationOption"))
    detail.remote = (detail.workplace == "remote") if detail.workplace else None
    return detail


def _eightfold(client, target, rules, site):
    board, company = target["board"], target["company"]
    roles, seen = [], set()
    for country in dict.fromkeys(rule[0] for rule in rules):
        offset, page_seen = 0, set()
        for page in range(d.MAX_SEARCH_PAGES):
            url = eightfold_url(site, country, offset)
            # Same search envelope and required fields as Microsoft's pcsx reader.
            found, total = d._microsoft_page(client.get_json(url), company, board=board)
            if not found:
                d._require(total is None or offset >= total, "Eightfold search ended before its published count")
                break
            ids = {r.external_id for r in found}
            d._require(ids - page_seen, "Eightfold pagination repeated a page")
            page_seen.update(ids)
            for role in found:
                if role.external_id in seen:
                    continue
                seen.add(role.external_id)
                # Search locations can omit cities, so do the geo check on detail.
                if (target["title_include"] and not d._kw_hit(role.title, target["title_include"])) or (
                        target["title_exclude"] and d._kw_hit(role.title, target["title_exclude"])):
                    continue
                detail = _eightfold_detail(client, site, company, board, role.external_id)
                if d.keep_role(detail, target):
                    roles.append(detail)
            offset += len(found)
            if total is not None and offset >= total:
                break
        else:
            raise d.FetchError(url, "try later: Eightfold search page cap reached")
    return roles


def _teamtailor(client, target, rules, site):
    board = target["board"]
    url = f"https://{site}/jobs.rss"
    text = client.get_text(url)
    d._require(not re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, re.I), "unsafe XML declaration")
    root = ET.fromstring(text)
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise ValueError("missing Teamtailor RSS channel")
    # A link read without a configured company takes the one the feed publishes.
    company = target["company"] or (channel.findtext("title") or "").strip()
    roles, seen = [], set()
    for item in channel.findall("item"):
        title, guid, link, desc = _texts_or_raise(
            [item.findtext(k) for k in ("title", "guid", "link", "description")], "invalid Teamtailor posting")
        parts = urllib.parse.urlsplit(link)
        d._require(parts.scheme == "https" and parts.netloc == site
                   and parts.path.startswith("/jobs/") and not d.is_never_fetch(link), "unsafe Teamtailor job URL")
        published = item.find(TT + "locations")
        if published is None:
            raise ValueError("missing Teamtailor locations")
        locations = []
        # An empty <tt:locations> is a posting without a published place: it
        # stays unlocated and the geo filter drops it, the board still reads.
        for loc in published.findall(TT + "location"):
            city, country, name = (loc.findtext(TT + k) for k in ("city", "country", "name"))
            label = ", ".join(filter(None, (city, country))) or name
            d._require(label, "missing Teamtailor location")
            locations.append(label)
        published_work = item.findtext("remoteStatus") or ""
        work = {"fully": "remote", "none": "on-site"}.get(published_work, d._workplace(published_work))
        stamp = item.findtext("pubDate")
        date = email.utils.parsedate_to_datetime(stamp).date().isoformat() if stamp else ""
        role = d.Role("own-site", company, board, guid, title.strip(),
                      location="; ".join(locations), remote=(work == "remote") if work else None,
                      workplace=work, url=link, description=d.html_to_text(desc), posted_at=date)
        if guid not in seen and d.keep_role(role, target):
            roles.append(role)
        seen.add(guid)
    return roles


def _bamboohr_role(client, base, external_id, company, board, listed_remote=None):
    """The open posting's detail as a Role, or None when it is closed."""
    url = base + "/" + external_id
    info = client.get_json(url + "/detail")["result"]["jobOpening"]
    d._require(isinstance(info, dict) and info.get("jobOpeningShareUrl") == url,
               "BambooHR detail identity changed")
    d._require(info.get("jobOpeningStatus") in ("Open", "Closed"), "unknown BambooHR status")
    if info["jobOpeningStatus"] == "Closed":
        return None
    for key in ("jobOpeningName", "description"):
        d._require(isinstance(info.get(key), str) and info[key], f"missing BambooHR {key}")
    loc, ats_loc = info.get("location") or {}, info.get("atsLocation") or {}
    location = ", ".join(filter(None, (loc.get("city") or ats_loc.get("city"),
                                     loc.get("state") or ats_loc.get("state"),
                                     loc.get("addressCountry") or ats_loc.get("country"))))
    # locationType is an undocumented numeric enum; never infer remote from it.
    remote = info.get("isRemote", listed_remote)
    remote = remote if type(remote) is bool else None
    return d.Role("own-site", company, board, external_id, info["jobOpeningName"].strip(),
                  location=location, remote=remote, workplace="remote" if remote else "",
                  url=url, description=d.html_to_text(info["description"]),
                  posted_at=d._date(info.get("datePosted")))


def _bamboohr(client, target, rules, site):
    board, company = target["board"], target["company"]
    base = f"https://{site}/careers"
    payload = client.get_json(base + "/list")
    d._require(isinstance(payload, dict) and isinstance(payload.get("result"), list)
               and isinstance(payload.get("meta"), dict), "invalid BambooHR list")
    jobs = payload["result"]
    d._require(d._count(payload["meta"].get("totalCount")) == len(jobs), "incomplete BambooHR list")
    roles, seen = [], set()
    for job in jobs:
        d._require(isinstance(job, dict) and re.fullmatch(r"[0-9]+", str(job.get("id", "")))
                   and isinstance(job.get("jobOpeningName"), str), "invalid BambooHR posting")
        external_id, title = str(job["id"]), job["jobOpeningName"]
        if external_id in seen:
            continue
        seen.add(external_id)
        if (target["title_include"] and not d._kw_hit(title, target["title_include"])) or (
                target["title_exclude"] and d._kw_hit(title, target["title_exclude"])):
            continue
        role = _bamboohr_role(client, base, external_id, company, board, job.get("isRemote"))
        if role is None:
            continue
        if d.keep_role(role, target):
            roles.append(role)
    return roles


_ANY = {"title_include": (), "title_exclude": (), "location_include": (), "ats": "link"}


def _label(system, site):
    return (site if isinstance(site, str) else site[0]).split(".")[0] if system != "workday" else site[1]


def fetch_one(client, url, company=""):
    """The one posting a vendor link points at, read with the vendor's detail contract; None when
    the link is not a vendor posting. A search is never run: one detail request, or the Teamtailor feed.
    A changed contract is a FetchError, as in `fetch`, never a stray parser exception."""
    try:
        return _fetch_one(client, url, company)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, ET.ParseError) as exc:
        raise d.FetchError(url, f"source changed: {exc}") from exc


def _fetch_one(client, url, company):
    found = parse_url(url)
    if not found:
        return None
    system, site, board = found
    if system != "teamtailor":
        company = company or _label(system, site).title()
    parts = urllib.parse.urlsplit(url)
    segments = [x for x in parts.path.split("/") if x]
    if segments and LOCALE_RX.fullmatch(segments[0]):
        segments = segments[1:]
    if system == "workday":
        # /<site>/job/<place>/<title>_<id>, optionally with a trailing /apply or /apply/<step>
        rest = strip_apply(segments[1:])
        if not rest or rest[0] != "job":
            return None
        path = _job_path("/" + "/".join(rest))
        role = _workday_role(client.get_json(_workday_base(site) + path), company, board, path, site)
        # The link ends in <title>_<requisition id>: the payload must be that posting.
        wanted = urllib.parse.unquote(path).rsplit("_", 1)
        d._require(len(wanted) == 1 or wanted[1] == role.external_id, "Workday posting identity changed")
        return role
    if system == "bamboohr":
        if len(segments) != 2 or segments[0] != "careers" or not segments[1].isdigit():
            return None
        return _bamboohr_role(client, f"https://{site}/careers", segments[1], company, board)
    if system == "eightfold":
        segments = strip_apply(segments)
        if len(segments) != 3 or segments[:2] != ["careers", "job"] or not segments[2].isdigit():
            return None
        role = _eightfold_detail(client, site, company, board, segments[2])
        if board not in EIGHTFOLD:
            # An unregistered tenant is only recognized again with its domain in the link.
            role.url += "?" + urllib.parse.urlencode({"domain": site[1]})
        return role
    if segments[-2:] == ["applications", "new"]:
        segments = segments[:-2]  # Teamtailor's application page of the posting
    ident = re.fullmatch(r"jobs/(\d+)(?:-.*)?", "/".join(segments[-2:]) if len(segments) >= 2 else "")
    if not ident:
        return None
    target = {"company": company, "board": board, **_ANY}
    for role in _teamtailor(client, target, (), site):
        if re.fullmatch(r"https://[^/]+/jobs/" + ident[1] + r"(?:-.*)?", role.url):
            role.company = role.company or _label(system, site).title()
            return role
    return None


READERS = {"workday": _workday, "eightfold": _eightfold, "teamtailor": _teamtailor, "bamboohr": _bamboohr}


def fetch(client, target):
    board = target["board"]
    rules = d.geo_rules(d.target_geos(target), target.get("home"))
    found = site_for(target)
    if found:
        system, site = found
        host, reader = (site if isinstance(site, str) else site[0]), READERS[system]
    elif board in EXISTING_ATS:
        ats, token = EXISTING_ATS[board]
        url_for, parse = d.ADAPTERS[ats]
        roles = parse(client.get_json(url_for(token)), target["company"], token)
        # Keep the actual ATS identity so existing-board dedup continues to work.
        return [role for role in roles if d._in_geo(role, rules)]
    else:
        raise d.FetchError(board, "no verified own-site reader")
    client.restrict_host(host, max_requests=REQUEST_CAP)
    try:
        return reader(client, target, rules, site)
    except d.FetchError as exc:
        if exc.reason.startswith(("invalid JSON", "invalid UTF-8")):
            raise d.FetchError(board, "source changed: " + exc.reason) from exc
        raise
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, ET.ParseError) as exc:
        raise d.FetchError(board, f"source changed: {exc}") from exc
