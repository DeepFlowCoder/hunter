"""Deterministic claim tracing for drafts: no model judges its own output.

Every sentence of a draft is checked against the master CV and the story bank.
A sentence that states a fact about the candidate (a number, a proper name, or
first-person experience) must be supported by one source passage: all of its
numbers and names appear there and at least half of its content words share a
stem with it. Anything else is flagged; flagged text is never approved.
"""
import json
import re

from tooling import bank

STOP = set("""a al algo ante con como contra cual cuando de del desde donde durante e el ella ellos en entre era es esa
ese esta este esto fue ha han hasta la las le lo los mas me mi mis muy no nos o para pero por que se sin sobre su sus
tambien te tu un una uno unos y ya the and for with from that this into over your our their they them was were are
been being has have had its it's not but all any can will would about after before more most other some such than then
there these those through while which who whom what when where why how also just only very""".split())
CLAIM = re.compile(
    r"\b(?:i|we)\s+(?:have|had|led|built|managed|launched|grew|reduced|increased|designed|created|delivered|drove|ran|"
    r"owned|shipped|developed|implemented|scaled|saved|cut|improved|deployed|founded|hired|worked|negotiated)\b"
    r"|\bi\s+(?:ve|d)\b|\bmy\s+(?:experience|background|team|work|role|track)\b"
    r"|\b(?:years?|experience|experienced|track record|expertise)\b"
    r"|\b(?:he|hemos)\s+\w+(?:ado|ido)\b"
    r"|\b(?:lidere|construi|disene|reduje|aumente|lance|cree|coordine|gestione|logre|consegui|dirigi|implemente|"
    r"desplegue|mejore|ahorre|funde|contrate|trabaje|ejecute|automatice|escale|negocie|organice|desarrolle|encabece)\b"
    r"|\b(?:llevo|tengo)\b|\bmi\s+(?:experiencia|trayectoria|equipo|trabajo|rol)\b|\b(?:anos|experiencia|trayectoria)\b")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
CAPITAL = re.compile(r"[A-ZÁÉÍÓÚÑÜ][\wÁÉÍÓÚÑÜáéíóúñü&+.-]*")


def numbers(text):
    out = set()
    for raw in NUMBER.findall(text):
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
            out.add(re.sub(r"[.,]", "", raw))  # thousands separators
        else:
            out.add(raw.replace(",", "."))
    return out


# bank.norm drops what ASCII cannot spell, so «Jun–Dec» or «SQL•Python» would read as one word while names() reads
# two: any mark that is not a letter, a digit or an accent separates words first, as an ASCII hyphen already does.
SEPARATOR = re.compile(r"[^\w\s\u0300-\u036f]")


def words(text):
    return bank.norm(SEPARATOR.sub(" ", str(text))).split()


def stems(text, ignore=()):
    return {w[:5] for w in words(text) if len(w) >= 4 and w not in STOP and w not in ignore}


def names(text):
    """Proper-noun-like tokens that are not merely the first word of the sentence."""
    out = set()
    for match in CAPITAL.finditer(text):
        before = text[:match.start()].rstrip()
        if not before or before[-1] in ".!?¿¡:«\"(-•*":
            continue
        out.update(w for w in words(match.group()) if len(w) >= 2)
    return out


def sentences(text):
    out = []
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line).strip()
        if not line or line.startswith("#"):
            continue
        out += [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡«\"])", line) if s.strip()]
    return out


_passages = {}  # (master, stories as JSON) -> passages: a home view checks many cases against the same master and bank


def sources(master, stories):
    """Passages: each line, short runs of lines, and a line under its heading."""
    key = (master, json.dumps(stories, sort_keys=True, default=str))
    built = _passages.get(key)
    if built is None:
        built = _build_sources(master, stories)
        if len(_passages) >= 4:  # the CV's and the drafts' material, as of now and one edit ago
            _passages.clear()
        _passages[key] = built
    return list(built)


def _build_sources(master, stories):
    docs = [("maestro", "CV maestro", True, master.splitlines())]
    docs += [(s["label"], f"Historia «{s['title']}»", bool(s.get("numbers_verified")),
              [s["title"], *s.get("body", "").splitlines()]) for s in stories]
    out = []
    for doc, label, verified, raw in docs:
        lines = [(n, re.sub(r"^\s*(?:#+|[-*•]|\d+[.)])\s*", "", line).strip()) for n, line in enumerate(raw, 1)]
        heading = None
        kept = [(n, line, raw[n - 1].lstrip().startswith("#")) for n, line in lines if line]
        for i, (n, line, is_heading) in enumerate(kept):
            if is_heading:
                heading = line
            where = f"{label} · línea {n}" if doc == "maestro" else label
            runs = [kept[j:i + 1] for j in range(max(0, i - 2), i + 1)]
            texts = [" ".join(x[1] for x in run) for run in runs]
            if heading and heading != line:
                texts.append(heading + " · " + line)
            for text in dict.fromkeys(texts):
                out.append({"doc": doc, "label": where, "text": text, "verified": verified,
                            "numbers": numbers(text), "words": set(words(text)), "stems": stems(text)})
    return out


def trace(sentence, passages, allowed=()):
    """Return (passage, reason). passage is None when the sentence is untraced."""
    allowed = set(allowed)
    wanted_numbers, wanted_names = numbers(sentence), names(sentence) - allowed
    content = stems(sentence, allowed)
    best, pending = None, None
    for p in passages:
        if not wanted_numbers <= p["numbers"] or not wanted_names <= p["words"]:
            continue
        score = len(content & p["stems"]) / len(content) if content else 1.0
        if wanted_numbers and not p["verified"]:
            pending = pending or (score >= 0.5 and p)
            continue
        # On equal support, cite the shortest passage: one line beats a run of three.
        if best is None or (score, -len(p["text"])) > (best[0], -len(best[1]["text"])):
            best = (score, p)
    if best and best[0] >= 0.5:
        return best[1], ""
    if pending:
        return None, f"La cifra sale de {pending['label']}, con cifras pendientes de verificar en tu banco."
    every_number = set().union(*(p["numbers"] for p in passages)) if passages else set()
    every_word = set().union(*(p["words"] for p in passages)) if passages else set()
    missing = sorted(wanted_numbers - every_number) + sorted(wanted_names - every_word)
    if missing:
        return None, "No aparece en tu CV maestro ni en tu banco: " + ", ".join(missing) + "."
    return None, "No encuentro un pasaje de tu CV maestro o tu banco que lo respalde."


def needs_source(sentence, allowed=(), context_names=()):
    if numbers(sentence) or names(sentence) - set(allowed) - set(context_names):
        return True
    return bool(CLAIM.search(" ".join(words(sentence))))


def check(text, passages, allowed=(), context_names=(), strict=False):
    """Per sentence: status ok (traced), free (no factual claim) or flag."""
    out = []
    for sentence in sentences(text):
        if strict:
            factual = len(stems(sentence, allowed)) >= 2 or needs_source(sentence, allowed)
        else:
            factual = needs_source(sentence, allowed, context_names)
        if not factual:
            out.append({"text": sentence, "status": "free", "source": "", "quote": "", "reason": ""})
            continue
        passage, reason = trace(sentence, passages, allowed)
        out.append({"text": sentence, "status": "ok" if passage else "flag",
                    "source": passage["label"] if passage else "", "quote": passage["text"] if passage else "",
                    "reason": reason})
    return out


def quoted(fragment, text):
    """A verbatim (normalized) quote check for JD and variant lines."""
    fragment = bank.norm(fragment)
    return bool(fragment) and fragment in bank.norm(text)
