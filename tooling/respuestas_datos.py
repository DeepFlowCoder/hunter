"""The saved shape of the standing answers (`standing` in data/postular.yaml), apart from the rules that apply them so
that `prefill` can validate the block before writing it without importing the module that imports `prefill`."""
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


def N(text):
    """Comparison form of a label or option: case-folded, accents dropped only from Latin letters, dashes and spacing
    flattened. Other scripts and symbols keep their marks: dropping them (as `bank.norm` does) would make two different
    options the same empty string."""
    text = unicodedata.normalize("NFKC", str(text or "")).casefold().replace("\u2019", "'")
    out, base = [], ""
    for char in unicodedata.normalize("NFD", text):
        if unicodedata.category(char) == "Mn" and base.startswith("LATIN"):
            continue
        if unicodedata.category(char) != "Mn":
            base = unicodedata.name(char, "")
        out.append(char)
    text = re.sub(r"(?<=\w)[\u2010-\u2015-](?=\w)", " ", unicodedata.normalize("NFC", "".join(out)))
    return re.sub(r"\s+", " ", text).strip(" .,:;!?\u00bf\u00a1*\"'")


# The words of a trap field for bots; extension/form.js keeps the same words, tests/test_prefill.py ties the two.
ROBOTS = re.compile(r"\bfor\s+robots?\s+only\b|\brobots?\s+only\b|\b(?:this|the)\s+(?:input|field)\s+is\s+for\s+robots?\b"
                    r"|\bif\s+you(?:'|\u2019)?re\s+(?:a\s+)?human\b", re.I)


CONFLICT = {"conflict": True}  # what `one_answer` returns when saved answers disagree: not an answer, and not a missing one either
DECORATION = re.compile(r"\(\s*(?:required|optional|obligatorio|opcional|requerido)\s*\)")


def qid(question, cleaned):
    """The identity of a question for its saved answer and its pending entry. It is never coarser than the cleaned words every portal has
    always used, so no record is merged with another it was kept apart from: where the question's own form (lower-cased, spaces, edge
    punctuation and a parenthesised «(required)» aside) says more than the cleaned words, it is added, so C++ and C#, 1.2 and 1-2,
    «travel required» and «travel optional», Straße and Strasse each keep their own answer and their own Borrar, while «Preferred shift»
    and «Preferred shift (required)» stay one answer on the portals that always read them so. Finding an answer is `one_answer`'s job."""
    own = re.sub(r"\s+", " ", DECORATION.sub(" ", unicodedata.normalize("NFKC", str(question or "")).lower())).strip(" .,:;!?\u00bf\u00a1*\"'")
    return cleaned if own == cleaned else f"{cleaned}|{own}"


def one_answer(hits, by_menu):
    """The saved answer for a question: the newest, except on a Workday menu, where records `N` reads as one question must also agree on the answer
    (Straße and Strasse saved apart with different answers contradict each other): then CONFLICT, so none is chosen and the person is told."""
    if by_menu and len({N(x["answer"]) for x in hits}) > 1:
        return CONFLICT
    return hits[-1] if hits else None


def pending_match(items, pid, label, group):
    """The entry already listed for a question: under its identity, or under the id an earlier version gave the very same text and kind."""
    return next((x for x in items if x["id"] == pid or (x.get("question") == label and x.get("kind") == group)), None)
