"""Add a job source by pasting its careers link; plain status per source.

`detect` recognizes the system from the link itself (no network) or, for a
company's own page, from one bounded GET of that page that looks for a link to
a known system. Only a vendor host pattern ever becomes a target host; see
career_sites.parse_url. `preview` counts what the daily search would bring
with the proposed filters under a small request budget. Nothing personal is
sent: the only requests are public GETs (and Workday's public search POST).
See docs/discovery.md ("Adding a source by link").
"""
from collections import Counter
from dataclasses import dataclass, field
import datetime
import html
import ipaddress
import json
import os
import re
import urllib.error
import urllib.parse

from tooling import discover, geography, career_sites, gmail_alerts, large_boards, source_reports, ui_text

MAX_REDIRECTS = 3
PREVIEW_REQUESTS = 30   # whole preview, every host; the daily run keeps its own caps
PREVIEW_RETRIES = 1
SAMPLE = 3

LABELS = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workday": "Workday",
          "eightfold": "Eightfold", "teamtailor": "Teamtailor", "bamboohr": "BambooHR",
          "google": "Empleos de Google", "amazon": "Empleos de Amazon",
          "microsoft": "Empleos de Microsoft", "getonboard": "Get on Board"}
def city_label(value):
    """How the app names a stored `cities` value: remote work by country, a city as typed."""
    rest = value[7:].strip() if value.lower().startswith("remote ") else None
    if rest is not None:
        code = next((c for c in geography.COUNTRIES if geography.has(geography.fold(rest), geography.country_words(c))), None)
        return "Remoto desde " + (geography.COUNTRY_NAMES_ES[code] if code else rest)
    return {"cdmx": "Ciudad de México"}.get(value.lower(), value)


def city_choices(home, entry=None):
    """(stored value, label) for the cities a filter offers: the person's own, remote from their
    country, and whatever the entry already stores so saving never drops it."""
    values = geography.home_geos(home) + [str(c) for c in ((entry or {}).get("cities") or [])]
    seen, out = set(), []
    for value in values:
        if geography.fold(value) not in seen:
            seen.add(geography.fold(value))
            out.append((value, city_label(value)))
    return tuple(out)


GREENHOUSE_HOSTS = {"boards.greenhouse.io", "job-boards.greenhouse.io"}
GOOGLE_HOSTS = {"www.google.com", "google.com"}
AMAZON_HOSTS = {"amazon.jobs", "www.amazon.jobs"}
MICROSOFT_HOSTS = {"careers.microsoft.com", "jobs.careers.microsoft.com", discover.MICROSOFT_HOST}
URL_IN_PAGE = re.compile(r"""(?:https?:)?//[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/[^\s"'<>\\)]*)?""")
MANDAR = "Puedes traer sus vacantes una por una con «Mandar vacante»."


class Unreadable(Exception):
    """A link Hunter cannot read; the message is plain Spanish for the screen."""


@dataclass
class Found:
    system: str                     # key of LABELS
    entry: dict                     # targets.yaml fields except company
    company: str                    # a guess the person can correct
    via_page: bool = False          # found inside the company's own page

    @property
    def label(self):
        return LABELS[self.system]


@dataclass
class Preview:
    posted: int = 0
    kept: int = 0
    complete: bool = True
    titles: list = field(default_factory=list)
    detail_limit: str = ""


def _guess(text):
    words = [w for w in re.split(r"[-_.\s]+", text or "") if w]
    return " ".join(w if w.isupper() else w.capitalize() for w in words)


def _normalize(url):
    url = str(url or "").strip()
    if not url:
        raise Unreadable("Pega el enlace de la página de empleo de la empresa.")
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
        url = "https://" + url.lstrip("/")
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port
    except ValueError:
        raise Unreadable("Ese texto no parece un enlace. Cópialo completo desde el navegador.")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Unreadable("Ese texto no parece un enlace. Cópialo completo desde el navegador.")
    if discover.is_never_fetch(url):
        raise Unreadable("Hunter no abre LinkedIn. Para sus vacantes usa tus alertas de LinkedIn "
                         "en Gmail o «Mandar vacante».")
    return url


def _token(value):
    return value if value and discover.BOARD_RX.fullmatch(value) and len(value) <= 100 else None


