"""What the person adds to an interview's preparation: tips they paste and one page of the company's own site.

Review sites (Glassdoor and the like) forbid automated reading in their terms, so Hunter never reads one: the
person reads them and pastes what helps. Hunter itself reads only one public https page of the company's own
site, when that site's robots.txt allows it, through the public-page client the app passes in (no redirects,
linkedin.com refused by discover.is_never_fetch). Both stay in the role's private Prep/ folder (0600) and leave
the Mac only inside prep_llm's reviewed send, where each question names which of them its quote comes from.
"""
import json
import re
import urllib.parse
import urllib.robotparser

try:
    import applications as a
    import discover
    import documents
    import geography
    import page_extract
    import state_file
except ImportError:
    from tooling import applications as a, discover, documents, geography, page_extract, state_file

MAX_TIPS = 20_000  # characters; prep_llm refuses a send over MAX_TEXT rather than cutting it
MAX_PAGE = 20_000
MIN_PAGE = 200
# Sites whose terms forbid automated reading or that block programs: never read, whatever the company.
REVIEW_SITES = {"glassdoor", "indeed", "teamblind", "comparably", "kununu", "ambitionbox", "leetcode",
                "computrabajo", "greatplacetowork", "builtin", "reddit", "geeksforgeeks", "interviewquery",
                "occ", "themuse", "wellfound", "levels"}
# A second-level label that names no one (empresa.com.mx): the company's name is the label before it.
GENERIC = {"com", "co", "org", "net", "gob", "gov", "edu", "ac"}
TIPS, PAGE = ".consejos.json", ".empresa.json"


def _path(row, name):
    root = documents.role_root(row)
    return a._inside(root / "Prep" / name, root)


def _write(path, data):
    state_file.read_for_write(path, {})  # a damaged earlier copy is moved aside, never overwritten
    state_file.write(path, json.dumps(data, ensure_ascii=False, indent=2))


def _remove(path):
    state_file.read_for_write(path, {})
    path.unlink(missing_ok=True)


def tips(row):
    """The pasted text, "" when there is none; an existing file that cannot be read raises OSError."""
    text = state_file.read(_path(row, TIPS), {}).get("text")
    return text if isinstance(text, str) else ""


def save_tips(row, text, today):
    text = (text or "").replace("\r\n", "\n").strip()
    if len(text) > MAX_TIPS:
        raise ValueError(f"Es demasiado texto: pega solo lo que más te sirva, hasta {MAX_TIPS // 1000} mil caracteres.")
    if not text:
        _remove(_path(row, TIPS))
        return
    _write(_path(row, TIPS), {"text": text, "saved": today})


def page(row):
    """{"url", "text", "read"} of the company page read for this role, or {}; unreadable raises OSError."""
    data = state_file.read(_path(row, PAGE), {})
    return data if isinstance(data.get("url"), str) and isinstance(data.get("text"), str) else {}


def forget_page(row):
    _remove(_path(row, PAGE))


def _name_label(host):
    labels = host.split(".")
    if len(labels) >= 3 and labels[-2] in GENERIC:
        return labels[-3]
    return labels[-2] if len(labels) >= 2 else ""


def company_url(url, company):
    """`url` checked as a page of `company`'s own site -> the address to read; ValueError says why not.

    The site's name (the label before its ending: exampleco in careers.exampleco.com.mx) must start with the
    company's name folded to letters and digits, or the other way round, as mail_replies matches a sender."""
    try:
        parts = urllib.parse.urlsplit((url or "").strip())
        host = (parts.hostname or "").lower().rstrip(".")
        if parts.scheme != "https" or not host or parts.username or parts.password or parts.port not in (None, 443):
            raise ValueError
    except ValueError:
        raise ValueError("Usa la dirección https de una página pública de la empresa.") from None
    if discover.is_never_fetch(url):
        raise ValueError("Hunter nunca abre LinkedIn.")
    if REVIEW_SITES & set(host.split(".")):
        raise ValueError("Ese sitio no permite que un programa lo lea. Ábrelo tú y pega aquí lo que te sirva.")
    name = _name_label(host)
    token = re.sub(r"[^a-z0-9]", "", geography.fold(company or ""))
    if len(token) < 4 or len(name) < 4 or not (name.startswith(token) or token.startswith(name)):
        raise ValueError(f"Hunter solo lee páginas del sitio de {company}; esa dirección es de otro sitio.")
    return urllib.parse.urlunsplit(("https", host, parts.path or "/", parts.query, ""))


def _robots_allow(http, url):
    """Whether the site's robots.txt lets Hunter read `url`. No robots.txt (a 4xx other than 401/403) sets no
    rule, as the robots convention says; one that cannot be read refuses, since nothing then says yes."""
    robots = urllib.robotparser.RobotFileParser()
    try:
        robots.parse(http.get_text(f"https://{urllib.parse.urlsplit(url).netloc}/robots.txt").splitlines())
    except discover.FetchError as exc:
        if exc.status is not None and 400 <= exc.status < 500 and exc.status not in (401, 403):
            return True
        raise ValueError("No pude leer las reglas para programas (robots.txt) de ese sitio; sin ellas no leo la página.") from None
    return robots.can_fetch(discover.USER_AGENT, url)


def read_page(row, url, today, http, *, lock):
    """Read one company page outside `lock`, then keep its visible text under it. -> the stored entry."""
    url = company_url(url, row.get("company") or "")
    if not _robots_allow(http, url):
        raise ValueError("Las reglas para programas (robots.txt) de ese sitio no permiten leer esa página.")
    try:
        text = page_extract.page_text(http.get_text(url))
    except discover.FetchError as exc:
        moved = exc.status in (301, 302, 303, 307, 308)
        raise ValueError("Esa dirección lleva a otra página: ábrela en tu navegador y pega aquí la dirección final."
                         if moved else f"No pude leer la página ({exc.reason}).") from None
    if len(text) < MIN_PAGE:
        raise ValueError("La página casi no tiene texto que leer; prueba con la de valores o la de cómo contratan.")
    if len(text) > MAX_PAGE:
        raise ValueError("La página tiene demasiado texto para enviarlo entero; prueba con una más corta.")
    entry = {"url": url, "text": text, "read": today}
    with lock:
        _write(_path(row, PAGE), entry)
    return entry
