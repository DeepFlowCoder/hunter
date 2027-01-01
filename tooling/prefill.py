"""Form prefill: decides each field's value; nothing here submits.

The Chrome extension in extension/ sends only field descriptors (label, name,
kind, options) from a Greenhouse, Lever, Ashby, Workable, Workday, Teamtailor,
BambooHR or Eightfold form, or (only after the person presses Llenar on it) from
any other https page that is not LinkedIn; ANY_KEYS limits what such a page gets.
This module matches the page URL to a role that passed the gate (a preparing stage), then maps each
field to the person's own data (data/postular.yaml), their saved answers, the
approved and re-verified cover note, and ONE PDF. Demographics, salary,
consents, "did you use AI?" and new eligibility questions stay blank and are
marked. Writers (data, receipts, pending questions, pairing) hold the app lock.
"""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time
import urllib.parse
from typing import Any

import yaml

from tooling import applications as a, bank, capture, career_sites, claims, discover, documents, respuestas_datos

DATA_PATH = Path(os.environ.get("PREFILL_DATA") or Path(discover.ROOT) / "data" / "postular.yaml")
STATE_DIR = Path(os.environ.get("PREFILL_DIR") or Path(discover.ROOT) / "data" / "prellenado")
EXTENSION_DIR = Path(discover.ROOT) / "extension"
PREPARING = {"To Apply", "Ready to Apply", "Staged"}
SENT = {"Applied", "Submitted"}
HOSTS = {"greenhouse": {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io",
                        "job-boards.eu.greenhouse.io"},
         "lever": {"jobs.lever.co", "jobs.eu.lever.co"},
         "ashby": {"jobs.ashbyhq.com"},
         "workable": {"apply.workable.com"}}
# Workday, Teamtailor, BambooHR and Eightfold live on a company's own subdomain:
# career_sites.VENDOR_HOSTS (and its verified custom domains) owns those patterns.
APPLY_TAIL = {"apply", "login", *career_sites.APPLY_STEPS}
SYSTEMS = "Greenhouse, Lever, Ashby, Workable, Workday, Teamtailor, BambooHR o Eightfold"
ORIGIN_RX = re.compile(r"chrome-extension://[a-p]{32}")
MAX_PDF = 5_000_000
PASS_TTL = 1800     # seconds a window fill pass stays valid
MAX_FIELDS = 300
MAX_PENDING = 200
FIELDS = (("first_name", "Nombre(s) legal(es)", 100), ("last_name", "Apellido(s)", 100),
          ("preferred_name", "Nombre preferido", 100), ("email", "Email", 200), ("phone", "Teléfono", 50),
          ("city", "Ciudad", 150), ("linkedin", "URL de LinkedIn (solo se escribe como texto)", 300),
          ("portfolio", "Portafolio o sitio web", 300), ("github", "GitHub", 300),
          ("work_authorization", "Autorización de trabajo", 500), ("notice_period", "Preaviso", 200))
URL_FIELDS = {"linkedin", "portfolio", "github"}
REASONS = {
    "demografica": "Pregunta demográfica voluntaria: la decides tú.", "sueldo": "Sueldo esperado: es una jugada de negociación, la escribes tú.",
    "consentimiento": "Consentimiento (marketing, SMS, WhatsApp o términos): lo decides tú.",
    "ia": "«¿Usaste IA?»: la respondes tú, con honestidad.",
    "elegibilidad": "Pregunta de elegibilidad nueva: respóndela tú. Puedes guardarla en Mis datos.",
    "nota_pdf": "No hay una nota aprobada para subir como archivo: redáctala y apruébala en la app.",
    "desconocida": "No sé qué va aquí: te toca. Puedes guardar tu respuesta en Mis datos.",
    "opcion": "Tu respuesta guardada no está entre las opciones de este formulario: elige tú.", "conflicto": "Tus respuestas guardadas para esta pregunta no coinciden entre sí: elige tú; no cambié ninguna.",
    "recortada": "No pude leer la pregunta completa: te toca a ti, y no la guardo en Mis datos.", "sin_dato": "Falta este dato en Mis datos.", "archivo": "Solo subo tu CV en PDF; este archivo lo decides tú.",
    "sin_pdf": "No hay PDF de tu CV para esta vacante; no subí nada.", "otro_cv": "Ya subí tu CV en otro campo.",
    "control": "Este control no es un campo estándar: llénalo tú.",
}


