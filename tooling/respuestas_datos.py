"""The saved shape of the standing answers (`standing` in data/postular.yaml), apart from the rules that apply them so
that `prefill` can validate the block before writing it without importing the module that imports `prefill`."""
import hashlib
import re
import unicodedata

CONSENTS = {"consent_required": "Consentimientos obligatorios (términos, privacidad, tratamiento de datos)",
            "certify_truth": "Certifico que lo que escribí es verdad",
            "marketing": "Correos de marketing o novedades", "sms": "SMS, WhatsApp o mensajes de texto",
            "talent_pool": "Bolsa de talento y vacantes futuras"}
DEFAULTS = {"marketing": "no", "sms": "no", "talent_pool": "no"}
DEMOGRAPHICS = {"gender": "Género", "hispanic": "Hispano o latino", "race": "Raza o etnia", "veteran": "Veterano",
                "disability": "Discapacidad", "orientation": "Orientación sexual", "pronouns": "Pronombres"}
PREFER_NOT = "prefer_not"
MAX_TEXT = 200
ORIGIN = "regla"


def clean(raw):
    """The saved settings, validated and bounded. A malformed block raises ValueError (callers say so and never write
    over the file); unknown keys and unknown yes/no words are dropped."""
    if raw in (None, {}):
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("Tus respuestas fijas en data/postular.yaml no son válidas; corrígelas o bórralas.")
    out = {"consents": {}, "demographic": {}, "salary": {}}
    for part, limit in (("consents", 0), ("demographic", MAX_TEXT), ("salary", MAX_TEXT)):
        block = raw.get(part)
        if block is None:
            continue
        if not isinstance(block, dict) or any(not isinstance(v, (str, type(None))) for v in block.values()):
            raise ValueError(f"Tus respuestas fijas ({part}) en data/postular.yaml no son válidas; corrígelas o bórralas.")
        for key, value in block.items():
            value = re.sub(r"\s+", " ", str(value or "")).strip()[:limit or None]
            if part == "consents" and key in CONSENTS and value in {"yes", "no"}:
                out[part][key] = value
            elif part == "demographic" and key in DEMOGRAPHICS and value:
                out[part][key] = value
            elif part == "salary" and key and key != "all" and value:
                out[part][str(key)] = value
    return out


def _plain(text):
    """NFC text with the accents of Latin letters dropped; other scripts keep their marks."""
    out, base = [], ""
    for char in unicodedata.normalize("NFD", text):
        if unicodedata.category(char) == "Mn" and base.startswith("LATIN"):
            continue
        if unicodedata.category(char) != "Mn":
            base = unicodedata.name(char, "")
        out.append(char)
    return unicodedata.normalize("NFC", "".join(out))


def N(text):
    """Comparison form of a label or option: case-folded, accents dropped only from Latin letters, dashes and spacing
    flattened. Other scripts and symbols keep their marks: dropping them (as `bank.norm` does) would make two different
    options the same empty string."""
    text = _plain(unicodedata.normalize("NFKC", str(text or "")).casefold().replace("\u2019", "'"))
    text = re.sub(r"(?<=\w)[\u2010-\u2015-](?=\w)", " ", text)
    return re.sub(r"\s+", " ", text).strip(" .,:;!?\u00bf\u00a1*\"'")


# The words of a trap field for bots; extension/form.js keeps the same words, tests/test_prefill.py ties the two.
ROBOTS = re.compile(r"\bfor\s+robots?\s+only\b|\brobots?\s+only\b|\b(?:this|the)\s+(?:input|field)\s+is\s+for\s+robots?\b"
                    r"|\bif\s+you(?:'|\u2019)?re\s+(?:a\s+)?human\b", re.I)


CONFLICT = {"conflict": True}  # what `one_answer` returns when saved answers disagree: not an answer, and not a missing one either


def own(question):
    """A question as itself: lower-cased, spaces and edge punctuation aside, with every symbol kept (C++ is not C#, «< 10» is not «> 10»)."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(question or "")).lower()).strip(" .,:;!?\u00bf\u00a1*\"'")


def one_answer(hits, by_menu):
    """The saved answer for a question: the newest, except on a Workday menu, where records `N` reads as one question must also agree on the answer
    (Straße and Strasse saved apart with different answers contradict each other): then CONFLICT, so none is chosen and the person is told."""
    if by_menu and len({N(x["answer"]) for x in hits}) > 1:
        return CONFLICT
    return hits[-1] if hits else None


def bare(text):
    """`N` of a question without the presentation a portal adds at its end: «(required)», «[optional]», «(requerido)» or «*», even after the question mark,
    and a last word «Required» when the question does not end in one (that word then belongs to the question: «Is travel required?»)."""
    mark = r"(?:required|optional|requerido|obligatorio|opcional)"
    text = re.sub(rf"\s*(?:[(\[]\s*{mark}\s*[)\]]|\*+)\s*$", "", str(text or "").strip(), flags=re.I)
    return N(text if re.search(r"[?\uff1f]\s*$", text) else re.sub(rf"\s+{mark}\s*$", "", text, flags=re.I))


def pending_match(items, question, group, exact, clean):
    """(entry, id) of a question about to be listed. A Workday menu (`exact`) is its own text: the entry marked for it, or an unmarked one without options an
    earlier version listed under the id it gave that question (a row with options was an ordinary selector), else a new id built from that text. Any other question keeps the identity it
    always had, the cleaned words, and marks its entries `plain`; it takes an entry marked `plain`, or an unmarked one of the same text (a text question is never a Workday menu, so any), and
    never one a Workday menu holds: when that id is taken it gets an id of its own."""
    legacy = hashlib.sha256(f"{clean(question)}|{group}".encode()).hexdigest()[:12]
    if exact:
        found = next((x for x in items if x.get("kind") == group and own(x.get("question")) == own(question)
                      and (x.get("exact") or (x["id"] == legacy and not x.get("plain") and not x.get("options")))), None)
        return (found, found["id"]) if found else (None, hashlib.sha256(f"exact|{own(question)}|{group}".encode()).hexdigest()[:12])
    alt = hashlib.sha256(f"plain|{clean(question)}|{group}".encode()).hexdigest()[:12]
    item = next((x for x in items if x["id"] in (legacy, alt) and not x.get("exact") and (x.get("plain") or group == "text" or bare(x.get("question")) == bare(question))), None)
    return item, item["id"] if item else alt if any(x["id"] == legacy for x in items) else legacy
