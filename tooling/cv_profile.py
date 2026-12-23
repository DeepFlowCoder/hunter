"""«Arma tu perfil»: a draft of the Bienvenida's fields from the person's current CV.

Read only on this Mac, only the file the person names, with no model: titles, skills, place and the
closest shipped example come from the CV's own words by fixed rules. The result is form text for the
person to correct; nothing is saved here and `data/cv/maestro.md` is never touched.
"""
import os
import re
try:
    import bank
    import geography
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import bank, geography

TITLE_POINTS = 25  # the profile's per-title maximum
MAX_TITLES, MAX_SKILLS = 6, 30
_ROLE_WORDS = ("manager", "engineer", "analyst", "director", "head of", "lead", "consultant", "specialist",
               "developer", "designer", "scientist", "architect", "coordinator", "associate", "officer",
               "gerente", "ingenier", "analista", "director", "directora", "lider", "consultor", "consultora",
               "especialista", "desarrollador", "desarrolladora", "disenador", "disenadora", "cientifico",
               "arquitecto", "coordinador", "coordinadora", "jefe", "jefa", "responsable")
_SKILL_HEADS = ("skills", "technical skills", "habilidades", "competencias", "tecnologias", "herramientas",
                "conocimientos", "core skills", "habilidades tecnicas")
_OTHER_HEADS = ("experience", "experiencia", "education", "educacion", "formacion", "idiomas", "languages",
                "certifications", "certificaciones", "projects", "proyectos", "summary", "resumen", "perfil",
                "profile", "contact", "contacto", "publications", "awards", "premios", "referencias")
_SUMMARY_HEADS = ("summary", "resumen", "perfil", "profile", "professional summary", "resumen profesional",
                  "perfil profesional", "about me", "sobre mi", "acerca de mi", "extracto", "objetivo", "objective")
# The period of a company's abbreviation («Ejemplo S.A.», «Muestra Inc.») does not end a sentence.
_ABBREVIATION = re.compile(r"(?:\w\.){2,}|(?:inc|ltd|ltda|corp|co|cia)\.")
_DATES = re.compile(r"(\(?\b(?:19|20)\d{2}\b.*|\b(?:ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic|jan|apr|aug|dec)[a-z]*\.?\s+\d{4}.*)$", re.I)
# A line wholly in bold, such as «**Técnicas**» or «__Blandas:__», names the group of skills below it. A list item in
# bold («- **Python**») is not matched: there the bold marks a skill. A label holds no list separator, so a bold line
# of several skills («**SQL, Python**») is not matched either.
_BOLD_LABEL = re.compile(r"^ {0,3}(\*\*|__)(?=\S)[^,;|•·/]{1,30}?(?<=\S)\1:?\s*$")
# A «Grupo: a, b» line's group name, its colon inside bold or outside it («**Técnicas:** SQL», «**Técnicas**: SQL»),
# or a label alone on its line («Técnicas:»), whose group's skills are on the lines below. Lines reach here with their
# trailing spaces cut, so nothing follows a lone label's colon.
_GROUP = re.compile(r"^[^,;|•·/]{1,30}:[*_]*(?:\s|$)")
_SEPARATORS = re.compile(r"[,;|•·]|\s/\s")
# A skill's level written after its name: «SQL: avanzado», «Inglés: B2», «Excel: 4/5», «Python: 3+ años», or in
# brackets or after a spaced dash: «SQL (avanzado)», «Excel - intermedio». A group's name also sits before a colon and
# a group may hold one skill («Blandas: liderazgo»); a spaced dash also joins the parts of one skill's name («Power BI
# - DAX») and brackets hold its short name («Google Cloud (GCP)»). So words name a level only when every one is a
# level word, a filler word, a CEFR grade or a number, and one is not a filler.
_LEVEL_WORDS = frozenset((
    "basico", "basica", "elemental", "principiante", "inicial", "intermedio", "intermedia", "avanzado", "avanzada",
    "experto", "experta", "alto", "alta", "medio", "media", "bajo", "baja", "nativo", "nativa", "fluido", "fluida",
    "bilingue", "competente", "dominio", "conversacional", "basic", "beginner", "elementary", "novice", "intermediate",
    "upper", "advanced", "expert", "proficient", "fluent", "native", "bilingual", "conversational"))