def _clean(label):
    """Normalized label without required/optional markers, for exact matching."""
    text = bank.norm(label)
    text = re.sub(r"\b(required|optional|obligatorio|opcional|requerido)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _rx(*words):
    return re.compile(r"\b(?:" + "|".join(words) + r")\b")


DEMOGRAPHIC = _rx(r"gender\w*", r"genero", r"sex", r"sexo", r"race", r"raza", r"racial", r"ethnic\w*", r"etni\w*",
                  r"hispanic", r"latin[oax]", r"veteran\w*", r"disabilit\w*", r"discapacidad\w*", r"disabled",
                  r"sexual orientation", r"orientacion sexual", r"transgender", r"lgbt\w*", r"pronouns?",
                  r"pronombres?", r"religio\w*", r"marital", r"estado civil", r"date of birth",
                  r"fecha de nacimiento", r"birth date", r"age range", r"rango de edad", r"how old", r"self identif\w*",
                  r"eeo\w*", r"demographic\w*", r"demografic\w*")
SALARY = _rx(r"salar\w*", r"sueldo\w*", r"compensation", r"compensacion", r"remuneraci\w*", r"pay", r"wages?",
             r"rate", r"tarifa", r"pretension\w*", r"ote", r"expectativas? economicas?", r"currency", r"moneda",
             r"bonus", r"equity")
CONSENT = _rx(r"consent\w*", r"consentimiento", r"agree\w*", r"acepto", r"aceptar", r"autorizo", r"acknowledg\w*",
              r"privacy", r"privacidad", r"gdpr", r"marketing", r"newsletter", r"sms", r"text messages?",
              r"whatsapp", r"mensajes de texto", r"promotional", r"communications?", r"comunicaciones",
              r"terms", r"terminos", r"talent (?:community|pool|network)",
              r"future (?:\w+ )?(?:opportunities|openings|roles|positions)", r"contact me", r"keep me (?:informed|updated)",
              r"job alerts?", r"opt in", r"subscribe\w*", r"suscrib\w*")
AI_TERMS = _rx(r"ai", r"ia", r"artificial intelligence", r"inteligencia artificial", r"chatgpt", r"gpt", r"llms?",
               r"genai", r"generative", r"generativa", r"copilot", r"claude")
AI_USE = _rx(r"use", r"used", r"using", r"usaste", r"uso", r"usar", r"utiliz\w*", r"assist\w*", r"help\w*",
             r"ayud\w*", r"generat\w*", r"wrote", r"write", r"written", r"escrib\w*", r"redact\w*", r"tools?",
             r"herramientas?", r"disclos\w*", r"disclaimer")
ELIGIBILITY = _rx(r"authori[sz]\w*", r"autoriza\w*", r"eligib\w*", r"elegib\w*", r"legal\w*", r"sponsor\w*",
                  r"patrocin\w*", r"visas?", r"permit", r"permiso", r"citizen\w*", r"ciudadan\w*", r"nationality",
                  r"nacionalidad", r"residen\w*", r"relocat\w*", r"reubica\w*", r"18", r"background check",
                  r"antecedentes", r"drug", r"clearance", r"non ?compete", r"previously", r"worked", r"trabajado",
                  r"former employee", r"years of experience", r"anos de experiencia", r"commut\w*", r"on ?site",
                  r"in office", r"hybrid", r"presencial", r"hibrido")
MOTIVATION = _rx(r"why", r"por que", r"interest\w*", r"interes\w*", r"motiv\w*", r"excite\w*", r"passion\w*")
DEMOGRAPHIC_NAMES = re.compile(r"^(?:eeo\[|surveysresponses|job_application\[(?:gender|race|hispanic_ethnicity|"
                               r"veteran_status|disability_status)\]|gender$|race$|hispanic_ethnicity$|"
                               r"veteran_status$|disability_status$|pronouns)", re.I)
LABELS = {
    "first_name": {"first name", "legal first name", "given name", "first", "nombre", "nombres", "primer nombre"},
    "last_name": {"last name", "legal last name", "surname", "family name", "last", "apellido", "apellidos"},
    "preferred_name": {"preferred name", "preferred first name", "nombre preferido"},
    "full_name": {"name", "full name", "legal name", "full legal name", "your name", "nombre completo",
                  "nombre y apellido", "nombre y apellidos"},
    "email": {"email", "e mail", "email address", "e mail address", "your email", "correo", "correo electronico"},
    "phone": {"phone", "phone number", "mobile", "mobile phone", "mobile number", "cell phone", "telephone",
              "telefono", "numero de telefono", "celular", "movil", "telefono movil", "telefono celular"},
    "city": {"location", "current location", "city", "location city", "current city", "city of residence",
             "where are you located", "where are you based", "ciudad", "ubicacion", "ubicacion actual",
             "ciudad de residencia", "lugar de residencia"},
    "linkedin": {"linkedin", "linkedin profile", "linkedin url", "linkedin profile url", "perfil de linkedin",
                 "url de linkedin"},
    "portfolio": {"website", "portfolio", "personal website", "portfolio url", "website url", "portfolio website",
                  "personal site", "portafolio", "sitio web", "pagina web"},
    "github": {"github", "github profile", "github url"},
    "work_authorization": {"work authorization", "work authorization status", "visa status", "current visa status",
                           "immigration status", "autorizacion de trabajo", "estatus migratorio",
                           "situacion migratoria", "permiso de trabajo"},
    "notice_period": {"notice period", "what is your notice period", "current notice period", "notice",
                      "preaviso", "periodo de preaviso", "tiempo de preaviso"},
    "note": {"cover letter", "cover letter text", "carta de presentacion", "carta de motivacion", "motivation letter"},
    "resume": {"resume", "resume cv", "cv", "cv resume", "curriculum", "curriculum vitae", "hoja de vida",
               "attach resume", "upload resume", "resume file"},
}
NAMES = {
    "greenhouse": {"first_name": "first_name", "last_name": "last_name", "preferred_name": "preferred_name",
                   "email": "email", "phone": "phone", "resume": "resume", "cover_letter_text": "note",
                   "job_application[first_name]": "first_name", "job_application[last_name]": "last_name",
                   "job_application[email]": "email", "job_application[phone]": "phone",
                   "job_application[resume]": "resume", "job_application[cover_letter_text]": "note"},
    "lever": {"name": "full_name", "email": "email", "phone": "phone", "location": "city", "resume": "resume",
              "urls[linkedin]": "linkedin", "urls[github]": "github", "urls[portfolio]": "portfolio",
              "comments": "note"},
    "ashby": {"_systemfield_name": "full_name", "_systemfield_email": "email", "_systemfield_phone": "phone",
              "_systemfield_location": "city", "_systemfield_resume": "resume"},
    "workable": {"firstname": "first_name", "lastname": "last_name", "email": "email", "phone": "phone",
                 "address": "city", "resume": "resume", "cover_letter": "note"},
    "workday": {"legalnamesection_firstname": "first_name", "legalnamesection_lastname": "last_name",
                "email": "email", "phone-number": "phone", "addresssection_city": "city", "file-upload-input-ref": "resume"},
    "teamtailor": {"candidate[first_name]": "first_name", "candidate[last_name]": "last_name",
                   "candidate[email]": "email", "candidate[phone]": "phone", "candidate[resume]": "resume",
                   "candidate[linkedin]": "linkedin"},
    "bamboohr": {"firstname": "first_name", "lastname": "last_name", "email": "email", "phonenumber": "phone",
                 "city": "city", "resumefilename": "resume", "linkedinurl": "linkedin", "websiteurl": "portfolio"},
    "eightfold": {"first_name": "first_name", "last_name": "last_name", "email": "email", "phone": "phone",
                  "resume": "resume"},
}
RESUME_FILE = _rx(r"resumes?", r"cv", r"curriculum", r"hoja de vida")
TEXT_KINDS = {"text", "textarea", "combobox"}
CHOICE_KINDS = {"select", "radio", "buttons", "menu"}
KINDS = TEXT_KINDS | CHOICE_KINDS | {"checkbox", "file"}
COVER_FILE = _rx(r"cover letter", r"carta de presentacion", r"carta de motivacion", r"motivation letter")


# ---------- the person's own data ----------
def load_data(path=None):
    path = Path(path or DATA_PATH)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        data = {}
    except yaml.YAMLError:
        data = None
    if not isinstance(data, dict):
        raise ValueError("data/postular.yaml no es válido; corrígelo o bórralo y guárdalo desde la app.")
    out: dict[str, Any] = {key: str(data.get(key) or "").strip() for key, _, _ in FIELDS}
    out["answers"] = [x for x in data.get("answers") or [] if isinstance(x, dict) and x.get("question")]
    if "standing" in data and data["standing"] not in (None, {}):
        out["standing"] = data["standing"]  # tooling/respuestas_datos.py owns its shape; an empty list is damage, not absence
    return out


def _write_data(data, path=None):
    keep = {key: data.get(key, "") for key, _, _ in FIELDS}
    keep["answers"] = data.get("answers") or []
    if data.get("standing") not in (None, {}):
        respuestas_datos.clean(data["standing"])  # a damaged block is refused, never rewritten (the file's bytes stay)
        keep["standing"] = data["standing"]
    text = ("# Mis datos: privado (data/ está en .gitignore). La app lo reescribe al guardar.\n"
            + yaml.safe_dump(keep, allow_unicode=True, sort_keys=False))
    bank.private_write(Path(path or DATA_PATH), text)


def save_data(form, path=None):
    data = load_data(path)
    for key, label, limit in FIELDS:
        value = re.sub(r"\s+", " ", str(form.get(key) or "")).strip()
        if len(value) > limit:
            raise ValueError(f"{label}: máximo {limit} caracteres.")
        if value and key == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Escribe un email válido.")
        if value and key in URL_FIELDS:
            parts = urllib.parse.urlsplit(value)
            if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
                raise ValueError(f"{label}: usa un enlace que empiece con https://.")
        data[key] = value
    _write_data(data, path)
    return data


def answer_id(answer):
    origin = f"|{answer['origin']}" if answer.get("origin") else ""  # a rule and an ordinary answer to one question coexist
    who = f"exact|{respuestas_datos.own(answer['question'])}" if answer.get("exact") else _clean(answer["question"])  # a Workday menu's answer is its own question's
    return hashlib.sha256(f"{who}|{answer.get('scope', 'all')}{origin}".encode()).hexdigest()[:12]


def save_answer(question, answer, scope, kind, path=None, origin=None, exact=False):
    """`origin` «regla» marks an answer saved from Mis respuestas fijas: only the form window's post-pass reads it."""
    question, answer = str(question or "").strip()[:MAX_LABEL_READ if exact else 300], str(answer or "").strip()
    if not question or not answer or len(answer) > 2500:
        raise ValueError("Escribe una respuesta de hasta 2500 caracteres.")
    if scope == "all" and kind == "text" and MOTIVATION.search(_clean(question)):
        raise ValueError("Las respuestas de motivación son solo para esta vacante; nunca se reutilizan entre empresas.")
    data = load_data(path)
    record = {"question": question, "answer": answer, "scope": scope, "kind": kind, **({"origin": origin} if origin else {}), **({"exact": True} if exact else {})}
    data["answers"] = [x for x in data["answers"] if answer_id(x) != answer_id(record)] + [record]
    _write_data(data, path)
    return record


def delete_answer(aid, path=None):
    data = load_data(path)
    kept = [x for x in data["answers"] if answer_id(x) != aid]
    if len(kept) == len(data["answers"]):
        raise ValueError("No encuentro esa respuesta.")
    data["answers"] = kept
    _write_data(data, path)


# ---------- which role this form belongs to ----------
def _vendor(host):
    """(system, board) for a Workday/Teamtailor/BambooHR/Eightfold host career_sites already knows, else None."""
    for system, rx in career_sites.VENDOR_HOSTS.items():
        found = rx.fullmatch(host)
        if found:
            return system, found.group(1)
    for system in ("eightfold", "teamtailor"):
        for board, site in career_sites.TABLES[system].items():
            if host == (site if isinstance(site, str) else site[0]):
                return system, board
    return None


def _vendor_route(system, board, parts, host):
    segments = [x for x in parts.path.split("/") if x]
    lower = [x.lower() for x in segments]
    if system == "workday":
        parsed = career_sites.parse_url(f"https://{host}{parts.path}")
        if parsed and "job" in lower:
            rest = [x for x in lower[lower.index("job") + 1:]]
            while rest and rest[-1] in APPLY_TAIL:
                rest.pop()
            if rest:
                return system, parsed[2].lower(), rest[-1]
    elif system == "teamtailor":
        found = re.search(r"/jobs/(\d+)(?:-|/|$)", parts.path)
        if found:
            return system, host, found[1]
    elif system == "bamboohr":
        found = re.search(r"/careers/(\d+)(?:/|$)", parts.path)
        if found:
            return system, host, found[1]
    elif system == "eightfold":
        found = re.search(r"/careers/job/(\d+)(?:/|$)", parts.path)
        if found:
            return system, host, found[1]
    raise ValueError("No reconozco la vacante en esta dirección.")


def route(url):
    """(system, board, job id) for an exact supported ATS URL, or ValueError. Never LinkedIn."""
    refuse = f"Solo lleno formularios de {SYSTEMS} (nunca LinkedIn)."
    try:
        parts = urllib.parse.urlsplit(url or "")
        parts.port
    except ValueError:
        parts = None
    if parts is None or parts.scheme != "https" or not parts.hostname or parts.port or parts.username \
            or parts.password or discover.is_never_fetch(url):
        raise ValueError(refuse)
    host = parts.hostname.lower().rstrip(".")
    system = next((name for name, hosts in HOSTS.items() if host in hosts), None)
    if system is None:
        vendor = _vendor(host)
        if vendor is None:
            raise ValueError(refuse)
        return _vendor_route(vendor[0], vendor[1], parts, host)
    if system == "workable":
        found = re.fullmatch(r"/([A-Za-z0-9_-]+)/j/([A-Za-z0-9]+)(?:/(?:apply/?)?)?", parts.path)
        if not found:
            raise ValueError("No reconozco la vacante en esta dirección.")
        return system, found[1].lower(), found[2].lower()
    query = urllib.parse.parse_qs(parts.query)
    if system == "greenhouse" and parts.path.rstrip("/").endswith("/embed/job_app"):
        board, job = (query.get("for") or [""])[0], (query.get("token") or [""])[0]
        if re.fullmatch(r"[A-Za-z0-9_-]+", board) and job.isdigit():
            return system, board.lower(), job
        raise ValueError("No reconozco este formulario incrustado de Greenhouse.")
    found = capture.route(urllib.parse.urlunsplit(("https", host, parts.path, "", "")))
    if found[0] != system:
        raise ValueError("No reconozco la vacante en esta dirección.")
    return system, found[1].lower(), found[2].lower() if system != "greenhouse" else found[2]


def identities(row, source=None, deep=False):
    """Exact (system, board, id) identities; deep also reads the JD header's official URL."""
    found = set()
    if source and source.get("source") in HOSTS:
        found.add((source["source"], str(source.get("board") or "").lower(), str(source.get("external_id") or "").lower()))
    for url in (row.get("url") or "", a.official_url(row) if deep else ""):
        try:
            found.add(route(url))
        except ValueError:
            continue
    return found


def vacancy(row, url):
    """{"destinations": [...]} (the application address Hunter builds for the chosen role) when `url` is that role's own
    posting or application page, else None: a recognised page of another role, or another page of this role (a contact
    path), identifies nothing for the form window. The role's own file is read here, so a failed read only
    withholds the identity (and, for the window, its standing answers)."""
    try:
        found = route(url)
        known = identities(row, deep=True)
        page = apply_url(row)
    except (ValueError, OSError):
        return None
    if found not in known or not page or not _is_posting_page(page) or not _is_posting_page(url):
        return None
    own = [row.get("url") or "", _official(row), page]
    if not any(_same_page(url, mine) for mine in own if mine):
        return None
    # The built address drops an Eightfold link's company domain, so the saved links naming this posting are the only
    # place left to check it. A link that names another posting, or cannot be read, claims no domain and is not parsed
    # further: it must neither raise nor take the recorded plan away.
    for saved in own[:2]:
        try:
            if saved and route(saved) == found and not _eightfold_domain_ok(saved, found):
                return None
        except ValueError:
            continue
    return {"destinations": [page]}


def _eightfold_domain_ok(link, found):
    """False for an Eightfold link that does not name exactly the pair the table registers. `found` is the (system,
    host, id) that `route` already recognised for the link, so a trailing DNS dot reads as the same host everywhere:
    a registered host takes no domain or the one registered, once; any other Eightfold host is never granted."""
    if found[0] != "eightfold":
        return True
    registered = {site[0]: site[1] for site in career_sites.EIGHTFOLD.values()}
    if found[1] not in registered:
        return False
    domains = [v.lower() for k, v in urllib.parse.parse_qsl(urllib.parse.urlsplit(link).query, keep_blank_values=True)
               if k == "domain"]
    return domains in ([], [registered[found[1]]])


def _is_posting_page(address):
    """Whether `address` is exactly the posting or application page of a system whose whole path shape is known. A
    sub-page that keeps the job id (a contact page), a query that repeats a name (two job tokens), an embedded form whose
    query carries anything beyond its company and job (a preview operation) and any shape not recognised here name no single application page, so nothing is granted. Checked for the page the window shows and for
    the destination built from the saved link: matching either one against the other proves neither."""
    parts = urllib.parse.urlsplit(address)
    names = [name for name, _ in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)]
    if len(set(names)) != len(names):
        return False
    try:
        system = route(address)[0]
    except ValueError:
        return False
    segments = [x for x in parts.path.split("/") if x]
    path = parts.path
    if system != "greenhouse" or "/embed/" not in path:
        # An ordinary posting names its operation by path alone: any query beyond campaign tags is another operation, and
        # the app drops the query when it builds the destination, so the destination could never expose it.
        if any(not re.fullmatch(r"utm_\w+|gh_src|lever-source|lever-origin", name) for name in names):
            return False
    if system == "greenhouse":
        if re.fullmatch(r"/embed/job_app/?", path):
            return sorted(names) == ["for", "token"]
        return len(segments) == 3 and "embed" not in (x.lower() for x in segments)
    if system == "lever":
        return len(segments) == 2 or (len(segments) == 3 and segments[2] == "apply")
    if system == "ashby":
        return len(segments) == 2 or (len(segments) == 3 and segments[2] == "application")
    if system == "bamboohr":
        return re.fullmatch(r"/careers/\d+/?", path) is not None
    if system == "teamtailor":
        return re.fullmatch(r"/jobs/\d+(-[^/]*)?(/applications/new)?/?", path) is not None
    if system == "eightfold":
        # An unregistered tenant is told apart only by the company domain of its link, which the built destination drops:
        # host and job number alone would then name no company, so only the registered tenants are granted.
        registered = {site[0] for site in career_sites.EIGHTFOLD.values()}
        return route(address)[1] in registered and re.fullmatch(r"/careers/job/\d+(/apply)?/?", path) is not None
    if system == "workday":
        lower = [x.lower() for x in segments]
        at = lower.index("job") if "job" in lower else -1
        # Before "job" comes the site, alone or after a language such as en-US: two arbitrary segments are not that.
        known = at == 1 or (at == 2 and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", segments[0]) is not None)
        rest = segments[at + 1:] if known else []
        rest = career_sites.strip_apply(rest)
        return len(rest) == 2 and re.fullmatch(r".+_[A-Za-z]*-?\d+(-\d+)?", rest[1]) is not None
    return system == "workable"


def _same_page(one, other):
    """Whether two addresses are one page: same host and path (trailing slashes aside) and the same query pairs. Another
    operation reached from the posting's own address (an added query) is a different page."""
    try:
        a, b = urllib.parse.urlsplit(one), urllib.parse.urlsplit(other)
        qa, qb = urllib.parse.parse_qsl(a.query, keep_blank_values=True), urllib.parse.parse_qsl(b.query, keep_blank_values=True)
    except ValueError:
        return False
    return ((a.hostname or "").lower() == (b.hostname or "").lower() and a.path.rstrip("/") == b.path.rstrip("/")
            and sorted(qa) == sorted(qb))


def apply_url(row):
    """The https page where the form of a role shows, else None.

    A known system gets its own form page (Lever /apply, Ashby /application, Workable /apply, Teamtailor
    /applications/new, Eightfold /apply; Greenhouse, Workday and BambooHR show the form from the posting itself).
    Any other role gets its own address once `any_page` accepts it, query kept (an employer page may name the posting
    by `?gh_jid=`) and fragment dropped. Known systems drop the query, except Greenhouse's embedded form.
    """
    addresses = []
    for url in (row.get("url") or "", _official(row)):
        if url and url not in addresses:
            addresses.append(url)
    for url in addresses:
        try:
            system = route(url)[0]
        except ValueError:
            continue
        parts = urllib.parse.urlsplit(url)
        segments = [x for x in parts.path.split("/") if x]
        path = parts.path
        if system == "lever":
            path = "/" + "/".join(segments[:2] + ["apply"])
        elif system == "ashby":
            path = "/" + "/".join(segments[:2] + ["application"])
        elif system == "workable":
            path = "/" + "/".join(segments[:3] + ["apply"]) + "/"
        elif system == "teamtailor":
            path = "/" + "/".join(segments[:2] + ["applications", "new"])
        elif system == "eightfold":
            path = "/" + "/".join(segments[:3] + ["apply"])
        query = parts.query if "/embed/" in parts.path else ""
        return urllib.parse.urlunsplit(("https", parts.hostname, path, query, ""))
    for url in addresses:
        try:
            any_page(url)
        except ValueError:
            continue
        parts = urllib.parse.urlsplit(url)
        return urllib.parse.urlunsplit(("https", parts.hostname, parts.path or "/", parts.query, ""))
    return None


def _official(row):
    try:
        return a.official_url(row) or ""
    except (OSError, ValueError):
        return ""


class Passes:
    """Permission for the form window to fill a role once per page load, valid PASS_TTL seconds.

    `grant` is the person pressing «Llenar en Hunter»; `take` spends it for one page load (a reload needs a new
    grant); `again` lets only that same load fill later steps (Workday). In memory: a restart ends every pass.
    """

    def __init__(self, clock=time.time):
        self.clock, self.lock, self.pending, self.active = clock, threading.Lock(), {}, {}

    def grant(self, key):
        with self.lock:
            self.pending[key] = self.clock() + PASS_TTL
            self.active.pop(key, None)

    def revoke(self, key):
        with self.lock:
            self.pending.pop(key, None)
            self.active.pop(key, None)

    def expires(self, key):
        """Seconds-since-epoch the unspent pass ends, else None; does not spend it."""
        with self.lock:
            end = self.pending.get(key)
            if end is not None and self.clock() >= end:
                del self.pending[key]
                end = None
            return end

    def take(self, key, load, unlisted=False):
        """True once per grant: the pass is gone whether or not it had expired. `unlisted` says a page outside the
        known systems spent it, which leaves `second` for the role's own known-system form in the same load."""
        with self.lock:
            end = self.pending.pop(key, None)
            if end is None or self.clock() >= end:
                return False
            self.active[key] = (str(load), end, unlisted)
            return True

    def second(self, key, load):
        """One more fill, for the role's known-system form, in a load whose pass an unlisted page took first (an
        employer page with its own search box above an embedded Greenhouse form)."""
        with self.lock:
            held = self.active.get(key)
            if not (held and held[0] == str(load) and held[2] and self.clock() < held[1]):
                return False
            self.active[key] = (held[0], held[1], False)
            return True

    def again(self, key, load):
        with self.lock:
            held = self.active.get(key)
            return bool(held and held[0] == str(load) and self.clock() < held[1])


def match(url, rows, sources):
    """The one preparing (or already sent) role this form URL belongs to, else LookupError (fills nothing)."""
    wanted = route(url)
    found = [r for r in rows if wanted in identities(r, sources.get(r["key"]), deep=r.get("status") in PREPARING | SENT)]
    if not found:
        raise LookupError("Esta vacante no está en tu lista para postular. Pulsa Postular en la app primero.")
    preparing = [r for r in found if r.get("status") in PREPARING]
    if len(preparing) > 1:
        raise LookupError("Dos vacantes de tu lista coinciden con esta dirección; ábrela desde la app.")
    if preparing:
        return preparing[0]
    sent = [r for r in found if r.get("status") in SENT]
    if len(sent) == 1:
        return sent[0]
    raise LookupError("Esta vacante no está en tu lista para postular (en pausa, cerrada o repetida).")


# ---------- any other page, only when the person presses Llenar on it ----------
ANY_SYSTEM = "pagina"
# What a page outside the known systems may receive: identity, links, the CV, the approved note and a saved
# answer to the same question. Work authorization and notice stay with the person there.
ANY_KEYS = {"first_name", "last_name", "preferred_name", "full_name", "email", "phone", "city",
            "linkedin", "portfolio", "github", "note", "resume"}
REASONS["pagina"] = "Esta página no es de un sistema conocido: este dato lo escribes tú."


def any_page(url):
    """The page URL without query or fragment when it is an ordinary https page, else ValueError. Never LinkedIn."""
    refuse = "Solo lleno páginas https (nunca LinkedIn)."
    try:
        parts = urllib.parse.urlsplit(url or "")
        parts.port
    except ValueError:
        raise ValueError(refuse) from None
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https" or "." not in host or parts.port or parts.username or parts.password \
            or discover.is_never_fetch(url) or re.fullmatch(r"[\d.]+|.*:.*", host):
        raise ValueError(refuse)
    return urllib.parse.urlunsplit(("https", host, parts.path.rstrip("/") or "/", "", ""))


# Second-level labels people register beneath under a two-letter country code (acme.com.mx, acme.co.uk).
_SECOND_LEVEL = {"ac", "co", "com", "edu", "gob", "go", "gov", "int", "ltd", "me", "mil", "ne", "net", "nic", "nom",
                 "or", "org", "plc", "sch"}
# Platforms where anyone gets a subdomain for free: each subdomain is its own site, never its neighbour's.
_SHARED = {"appspot.com", "azurewebsites.net", "blogspot.com", "carrd.co", "cloudfront.net", "firebaseapp.com",
           "fly.dev", "framer.app", "framer.website", "github.io", "gitlab.io", "glitch.me", "godaddysites.com",
           "herokuapp.com", "hs-sites.com", "myshopify.com", "netlify.app", "ngrok-free.app", "ngrok.io", "notion.site",
           "onrender.com", "pages.dev", "replit.app", "s3.amazonaws.com", "squarespace.com", "surge.sh",
           "trycloudflare.com", "typeform.com", "vercel.app", "web.app", "webflow.io", "weebly.com", "wixsite.com",
           "wordpress.com", "workers.dev"}


def site(host):
    """The part of a host its owner registers: careers.acme.com.mx -> acme.com.mx, and a subdomain of a `_SHARED`
    platform is a site of its own. Hunter carries no public suffix list, so this is the usual approximation: a suffix
    it does not know groups too little (the window asks once more), and only an unlisted free-subdomain platform could
    group too much."""
    labels = (host or "").lower().rstrip(".").split(".")
    for n in range(len(labels) - 1, 1, -1):
        if ".".join(labels[-n:]) in _SHARED:
            return ".".join(labels[-(n + 1):])
    keep = 3 if len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL else 2
    return ".".join(labels[-keep:])


def sites(row):
    """The sites of the role's own addresses (the posting and its official page): a page outside the known systems on
    one of them is the employer's own."""
    found = set()
    for url in (row.get("url") or "", _official(row)):
        try:
            host = urllib.parse.urlsplit(url).hostname
        except ValueError:
            continue
        if host:
            found.add(site(host))
    return found


class OffSite(Exception):
    """A page outside the known systems whose host is not on the role's sites, and the person has not said yes to it."""

    def __init__(self, host):
        self.host = host
        super().__init__(f"{host} no es del sitio de la vacante. Hunter llena tus datos aquí solo si tú lo confirmas.")


def _page_key(url):
    try:
        return any_page(url)
    except ValueError:
        return None


def _query(url):
    try:
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url or "").query))
    except ValueError:
        return {}


