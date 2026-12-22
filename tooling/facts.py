"""Facts Hunter reads by fixed rules from the free text it still never sends as words: the notes on a role, the reason
of a decision and a contact's position, plus a posting's published pay. No model.

The agent inside a card (`agente_tarjeta`) reads a posting, the master CV and the bank's stories as real text, which the
Vision now allows, so the catalog facts that once stood in for them (skills, themes, languages, modality, studies,
years, the CV and the bank as counts) are gone. Notes, reasons and positions can name people, so they stay closed.

Nothing of those texts is copied. Every fact is the label of a catalog written here (or a discard reason, a known
currency), a whole number the rules read, or this module's own wording, so every word a fact can hold is known before
any text is read (`VOCABULARY`); a name in the text, in any spelling or case, has no way out. A term matches as a
whole word or phrase of the folded text (accents and capitals removed); an alias written «=X» matches only with those
exact capitals, for short terms that are also common words. No word of a label is also somebody's name
(`vocabulario.NAMESAKES`), which tests/test_facts.py checks with the closed vocabulary itself."""
import re

try:
    import triage
    import vocabulario
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import triage, vocabulario, workflow

FAMILIES = {
    "reclutamiento": ("recruiter", "recruiting", "recruitment", "talent acquisition", "reclutador", "reclutadora",
                      "reclutamiento", "headhunter", "sourcer", "seleccion de personal", "atraccion de talento"),
    "recursos humanos": ("human resources", "=HR", "hrbp", "people partner", "people operations", "recursos humanos",
                         "rrhh"),
    "dirección": ("ceo", "cto", "cfo", "coo", "cio", "chief", "founder", "co-founder", "cofounder", "fundador",
                  "fundadora", "cofundador", "cofundadora", "=VP", "vice president", "vicepresidente", "vicepresidenta",
                  "director", "directora", "head of", "president", "presidente", "presidenta"),
    "gerencia": ("manager", "gerente", "jefe", "jefa", "supervisor", "supervisora", "coordinator", "coordinador",
                 "coordinadora", "team lead", "tech lead", "lider de equipo"),
    "ingeniería": ("engineer", "engineering", "ingeniero", "ingeniera", "developer", "desarrollador", "desarrolladora",
                   "programmer", "programador", "programadora", "software", "devops", "=SRE", "architect",
                   "arquitecto", "arquitecta"),
    "datos": ("data", "datos", "analyst", "analista", "analytics", "scientist", "cientifico de datos",
              "cientifica de datos", "business intelligence", "=BI", "machine learning"),
    "producto": ("product manager", "product owner", "product lead", "gerente de producto", "=PM"),
    "diseño": ("designer", "ux designer", "disenador", "disenadora", "=UX", "=UI"),
    "ventas": ("sales", "ventas", "account executive", "account manager", "ejecutivo comercial", "business development",
               "desarrollo de negocio", "=SDR", "=BDR"),
    "marketing": ("marketing", "mercadotecnia", "growth"),
    "finanzas": ("finance", "financial", "finanzas", "financiero", "financiera", "accountant", "accounting", "contador",
                 "contadora", "contabilidad", "controller", "treasury", "tesoreria", "auditor", "auditora", "fp&a"),
    "operaciones": ("operations", "operaciones", "logistics", "logistica", "supply chain", "cadena de suministro",
                    "procurement", "compras"),
    "consultoría": ("consultant", "consulting", "consultor", "consultora", "consultoria", "advisor", "asesor", "asesora"),
    "legal": ("legal", "lawyer", "abogado", "abogada", "counsel", "compliance"),
    "atención al cliente": ("customer success", "customer support", "customer service", "soporte", "servicio al cliente",
                            "atencion al cliente"),
    "prácticas": ("intern", "internship", "practicante", "becario", "becaria", "trainee"),
}
NOTE_TOPICS = {
    "referencia o contacto": (*triage.WARM_HINTS, "referido", "referida", "referencia", "recomendacion", "reclutamiento",
                              "recruiting", "headhunter"),
    "sueldo": ("sueldo", "salario", "salary", "compensation", "compensacion"),
    "entrevista": ("entrevista", "entrevistas", "interview", "interviews", "llamada", "screening"),
    "prueba técnica": ("take-home", "take home", "prueba tecnica", "caso practico", "assessment", "coding challenge"),
    "oferta": ("oferta", "offer"),
    "rechazo": ("rechazo", "rechazada", "rechazado", "rechazaron", "rejected", "rejection", "declined"),
    "seguimiento": ("seguimiento", "follow up", "follow-up", "followup", "recordatorio", "reminder"),
    "visa o reubicación": ("visa", "sponsorship", "relocation", "reubicacion"),
    "plazo": ("deadline", "fecha limite", "plazo"),
}
DISCARD = {reason: reason for reason in workflow.DISCARD_REASONS}

