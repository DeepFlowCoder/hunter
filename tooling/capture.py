"""Desktop intake seam: resolve without writes, then save under the app lock.

Future share/mail adapters can supply the same fields. GET never captures.
LinkedIn uses the existing pending resolver, with no request to LinkedIn.
"""
import contextlib
import hashlib
from http.client import HTTPConnection
from html import unescape
from html.parser import HTMLParser
import ipaddress
import json
import re
import socket
import ssl
import time
import unicodedata
import urllib.parse

from tooling import career_sites, discover, linkedin_alerts as li, pipeline_db as db


def public_url(url):
    try:
        p = urllib.parse.urlsplit(url)
        if (p.scheme not in {"https", "http"} or not p.hostname or p.username or p.password
                or p.port not in {None, 80, 443}):
            raise ValueError
    except ValueError:
        raise ValueError("Usa un enlace público http o https, sin credenciales.") from None
    return p


MAX_HOPS = 3  # redirects followed for the page a person shares; each hop must pass the same public checks


def _host(parts):
    """The one name DNS, the LinkedIn veto, the Host header and TLS all use: ASCII (IDNA), lowercase, no root dot."""
    try:
        return parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
    except UnicodeError:
        raise ValueError("Usa un enlace público http o https, sin credenciales.") from None


def _check(url):
    """The public addresses this URL resolves to; the connection may use only these, never resolving again."""
    p = public_url(url)
    host = _host(p)
    if discover.is_never_fetch(f"{p.scheme}://{host}/"):
        raise discover.FetchError(url, "LinkedIn nunca se abre")
    found = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(x[4][0] for x in found))
    if not addresses or any(not ipaddress.ip_address(x).is_global for x in addresses):
        raise discover.FetchError(url, "Solo se leen páginas públicas de empleo")
    return addresses


def _connection(parts, addresses, timeout):
    """Connects to one of the addresses that were checked, trying each within the same time limit, never
    resolving the name again and never through a proxy; HTTPS verifies the certificate against the host name."""
    secure = parts.scheme == "https"
    context = ssl.create_default_context()

    class Pinned(HTTPConnection):  # one base for both schemes: connect() wraps the socket in TLS itself when secure
        # http.client leaves the port out of the Host header only when it equals default_port, which is 80 on
        # HTTPConnection: without this an https link would send Host: name:443 and one on port 80 a bare name.
        default_port = 443 if secure else 80

        def connect(self):
            deadline, failure = time.monotonic() + timeout, OSError("sin tiempo para conectar")
            for index, address in enumerate(addresses):
                # Each address gets an equal share of what is left, so one that hangs cannot starve the rest.
                left = (deadline - time.monotonic()) / (len(addresses) - index)
                if left <= 0:
                    break
                attempt_ends = time.monotonic() + left
                try:
                    sock = socket.create_connection((address, self.port), left)
                    try:
                        # TCP and the TLS handshake share this address's share of the time.
                        sock.settimeout(max(attempt_ends - time.monotonic(), 0.001))
                        sock = context.wrap_socket(sock, server_hostname=self.host) if secure else sock
                        sock.settimeout(timeout)  # reading the page gets the full limit again
                    except OSError:
                        sock.close()
                        raise
                except OSError as exc:
                    failure = exc
                    continue
                self.sock = sock
                return
            raise failure

    # Always an explicit port: given None, http.client reads one out of an IPv6 literal's last group.
    return Pinned(_host(parts), parts.port if parts.port is not None else Pinned.default_port, timeout=timeout)


def _request(url, timeout, addresses):
    parts = public_url(url)
    conn = _connection(parts, addresses, timeout)
    try:
        conn.request("GET", (parts.path or "/") + ("?" + parts.query if parts.query else ""),
                     headers={"User-Agent": discover.USER_AGENT, "Accept": "application/json, text/html;q=0.9"})
        response = conn.getresponse()
        body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise discover.FetchError(url, "La página es demasiado grande; pega la descripción")
        return response.status, dict(response.getheaders()), body
    finally:
        conn.close()