def same_page(url, address):
    """Whether `address` (a role's own or official one) is the page `url`. The path decides; a query parameter both
    carry with different values (?gh_jid=77 against ?gh_jid=78) is another posting of the same careers page, while a
    tracking parameter only one carries is not."""
    asked = _query(url)
    page = _page_key(url)
    return page is not None and _page_key(address or "") == page and all(asked[k] == v for k, v in _query(address).items() if k in asked)


def match_page(url, rows):
    """The one preparing (or already sent) role whose own address is this page, else None."""
    found = []
    for row in rows:
        if row.get("status") not in PREPARING | SENT:
            continue
        try:
            addresses = (row.get("url") or "", a.official_url(row))
        except (OSError, ValueError):
            addresses = (row.get("url") or "",)
        if any(same_page(url, address) for address in addresses):
            found.append(row)
    preparing = [r for r in found if r.get("status") in PREPARING]
    if len(preparing) == 1 or (not preparing and len(found) == 1):
        return (preparing or found)[0]
    return None


def preparing_roles(rows):
    return [{"key": r["key"], "company": r.get("company") or "", "title": r.get("title") or ""}
            for r in rows if r.get("status") in PREPARING]


def restrict(fields, decisions):
    """Turn every decision outside ANY_KEYS and saved answers into a left field, for a page nobody listed."""
    out = []
    for field, decision in zip(fields, decisions):
        known = _known(field, ANY_SYSTEM)
        if decision["action"] != "leave" and known and known not in ANY_KEYS:
            decision = {"id": field["id"], "label": field["label"], "action": "leave", "reason": "pagina",
                        "note": REASONS["pagina"]}
        out.append(decision)
    return out


