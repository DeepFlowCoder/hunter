"""Desktop intake seam: resolve without writes, then save under the app lock.

Future share/mail adapters can supply the same fields. GET never captures.
LinkedIn uses the existing pending resolver, with no request to LinkedIn.
"""
import hashlib
from html.parser import HTMLParser
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

try:
    import discover
    import linkedin_alerts as li
    import pipeline_db as db
except ImportError:
    from tooling import discover, linkedin_alerts as li, pipeline_db as db


def public_url(url):
    try:
        p = urllib.parse.urlsplit(url)
        if (p.scheme not in {"https", "http"} or not p.hostname or p.username or p.password
                or p.port not in {None, 80, 443}):
            raise ValueError
    except ValueError:
        raise ValueError("Usa un enlace público http o https, sin credenciales.") from None
    return p


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # one GET only; a redirect becomes a paste fallback


def _open(url, timeout):
    p = public_url(url)
    if discover.is_never_fetch(url):
        raise discover.FetchError(url, "LinkedIn nunca se abre")
    addresses = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(x[4][0]).is_global for x in addresses):
        raise discover.FetchError(url, "Solo se leen páginas públicas de empleo")
    req = urllib.request.Request(url, headers={"User-Agent": discover.USER_AGENT,
                                               "Accept": "application/json, text/html;q=0.9"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as response:
            body = response.read(2_000_001)
            if len(body) > 2_000_000:
                raise discover.FetchError(url, "La página es demasiado grande; pega la descripción")
            return response.status, dict(response.headers), body
    except urllib.error.HTTPError as exc:
        return exc.code, {}, b""


def client():
    return discover.PoliteClient(opener=_open, retries=0)


def fields(text, title="", company=""):
    """Shared browser titles are hints, never fetched to recover missing names."""
    text = (text or "").strip()
    found = re.search(r"https?://[^\s<>]+", text)
    url = found.group(0).rstrip(".,;)") if found else ""
    label = text.replace(found.group(0), "").strip(" ·|\n") if found else text
    label = re.sub(r"\s*[|·-]\s*LinkedIn\s*$", "", label, flags=re.I)
    match = re.fullmatch(r"(.+?)\s+(?:at|en)\s+(.+)", label, re.I)
    if match:
        title, company = title or match[1], company or match[2]
    return url, title.strip(), company.strip()


def route(url):
    """(source, board, id) from exact supported hosts; no substring routing."""
    if not url:
        return "text", "", ""
    p = public_url(url)
    host, parts = p.hostname.lower().rstrip("."), p.path.strip("/").split("/")
    if discover.is_never_fetch(url):
        return "linkedin", li.BOARD, li.job_id_from_url(url) or ""
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io"}:
        if len(parts) >= 3 and parts[1] == "jobs" and parts[2].isdigit():
            return "greenhouse", parts[0], parts[2]
    if host in {"jobs.lever.co", "jobs.eu.lever.co", "jobs.ashbyhq.com"} and len(parts) >= 2:
        if re.fullmatch(r"[A-Za-z0-9_-]+", parts[0]) and re.fullmatch(r"[A-Za-z0-9-]+", parts[1]):
            return ("ashby" if host == "jobs.ashbyhq.com" else "lever"), parts[0], parts[1]
    own = (("amazon.jobs", "amazon", r"/jobs/(\d+)"),
           ("google.com", "google", r"/jobs/results/(\d+)"),
           ("careers.microsoft.com", "microsoft", r"/job/(\d+)"),
           (discover.MICROSOFT_HOST, "microsoft", r"/job/(\d+)"))
    for domain, board, pattern in own:
        match = re.search(pattern, p.path)
        if (host == domain or host == "www." + domain) and match:
            return "own-site", board, match[1]
    return "page", "", ""


class _Posting(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active, self.parts, self.jobs = False, [], []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("type") == "application/ld+json":
            self.active, self.parts = True, []

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.active:
            self.active = False
            try:
                self.visit(json.loads("".join(self.parts)))
            except ValueError:
                pass

    def visit(self, value):
        if isinstance(value, list):
            for x in value:
                self.visit(x)
        elif isinstance(value, dict):
            types = value.get("@type") or []
            if types == "JobPosting" or isinstance(types, list) and "JobPosting" in types:
                self.jobs.append(value)
            self.visit(value.get("@graph"))


def resolve(text, *, title="", company="", location="", description="", targets_path=None, http=None):
    """Return a role plus its intake route; network failures need a JD paste."""
    url, title, company = fields(text, title, company)
    source, board, job_id = route(url)
    entries, _ = li.read_config(targets_path)
    company = li.match_company(company, entries) or company
    try:
        targets, _ = discover.load_targets(targets_path)
    except SystemExit:
        targets = []
    http = http or client()
    posting = None
    if url and source not in {"linkedin", "text"} and not description.strip():
        try:
            if source in discover.ADAPTERS:
                company = next((t["company"] for t in targets if t["ats"] == source and t["board"] == board), company or board)
                url_for, parser = discover.ADAPTERS[source]
                endpoint = url_for(board)
                # Lever publishes regional boards on a separate API host.
                if source == "lever" and urllib.parse.urlsplit(url).hostname == "jobs.eu.lever.co":
                    endpoint = endpoint.replace("api.lever.co", "api.eu.lever.co")
                roles = parser(http.get_json(endpoint), company, board)
                posting = next((r for r in roles if r.external_id == job_id), None)
            elif source == "own-site":
                company = company or board.title()
                target = {"company": company, "ats": source, "board": board, "meta": {}}
                posting = next((r for r in discover.fetch_own_site(http, target) if r.external_id == job_id), None)
            else:
                page = _Posting()
                page.feed(http.get_text(url))
                if len(page.jobs) == 1:
                    job = page.jobs[0]
                    title = title or str(job.get("title") or "")
                    org = job.get("hiringOrganization") or {}
                    company = company or (str(org.get("name") or "") if isinstance(org, dict) else "")
                    description = discover.html_to_text(job.get("description") or "")
                    places = job.get("jobLocation") or []
                    places = places if isinstance(places, list) else [places]
                    labels = []
                    for place in places:
                        address = place.get("address") or {} if isinstance(place, dict) else {}
                        if isinstance(address, dict):
                            labels.extend(str(address[k]) for k in ("addressLocality", "addressRegion", "addressCountry") if address.get(k))
                    location = location or "; ".join(labels)
        except (discover.FetchError, ValueError, TypeError, KeyError):
            pass
    if posting:
        return posting, source
    if not title or not company:
        raise ValueError("Completa el puesto y la empresa. Si no se pudo leer el enlace, pega también su descripción.")
    if description.strip() and len(description.strip()) < 80:
        raise ValueError("Pega la descripción completa (al menos 80 caracteres).")
    if source == "text" and not description.strip():
        description = text.strip()
        if len(description) < 80:
            raise ValueError("Pega el texto completo de la vacante (al menos 80 caracteres).")
    if source == "linkedin":
        if not job_id:
            raise ValueError("Usa el enlace de una vacante de LinkedIn (/jobs/view/…). No se abre LinkedIn.")
        url = li.canonical_url(job_id)  # discard alert/login tokens
        card = dict(job_id=job_id, url=url, title=title, company=company, location=location,
                    alert="", badges=[], signals=[], workplace="")
        role = li.card_role(card, company)
        if description.strip():
            role.description = description.strip()
            role.meta.pop("needs_jd", None)
        return role, source
    identity = job_id or hashlib.sha256((url or company + "\n" + title).encode()).hexdigest()[:20]
    return discover.Role(source if source in discover.ADAPTERS or source == "own-site" else "manual",
                         company, board or "capture", identity, title, location=location, url=url,
                         description=description.strip(), meta={"needs_jd": not bool(description.strip())}), source


def save(role, intake_route, today, *, targets_path=None, http=None, lock=None):
    """Ingest/dedup, mark provenance, resolve LinkedIn. Caller holds the lock."""
    discover.ingest([role], today=today)
    con = db.connect()
    try:
        found = con.execute("SELECT key FROM discovered WHERE source=? AND board=? AND external_id=?",
                            (role.source, role.board, role.external_id)).fetchone()
        if not found and role.url:
            found = con.execute("SELECT key FROM opportunities WHERE url=?", (role.url,)).fetchone()
        if not found:
            found = next(((key,) for key, c, t in con.execute("SELECT key,company,title FROM opportunities")
                          if discover.norm_key(c, t) == discover.norm_key(role.company, role.title)), None)
        if not found:
            raise ValueError("No pude asociar la captura con una vacante; revisa el título.")
        key = found[0]
        con.execute("INSERT OR IGNORE INTO captured_roles(key,captured_on,route) VALUES(?,?,?)",
                    (key, today, intake_route))
        db.commit_back(con)
        con = None
    finally:
        if con is not None:
            con.close()
    if intake_route == "linkedin":
        li.resolve_pending(targets_path=targets_path, client=http or client(), today=today, lock=lock)
    return key