_LEVEL_FILLERS = frozenset(("nivel", "level", "muy", "very", "de", "y", "and", "manejo", "conocimiento",
                            "conocimientos", "knowledge", "ano", "anos", "year", "years", "experiencia", "experience"))
_GRADE = re.compile(r"[abc][12]|\d+[+%]?")
_BEFORE_LEVEL = re.compile(r":|\s+[-–—]\s+")
# A bracket with no bracket inside; one still open at the line's end closes there, as on a line a PDF wraps inside it.
_BRACKETS = re.compile(r"\s*\(([^()]*)(?:\)|$)")
# A bracket kept in its skill is marked while the line is read: the bracket around it is read next, the reading ends,
# and a bracket left unmarked afterwards is half of one.
_UNMARK = str.maketrans("\x01\x02", "()")
# A skill's edges: spaces, Markdown emphasis, dashes and the period that ends a list. A dot directly before a letter
# or digit starts the name itself («.NET»), so it stays.
_EDGES = re.compile(r"^(?:[ *_–—-]|\.(?![^\W_]))+|[ .*_–—-]+$")
# A one-character skill is a language written as a capital letter (R, C); a lowercase letter, a digit or a sign alone
# is no skill.
_ONE_LETTER = re.compile(r"[A-Z]")
_BULLET = re.compile(r"^[\s\-–—•·*▪◦>]+")
# A Markdown heading's «#» marks. A closing run needs a space before it, so «Desarrollador C#» keeps its «#».
_HEADING = re.compile(r"^#+\s*|\s+#+$")
# A Markdown heading line and its level, the number of «#»; a run glued to a word («#SQL») is not a heading.
_MD_HEAD = re.compile(r"^ {0,3}(#{1,6})(?=\s|$)")


def _head(line):
    return geography.fold(line).strip(" :*#|-_").strip()


def _sentence(line):
    """Prose, not a title: the line ends a sentence, unless its last period closes a company's abbreviation."""
    if line.endswith(("!", "?", "…")):
        return True
    return line.endswith(".") and not _ABBREVIATION.fullmatch(geography.fold(line.split()[-1]))


def _in_summary(lines):
    """Per line, whether it belongs to the paragraph under a «Resumen», «Perfil» or «Summary» heading.

    The paragraph ends at the first blank line after its text, at a known heading or at a Markdown heading, so a
    summary that pdftotext wraps over lines with no period of their own proposes none of them as a title.
    """
    flags, state = [], None  # None outside the summary, "head" before its first words, "text" inside them
    for raw in lines:
        line = raw.strip()
        lead, _, rest = line.partition(":")
        if _head(lead) in _SUMMARY_HEADS:
            # «Resumen: Analista con…» is only its own line: «Perfil: linkedin.com/in/…» sits in a contact header.
            flags.append(True)
            state = None if rest.strip() else "head"
            continue
        if state and (raw.lstrip().startswith("#") or _head(line) in _SKILL_HEADS + _OTHER_HEADS
                      or (state == "text" and not line)):
            state = None
        elif state and line:
            state = "text"
        flags.append(state is not None)
    return flags


def _titles(lines):
    out, seen = [], set()
    for raw, summary in zip(lines, _in_summary(lines)):
        if summary:  # the summary describes the person; a job's title heads an entry
            continue
        if _BULLET.match(raw.lstrip()[:1] or "x") and raw.strip():  # bullets describe work, titles head an entry
            continue
        line = _HEADING.sub("", raw.strip())
        if not 3 <= len(line) <= 80 or "@" in line or "http" in line.lower():
            continue
        if _head(line) in _SKILL_HEADS + _OTHER_HEADS:
            continue
        # Whole, before dates and «Title en Company» are cut off: «Analista con experiencia en datos.» is a sentence.
        if _sentence(line):
            continue
        line = _DATES.sub("", line).strip(" ,;|-–—(")
        # "Title - Company", "Title at Company", "Title | Company": the title is the first part.
        line = re.split(r"\s+(?:[-–—|@]|at|en)\s+|\s*\|\s*", line, maxsplit=1)[0].strip(" ,;")
        folded = geography.fold(line)
        if (3 <= len(line) <= 60 and len(line.split()) <= 7 and "," not in line
                and any(w in folded for w in _ROLE_WORDS) and folded not in seen):
            seen.add(folded)
            out.append(line)
    return out[:MAX_TITLES]