# ---------- the note and the one PDF ----------
def approved_note(row, result):
    """(text, None) for the newest approved note that still traces, or (None, reason). Never untraced text."""
    from tooling import drafting
    saved = [d for d in drafting.drafts(row, "application") if d["approved"].get("note")]
    if not saved:
        return None, "No hay nota aprobada: redáctala y guárdala en Postulación con Claude, o escribe la tuya."
    try:
        root = documents.role_root(row)
        text = a._inside(root / saved[-1]["approved"]["note"], root).read_text(encoding="utf-8").strip()
        _, passages, allowed, jd_names, _ = drafting._passages(row, result, saved[-1])
    except (OSError, ValueError, KeyError) as exc:
        return None, f"No pude verificar la nota aprobada: {exc}"
    if not text or any(c["status"] == "flag" for c in claims.check(text, passages, allowed, jd_names)):
        return None, "La nota aprobada ya no se verifica contra tu CV maestro; revísala en la app antes de usarla."
    return text, None


def _pdf_ok(path, root):
    try:
        if Path(path).is_symlink():
            return False
        path = a._inside(path, root)
        return path.is_file() and path.stat().st_size <= MAX_PDF and path.read_bytes()[:5] == b"%PDF-"
    except (OSError, ValueError):
        return False


def choose_pdf(row, variant):
    """(path, source) for the only file prefill uploads, or (None, reason).

    The newest PDF saved for this role (its CV/ folder) wins over the variant PDF
    in data/cv/variantes/. A PDF older than its edited source is never uploaded.
    No DOCX or Markdown is ever uploaded.
    """
    try:
        root = documents.role_root(row)
        mine = [p for p in (root / "CV").glob("*.pdf") if _pdf_ok(p, root)]
    except (OSError, ValueError):
        mine = []
    fresh = [p for p in mine if not documents.is_stale(p)]
    if fresh:
        newest = max(fresh, key=lambda p: (p.stat().st_mtime, p.name))
        return newest, f"PDF guardado para esta vacante: CV/{newest.name}"
    if mine:
        return None, ("Tu CV cambió después de generar su PDF. Pulsa Regenerar PDF en los documentos de la "
                      "vacante. No subí ningún archivo.")
    for directory in (a.VARIANTS_DIR, a.LEGACY_VARIANTS_DIR):
        candidate = Path(directory) / f"{variant}.pdf"
        if _pdf_ok(candidate, directory):
            return candidate, f"PDF de la variante {variant}"
    return None, (f"No hay PDF de tu CV para esta vacante. Guarda data/cv/variantes/{variant}.pdf o un PDF en la "
                  "carpeta CV de la vacante. No subí ningún archivo.")


