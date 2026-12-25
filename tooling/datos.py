"""«Mis datos» in the CVs: [phone]-style markers filled only when printing, and the one contact mask.

One table of markers serves three jobs: `fill` (PDF and Word printing),
`mask` (each Mis datos value as its marker) and `scan` (the «En tus CV» box).
`scrub` is the one contact mask every text sent to a model goes through:
`mask`, then any other email address or phone number (and, where a use asks,
any link) as a marker `fill` leaves as written. This module is the only owner
of those patterns;
docs/llm-safety.md lists which part of each use's text goes through it.
Source .md/.docx files and sent copies are never rewritten. The values come
from data/postular.yaml through prefill.load_data (imported lazily: prefill
imports documents, which imports this module).
"""
import hashlib
import json
from pathlib import Path
import re
import unicodedata

MARKER = re.compile(r"\[([^\[\]\n]{1,40})\](?!\()")  # not a Markdown link
SEPARATORS = "•·|,–"
_GONE = ""  # stands for a removed marker while its separator is cleaned
STAMPS = ".datos-pdf.json"  # beside each PDF: {pdf name: {"fp": ..., "docx": ...}}

# marker name (lowercase, no accents) -> value key; "name" is built by values()
NAMES = {"phone": "phone", "telefono": "phone", "email": "email", "correo": "email",
         "linkedin": "linkedin", "city": "city", "ciudad": "city", "name": "name", "nombre": "name",
         "github": "github", "portfolio": "portfolio", "portafolio": "portfolio", "website": "portfolio"}
LABELS = {"name": "nombre", "phone": "teléfono", "email": "email", "city": "ciudad",
          "linkedin": "LinkedIn", "github": "GitHub", "portfolio": "portafolio"}
# Never masked: the city also names where the person worked, and Claude's
# changes anchor to those experience lines.
MASKED = ("name", "phone", "email", "linkedin", "github", "portfolio")
# Any email address, phone number or link, whoever's: `scrub` turns them into markers and perfil_publico.unsafe
# refuses the first two. The email pattern leaves a sentence's closing stop outside the address.
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Three shapes, each one a pattern set an earlier mask had on its own, so no send masks less than before: a local or
# international number ending in four digits (81 1234 5678, (81) 1234-5678); four groups of digits, which also takes a
# nine-digit number (612 345 678); a + and digits in any grouping (+34 612 34 56 78, +44 (0)20 7946 0958). Between them
# they also take some figures, which then go as a phone: three years in a row (2019 2020 2021), two year ranges side by
# side (of 2018-2020 2021-2023 only -2023 stays), nine or more digits grouped by spaces or stops (120 000 000,
# 1.200.000.000) and a + before a grouped figure (+1 000 000). 70,000, 2019-2023, 12.000.000, 1,200,000 and
# «2019, 2020 y 2021» stay.
PHONE = re.compile("|".join((
    r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,3}\)\s*|\d{2,3}[\s.-]?)\d{3,4}[\s.-]?\d{4}(?!\d)",
    r"(?<![\w.,])\+?\d{1,3}[\s.-]?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?!\w|[.,]\d)",
    r"(?<!\d)\+\d[\d ()-]{7,}\d(?!\d)")))
LINK = re.compile(r"https?://\S+|(?:www\.|linkedin\.com/|github\.com/)\S+", re.I)
# What `scrub` writes for an address, number or link Mis datos does not hold. NAMES maps none of them, so `fill` prints
# them as written: [email] and [phone] print the person's own values, and a supplier's address, someone else's number or
# a figure the phone pattern took must never print as theirs.
OTHER_EMAIL, OTHER_PHONE, OTHER_LINK = "[correo omitido]", "[teléfono omitido]", "[enlace omitido]"


def current():
    try:
        import prefill
    except ImportError:
        from tooling import prefill
    return prefill.load_data()


def norm(name):
    plain = unicodedata.normalize("NFKD", name.strip().lower())
    return "".join(c for c in plain if not unicodedata.combining(c))


def values(data):
    """One value per marker field; empty when the person has not written it."""
    data = data or {}
    get = lambda key: str(data.get(key) or "").strip()
    first = get("preferred_name") or get("first_name")
    out = {key: get(key) for key in ("phone", "email", "city", "linkedin", "github", "portfolio")}
    out["name"] = " ".join(x for x in (first, get("last_name")) if x)
    return out


