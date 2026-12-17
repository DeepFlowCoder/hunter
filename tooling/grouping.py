"""Decidir by company: one card per company, no company twice in a row, and a soft same-company guard.

Decidir feedback: too many roles from one company in a row, and
applying to several openings at a company where the person already applied does not
look good. Nothing here blocks or sends anything:

- `applied` finds the companies where the person already chose to apply
  (preparing, sent or in interviews) or sent an application within the
  window (Ajustes, 90 days by default), from the pipeline rows and the stage
  history. Decidir moves those companies' other roles to their own group and
  the apply step asks to confirm, naming the earlier application.
- `interleave` orders «Nuevas», the deck, so that no two roles of the same
  company come in a row; what cannot be spread follows as the last cards
  (`deck_ui.order` flattens it; only Todas folds a company).
- `grouped` is Todas's one group-by control: company (default), profile,
  workplace and city, level, or source.

Companies match on a normalized name (case, accents, punctuation and legal
suffixes such as Inc. or S.A. de C.V. ignored), never on a fuzzy guess:
«Amazon Web Services» and «Amazon» stay two companies.
"""
import json
import os
import re
import unicodedata

try:
    import bank
    import discover
    import triage
    import ui_text
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import bank, discover, triage, ui_text, workflow

STATE_PATH = os.environ.get("SAME_COMPANY_STATE") or os.path.join(discover.ROOT, "data", "misma_empresa.json")
DEFAULT_WINDOW = 90  # days
MAX_WINDOW = 730
PREPARING = {"To Apply", "Ready to Apply", "Staged"}
SENT = {"Applied", "Submitted", "Offer"} | workflow.INTERVIEWS
LEGAL = {"inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "co", "company", "plc", "gmbh",
         "ag", "sa", "sas", "sl", "slu", "bv", "nv", "srl", "spa", "de", "cv", "sapi", "rl", "ab", "oy", "as"}
BY = (("empresa", "Empresa"), ("perfil", "Tipo de puesto"), ("lugar", "Remoto o ciudad"),
      ("nivel", "Nivel"), ("fuente", "Fuente"))
LEVELS = (("Dirección", ("vp", "vice president", "head of", "director", "chief")),
          ("Principal o staff", ("principal", "staff", "distinguished")),
          ("Líder", ("lead", "líder", "lider", "manager", "gerente")),
          ("Senior", ("senior", "sr", "sênior")),
          ("Inicial", ("junior", "jr", "associate", "intern", "trainee", "entry")))
NO_LEVEL = "Nivel sin indicar"


# ---------- the window (Ajustes) ----------
def window_days(path=None):
    try:
        with open(path or STATE_PATH, encoding="utf-8") as f:
            days = json.load(f).get("window_days")
    except (OSError, ValueError, AttributeError):
        return DEFAULT_WINDOW
    return days if isinstance(days, int) and not isinstance(days, bool) and 0 <= days <= MAX_WINDOW else DEFAULT_WINDOW


def set_window_days(text, path=None):
    try:
        days = int(str(text).strip())
    except ValueError:
        raise ValueError("Escribe un número entero de días.") from None
    if not 0 <= days <= MAX_WINDOW:
        raise ValueError(f"Elige entre 0 y {MAX_WINDOW} días.")
    write_state({"window_days": days}, path)
    return days


def read_state(path=None):
    """The whole private settings file; Ajustes' other view choices (vistas.py) live in it beside the window."""
    try:
        with open(path or STATE_PATH, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def write_state(changes, path=None):
    """Save `changes` over the file's current contents, so one setting never erases another."""
    bank.private_write(path or STATE_PATH, json.dumps({**read_state(path), **changes}, indent=2))


# ---------- companies ----------
def company_key(name):
    """'Amazon.com, Inc.' and 'amazon.com' -> 'amazon com'; legal suffixes never decide a match."""
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"\b([a-z])\.\s*(?=[a-z]\b)", r"\1", text)  # 'S.A. de C.V.' -> 'sa. de cv.'
    words = re.findall(r"[a-z0-9]+", text.replace("&", " and "))
    while len(words) > 1 and words[-1] in LEGAL:
        words.pop()
    return " ".join(words)