def note_pdf(text, data):
    """The approved note printed as a PDF: (name, bytes). Printed fresh from the traced text, never a stale file."""
    with tempfile.TemporaryDirectory() as tmp:
        target = documents.render_pdf(text, Path(tmp) / "CoverLetter.pdf")
        raw = Path(target).read_bytes()
    if not raw.startswith(b"%PDF-") or len(raw) > MAX_PDF:
        raise ValueError("No pude preparar el PDF de la nota.")
    return upload_name(data, "CoverLetter"), raw


def upload_name(data, prefix="CV"):
    words = [w for w in re.split(r"[^A-Za-z0-9]+", bank.norm(f"{data.get('first_name')} {data.get('last_name')}").title()) if w]
    return prefix + "_" + "_".join(words) + ".pdf" if words else prefix + ".pdf"


# ---------- field by field ----------
def _text(value, limit):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


MAX_LABEL_READ, MAX_OPTION_READ = 500, 200  # what `descriptors` keeps of a label and of an option


def descriptors(raw):
    """Validated, bounded copies of what the extension saw: labels and options only, never values."""
    if not isinstance(raw, list) or len(raw) > MAX_FIELDS:
        raise ValueError("El formulario tiene demasiados campos.")
    out = []
    for item in raw:
        if not isinstance(item, dict) or not re.fullmatch(r"f\d{1,4}", str(item.get("id") or "")):
            raise ValueError("Descripción de campo no válida.")
        options = item.get("options") or []
        kind = _text(item.get("kind"), 20)
        label = re.sub(r"\s+", " ", str(item.get("label") or "")).strip()
        if respuestas_datos.ROBOTS.search(label): continue  # a bots' trap field is never the person's to fill or leave
        out.append({"id": item["id"], "kind": kind if kind in KINDS else "other", "type": _text(item.get("type"), 20).lower(),
                    "name": _text(item.get("name"), 200), "label": label[:MAX_LABEL_READ],
                    "options": [_text(o, MAX_OPTION_READ) for o in options[:100]] if isinstance(options, list) else [],
                    **({"required": True} if item.get("required") is True else {}),
                    **({"cut": True} if len(label) > MAX_LABEL_READ or (isinstance(options, list) and (
                        len(options) > 100 or any(len(str(o)) > MAX_OPTION_READ for o in options))) else {})})  # a cut label or option list is never matched as if whole
    return out