def fill(text, data):
    """(text, used, unknown): known markers replaced; an empty value drops the
    marker and one neighbouring separator; unknown markers stay as written.

    used maps each known value key to the value printed ("" when dropped);
    unknown lists (marker, line number) in order.
    """
    vals, used, unknown = values(data), {}, []
    text = text.replace(_GONE, "")

    def one(match):
        key = NAMES.get(norm(match.group(1)))
        if key is None:
            unknown.append((match.group(1), text.count("\n", 0, match.start()) + 1))
            return match.group(0)
        used[key] = vals[key]
        return vals[key] or _GONE

    out = MARKER.sub(one, text)
    if _GONE in out:
        before = rf"[ \t]*[{SEPARATORS}][ \t]*"
        out = re.sub(rf"{_GONE}{before}", "", out)
        out = re.sub(rf"{before}{_GONE}", "", out)
        out = re.sub(rf"[ \t]*{_GONE}[ \t]*", "", out)
    return out, used, unknown


def fingerprint(text, data):
    """Digest of the values a text prints, or None when it has no known marker."""
    used = fill(text, data)[1]
    if not used:
        return None
    return hashlib.sha256(json.dumps(used, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def mask(text, data):
    """Swap each exact value for its marker; the text Claude sees has no contact data."""
    vals = values(data)
    forms = {"name": [vals["name"]]}
    first, last = str(data.get("first_name") or "").strip(), str(data.get("last_name") or "").strip()
    if first and last:
        forms["name"].append(f"{first} {last}")
    for key in MASKED[1:]:
        forms[key] = [vals[key]]
    pairs = sorted(((v, key) for key, vs in forms.items() for v in vs if len(v) >= 3),
                   key=lambda p: -len(p[0]))
    for value, key in pairs:
        text = text.replace(value, f"[{key}]")
    return text


def scrub(text, data, *, links=False):
    """The one contact mask: `mask`, then every other email address or phone number as OTHER_EMAIL or OTHER_PHONE, and
    with `links` every link as OTHER_LINK. An address or a number need not be the one in Mis datos, or not written the
    same way («81 1234 5678» for «+52 81 1234 5678»). Email goes first, since an address can hold a run of digits, and
    links before phones, since a link can hold one too."""
    text = EMAIL.sub(OTHER_EMAIL, mask(text or "", data or {}))
    if links:
        text = LINK.sub(OTHER_LINK, text)
    return PHONE.sub(OTHER_PHONE, text)


# ---------- which PDF printed which values ----------
def _stamps(pdf):
    try:
        data = json.loads((Path(pdf).parent / STAMPS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def stamped(pdf):
    entry = _stamps(pdf).get(Path(pdf).name)
    return entry if isinstance(entry, dict) else {}


LAYOUT = ("style", "pt", "pages", "overflow", "target")  # how a CV was printed (documents.render_pdf)


def layout(pdf, **printed):
    """Remember how `pdf` was laid out, keeping what it already records about its values."""
    pdf = Path(pdf)
    stamps = _stamps(pdf)
    entry = stamps.get(pdf.name) if isinstance(stamps.get(pdf.name), dict) else {}
    stamps[pdf.name] = {**entry, **printed}
    _write(pdf.parent / STAMPS, json.dumps(stamps, ensure_ascii=False, indent=2))


def record(pdf, fp, docx_sha=""):
    """Remember what `pdf` printed. Callers hold the app lock and print through Chrome.

    The layout recorded by `layout` stays: it describes the same print.
    """
    pdf = Path(pdf)
    stamps = _stamps(pdf)
    kept = {k: v for k, v in (stamped(pdf)).items() if k in LAYOUT}
    if fp is None and not kept:
        stamps.pop(pdf.name, None)
    else:
        stamps[pdf.name] = {**({} if fp is None else {"fp": fp, "docx": docx_sha}), **kept}
    path = pdf.parent / STAMPS
    if stamps:
        _write(path, json.dumps(stamps, ensure_ascii=False, indent=2))
    elif path.exists():
        path.unlink()


def _write(path, text):
    try:
        import bank
    except ImportError:
        from tooling import bank
    bank.private_write(path, text)


def data_stale(pdf, text, data):
    """The PDF printed other values than the ones the text would print now."""
    fp = fingerprint(text, data)
    return fp is not None and stamped(pdf).get("fp") != fp


# ---------- the «En tus CV» box ----------
def scan(root, data):
    """One row per Markdown CV under root: its markers, which have a value, and unknown ones."""
    root, rows = Path(root), []
    vals = values(data)
    for path in sorted(root.rglob("*.md")) if root.is_dir() else []:
        if path.is_symlink() or any(p.startswith(".") for p in path.relative_to(root).parts):
            continue
        try:
            _, used, unknown = fill(path.read_text(encoding="utf-8"), data)
        except (OSError, UnicodeDecodeError):
            continue
        if used or unknown:
            rows.append({"file": str(path.relative_to(root)),
                         "known": [{"key": k, "label": LABELS[k], "filled": bool(vals[k])} for k in used],
                         "unknown": unknown})
    return rows
