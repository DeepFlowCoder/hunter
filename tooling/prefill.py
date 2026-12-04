"""Form prefill (phase 1): decides each field's value; nothing here submits.

The Chrome extension in extension/ sends only field descriptors (label, name,
kind, options) from a Greenhouse, Lever or Ashby form. This module matches the
page URL to a role that passed the gate (a preparing stage), then maps each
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
import urllib.parse

import yaml

try:
    import applications as a
    import bank
    import capture
    import claims
    import discover
    import documents
except ImportError:
    from tooling import applications as a, bank, capture, claims, discover, documents

DATA_PATH = Path(os.environ.get("PREFILL_DATA") or Path(discover.ROOT) / "data" / "postular.yaml")
STATE_DIR = Path(os.environ.get("PREFILL_DIR") or Path(discover.ROOT) / "data" / "prellenado")
EXTENSION_DIR = Path(discover.ROOT) / "extension"
PREPARING = {"To Apply", "Ready to Apply", "Staged"}
HOSTS = {"greenhouse": {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io",
                        "job-boards.eu.greenhouse.io"},
         "lever": {"jobs.lever.co", "jobs.eu.lever.co"},
         "ashby": {"jobs.ashbyhq.com"}}
ORIGIN_RX = re.compile(r"chrome-extension://[a-p]{32}")
MAX_PDF = 5_000_000
MAX_FIELDS = 300
MAX_PENDING = 200
FIELDS = (("first_name", "Nombre(s) legal(es)", 100), ("last_name", "Apellido(s)", 100),
          ("preferred_name", "Nombre preferido", 100), ("email", "Email", 200), ("phone", "Teléfono", 50),
          ("city", "Ciudad", 150), ("linkedin", "URL de LinkedIn (solo se escribe como texto)", 300),
          ("portfolio", "Portafolio o sitio web", 300), ("github", "GitHub", 300),
          ("work_authorization", "Autorización de trabajo", 500), ("notice_period", "Preaviso", 200))
URL_FIELDS = {"linkedin", "portfolio", "github"}
REASONS = {
    "demografica": "Pregunta demográfica voluntaria: la decides tú.",
    "sueldo": "Sueldo esperado: es una jugada de negociación, la escribes tú.",
    "consentimiento": "Consentimiento (marketing, SMS, WhatsApp o términos): lo decides tú.",
    "ia": "«¿Usaste IA?»: la respondes tú, con honestidad.",
    "elegibilidad": "Pregunta de elegibilidad nueva: respóndela tú. Puedes guardarla en Mis datos.",
    "desconocida": "No sé qué va aquí: te toca. Puedes guardar tu respuesta en Mis datos.",
    "opcion": "Tu respuesta guardada no está entre las opciones de este formulario: elige tú.",
    "sin_dato": "Falta este dato en Mis datos.",
    "archivo": "Solo subo tu CV en PDF; este archivo lo decides tú.",
    "sin_pdf": "No hay PDF de tu CV para esta vacante; no subí nada.",
    "otro_cv": "Ya subí tu CV en otro campo.",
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
}
RESUME_FILE = _rx(r"resumes?", r"cv", r"curriculum", r"hoja de vida")
TEXT_KINDS = {"text", "textarea", "combobox"}
CHOICE_KINDS = {"select", "radio"}
KINDS = TEXT_KINDS | CHOICE_KINDS | {"checkbox", "file", "buttons"}


# ---------- the person's own data ----------
def load_data(path=None):
    path = Path(path or DATA_PATH)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("data/postular.yaml no es válido; corrígelo o bórralo y guárdalo desde la app.")
    out = {key: str(data.get(key) or "").strip() for key, _, _ in FIELDS}
    out["answers"] = [x for x in data.get("answers") or [] if isinstance(x, dict) and x.get("question")]
    return out


def _write_data(data, path=None):
    keep = {key: data.get(key, "") for key, _, _ in FIELDS}
    keep["answers"] = data.get("answers") or []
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
    return hashlib.sha256(f"{_clean(answer['question'])}|{answer.get('scope', 'all')}".encode()).hexdigest()[:12]


def save_answer(question, answer, scope, kind, path=None):
    question, answer = str(question or "").strip()[:300], str(answer or "").strip()
    if not question or not answer or len(answer) > 2500:
        raise ValueError("Escribe una respuesta de hasta 2500 caracteres.")
    if scope == "all" and kind == "text" and MOTIVATION.search(_clean(question)):
        raise ValueError("Las respuestas de motivación son solo para esta vacante; nunca se reutilizan entre empresas.")
    data = load_data(path)
    record = {"question": question, "answer": answer, "scope": scope, "kind": kind}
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
def route(url):
    """(system, board, job id) for an exact Greenhouse/Lever/Ashby URL, or ValueError. Never LinkedIn."""
    try:
        parts = urllib.parse.urlsplit(url or "")
    except ValueError:
        parts = None
    if parts is None or parts.scheme != "https" or not parts.hostname or discover.is_never_fetch(url):
        raise ValueError("Solo lleno formularios de Greenhouse, Lever o Ashby (nunca LinkedIn).")
    host = parts.hostname.lower().rstrip(".")
    system = next((name for name, hosts in HOSTS.items() if host in hosts), None)
    if system is None:
        raise ValueError("Solo lleno formularios de Greenhouse, Lever o Ashby (nunca LinkedIn).")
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


def match(url, rows, sources):
    """The one preparing role this form URL belongs to, else LookupError (fills nothing)."""
    wanted = route(url)
    found = [r for r in rows if wanted in identities(r, sources.get(r["key"]), deep=r.get("status") in PREPARING)]
    if not found:
        raise LookupError("Esta vacante no está en tu lista para postular. Pulsa Postular en la app primero.")
    preparing = [r for r in found if r.get("status") in PREPARING]
    if not preparing:
        raise LookupError("Esta vacante no está en tu lista para postular (ya enviada, en pausa o cerrada).")
    if len(preparing) > 1:
        raise LookupError("Dos vacantes de tu lista coinciden con esta dirección; ábrela desde la app.")
    return preparing[0]


# ---------- the note and the one PDF ----------
def approved_note(row, result):
    """(text, None) for the newest approved note that still traces, or (None, reason). Never untraced text."""
    try:
        import drafting
    except ImportError:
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


def upload_name(data):
    words = [w for w in re.split(r"[^A-Za-z0-9]+", bank.norm(f"{data.get('first_name')} {data.get('last_name')}").title()) if w]
    return "CV_" + "_".join(words) + ".pdf" if words else "CV.pdf"


# ---------- field by field ----------
def _text(value, limit):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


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
        out.append({"id": item["id"], "kind": kind if kind in KINDS else "other", "type": _text(item.get("type"), 20).lower(),
                    "name": _text(item.get("name"), 200), "label": _text(item.get("label"), 500),
                    "options": [_text(o, 200) for o in options[:100]] if isinstance(options, list) else []})
    return out


def _known(field, system):
    by_name = NAMES.get(system, {}).get(field["name"].lower())
    if by_name:
        return by_name
    label = _clean(field["label"])
    found = next((key for key, labels in LABELS.items() if label in labels), None)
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


def _value(key, data):
    if key == "full_name":
        return " ".join(x for x in (data.get("first_name"), data.get("last_name")) if x)
    return data.get(key, "")


def _saved(field, answers):
    group = "choice" if field["kind"] in CHOICE_KINDS else "text"
    label = _clean(field["label"])
    return next((x for x in reversed(answers) if _clean(x["question"]) == label and x.get("kind", group) == group), None)


def plan(fields, data, key, system, *, note=None, note_reason="", pdf=False, pdf_reason=""):
    """One decision per field: fill (value/option/file) or leave (reason). Pure and deterministic."""
    answers = [x for x in data.get("answers") or [] if x.get("scope") in {"all", key}]
    out, resume_used = [], False
    for field in fields:
        kind, decision = field["kind"], None
        reason = never(field)
        known = None if reason else _known(field, system)
        if reason:
            pass
        elif kind == "file":
            if known != "resume":
                reason = "archivo"
            elif resume_used:
                reason = "otro_cv"
            elif not pdf:
                reason = "sin_pdf"
            else:
                resume_used, decision = True, {"action": "file"}
        elif known == "note" and kind in TEXT_KINDS:
            decision = {"action": "fill", "value": note} if note else None
            reason = None if note else "nota"
        elif known and known not in {"resume", "note"} and kind in TEXT_KINDS:
            value = _value(known, data)
            decision = {"action": "fill", "value": value} if value else None
            reason = None if value else "sin_dato"
        if decision is None and reason is None:
            saved = _saved(field, answers) if kind in {"text", "textarea"} | CHOICE_KINDS else None
            if saved and kind in CHOICE_KINDS:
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
            text = note_reason if reason == "nota" else pdf_reason if reason == "sin_pdf" else REASONS[reason]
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


def record(row, url, system, decisions, upload, today):
    """Append what was handed to the browser: field labels, never the values, plus the file hash."""
    root = documents.role_root(row)
    previous = receipts(row)
    parts = urllib.parse.urlsplit(url)  # tracking or referral query strings stay out of the receipt
    url = urllib.parse.urlunsplit(parts._replace(query=parts.query if "/embed/" in parts.path else "", fragment=""))
    entry = {"date": today, "at": dt.datetime.now().isoformat(timespec="seconds"), "url": url, "system": system,
             "filled": [d["label"] for d in decisions if d["action"] != "leave"],
             "left": [[d["label"], d["reason"]] for d in decisions if d["action"] == "leave"],
             "file": upload}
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
    known = {x["id"]: x for x in items}
    for d in decisions:
        field = by_id[d["id"]]
        if d["action"] != "leave" or d["reason"] not in {"elegibilidad", "desconocida", "opcion"}:
            continue
        if field["kind"] not in {"text", "textarea"} | CHOICE_KINDS or not _clean(field["label"]):
            continue
        group = "choice" if field["kind"] in CHOICE_KINDS else "text"
        pid = hashlib.sha256(f"{_clean(field['label'])}|{group}".encode()).hexdigest()[:12]
        entry = {"id": pid, "question": field["label"], "kind": group, "options": field["options"],
                 "key": row["key"], "company": row.get("company") or "", "seen_on": today}
        if pid in known:
            known[pid].update(entry)
        else:
            known[pid] = entry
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
