"""Facts Hunter reads by fixed rules from the person's free text, for a model that reads the search: a posting, the
notes on a role, the reason of a decision, the master CV, the interview bank and a contact's position. No model.

Nothing of the text is copied. Every fact is the label of a catalog written here (or of the bank's themes, the discard
reasons, the known currencies), a whole number the rules read, or this module's own wording, so every word a fact can
hold is known before any text is read (`VOCABULARY`); a name in the text, in any spelling or case, has no way out. The
worst a name can do is match a term and add that term's fact: the label that leaves is Hunter's, never the text's.
A term matches as a whole word or phrase of the folded text (accents and capitals removed); an alias written «=X»
matches only with those exact capitals, for short terms that are also common words. No word of a label is also
somebody's name (`vocabulario.NAMESAKES`), which tests/test_facts.py checks with the closed vocabulary itself."""
import re

try:
    import bank
    import prep
    import triage
    import vocabulario
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import bank, prep, triage, vocabulario, workflow

SKILLS = {
    "SQL": ("sql",), "Python": ("python",), "Excel": ("=Excel", "=EXCEL"), "Power BI": ("power bi", "powerbi"),
    "Tableau": ("tableau",), "Looker": ("looker",), "Java": ("java",), "JavaScript": ("javascript",),
    "TypeScript": ("typescript",), "C#": ("c#",), "C++": ("c++",), ".NET": (".net", "dotnet"),
    "AWS": ("aws", "amazon web services"), "Azure": ("azure",), "Google Cloud": ("google cloud", "gcp"),
    "Docker": ("docker",), "Kubernetes": ("kubernetes", "k8s"), "Terraform": ("terraform",), "Linux": ("linux",),
    "Git": ("git", "github", "gitlab"), "Spark": ("pyspark", "apache spark", "=Spark"), "Airflow": ("airflow",),
    "Snowflake": ("snowflake",), "Databricks": ("databricks",), "dbt": ("dbt",), "Salesforce": ("salesforce",),
    "SAP": ("=SAP",), "HubSpot": ("hubspot",), "Jira": ("jira",), "Figma": ("figma",), "React": ("=React", "reactjs"),
    "Angular": ("=Angular", "angularjs"), "Node.js": ("node.js", "nodejs"), "PostgreSQL": ("postgresql", "postgres"),
    "MySQL": ("mysql",), "MongoDB": ("mongodb",), "pandas": ("pandas",), "TensorFlow": ("tensorflow",),
    "PyTorch": ("pytorch",), "scikit-learn": ("scikit-learn", "sklearn"),
    "aprendizaje automático": ("machine learning", "aprendizaje automatico"),
    "inteligencia artificial": ("artificial intelligence", "inteligencia artificial", "=AI", "=IA", "generative ai",
                                "ia generativa"),
    "modelos de lenguaje": ("llm", "llms", "large language model", "large language models"),
    "estadística": ("statistics", "statistical", "estadistica"),
    "ETL": ("etl", "elt"), "APIs": ("api", "apis"), "CI/CD": ("ci/cd",), "Scrum": ("scrum",),
    "metodologías ágiles": ("agile", "agil", "metodologias agiles"), "Kanban": ("kanban",),
    "Six Sigma": ("six sigma",), "OKR": ("okr", "okrs"), "Google Analytics": ("google analytics",),
    "SEO": ("=SEO",), "CRM": ("crm",), "ERP": ("erp",),
    "pruebas A/B": ("a/b testing", "a/b tests", "pruebas a/b", "experimentation", "experimentacion"),
    "análisis de datos": ("data analysis", "data analytics", "analisis de datos", "analitica de datos"),
    "visualización de datos": ("data visualization", "dashboards", "dashboard", "tableros", "visualizacion de datos"),
    "gestión de proyectos": ("project management", "gestion de proyectos", "administracion de proyectos", "pmp"),
    "gestión de producto": ("product management", "gestion de producto"),
    "liderazgo de equipos": ("people management", "team leadership", "liderazgo de equipos", "gestion de equipos",
                             "direct reports"),
    "gestión de interesados": ("stakeholder management", "stakeholders", "partes interesadas"),
    "negociación": ("negotiation", "negociacion"),
    "presupuestos": ("budgeting", "budgets", "presupuestos"),
    "análisis financiero": ("financial analysis", "financial modeling", "financial modelling", "analisis financiero",
                            "modelado financiero", "fp&a"),
    "pronósticos": ("forecasting", "pronosticos"),
    "cadena de suministro": ("supply chain", "cadena de suministro"), "logística": ("logistics", "logistica"),
    "compras": ("procurement", "purchasing", "abastecimiento"),
    "mejora de procesos": ("process improvement", "continuous improvement", "mejora continua", "mejora de procesos"),
    "automatización": ("automation", "automatizacion"),
    "atención al cliente": ("customer service", "customer support", "atencion al cliente", "servicio al cliente"),
}
LANGUAGES = {"inglés": ("english", "ingles"), "español": ("spanish", "espanol"), "portugués": ("portuguese", "portugues"),
             "francés": ("=French", "=francés", "=Francés"), "alemán": ("german", "aleman"),
             "italiano": ("italian", "italiano"), "chino": ("chinese", "mandarin"), "japonés": ("japanese", "japones")}