def _open(url, timeout, trail=None, hops=0):
    """GET following up to `hops` redirects; `trail` collects every URL visited, the last being the page read."""
    for hop in range(hops + 1):
        try:
            addresses = _check(url)
        except ValueError as exc:
            if hop == 0:
                raise
            raise discover.FetchError(url, "Una redirección salió a un enlace que no es público") from exc
        if trail is not None:
            trail.append(url)
        status, headers, body = _request(url, timeout, addresses)
        target = next((v for k, v in headers.items() if k.lower() == "location"), "")
        if status not in (301, 302, 303, 307, 308) or not target or hops == 0:
            return status, headers, body
        url = urllib.parse.urljoin(url, target.strip())
    raise discover.FetchError(url, f"Más de {hops} redirecciones; pega la descripción")


class CaptureClient(discover.PoliteClient):
    """One GET, no redirects, as every ATS and board query. Only `page` follows up to MAX_HOPS
    redirects, and only for the page a person shared; `final_url` is where that page ended."""

    def __init__(self):
        self.trail, self.hops = [], 0
        super().__init__(opener=lambda url, timeout: _open(url, timeout, self.trail, self.hops), retries=0)

    def page(self, url):
        self.trail.clear()
        self.hops = MAX_HOPS
        try:
            return self.get_text(url)
        finally:
            self.hops = 0

    @property
    def final_url(self):
        return self.trail[-1] if self.trail else ""


def client():
    return CaptureClient()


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


class NeedsMore(ValueError):
    """The link was read but not enough for a role; `found` is what was verified, for the form.

    `link` is the short fixed sentence the form draws under the link's own field, never the page, the address or the
    exception's text. `by_field` says each field of the form already carries its own reason, so the general `message`
    is not drawn again; `hinted` names the fields the page's title filled."""

    def __init__(self, message, found=None, link="", by_field=False, hinted=()):
        super().__init__(message)
        self.found, self.link, self.hinted = found or {}, link, tuple(hinted)
        self.by_field = by_field or bool(link)


_STATUS_WORDS = {404: "no existe", 410: "no existe", 401: "no deja leer", 403: "no deja leer",
                 429: "pide esperar un rato"}


def link_reason(exc):
    """The short, fixed reason a link could not be opened, for the field of the link: a code the page answered or one
    of a closed list of words. Nothing of the exception is copied: its text carries the address and the page."""
    status, reason = getattr(exc, "status", None), getattr(exc, "reason", "")
    if isinstance(exc, discover.FetchError) and status:
        word = _STATUS_WORDS.get(status) or ("falló de su lado" if status >= 500 else "")
        return f"la página respondió {status}" + (f" ({word})" if word else "")
    if "LinkedIn" in reason or "linkedin.com" in reason:
        return "Hunter nunca abre ese sitio (como linkedin.com)"
    if "timed out" in reason or "sin tiempo" in reason:
        return "se agotó el tiempo de espera"
    if "network error" in reason:
        return "no se pudo conectar con el sitio"
    if "demasiado grande" in reason or "size limit" in reason:
        return "la página es demasiado grande"
    if "Más de" in reason:
        return "el enlace redirige demasiadas veces"
    if "redirección" in reason or "públicas" in reason:
        return "el enlace lleva a una página que no es pública"
    if isinstance(exc, ValueError) and not isinstance(exc, discover.FetchError):
        return "el enlace no es una dirección https pública"
    return "no se pudo abrir la página"


def postings(html):
    """Every schema.org JobPosting the page's JSON-LD scripts hold, as published."""
    page = _Posting()
    page.feed(html)
    return page.jobs


