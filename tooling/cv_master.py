"""The master CV (`data/cv/maestro.md`) written from Hunter, only on the person's click.

Every draft, cover note and full CV is checked against the master (`claims.py`), so no model writes it: it comes
from the person's own CV file, read on this Mac by fixed rules, or from what they type, and they see it before it
is saved. `markdown` adds structure only (their name as the title, known section headings, bullets); `save` keeps
the master it replaces under `anteriores/` with its date.
"""
import re
from pathlib import Path
try:
    import bank
    import cv_profile
    import documents
    import state_file
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import bank, cv_profile, documents, state_file

NAME = "maestro.md"
TYPES = {".pdf", ".docx", ".md", ".txt"}
_BULLET = re.compile(r"^(?:[•▪◦●■◆►‣∙·]|[-–*](?=\s))\s*")
_HEADINGS = set(cv_profile._SKILL_HEADS + cv_profile._OTHER_HEADS) | {
    "experiencia profesional", "experiencia laboral", "professional experience", "work experience",
    "formacion academica", "cursos", "courses", "logros", "achievements", "voluntariado", "volunteering"}


def path():
    return Path(documents.CV_ROOT) / NAME


def exists():
    return path().is_file()


def markdown(text):
    """The CV's text as the master's Markdown. A text that already has a `#` heading is the person's own Markdown and
    stays as written; otherwise the first line becomes the title (their name, which the full CV's header needs) and
    the known section names and bullet lines get their marks. No word is added, dropped or reordered."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if any(line.lstrip().startswith("#") for line in lines):
        return "\n".join(line.rstrip() for line in lines).strip("\n") + "\n"
    out = []
    for raw in lines:
        line = re.sub(r"\s+", " ", raw).strip()  # pdftotext -layout pads columns with runs of spaces
        if not line:
            if out and out[-1]:
                out.append("")
            continue
        if not out:
            out.append("# " + line)
        elif cv_profile._head(line) in _HEADINGS:
            out += ([""] if out[-1] else []) + ["## " + line]
        elif _BULLET.match(line) and _BULLET.sub("", line):
            out.append("- " + _BULLET.sub("", line))
        else:
            out.append(line)
    return "\n".join(out).strip("\n") + "\n"


def from_file(file, runner=None):
    """-> the master's Markdown from the person's CV file; raises ValueError with a Spanish reason."""
    try:
        text = bank.extract(file, runner=runner)
    except OSError:
        raise ValueError("No pude abrir ese archivo.")
    except UnicodeDecodeError:
        raise ValueError("No pude leer ese archivo como texto.")
    if not text.strip():
        raise ValueError("No encontré texto en ese archivo. Si es un escaneo, exporta tu CV a texto o a DOCX.")
    return markdown(text)


def save(text, today):
    """Write the master the person reviewed. -> False when it is the same text. The master it replaces is kept first
    as `anteriores/maestro_<today>[_n].md`, created only, so an earlier copy of the same day is never overwritten."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not text.strip():
        raise ValueError("Tu CV maestro está vacío; escribe o sube tu CV antes de guardarlo.")
    text += "\n"
    target = path()
    if target.is_file():
        previous = target.read_bytes()
        if previous == text.encode("utf-8"):
            return False
        n = 0
        while not documents._new(Path(documents.CV_ROOT) / documents.ARCHIVE / f"maestro_{today}{f'_{n}' if n else ''}.md",
                                 previous):
            n += 1
    state_file.write(target, text)
    return True