MODALITY = {"remoto": ("remote", "remoto", "remota", "teletrabajo", "work from home", "home office"),
            "híbrido": ("hybrid", "hibrido", "hibrida"),
            "presencial": ("on-site", "onsite", "on site", "in office", "in-office", "presencial", "en oficina")}
EDUCATION = {"licenciatura": ("bachelor", "bachelors", "bachelor's", "licenciatura", "undergraduate degree"),
             "maestría": ("master's degree", "masters degree", "master of", "maestria", "mba", "msc"),
             "doctorado": ("phd", "ph.d", "doctorate", "doctorado")}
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
THEMES = {key: prep.LABELS[key][:1].lower() + prep.LABELS[key][1:] for key in bank.THEMES}
DISCARD = {reason: reason for reason in workflow.DISCARD_REASONS}

# Every word of the module's own sentences below; a new sentence adds its words here or tests/test_facts.py fails.
WORDING = """
del anuncio segun el catalogo de hunter texto no se envia temas habilidades idiomas modalidad estudios anos experiencia
que menciona sueldo publicado cantidades dinero a moneda confirmada por hora al mes ano sin guardado notas hay tus tocan
ninguno los reconoce motivo con referencia su escrito puesto categoria cv maestro tu tipos en las lineas titulo la
vacante nombra lista tambien ninguna aparecen banco historias casos preguntas tema contadas alguna entrevista toca pide
cubren alguno historia
"""
_MAX_YEARS = 30
_YEARS = re.compile(r"(?<![\d.,])(\d{1,2})(?:\s*(?:-|–|a|to)\s*\d{1,2})?\s*\+?\s*(?:years?|yrs?|anos)(?!\w)")
_EXPERIENCE = re.compile(r"experien|trayectoria")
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


_SKILLS, _LANGUAGES, _MODALITY = _matchers(SKILLS), _matchers(LANGUAGES), _matchers(MODALITY)
_EDUCATION, _FAMILIES, _NOTES = _matchers(EDUCATION), _matchers(FAMILIES), _matchers(NOTE_TOPICS)


def found(matchers, text):
    """The labels whose terms appear in `text`, in catalog order."""
    text = text or ""
    folded = vocabulario.fold(text)
    return [label for label, plain, exact in matchers
            if (plain and plain.search(folded)) or (exact and exact.search(text))]


def skills(text):
    return found(_SKILLS, text)


def themes(text):
    return [THEMES[key] for key in bank.themes(text or "") if key in THEMES]


def years(text):
    """The years of experience a text asks for (the lower end of a range), each next to the word «experience»."""
    folded = vocabulario.fold(text or "")
    out = set()
    for m in _YEARS.finditer(folded):
        near = folded[max(0, m.start() - 40):m.end() + 60]
        if _EXPERIENCE.search(near) and 0 < int(m.group(1)) <= _MAX_YEARS:
            out.add(int(m.group(1)))
    return sorted(out)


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