def _json_ld(html):
    jobs = postings(html)
    if len(jobs) != 1:
        return None
    job = jobs[0]
    org = job.get("hiringOrganization") or {}
    places = job.get("jobLocation") or []
    places = places if isinstance(places, list) else [places]
    labels = []
    for place in places:
        address = place.get("address") or {} if isinstance(place, dict) else {}
        if isinstance(address, dict):
            labels.extend(str(address[k]) for k in ("addressLocality", "addressRegion", "addressCountry") if address.get(k))
    return {"title": str(job.get("title") or ""),
            "company": str(org.get("name") or "") if isinstance(org, dict) else "",
            "location": "; ".join(labels), "description": discover.html_to_text(job.get("description") or "")}


_TAG = re.compile(r"<(/?)([a-zA-Z][^\s/<>]*)[^<>]*>")


def _page_title(html):
    """The document's first <title>, tags dropped and entities not yet decoded. An <svg> holds <title> elements of
    its own: a picture's label, not the page's. Every step moves forward through the text: the stdlib's HTMLParser
    rescans the rest of a page from each unclosed tag before Python 3.12.11, which ran for hours on a hostile page."""
    low = html.lower()
    pos, svg, inside, last, parts = 0, 0, False, 0, []
    while (pos := html.find("<", pos)) != -1:
        if html.startswith("<!--", pos):
            end = html.find("-->", pos + 4)
            if end == -1:
                break
            if inside:
                parts.append(html[last:pos])
                last = end + 3
            pos = end + 3
            continue
        tag = _TAG.match(html, pos)
        if tag is None:
            pos += 1
            continue
        closing, name = tag.group(1), tag.group(2).lower()
        if inside:
            parts.append(html[last:pos])
            if name == "title" and closing:
                return "".join(parts)
            last = tag.end()
        elif name == "svg":
            svg = max(svg + (-1 if closing else 1), 0)
        elif name == "title" and not closing and not svg:
            inside, last = True, tag.end()
        elif name in ("script", "style") and not closing:
            end = low.find("</" + name, tag.end())
            if end == -1:
                break
            pos = end
            continue
        pos = tag.end()
    return ""


# "Puesto - Empresa", "Puesto | Empresa": a separator needs a space on each side, so "e-commerce" stays whole.
_SEPARATOR = re.compile(r"\s+[-\u2013\u2014|\u00b7\u2022]\s+")
_SITE_WORDS = re.compile(r"(?i)careers?|jobs?|empleos?|vacantes?|bolsa de trabajo|trabaja con nosotros|job details")
_SITE_SUFFIX = re.compile(r"(?i)\s+(?:careers|jobs|empleos|vacantes)$")


def _names_site(part, host):
    """True when the part is the site's own name: "Empresa Inventada" on empresainventada.com."""
    name = re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", part).encode("ascii", "ignore").decode().lower())
    return bool(name) and name in host.lower().split(".")


def title_fields(html, url=""):
    """-> {title, company} read from the page's <title> without a model, or {} when it does not hold exactly one
    of each. They only fill the form the person reviews, never a role saved on its own, since the order of the
    two parts is a convention: the part that names the site is the company, otherwise the first is the title.
    Three parts could be "puesto - lugar - empresa" or "puesto - empresa | bolsa", so nothing is filled.
    A scan, not a search for <title>…</title>: a page full of unclosed <title> tags would make that quadratic."""
    text = " ".join(unescape(_page_title(html or "")).split())
    parts = [_SITE_SUFFIX.sub("", p) for p in _SEPARATOR.split(text) if p and not _SITE_WORDS.fullmatch(p)]
    if len(parts) == 1:
        at = re.fullmatch(r"(.+?)\s+at\s+(.+)", parts[0])
        parts = list(at.groups()) if at and " at " in parts[0] else []
    if len(parts) != 2 or any(_SITE_WORDS.fullmatch(p) or len(p) > 200 for p in parts):
        return {}
    host = urllib.parse.urlsplit(url).hostname or ""
    title, company = reversed(parts) if [_names_site(p, host) for p in parts] == [True, False] else parts
    return {"title": title, "company": company} if title.lower() != company.lower() else {}