# Every word of the module's own sentences below; a new sentence adds its words here or tests/test_facts.py fails.
WORDING = """
sueldo publicado cantidades dinero que menciona a moneda por hora al mes ano notas hay tus tocan segun el catalogo de hunter texto
no se envia ninguno los temas reconoce motivo con referencia confirmada su escrito puesto sin categoria
"""
_CODES = "|".join(sorted(vocabulario.CURRENCIES))
_AMOUNT = r"(\d{1,3}(?:[,.]\d{3})+|\d+(?:[.,]\d+)?)\s*(k|mil)?(?![\w])"
_SIGN = r"(\$|€|£|(?<![A-Za-z])(?:" + _CODES + r")(?![A-Za-z]))"
_TO = r"\s*(?:-|–|to|a|hasta)\s*"
# «USD 70,000 - 90,000», «$70k–$90k», «70.000 a 90.000 EUR»: a sign before the first amount, or a code after the last.
_PAY = re.compile(r"(?i)" + _SIGN + r"\s*" + _AMOUNT + r"(?:" + _TO + r"(?:\$|€|£)?\s*" + _AMOUNT + r")?"
                  r"|" + _AMOUNT + r"(?:" + _TO + _AMOUNT + r")?\s*(?<![A-Za-z])(" + _CODES + r")(?![A-Za-z])")
_PERIOD = (("por hora", re.compile(r"(?i)per hour|/ ?h(?:ou)?r\b|hourly|por hora")),
           ("al mes", re.compile(r"(?i)per month|/ ?mo(?:nth)?\b|monthly|mensual|al mes|por mes")),
           ("al año", re.compile(r"(?i)per year|/ ?y(?:ea)?r\b|annual|yearly|anual|al año|por año")))


def _matchers(catalog):
    """(label, pattern over the folded text, pattern over the text as written) for each label, in catalog order."""
    out = []
    for label, aliases in catalog.items():
        plain = [re.escape(vocabulario.fold(a)) for a in aliases if not a.startswith("=")]
        exact = [re.escape(a[1:]) for a in aliases if a.startswith("=")]
        out.append((label, re.compile(r"(?<!\w)(?:" + "|".join(plain) + r")(?!\w)") if plain else None,
                    re.compile(r"(?<!\w)(?:" + "|".join(exact) + r")(?!\w)") if exact else None))
    return out


_FAMILIES, _NOTES = _matchers(FAMILIES), _matchers(NOTE_TOPICS)


def found(matchers, text):
    """The labels whose terms appear in `text`, in catalog order."""
    text = text or ""
    folded = vocabulario.fold(text)
    return [label for label, plain, exact in matchers
            if (plain and plain.search(folded)) or (exact and exact.search(text))]


def _number(digits, scale):
    whole = re.sub(r"[,.](?=\d{3}(?!\d))", "", digits).replace(",", ".")
    return int(float(whole) * (1000 if scale else 1))


def salary(text):
    """-> «sueldo publicado: …» for each amount or range written next to a money sign or currency code, the currency
    only when that mention names a known one, and the period only when the text names exactly one; '' when it names no
    amount of money. Several mentions stay apart, so a bonus is never read as the top of the salary range."""
    periods = [name for name, pattern in _PERIOD if pattern.search(text or "")]
    least = 5 if periods == ["por hora"] else 1000
    said = []
    for m in _PAY.finditer(text or ""):
        g = m.groups()
        sign, pairs = (g[0], [(g[1], g[2]), (g[3], g[4])]) if g[0] else (g[9], [(g[5], g[6]), (g[7], g[8])])
        amounts = [_number(d, k) for d, k in pairs if d]
        if min(amounts) < least:
            continue
        code = {"€": "EUR", "£": "GBP"}.get(sign, sign.upper())
        phrase = (f"{amounts[0]}" if len(amounts) == 1 or amounts[0] == amounts[1] else f"{amounts[0]} a {amounts[1]}") \
            + " " + (code if code in vocabulario.CURRENCIES else "(moneda no confirmada)")
        if phrase not in said:
            said.append(phrase)
    if not said:
        return ""
    return ("sueldo publicado: " if len(said) == 1 else "cantidades de dinero que menciona: ") + "; ".join(said) \
        + (f" {periods[0]}" if len(periods) == 1 else "")


def notes(text):
    if not (text or "").strip():
        return "Notas: no hay."
    topics = found(_NOTES, text)
    return ("Tus notas tocan, según el catálogo de Hunter (el texto no se envía): " + ", ".join(topics) + "."
            if topics else "Tus notas no tocan ninguno de los temas que Hunter reconoce (el texto no se envía).")


def reason(choice, written):
    """What a decision's reason may say: a discard reason of the closed list, or that a referral was confirmed (the
    one line the person wrote for it never goes)."""
    if choice == "Skipped" and written in DISCARD:
        return f"motivo: {DISCARD[written]}"
    if choice == "To Apply" and (written or "").strip():
        return "con referencia confirmada (su motivo escrito no se envía)"
    return ""


def position(text):
    """The kinds of a contact's position, at most three; never the position itself."""
    kinds = found(_FAMILIES, text)[:3]
    return f"puesto: {', '.join(kinds)}" if kinds else "puesto: sin categoría"


def _words(text):
    return {vocabulario.fold(w) for w in re.findall(r"[^\W\d_]+", text)}


VOCABULARY = frozenset(_words(WORDING) | {w for catalog in (FAMILIES, NOTE_TOPICS, DISCARD, vocabulario.CURRENCIES)
                                          for label in catalog for w in _words(label)})