def direct(url):
    """A Found when the link itself names a supported system; else None. No network."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    seg = [urllib.parse.unquote(x) for x in parts.path.split("/") if x]
    query = urllib.parse.parse_qs(parts.query)
    ats = token = None
    if host in GREENHOUSE_HOSTS:
        ats, token = "greenhouse", (query.get("for") or [""])[0] if seg[:1] == ["embed"] else (seg or [""])[0]
    elif host == "boards-api.greenhouse.io" and seg[:2] == ["v1", "boards"] and len(seg) > 2:
        ats, token = "greenhouse", seg[2]
    elif host == "jobs.lever.co" and seg:
        ats, token = "lever", seg[0]
    elif host == "api.lever.co" and seg[:2] == ["v0", "postings"] and len(seg) > 2:
        ats, token = "lever", seg[2]
    elif host == "jobs.ashbyhq.com" and seg:
        ats, token = "ashby", seg[0]
    elif host == "api.ashbyhq.com" and seg[:2] == ["posting-api", "job-board"] and len(seg) > 2:
        ats, token = "ashby", seg[2]
    if ats:
        token = _token(token)
        return Found(ats, {"ats": ats, "token": token}, _guess(token)) if token else None
    if (host in GOOGLE_HOSTS and parts.path.startswith("/about/careers")) or host == "careers.google.com":
        return Found("google", {"ats": "own-site", "token": "google"}, "Google")
    if host in AMAZON_HOSTS:
        return Found("amazon", {"ats": "own-site", "token": "amazon"}, "Amazon")
    if host in MICROSOFT_HOSTS:
        return Found("microsoft", {"ats": "own-site", "token": "microsoft"}, "Microsoft")
    parsed = career_sites.parse_url(url)
    if parsed:
        system, site, board = parsed
        known = board in career_sites.TABLES[system]
        name = board if known else (site[1] if system == "workday" else
                                    (site if isinstance(site, str) else site[0]).split(".")[0])
        return Found(system, {"ats": "own-site", "token": board,
                              "url": career_sites.canonical_url(system, site)}, _guess(name))
    return None


def _refuse_host(url):
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    return (host == "localhost" or "." not in host
            or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")))


def _header(headers, name):
    return next((v for k, v in (headers or {}).items() if k.lower() == name), "")


def _page(client, url):
    """One public GET of the pasted page, following at most MAX_REDIRECTS by hand.

    Returns (final_url, text) or a Found when a redirect lands on a known system.
    """
    for _ in range(MAX_REDIRECTS + 1):
        if _refuse_host(url):
            raise Unreadable("Ese enlace apunta a una dirección privada; pega la página pública de empleo.")
        if discover.is_never_fetch(url):
            raise Unreadable("La página manda a LinkedIn, y Hunter no abre LinkedIn. " + MANDAR)
        try:
            status, headers, body = client.opener(url, client.timeout)
        except discover.FetchError:
            raise Unreadable("La página es demasiado grande para revisarla. " + MANDAR)
        except (urllib.error.URLError, OSError, ValueError):
            raise Unreadable("No pude abrir esa página. Revisa el enlace o tu conexión.")
        if status in (301, 302, 303, 307, 308):
            location = _header(headers, "location")
            if not location:
                break
            url = urllib.parse.urljoin(url, location)
            if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
                break
            found = direct(url)
            if found:
                return found
            continue
        if not 200 <= status < 300:
            raise Unreadable(f"La página respondió con un error ({status}). Revisa el enlace.")
        return url, body.decode("utf-8", "replace")
    raise Unreadable("La página redirige demasiadas veces. Pega el enlace al que llegas en el navegador.")


def scan(text):
    """Known-system links inside a page, most frequent first."""
    text = html.unescape(text.replace("\\/", "/"))
    found = Counter()
    first = {}
    for match in URL_IN_PAGE.finditer(text):
        link = match.group(0)
        link = ("https:" + link) if link.startswith("//") else link
        try:
            hit = direct(link)
        except ValueError:
            continue
        if hit:
            key = json.dumps(hit.entry, sort_keys=True)
            found[key] += 1
            first.setdefault(key, hit)
    return [first[key] for key, _ in found.most_common()]


def detect(url, client):
    """Found for a careers link, or raise Unreadable with a plain explanation."""
    url = _normalize(url)
    found = direct(url)
    if found:
        return found
    page = _page(client, url)
    if isinstance(page, Found):
        return page
    hits = scan(page[1])
    if hits:
        hits[0].via_page = True
        return hits[0]
    raise Unreadable("Hunter no reconoce el sistema de esta página. Lee Greenhouse, Lever, Ashby, "
                     "Workday, Teamtailor, Eightfold, BambooHR y las páginas de Google, Amazon y "
                     "Microsoft. " + MANDAR)


def _bounded(client):
    """Cap the preview: every request counts, retries stay short."""
    opener, used = client.opener, [0]

    def counted(url, timeout, **kw):
        used[0] += 1
        if used[0] > PREVIEW_REQUESTS:
            raise discover.FetchError(url, "preview budget reached")
        return opener(url, timeout, **kw)
    client.opener = counted
    client.retries = min(client.retries, PREVIEW_RETRIES)
    return client


def preview(entry, company, client, defaults=None, home=None):
    """What the daily search would bring for this entry and its filters."""
    try:
        target = discover.make_target({**entry, "company": company}, defaults, home)
    except ValueError:
        raise Unreadable("Revisa el nombre de la empresa y las ciudades elegidas.")
    if "reason" in target:
        raise Unreadable("Hunter todavía no sabe leer esta página. " + MANDAR)
    client = _bounded(client)
    try:
        if target["ats"] == "greenhouse":
            # The list alone counts; descriptions come with the daily search.
            roles = discover.greenhouse_summaries(client.get_json, company, target["board"])
        else:
            roles = discover.fetch_target(client, target)
    except discover.FetchError as exc:
        if exc.reason == "preview budget reached" or "cap reached" in exc.reason:
            return Preview(complete=False)
        raise Unreadable(plain_failure(exc.reason) + " " + MANDAR)
    except (ValueError, TypeError, KeyError, AttributeError):
        raise Unreadable(plain_failure("source changed") + " " + MANDAR)
    kept = [r for r in roles if r.title and r.external_id and discover.keep_role(r, target)]
    detail_limit = ""
    if target["ats"] == "greenhouse" and len(kept) > discover.GREENHOUSE_DETAIL_CAP:
        detail_limit = "exceeded" if large_boards.greenhouse_filtered(target) else "conditional"
    return Preview(len(roles), len(kept), True, [r.title for r in kept[:SAMPLE]], detail_limit=detail_limit)


def deferred(failure):
    if "outcome" in failure:
        return failure["outcome"] == "deferred"
    # Older reports have only the transport's English reason, never the translated sentence.
    return bool(re.match(r"(?:try later: )?HTTP 429\b", failure.get("error") or "", re.I))


def wait_text(retry_at):
    try:
        earliest = datetime.datetime.fromtimestamp(retry_at)
    except (OSError, OverflowError, TypeError, ValueError):
        return "La página pidió esperar; Hunter volverá a intentarlo en una próxima búsqueda."
    return ("La página pidió esperar; Hunter podrá consultarla en una búsqueda a partir del "
            f"{ui_text.date(earliest.date().isoformat())} a las {earliest:%H:%M:%S}.")


def plain_failure(reason, waiting=None, retry_at=None):
    """A failed read in words the person uses. The raw reason stays in the report."""
    text = (reason or "").lower()
    if waiting is None:
        waiting = deferred({"error": reason})
    if waiting:
        return wait_text(retry_at)
    if "pass the filters" in text:
        return (f"Hay demasiadas vacantes para leer sus fichas (máximo {discover.GREENHOUSE_DETAIL_CAP}). "
                "Acota los puestos o las ciudades en los filtros de la empresa.")
    if "ashby size limit" in text:
        return "La lista de Ashby supera el límite de descarga y no ofrece páginas más pequeñas."
    if "board read time budget" in text or "lever page budget" in text:
        return "La bolsa no se pudo leer completa dentro del límite de búsqueda."
    if "cap reached" in text:
        return "Tiene demasiadas vacantes para leerlas todas; agrega palabras de puesto para acotarla."
    if "unsupported geos" in text:
        return "Una de sus ciudades no se reconoce; revisa sus filtros."
    if "no geography" in text:
        return "Falta tu país y tus ciudades; ponlos en Lo que busco → Dónde buscas, o elige ciudades en sus filtros."
    if "no verified own-site reader" in text:
        return "Hunter todavía no sabe leer esta página."
    status = re.search(r"\bhttp (\d{3})\b", text)
    if status:
        code = int(status.group(1))
        if code in (404, 410):
            return "Esa dirección ya no existe; quizá la empresa cambió de página. Vuelve a pegar su enlace."
        if code in (401, 403):
            return "La página no deja ver sus vacantes sin entrar con una cuenta."
        if 300 <= code < 400:
            return "La página ahora manda a otra dirección; vuelve a pegar su enlace."
        if code >= 500:
            return "La página falló de su lado; Hunter lo intenta de nuevo en la próxima búsqueda."
    if "network error" in text:
        return "No hubo conexión con la página."
    if "size limit" in text:
        return "La página es demasiado grande para leerla."
    if "source changed" in text or "invalid json" in text or "invalid utf-8" in text:
        return "La página cambió su formato y Hunter ya no la entiende."
    return "No se pudo leer."


def system_of(entry):
    """LABELS key for a targets.yaml entry, or None for a page Hunter cannot read."""
    ats = str(entry.get("ats") or "").lower()
    if ats in discover.ADAPTERS or ats == "getonboard":
        return ats
    if ats != "own-site":
        return None
    board = discover.own_site_board(entry)
    if board in discover.OWN_SITES:
        return board
    if board in career_sites.EXISTING_ATS:
        return career_sites.EXISTING_ATS[board][0]
    found = career_sites.site_for({"board": board, "url": entry.get("url")}) if board else None
    return found[0] if found else None


def manual_reason(entry):
    """Why an own-site entry is not read automatically, in plain words ("" when it is)."""
    if str(entry.get("ats") or "").lower() != "own-site" or system_of(entry):
        return ""
    system = career_sites.SYSTEMS.get(discover._fold(str(entry.get("company") or "").strip()))
    return (f"Su página ({system}) no se puede leer automáticamente." if system
            else "Su página no se puede leer automáticamente.")


PUBLIC = {"greenhouse": "https://job-boards.greenhouse.io/{}", "lever": "https://jobs.lever.co/{}",
          "ashby": "https://jobs.ashbyhq.com/{}",
          "google": "https://www.google.com/about/careers/applications/jobs/results",
          "amazon": "https://www.amazon.jobs/", "microsoft": "https://jobs.careers.microsoft.com/",
          "getonboard": "https://www.getonbrd.com/"}


def public_link(entry):
    """The source's public page, rebuilt from fixed patterns (never a stored free URL)."""
    system = system_of(entry)
    if system in ("greenhouse", "lever", "ashby"):
        token = entry.get("token") or entry.get("board")
        if str(entry.get("ats")).lower() == "own-site":
            token = career_sites.EXISTING_ATS[discover.own_site_board(entry)][1]
        return PUBLIC[system].format(token) if _token(str(token or "")) else ""
    if system in PUBLIC:
        return PUBLIC[system]
    found = career_sites.site_for({"board": discover.own_site_board(entry), "url": entry.get("url")}) if system else None
    return career_sites.canonical_url(*found) if found else ""