def _known(field, system):
    by_name = NAMES.get(system, {}).get(field["name"].lower())
    label = _clean(field["label"])
    found = next((key for key, labels in LABELS.items() if label in labels), None)
    if by_name:
        return by_name if found in (None, by_name) else None  # a page that kept the field's name but asked another question
    if found:
        return found
    if field["kind"] == "file" and RESUME_FILE.search(label) and not re.search(r"\bcover\b|\bcarta\b", label):
        return "resume"
    if not label and field["kind"] in TEXT_KINDS:
        return {"email": "email", "tel": "phone"}.get(field["type"])
    return None


def never(field):
    """The reason a field is always left to the person, whatever is saved, or None."""
    label, name = _clean(field["label"]), field["name"]
    if DEMOGRAPHIC_NAMES.match(name) or DEMOGRAPHIC.search(label):
        return "demografica"
    if AI_TERMS.search(label) and AI_USE.search(label):
        return "ia"
    if field["kind"] in CHOICE_KINDS | {"checkbox", "buttons"} and CONSENT.search(label):
        return "consentimiento"
    if SALARY.search(label) or re.search(r"salary|compensation", name, re.I):
        return "sueldo"
    return None


def asks_cover_file(field, system):
    """A file input that asks for the cover letter as a file."""
    return field["kind"] == "file" and not never(field) and (
        _known(field, system) == "note" or bool(COVER_FILE.search(_clean(field["label"]))))


