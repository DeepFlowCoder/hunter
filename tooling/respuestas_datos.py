"""The saved shape of the standing answers (`standing` in data/postular.yaml), apart from the rules that apply them so
that `prefill` can validate the block before writing it without importing the module that imports `prefill`."""
import re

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