def _api_posting(http, source, board, job_id, url, company, targets):
    """(posting, company) from a known ATS or own-site route; posting is None when the id is absent."""
    if source in discover.ADAPTERS:
        company = next((t["company"] for t in targets if t["ats"] == source and t["board"] == board), company or board)
        url_for, parser = discover.ADAPTERS[source]
        endpoint = url_for(board)
        # Lever publishes regional boards on a separate API host.
        if source == "lever" and urllib.parse.urlsplit(url).hostname == "jobs.eu.lever.co":
            endpoint = endpoint.replace("api.lever.co", "api.eu.lever.co")
        roles = parser(http.get_json(endpoint), company, board)
        return next((r for r in roles if r.external_id == job_id), None), company
    company = company or board.title()
    target = {"company": company, "ats": source, "board": board, "meta": {}}
    return next((r for r in discover.fetch_own_site(http, target) if r.external_id == job_id), None), company


def _try(read, *args, lost=None):
    """A reader that fails (changed contract, bad data, network) gives nothing, so the page or the form takes over;
    `lost` collects the failure that said why, for the link's reason."""
    try:
        return read(*args)
    except (discover.FetchError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
        if lost is not None:
            lost.append(exc)
        return None


def _read_link(http, url, source, board, job_id, company, targets, extract):
    """What a link gives: (posting | None, fields, final url, route, why, from the title). `why` is "js", "short",
    "none", "model" or "cut" when a page without structured data was sent for extraction and gave no verified
    description. The last is `title_fields` of the page that was read, for the form only."""
    if source != "page":
        lost = []
        found = _try(lambda: _api_posting(http, source, board, job_id, url, company, targets)[0], lost=lost)
        if found is None and lost and isinstance(lost[0], discover.FetchError):
            raise lost[0]  # resolve turns it into the link's reason and opens the form as for any unreadable page
        return found, {}, url, source, "", {}
    posting = _try(career_sites.fetch_one, http, url, company)
    if posting:
        return posting, {}, url, "own-site", "", {}
    html = http.page(url) if hasattr(http, "page") else http.get_text(url)
    final = getattr(http, "final_url", "") or url
    if final != url:
        url = final
        source, board, job_id = route(url)
        if source in ("greenhouse", "lever", "ashby", "own-site"):
            posting = _try(lambda: _api_posting(http, source, board, job_id, url, company, targets)[0])
        else:
            posting, source = _try(career_sites.fetch_one, http, url, company), "own-site"
        if posting:
            return posting, {}, url, source, "", {}
    titled = title_fields(html, url)
    found = _json_ld(html)
    if found is not None and (found["description"].strip() or extract is None):
        return None, found, url, "page", "", titled
    if extract is None:
        return None, {}, url, "page", "none", titled  # the page answered: that is not a network failure
    # No structured data, or a JobPosting without its description: the model points at it on the page.
    read, why = extract(html)
    read = {**read, **{k: v for k, v in (found or {}).items() if v and k != "description"}}
    return None, read, url, "page", why, titled


def resolve(text, *, title="", company="", location="", description="", targets_path=None, http=None,
            extract=None, unanswered=None, notes=None, allow_no_description=False):
    """Return a role plus its intake route; network failures need a JD paste.

    `extract(html) -> (fields, why)` is the model fallback for a page without structured data
    (page_extract.read); `unanswered()` says why its model gave no answer (second_reader.Caller.unanswered);
    `notes` collects what was read, for the person."""
    url, title, company = fields(text, title, company)
    source, board, job_id = route(url)
    entries, _ = li.read_config(targets_path)
    company = li.match_company(company, entries) or company
    try:
        targets, _ = discover.load_targets(targets_path)
    except SystemExit:
        targets = []
    http = http or client()
    posting, why, read, titled, link = None, "", {}, {}, ""
    if url and source not in {"linkedin", "text"} and not description.strip():
        try:
            posting, read, url, source, why, titled = _read_link(http, url, source, board, job_id, company, targets,
                                                                extract)
        except (discover.FetchError, ValueError, TypeError, KeyError) as exc:
            read = {}  # the page itself could not be read: the form opens
            link = f"No pude abrir el enlace: {link_reason(exc)}. Pega su descripción abajo."
        if posting and not (posting.title.strip() and posting.company.strip() and posting.description.strip()):
            raise NeedsMore("Leí la vacante pero le falta el puesto, la empresa o la descripción: completa lo que falte.",
                            {"title": posting.title or title, "company": posting.company or company,
                             "location": posting.location or location, "jd": posting.description or ""}, by_field=True)
        if posting:
            if notes is not None:
                notes.append(_notice(url, posting.title, posting.company, posting.description))
            return posting, source
        title = title or read.get("title", "")
        company = company or read.get("company", "")
        location = location or read.get("location", "")
        description = read.get("description", "")
        if description and notes is not None:
            notes.append(_notice(url, title, company, description))
    if not title or not company or why or (read and not description.strip()):
        # The page's title fills only what nothing better gave, and only here, on the way to the form.
        hinted = tuple(k for k, v in titled.items() if not {"title": title, "company": company}[k])
        title, company = title or titled.get("title", ""), company or titled.get("company", "")
        ask = "" if title and company else " y completa el puesto y la empresa"
        message = {"js": "Esa página parece cargarse solo con JavaScript, así que no pude leerla: "
                         "pega la descripción de la vacante.",
                   "short": "Esa página trae muy poco texto para ser una vacante: pega la descripción de la vacante.",
                   "none": "Leí la página pero no trae datos de la vacante que pueda leer sin el modelo: "
                           f"pega la descripción de la vacante{ask}.",
                   "cut": "Leí la página pero no pude confirmar la descripción tal cual aparece en ella: "
                          "pégala y completa lo que falte."}.get(why)
        if why == "model":
            message = ("No pude leer la página con el modelo. " + (unanswered() if unanswered else "El modelo no respondió.")
                       + f" Pega la descripción de la vacante{ask}.")
        if hinted:
            message = " ".join(filter(None, [message, {
                ("title", "company"): "Llené «Puesto» y «Empresa» con el título de la página: revísalos.",
                ("title",): "Llené «Puesto» con el título de la página: revísalo.",
                ("company",): "Llené «Empresa» con el título de la página: revísala."}[hinted]]))
        if why in ("js", "short", "none"):
            link = "No pude leer el enlace: la página no trae texto de vacante. Pega su descripción abajo."
        elif source == "linkedin" and url and not link:
            link = "No pude abrir el enlace: Hunter nunca abre linkedin.com. Completa lo que falta abajo."
        raise NeedsMore(message or link or "Completa el puesto y la empresa. Si no se pudo leer el enlace, pega también su descripción.",
                        {"title": title, "company": company, "location": location, "jd": description},
                        link=link, hinted=hinted)
    if description.strip() and len(description.strip()) < 80:
        raise ValueError("Pega la descripción completa (al menos 80 caracteres).")
    if source == "text" and not description.strip() and not allow_no_description:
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


def _notice(url, title, company, description):
    site = urllib.parse.urlsplit(url).hostname or ""
    return f"Leí la vacante en {site}: {title}, {company} y {len(description.split())} palabras."


def save(role, intake_route, today, *, targets_path=None, http=None, lock=None):
    """Ingest/dedup and mark provenance under `lock`, then resolve LinkedIn. Call it without the lock held:
    resolve_pending fetches company boards with the lock released and takes it only to read and write rows."""
    with lock or contextlib.nullcontext():
        key = _store(role, intake_route, today)
    if intake_route == "linkedin":
        li.resolve_pending(targets_path=targets_path, client=http or client(), today=today, lock=lock)
    return key


def _store(role, intake_route, today):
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
    return key