def _value(key, data):
    if key == "full_name":
        return " ".join(x for x in (data.get("first_name"), data.get("last_name")) if x)
    return data.get(key, "")


def _saved(field, answers):
    group = "choice" if field["kind"] in CHOICE_KINDS else "text"
    by_menu = field["kind"] == "menu" and field.get("type") in {"listbox", "prompt"}  # Workday's menus keep symbols (C++ is not C#); a record saved from one answers only them
    norm = respuestas_datos.N if by_menu else _clean
    return respuestas_datos.one_answer([x for x in answers if norm(x["question"]) == norm(field["label"]) and x.get("kind", group) == group and (by_menu or not x.get("exact"))], by_menu)


def plan(fields, data, key, system, *, note=None, note_reason: str | None = "", pdf=False, pdf_reason="", note_pdf=False):
    """One decision per field: fill (value/option/file) or leave (reason). Pure and deterministic. An answer saved from
    Mis respuestas fijas (it has an `origin`) is never read here: tooling/respuestas_fijas.py applies it for the window."""
    answers = [x for x in data.get("answers") or [] if x.get("scope") in {"all", key} and not x.get("origin")]
    out, resume_used = [], False
    for field in fields:
        kind, decision = field["kind"], None
        reason = never(field) or ("recortada" if field.get("cut") and field.get("type") in {"listbox", "prompt"} else None)  # a prefix is not the question
        known = None if reason else _known(field, system)
        if reason:
            pass
        elif kind == "file":
            if asks_cover_file(field, system):
                reason = None if note_pdf else "nota_pdf"
                decision = {"action": "file", "which": "note"} if note_pdf else None
            elif known != "resume":
                reason = "archivo"
            elif resume_used:
                reason = "otro_cv"
            elif not pdf:
                reason = "sin_pdf"
            else:
                resume_used, decision = True, {"action": "file", "which": "resume"}
        elif known == "note" and kind in TEXT_KINDS:
            decision = {"action": "fill", "value": note} if note else None
            reason = None if note else "nota"
        elif known and known not in {"resume", "note"} and kind in TEXT_KINDS | {"menu"}:
            value = _value(known, data)
            decision = {"action": "fill", "value": value} if value else None
            reason = None if value else "sin_dato"
        if decision is None and reason is None:
            saved = _saved(field, answers) if kind in {"text", "textarea"} | CHOICE_KINDS else None
            if saved is respuestas_datos.CONFLICT:
                reason = "conflicto"
            elif saved and kind == "menu":
                decision = {"action": "fill", "value": saved["answer"]}  # the page's own options are checked in the browser
            elif saved and kind in CHOICE_KINDS:
                option = next((o for o in field["options"] if bank.norm(o) == bank.norm(saved["answer"])), None)
                decision = {"action": "fill", "value": option} if option else None
                reason = None if option else "opcion"
            elif saved:
                decision = {"action": "fill", "value": saved["answer"]}
            elif kind in CHOICE_KINDS | {"buttons"} and ELIGIBILITY.search(_clean(field["label"])):
                reason = "elegibilidad"
            else:
                reason = "desconocida" if kind in {"text", "textarea", "checkbox"} | CHOICE_KINDS else "control"
        if decision:
            decision.update(id=field["id"], label=field["label"])
            if kind == "combobox":
                decision["note"] = "Si aparece una lista, elige tu opción."
            out.append(decision)
        else:
            assert reason is not None  # a field without a decision was given its reason above
            text = (note_reason if reason == "nota" else pdf_reason if reason == "sin_pdf"
                    else note_reason if reason == "nota_pdf" and note_reason else REASONS[reason])
            out.append({"id": field["id"], "label": field["label"], "action": "leave", "reason": reason, "note": text})
    return out