def _level(text):
    words = re.findall(r"[a-z0-9+%]+", geography.fold(text))
    return (any(w not in _LEVEL_FILLERS for w in words)
            and all(w in _LEVEL_WORDS or w in _LEVEL_FILLERS or _GRADE.fullmatch(w) for w in words))


def _bracket(match):
    """What a skills line's bracket becomes before the line is split at its separators, so a separator inside it never
    cuts a name in two. Every item that names a level goes: «(avanzado, 5 años)» leaves nothing. Two or more items
    left become parts of the line, each a skill of its own («Python (Pandas, NumPy)» -> Python, Pandas, NumPy),
    because a grouped profile keeps a group's skills split at their commas, where a whole «Python (Pandas, NumPy)»
    cannot last. One item left stays in its skill: «Google Cloud (GCP, avanzado)» -> «Google Cloud (GCP)»."""
    items = [item.strip() for item in _SEPARATORS.split(match.group(1)) if not _level(item)]
    if len(items) == 1:
        return f" \x01{items[0]}\x02"
    return "".join(", " + item for item in items)


def _without_level(part):
    """The skill of «SQL: avanzado» or «Excel - intermedio - 5 años»: the words before the first colon or spaced dash
    after which every word names a level. «Power BI - DAX - avanzado» keeps «Power BI - DAX»."""
    for mark in _BEFORE_LEVEL.finditer(part):
        if _level(part[mark.end():]):
            return part[:mark.start()]
    return part


def _skills(lines):
    """The skills section ends at a known heading, at a Markdown heading of its own level or above, or at two blank
    lines in a row once it holds a skill. A deeper Markdown heading («### Técnicas» under «## Habilidades») names
    a group: it is never a skill, and the section goes on past it."""
    out, seen, blanks = [], set(), 0
    level = None  # the skills heading's number of «#», 0 for a plain one; None outside the section
    for raw in lines:
        mark = _MD_HEAD.match(raw)
        depth = len(mark.group(1)) if mark else 0
        head = _head(raw.split(":")[0]) if ":" in raw and len(raw.split(":")[0]) <= 40 else _head(raw)
        if level is not None and depth and (not level or depth > level) and head not in _OTHER_HEADS:
            raw = raw.partition(":")[2]
        elif head in _SKILL_HEADS:
            if level is None or depth:  # «Herramientas: Excel» inside «## Habilidades» keeps the section's level
                level = depth
            raw = raw.partition(":")[2]
        elif head in _OTHER_HEADS or (level is not None and depth):
            level = None
        elif level is not None and not raw.strip():
            blanks += 1
            if blanks >= 2 and out:
                level = None
            continue
        if level is None:
            continue
        blanks = 0
        text = _BULLET.sub("", raw)
        if _BOLD_LABEL.match(raw):
            continue
        found = True
        while found:  # innermost first: «Python (Pandas (avanzado), NumPy)»
            text, found = _BRACKETS.subn(_bracket, text)
        # A closing bracket left over opened on the line before, which a PDF wrapped inside its bracket.
        text = text.replace(")", "").translate(_UNMARK)
        # The group name is not a skill; a line that starts with a skill and its level («SQL: avanzado, Python:
        # intermedio») names no group.
        if _GROUP.match(text) and not _level(_SEPARATORS.split(text.partition(":")[2])[0]):
            text = text.partition(":")[2]
        for part in _SEPARATORS.split(text):
            word = _EDGES.sub("", _without_level(part))
            if (2 <= len(word) <= 40 or _ONE_LETTER.fullmatch(word)) and geography.fold(word) not in seen:
                seen.add(geography.fold(word))
                out.append(word)
    return out[:MAX_SKILLS]