@dataclass
class Status:
    kind: str           # ok | wait | err | manual | new
    text: str
    last_read: str = ""
    kept: int = 0
    new: int = 0


def _reports(reports_dir):
    for path in source_reports.paths(reports_dir)[-source_reports.STATUS_DAYS:]:
        data = source_reports.read(path)
        if data is not None:
            yield os.path.basename(path)[:10], data


def latest_report(reports_dir):
    """(day, report) of the newest daily discovery report, or None. Whichever search read the boards last wrote it:
    the app's own or the 06:30 one, which runs in its own process and leaves nothing else the app can read. An
    unreadable newest report gives None, never the one before it, which would speak of an older search."""
    paths = source_reports.paths(reports_dir)
    data = source_reports.read(paths[-1]) if paths else None
    return (os.path.basename(paths[-1])[:10], data) if data is not None else None


def board_summary(report):
    failed = report.get("failed") or []
    waits = sum(deferred(f) for f in failed)
    new = report.get("new")
    return ("Bolsas", f"{ui_text.n(len(new) if isinstance(new, list) else 0, 'nueva', 'nuevas')}, {len(failed) - waits} con error"
            + (f", {waits} en espera" if waits else ""), not failed)


RECOVERED = "Leída al reintentar al final de la búsqueda."
RECONNECT = "Reconecta Gmail en Fuentes"  # how a search's Gmail line ends while Google asks to connect again