def _list(name, values):
    return f"{name}: {', '.join(values)}" if values else ""


def posting(text):
    """The lines a role's posting gives: Hunter's catalog facts, never its words."""
    if not (text or "").strip():
        return ["Sin anuncio guardado."]
    lines = [_list("temas", themes(text)), _list("habilidades", skills(text)),
             _list("idiomas", found(_LANGUAGES, text)), _list("modalidad", found(_MODALITY, text)),
             _list("estudios", found(_EDUCATION, text)),
             _list("años de experiencia que menciona", [str(y) for y in years(text)]), salary(text)]
    lines = [line for line in lines if line]
    return ["Del anuncio, según el catálogo de Hunter (el texto no se envía): "
            + ("; ".join(lines) if lines else "no toca ninguno de los temas que Hunter reconoce") + "."]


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


def _title_lines(text):
    """The CV's lines that can hold a title: short, not a bullet. A section heading adds no kind."""
    return [ln for ln in (text or "").splitlines()
            if ln.strip() and len(ln) <= 90 and not re.match(r"^\s*[-–—•·*▪◦>]", ln)]


def cv(text, against=None):
    """The master CV's catalog facts; with `against` (a posting's text), which of its skills the CV names too."""
    if not (text or "").strip():
        return ["Sin CV maestro guardado."]
    mine = skills(text)
    kinds = []
    for line in _title_lines(text):
        kinds += [k for k in found(_FAMILIES, line) if k not in kinds]
    lines = ["Tu CV maestro, según el catálogo de Hunter (el texto no se envía):",
             _list("habilidades", mine), _list("tipos de puesto en las líneas de título", [k for k in FAMILIES if k in kinds]),
             _list("idiomas", found(_LANGUAGES, text)), _list("estudios", found(_EDUCATION, text))]
    if against is not None:
        asked = skills(against)
        lines.append(_list("la vacante nombra", asked) or "la vacante no nombra habilidades de la lista")
        if asked:
            lines.append(_list("también en tu CV", [s for s in asked if s in mine]) or "también en tu CV: ninguna")
            lines.append(_list("no aparecen en tu CV", [s for s in asked if s not in mine])
                         or "no aparecen en tu CV: ninguna")
    return [line for line in lines if line]


def stories(records, against=None):
    """The interview bank as counts by theme, never a title or a line of a story; with `against` (a role's title and
    posting), the themes it asks for and how many stories cover them."""
    kinds = {k: sum(r.get("kind") == k for r in records) for k in ("story", "case", "question")}
    told = [r for r in records if r.get("kind") == "story" and r.get("uses")]
    per = [f"{label} {sum(r.get('kind') == 'story' and key in (r.get('themes') or []) for r in records)}"
           for key, label in THEMES.items()]
    lines = [f"Tu banco: historias {kinds['story']}, casos {kinds['case']}, preguntas {kinds['question']}.",
             "historias por tema: " + ", ".join(per) + ".",
             f"historias contadas en alguna entrevista: {len(told)}."]
    if against is not None:
        asked = [key for key in bank.themes(against) if key in THEMES]
        if not asked:
            lines.append("la vacante no toca ninguno de los temas del banco.")
        else:
            cover = [r for r in records if r.get("kind") == "story" and set(asked) & set(r.get("themes") or [])]
            gaps = [THEMES[k] for k in asked if not any(k in (r.get("themes") or []) for r in cover)]
            lines.append(_list("temas que pide la vacante", [THEMES[k] for k in asked]) + "; "
                         + f"historias que cubren alguno: {len(cover)}"
                         + ("; " + _list("tema sin historia", gaps) if gaps else "") + ".")
    return lines


def _words(text):
    return {vocabulario.fold(w) for w in re.findall(r"[^\W\d_]+", text)}


VOCABULARY = frozenset(_words(WORDING) | {w for catalog in (SKILLS, LANGUAGES, MODALITY, EDUCATION, FAMILIES, NOTE_TOPICS,
                                                            THEMES.values(), DISCARD, vocabulario.CURRENCIES)
                                          for label in catalog for w in _words(label)})