# A contact line's pieces: «Analista · Ciudad de México · correo · teléfono» is read piece by piece.
_PIECES = re.compile(r"[|·•]")


def _city(part):
    return (bool(part) and len(part) <= 40 and "@" not in part and not re.search(r"\d", part)
            and not geography.has(geography.fold(part), geography.REMOTE_WORDS))


def _place(lines):
    """Country and city from a header line, the city as the CV writes it; empty when the CV names none.

    A line is read between its «|», «·» and «•», so a long contact line still gives its place, and a piece longer than
    60 characters is prose, not a place. A city Hunter knows by name («Ciudad de México», «CDMX», «Monterrey») names
    its country, and is matched first because its name may hold a country's word. Otherwise a piece that names a
    country gives the first city-like part before it: «Guadalajara, Jalisco, México» proposes Guadalajara.
    """
    for raw in lines[:15]:
        for piece in _PIECES.split(raw):
            label, colon, rest = piece.partition(":")
            if colon and len(label) <= 20 and "http" not in label.lower():  # «Ubicación: Bogotá, Colombia»
                piece = rest
            if len(piece.strip()) > 60 or "@" in piece or "http" in piece.lower():
                continue
            parts = [p.strip(" *_#") for p in piece.split(",")]
            for part in parts:
                for code, aliases in geography.CITY_ALIASES.values():
                    if geography.fold(part) in aliases:
                        return code, [part]
            for code in geography.COUNTRY_NAMES_ES:
                # Two-letter country words ("es", "co") are ordinary Spanish words in a CV header.
                words = tuple(w for w in geography.country_words(code) if len(w) > 2)
                at = next((i for i, part in enumerate(parts) if geography.has(geography.fold(part), words)), None)
                if at is not None:
                    return code, [part for part in parts[:at] if _city(part)][:1]
    return "", []


def _closest(text, examples):
    """The example whose own words the CV uses most; "" when it uses none, or as many of two examples' words, so a CV
    never starts from an example it shares nothing particular with. `examples` maps a name to its phrases."""
    folded = geography.fold(text)
    counts = {name: sum(1 for w in {geography.fold(w) for w in words} if geography.has(folded, (w,)))
              for name, words in (examples or {}).items()}
    best = max(counts.values(), default=0)
    winners = [name for name, n in counts.items() if n == best]
    return winners[0] if best and len(winners) == 1 else ""


def draft(file, runner=None, examples=None):
    """-> dict of Bienvenida field values read from the CV at `file`; raises ValueError with a Spanish reason.

    Skills come one per line; `base` names the entry of `examples` ({name: phrases}) the CV is closest to (`_closest`)."""
    path = os.path.expanduser((file or "").strip())
    if not path:
        raise ValueError("escribe la ruta de tu CV en este Mac")
    if not os.path.isfile(path):
        raise ValueError("no encontré ese archivo en este Mac")
    try:
        text = bank.extract(path, runner=runner)
    except OSError:
        raise ValueError("no pude abrir ese archivo")
    except UnicodeDecodeError:
        raise ValueError("no pude leer ese archivo como texto")
    lines = [ln.rstrip() for ln in text.splitlines()]
    titles, skills = _titles(lines), _skills(lines)
    if not titles and not skills:
        raise ValueError("no encontré títulos ni habilidades en ese CV; llena las preguntas a mano")
    country, cities = _place(lines)
    return {
        "titles": "\n".join(f"{t}: {TITLE_POINTS}" for t in titles),
        "skills": "\n".join(skills),
        "name": re.sub(r"[^a-z0-9]+", "-", geography.fold(titles[0])).strip("-")[:40] if titles else "",
        "pais": country, "ciudades": "\n".join(cities), "base": _closest(text, examples),
    }