def last_search(status, reports_dir, gmail_state):
    """The newest search that is over, shaped as `app.Search.status` ({running, finished, finished_on, lines}), or None
    while `status` runs or when none finished; the sidebar, Decidir's search box and the home's notice all speak of it.

    `status` is the app's own search, which keeps every source's line in memory. The 06:30 search runs in its own
    process (scheduled_daily.py) and leaves only its boards' report, which is also all that stays of the app's search
    after a restart. From the report come the lines the app's search writes for the boards (each failed board, then
    the boards' count), led by Gmail's while its state at `gmail_state` says it needs reconnecting; the app's own search
    drops its Gmail line asking to reconnect once that state no longer does. The report wins
    when it was written after the app's search ended (`finished_at`; that search's own report is written before its
    end), and then the result carries `report: True`."""
    if status["running"]:
        return None
    gmail = gmail_alerts.shown_state(gmail_state).get("needs_reconnect")
    day, report = latest_report(reports_dir) or ("", {})
    if not (report.get("time") and f"{day}T{report['time']}" > status.get("finished_at", "")):
        if not status["finished"]:
            return None
        if gmail:
            return status
        # Gmail no longer waits to be connected again: that request of the search is done, as a report's would be.
        return {**status, "lines": [(label, text, ok) for label, text, ok in status["lines"]
                                    if not (label == "Gmail" and text.endswith(RECONNECT))]}
    failed = [f for f in report.get("failed") or [] if isinstance(f, dict) and f.get("company")]
    waiting = [f"Bolsa · {f['company']}" for f in failed if deferred(f)]
    lines = ([("Gmail", RECONNECT, False)] if gmail else []) + [
        (f"Bolsa · {f['company']}", plain_failure(f.get("error"), deferred(f), f.get("retry_at")), False) for f in failed]
    lines.append(board_summary({**report, "failed": failed}))
    lines.extend((f"Bolsa · {r['company']}", RECOVERED, True) for r in report.get("retried") or [] if r.get("recovered"))
    return {"running": False, "finished": str(report["time"])[:5], "finished_on": day, "lines": lines,
            "waiting": waiting, "report": True}