# ---------- receipts and pending questions ----------
def receipts(row):
    root = documents.role_root(row)
    path = a._inside(root / ".prellenado.json", root)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else []


def record(row, url, system, decisions, upload, today, note_upload=None):
    """Append what was handed to the browser: field labels, never the values, plus the file hash. A field the person's
    own standing answer proposes (tooling/respuestas_fijas.py) is listed apart under `rules`, never under `filled`: its
    label is the question or consent text exactly as the page asked it, with its category. It is what the window was told
    to do, not what the page took; the window's panel shows the result."""
    root = documents.role_root(row)
    previous = receipts(row)
    parts = urllib.parse.urlsplit(url)  # tracking or referral query strings stay out of the receipt
    url = urllib.parse.urlunsplit(parts._replace(query=parts.query if "/embed/" in parts.path else "", fragment=""))
    entry = {"date": today, "at": dt.datetime.now().isoformat(timespec="seconds"), "url": url, "system": system,
             "filled": [d["label"] for d in decisions if d["action"] != "leave" and d.get("origin") != "regla"],
             "left": [[d["label"], d["reason"]] for d in decisions if d["action"] == "leave"],
             "file": upload, "note_file": note_upload}
    rules = [[d["label"], d["category"]] for d in decisions if d.get("origin") == "regla"]
    if rules:
        entry["rules"] = rules
    bank.private_write(a._inside(root / ".prellenado.json", root),
                       json.dumps(previous + [entry], ensure_ascii=False, indent=2))
    if not any(r.get("date") == today and r.get("url") == url for r in previous):
        discover.append_decision(str(root), f"{today} — Formulario prellenado ({system}); lo envías tú")
    return entry


def pending(path=None):
    path = Path(path or STATE_DIR / "preguntas.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [x for x in data if isinstance(x, dict) and x.get("id")] if isinstance(data, list) else []


def _write_pending(items, path=None):
    bank.private_write(Path(path or STATE_DIR / "preguntas.json"),
                       json.dumps(items[:MAX_PENDING], ensure_ascii=False, indent=2))


def remember(fields, decisions, row, today, path=None):
    """Questions the person may answer once in the app; never the always-blank kinds."""
    by_id = {f["id"]: f for f in fields}
    items = pending(path)
    for d in decisions:
        field = by_id[d["id"]]
        if d["action"] != "leave" or d["reason"] not in {"elegibilidad", "desconocida", "opcion"}:
            continue
        exact = field.get("type") in {"listbox", "prompt"}
        if field["kind"] not in {"text", "textarea"} | CHOICE_KINDS or not _clean(field["label"]):
            continue
        group = "choice" if field["kind"] in CHOICE_KINDS else "text"
        item, pid = respuestas_datos.pending_match(items, field["label"], group, exact, _clean)
        entry = {"id": pid, "question": field["label"], "kind": group, "options": field["options"],
                 "key": row["key"], "company": row.get("company") or "", "seen_on": today, **({"exact": True} if exact else {"plain": True})}
        if item:
            item.update(entry)
        else:
            items.insert(0, entry)
    _write_pending(items, path)


def drop_pending(pid, path=None):
    _write_pending([x for x in pending(path) if x["id"] != pid], path)


# ---------- the paired browser (token hash only, never the token) ----------
def _pair_path(path=None):
    return Path(path or STATE_DIR / "navegador.json")


def paired(path=None):
    try:
        data = json.loads(_pair_path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("token_sha256") else {}


def pair(origin, today, path=None):
    if not ORIGIN_RX.fullmatch(origin or ""):
        raise ValueError("Solo la extensión puede emparejarse.")
    token = secrets.token_urlsafe(32)
    bank.private_write(_pair_path(path), json.dumps(
        {"origin": origin, "token_sha256": hashlib.sha256(token.encode()).hexdigest(), "paired_on": today}, indent=2))
    return token


def authorized(origin, token, path=None):
    state = paired(path)
    return bool(state and origin and token and secrets.compare_digest(origin, state.get("origin", ""))
                and secrets.compare_digest(hashlib.sha256(token.encode()).hexdigest(), state["token_sha256"]))


def unpair(path=None):
    try:
        _pair_path(path).unlink()
    except FileNotFoundError:
        pass


def extension_version():
    try:
        return json.loads((EXTENSION_DIR / "manifest.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return ""
