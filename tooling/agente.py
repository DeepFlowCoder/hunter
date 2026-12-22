"""The cleaning every text that leaves for a model goes through, kept from the retired Tu copiloto tab.

`scrub` takes out emails, links and phone numbers and replaces every known name (contacts and the person's own,
`name_pattern`) by «una persona»; `omit_typed` keeps a typed fragment only when every word in it is recognised
(vocabulario), so a name nobody saved cannot leave either. `USE` is the «asistente» use, still priced and budgeted
without a screen.
"""
import re

try:
    import copiloto
    import vocabulario
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import copiloto, vocabulario

USE = copiloto.USE
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"https?://\S+|(?:www\.|linkedin\.com/|github\.com/)\S+", re.I)
_PHONE = re.compile(r"(?<![\w.,])\+?\d{1,3}[\s.-]?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?!\w|[.,]\d)")


def name_pattern(names, own=()):
    """One pattern for every known contact name (the contacts export can hold thousands), longest first.

    `names` are full names of contacts (two words or more, so a common single word is never taken for a person);
    `own` are the person's own names, which go whether one word or several."""
    found = {" ".join(n.split()) for n in names if n and len(n.split()) > 1}
    found |= {" ".join(n.split()) for n in own if n and len(n.strip()) >= 3}
    found = sorted(found, key=len, reverse=True)
    return re.compile(r"\b(?:" + "|".join(map(re.escape, found)) + r")\b", re.I) if found else None


def scrub(text, names=None):
    """Every text that leaves, typed or read: emails, links and phone numbers out, and every known name (contacts and
    the person's own) replaced by «una persona». A name nobody saved cannot be found: a value the person typed into their search goes through `omit_typed` too."""
    text = _EMAIL.sub("[correo omitido]", text or "")
    text = _PHONE.sub("[teléfono omitido]", _URL.sub("[enlace omitido]", text))
    return names.sub("una persona", text) if names else text


SAFE_WORDS = frozenset(w.casefold() for w in (
    "Python Java JavaScript TypeScript Excel Word PowerPoint Google Microsoft Amazon Apple Meta Oracle SAP Salesforce Slack "
    "Jira Notion Figma Tableau Looker Docker Kubernetes Linux Windows Android Git GitHub GitLab Azure Snowflake Databricks "
    "Spark Hadoop Airflow Flask React Angular Node Rust Go Kotlin Scala Postgres PostgreSQL MySQL MongoDB "
    "Redis Terraform Ansible Agile Scrum Kanban English Spanish México Mexico Monterrey Guadalajara Ciudad "
    "Estados Unidos España Colombia Argentina Chile Perú Brasil Canadá Europa Latinoamérica Enero Febrero "
    "Septiembre Octubre Noviembre Diciembre January February "
    "September October November December Monday Tuesday Wednesday Thursday Friday Saturday Lunes Martes Miércoles "
    "Jueves Viernes Sábado Remote Hybrid Senior Junior Lead Manager Director Engineer Analyst Developer").split())
_FRAGMENT = re.compile(r"(?<=[.!?;:])\s+|\n+")
OMITTED = "[fragmento omitido]"


def _recognised(fragment, known):
    return not vocabulario.unknown_words(fragment, known)


_KNOWN = {vocabulario.fold(w) for w in SAFE_WORDS}


def omit_typed(text):
    """-> (text, n): what the person typed, kept fragment by fragment only when every word in it is recognised
    (vocabulario); a fragment with any other word, whatever its case, becomes a placeholder, so the output is built from
    recognised facts and never from the absence of a name-like shape. The company and title of a role are fields of its
    own row, never a licence to quote the same word elsewhere."""
    known = _KNOWN
    out, dropped, last = [], 0, 0
    for found in _FRAGMENT.finditer(text or ""):
        out.append((text[last:found.start()], found.group()))
        last = found.end()
    out.append((text[last:] if text else "", ""))
    kept = []
    for fragment, tail in out:
        if fragment.strip() and not _recognised(fragment, known):
            dropped += 1
            fragment = OMITTED
        kept.append(fragment + tail)
    return "".join(kept), dropped