def statuses(entries, reports_dir, date_text):
    """{company: Status} from the configuration and the recent daily reports."""
    identities = {e.get("company"): (e.get("ats"), discover.own_site_board(e) if e.get("ats") == "own-site" else
                                     "getonboard" if e.get("ats") == "getonboard" else e.get("token") or e.get("board"))
                  for e in entries}

    def matches(row):
        identity = identities.get(row.get("company")) if isinstance(row, dict) else None
        return identity and all(not row.get(k) or row[k] == v for k, v in zip(("ats", "board"), identity))

    read, failed, new = {}, {}, Counter()
    for day, data in _reports(reports_dir):
        recovered = {r["company"] for r in data.get("retried") or [] if matches(r) and r.get("recovered")}
        for t in data.get("targets") or []:
            if matches(t) and source_reports.valid_read(t):
                read[t["company"]] = (day, t["kept"], t["company"] in recovered)
        for f in data.get("failed") or []:
            if matches(f):
                failed[f["company"]] = (day, f)
        for r in data.get("new") or []:
            if isinstance(r, dict) and r.get("company"):
                new[(r["company"], day)] += 1
                new[(r.get("source"), day)] += 1  # Get on Board lists its employers' names, not its own
    out = {}
    for e in entries:
        company = str(e.get("company") or "")
        reason = manual_reason(e)
        good, bad = read.get(company), failed.get(company)
        if reason:
            out[company] = Status("manual", reason + " " + MANDAR)
        elif bad and (not good or bad[0] >= good[0]):
            f = bad[1]
            waiting = deferred(f)
            message = plain_failure(f.get("error"), waiting, f.get("retry_at"))
            text = f"{'En espera' if waiting else 'No se pudo leer'} el {date_text(bad[0])}: {message}"
            last_read = max(f.get("last_read") or "", good[0] if good else "")
            if last_read:
                text += f" Última lectura buena: {date_text(last_read)}."
            out[company] = Status("wait" if waiting else "err", text, last_read)
        elif good:
            n_new = new[("getonboard" if e.get("ats") == "getonboard" else company, good[0])]
            text = (f"Leída el {date_text(good[0])} · {good[1]} vacante{'s' if good[1] != 1 else ''} "
                    f"con tus filtros" + (f", {n_new} nueva{'s' if n_new != 1 else ''}" if n_new else ""))
            if good[2]:
                text += ". " + RECOVERED
            out[company] = Status("ok", text, good[0], good[1], n_new)
        else:
            out[company] = Status("new", "Todavía no se ha leído; entra en la próxima búsqueda.")
    return out