def applied(rows, hist, today, window=None):
    """{company_key: earlier application} for companies the person already applied to, or chose to.

    One entry per company, the most relevant first: one being prepared or
    in progress (`live`) beats a closed one, then the latest date. A closed
    application counts only when it was sent within `window` days. Each value:
    {key, company, title, status, date, live, sent}.
    """
    window = window_days() if window is None else window
    day = workflow.date(today)
    first = {}
    for h in hist:
        if h.get("status") in SENT | PREPARING:
            first.setdefault((h["key"], h["status"] in SENT), h.get("snapshot_date"))
    out = {}
    for r in rows:
        status, ck = r.get("status") or "", company_key(r.get("company"))
        sent_on = first.get((r["key"], True))
        chose_on = first.get((r["key"], False))
        live = status in SENT | PREPARING
        recent = bool(sent_on and day and workflow.date(sent_on)
                      and 0 <= (day - workflow.date(sent_on)).days <= window)
        if not ck or not (live or recent):
            continue
        entry = {"key": r["key"], "company": r.get("company") or "", "title": r.get("title") or "",
                 "status": status, "live": live, "sent": bool(sent_on) or status in SENT,
                 "date": sent_on or chose_on or r.get("date_added") or ""}
        best = out.get(ck)
        if best is None or (entry["live"], entry["date"]) > (best["live"], best["date"]):
            out[ck] = entry
    return out


def badge(entry):
    """«Ya postulaste aquí: <role>, <date>», or «Ya elegiste postular aquí…» while it is still being prepared."""
    verb = "Ya postulaste aquí" if entry["sent"] else "Ya elegiste postular aquí"
    return f"{verb}: {entry['title'] or 'otra vacante'}, {ui_text.date(entry['date'])}"


def warning(entry, window=None):
    """The apply step's plain-Spanish note: names the earlier application; the person decides."""
    window = window_days() if window is None else window
    when = (f"el {ui_text.date(entry['date'])}" if entry["date"] else "hace poco")
    if entry["sent"]:
        state = ("y sigue en curso" if entry["live"] else f"en los últimos {window} días")
        what = f"Ya postulaste a {entry['title'] or 'otra vacante'} en {entry['company']} {when} {state}."
    else:
        what = f"Ya elegiste postular a {entry['title'] or 'otra vacante'} en {entry['company']} {when}."
    return (f"{what} Postular a varias vacantes de la misma empresa puede verse disperso. "
            "Si esta encaja mejor, puedes seguir: tú decides.")


# ---------- Nuevas: never the same company twice in a row ----------
def interleave(rows):
    """Best first, never two cards of one company in a row -> [("card", row) | ("more", company, rows)].

    Greedy by the given order: each step takes the best remaining row of a
    company other than the previous one. When only one company is left, its
    rest folds into a single ("more", ...) item under its last card instead of
    stacking cards.
    """
    left, out, prev = list(rows), [], None
    while left:
        pick = next((r for r in left if company_key(r.get("company")) != prev), None)
        if pick is None:
            out.append(("more", left[0].get("company") or "", left))
            break
        left.remove(pick)
        out.append(("card", pick))
        prev = company_key(pick.get("company"))
    return out


# ---------- Todas: one group-by control ----------
def workplace(row):
    """'Remoto', or the city as written ('Madrid'), with 'híbrido' when the posting says so."""
    text = " ".join(x for x in (row.get("type"), row.get("location")) if x)
    low = text.lower()
    if any(h in low for h in triage.REMOTE_HINTS):
        return "Remoto"
    city = (row.get("location") or "").split(",")[0].split(" - ")[0].strip() or "Ciudad sin indicar"
    return f"Híbrido · {city}" if "hybrid" in low or "híbrido" in low or "hibrido" in low else city


def level(title):
    low = f" {re.sub(r'[^a-z0-9áéíóúê ]', ' ', str(title or '').lower())} "
    return next((label for label, words in LEVELS if any(f" {w} " in low for w in words)), NO_LEVEL)


def label(row, by, names=None):
    if by == "perfil":
        return ui_text.profile((row.get("result") or {}).get("profile"), names)
    if by == "lugar":
        return workplace(row)
    if by == "nivel":
        return level(row.get("title"))
    if by == "fuente":
        return row.get("source_es") or "Manual"
    return row.get("company") or "Empresa sin nombre"


def grouped(rows, by="empresa"):
    """[(label, rows)] in the rows' order (best first): a group sits where its best role would."""
    groups, order = {}, []
    names = ui_text.own_labels() if by == "perfil" else None  # read the profiles once, not once per role
    for r in rows:
        name = label(r, by, names)
        k = company_key(name) if by == "empresa" else name
        if k not in groups:
            groups[k] = (name, [])
            order.append(k)
        groups[k][1].append(r)
    return [groups[k] for k in order]
