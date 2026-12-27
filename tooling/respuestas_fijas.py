"""Standing answers: what the person decides once, by type, for the questions `prefill.plan` always leaves to them.

Intent (the approved plan for the form window, part «Respuestas de una vez»): the person saves, under Mis datos, whether
the required consents and the truth certification are yes or no, each marketing, SMS and talent-pool opt-in (default no),
each demographic question («prefiero no decir» included) and a salary for one role. `apply` is a post-pass over the plan
the form window gets: a field left for reason consentimiento, demografica or sueldo becomes a fill with origin «regla»
only when the saved answer equals one of the page's own options (a lone checkbox is ticked, never typed). Nothing here
decides for the person what they did not save, and nothing here reaches the extension's /llenar/valores.

Never converted: «¿usaste IA?» (reason ia), a legal text outside the saved types (arbitration, background check,
non-compete, confidentiality), a consent no saved type names, a menu whose options the server cannot see, and any page
of a system nobody listed. Eligibility questions are saved through `prefill.save_answer`, as before.
"""
import re

from tooling import bank

CONSENTS = {"consent_required": "Consentimientos obligatorios (términos, privacidad, tratamiento de datos)",
            "certify_truth": "Certifico que lo que escribí es verdad",
            "marketing": "Correos de marketing o novedades", "sms": "SMS, WhatsApp o mensajes de texto",
            "talent_pool": "Bolsa de talento y vacantes futuras"}
DEFAULTS = {"marketing": "no", "sms": "no", "talent_pool": "no"}
DEMOGRAPHICS = {"gender": "Género", "hispanic": "Hispano o latino", "race": "Raza o etnia", "veteran": "Veterano",
                "disability": "Discapacidad", "orientation": "Orientación sexual", "pronouns": "Pronombres"}
PREFER_NOT = "prefer_not"
MAX_TEXT = 200

_N = bank.norm


def _rx(*words):
    return re.compile(r"\b(?:" + "|".join(words) + r")\b")


# A legal text with its own consequences: no standing answer covers it, whatever else the label says.
LEGAL = _rx(r"arbitrat\w*", r"arbitraje", r"background", r"antecedentes", r"non ?compete", r"competencia", r"confidential\w*",
            r"confidencial\w*", r"nda", r"waive\w*", r"renuncio", r"indemnif\w*", r"credit check", r"drug", r"polygraph",
            r"biometric\w*", r"biometri\w*", r"employment agreement", r"at will", r"intellectual property")
CONSENT_TYPES = (
    ("sms", _rx(r"sms", r"text messages?", r"whatsapp", r"mensajes de texto", r"texting")),
    ("talent_pool", _rx(r"talent (?:community|pool|network)", r"future (?:\w+ )?(?:opportunities|openings|roles|positions)",
                        r"oportunidades futuras", r"vacantes futuras", r"keep me (?:informed|updated)", r"contact me", r"job alerts?")),
    ("marketing", _rx(r"marketing", r"newsletter", r"promotional", r"promociones", r"communications?", r"comunicaciones",
                      r"subscribe\w*", r"suscrib\w*", r"opt in")),
    ("certify_truth", _rx(r"certify", r"certifico", r"truthful", r"true and (?:correct|complete|accurate)",
                          r"(?:correct|accurate|complete) and (?:true|truthful)", r"veracidad", r"son ciertos", r"es verdad")),
    ("consent_required", _rx(r"privacy", r"privacidad", r"gdpr", r"terms", r"terminos", r"data processing",
                             r"tratamiento de (?:mis )?datos", r"consent to (?:the )?(?:processing|collection)", r"acknowledg\w*")),
)
DEMOGRAPHIC_TYPES = (
    ("hispanic", _rx(r"hispanic", r"latin[oax]")),
    ("orientation", _rx(r"sexual orientation", r"orientacion sexual", r"lgbt\w*", r"transgender")),
    ("pronouns", _rx(r"pronouns?", r"pronombres?")),
    ("veteran", _rx(r"veteran\w*")),
    ("disability", _rx(r"disabilit\w*", r"discapacidad\w*", r"disabled")),
    ("race", _rx(r"race", r"raza", r"racial", r"ethnic\w*", r"etni\w*")),
    ("gender", _rx(r"gender\w*", r"genero", r"sex", r"sexo")),
)
DECLINE = {_N(x) for x in (
    "Prefer not to say", "I prefer not to say", "Prefer not to answer", "I prefer not to answer",
    "I do not wish to answer", "I don't wish to answer", "I don't want to answer", "Decline to self identify",
    "Decline To Self Identify", "I decline to self identify", "I do not want to answer", "Decline to answer",
    "Choose not to disclose", "I choose not to disclose", "Prefiero no decir", "Prefiero no responder",
    "Prefiero no contestar", "No deseo responder", "Rather not say")}
YES = {_N(x) for x in ("Yes", "Sí", "Si", "I agree", "Agree", "I consent", "I accept", "Accept", "Acepto", "I acknowledge")}
NO = {_N(x) for x in ("No", "I do not agree", "I disagree", "Disagree", "I do not consent", "Decline", "No acepto")}
EXPECTED = _rx(r"expected", r"desired", r"target", r"esperad\w*", r"deseado", r"pretension\w*", r"expectativas?", r"expectations?")
SALARY_TERMS = _rx(r"salar\w*", r"sueldo\w*", r"compensation", r"compensacion", r"remuneraci\w*", r"pay", r"expectativas? economicas?")
PRESENT = _rx(r"current", r"present", r"previous", r"last", r"actual", r"anterior")
CHOICE = {"select", "radio", "buttons"}  # a menu's options are drawn by the page and unseen here: never filled from a rule
TEXT = {"text", "textarea"}


def clean(raw):
    """The saved settings, validated and bounded; anything unknown is dropped."""
    raw = raw if isinstance(raw, dict) else {}
    out = {"consents": {}, "demographic": {}, "salary": {}}
    for key in CONSENTS:
        value = (raw.get("consents") or {}).get(key)
        if value in {"yes", "no"}:
            out["consents"][key] = value
    for key in DEMOGRAPHICS:
        value = re.sub(r"\s+", " ", str((raw.get("demographic") or {}).get(key) or "")).strip()[:MAX_TEXT]
        if value:
            out["demographic"][key] = value
    for role, text in ((raw.get("salary") or {}).items() if isinstance(raw.get("salary"), dict) else ()):
        text = re.sub(r"\s+", " ", str(text or "")).strip()[:MAX_TEXT]
        if role and role != "all" and text:
            out["salary"][str(role)] = text
    return out


def consent_setting(standing, kind):
    return (standing.get("consents") or {}).get(kind) or DEFAULTS.get(kind)


def form_to_standing(form, current, roles):
    """The screen's POST as new settings. Salary is saved for the one role named (`roles`: the keys that may be named)
    and never for all of them."""
    out = clean(current)
    for key in CONSENTS:
        value = str(form.get(f"consent_{key}") or "")
        if value in {"yes", "no"}:
            out["consents"][key] = value
        else:
            out["consents"].pop(key, None)
    for key in DEMOGRAPHICS:
        choice, text = str(form.get(f"demo_{key}") or ""), str(form.get(f"demo_{key}_text") or "").strip()
        if choice == PREFER_NOT:
            out["demographic"][key] = PREFER_NOT
        elif choice == "text" and text:
            out["demographic"][key] = re.sub(r"\s+", " ", text)[:MAX_TEXT]
        else:
            out["demographic"].pop(key, None)
    salary = re.sub(r"\s+", " ", str(form.get("salary") or "")).strip()
    scope = str(form.get("salary_scope") or "")
    if salary:
        if scope not in roles:  # "all" is never a role key
            raise ValueError("El sueldo se guarda solo para una vacante: elige cuál. Nunca se reutiliza entre vacantes.")
        if len(salary) > MAX_TEXT:
            raise ValueError(f"El sueldo: máximo {MAX_TEXT} caracteres.")
        out["salary"][scope] = salary
    elif scope in roles:
        out["salary"].pop(scope, None)
    return out


def consent_kind(label):
    """Which saved type a consent's text belongs to, or None (an unknown or legal text stays with the person)."""
    text = _N(label)
    if LEGAL.search(text):
        return None
    return next((kind for kind, rx in CONSENT_TYPES if rx.search(text)), None)


def demographic_kind(field):
    text = _N(field["label"]) or _N(field["name"])
    return next((kind for kind, rx in DEMOGRAPHIC_TYPES if rx.search(text)), None)


def _option(options, wanted):
    return next((o for o in options if _N(o) in wanted), None)


def _converted(field, **extra):
    return {"id": field["id"], "label": field["label"], "origin": "regla", **extra}


def _consent(field, standing):
    kind = consent_kind(field["label"])
    answer = consent_setting(standing, kind) if kind else None
    if answer is None:
        return None
    if field["kind"] == "checkbox" and not field["options"] and field["type"] == "checkbox":
        if answer == "yes":
            return _converted(field, action="tick", category=kind)
        return None  # a box the person said no to stays unticked: nothing to do, nothing to hide
    if field["kind"] in CHOICE:
        option = _option(field["options"], YES if answer == "yes" else NO)
        if option:
            return _converted(field, action="fill", value=option, category=kind)
    return None


def _demographic(field, standing):
    kind = demographic_kind(field)
    saved = (standing.get("demographic") or {}).get(kind or "")
    if not saved or field["kind"] not in CHOICE:
        return None
    wanted = DECLINE if saved == PREFER_NOT else {_N(saved)}
    option = _option(field["options"], wanted)
    return _converted(field, action="fill", value=option, category="demografica") if option else None


def _salary(field, standing, role_key):
    text = (standing.get("salary") or {}).get(role_key)
    label = _N(field["label"])
    if not text or not (SALARY_TERMS.search(label) and EXPECTED.search(label)) or PRESENT.search(label):
        return None
    if field["kind"] in TEXT:
        return _converted(field, action="fill", value=text, category="sueldo")
    option = _option(field["options"], {_N(text)}) if field["kind"] in CHOICE else None
    return _converted(field, action="fill", value=option, category="sueldo") if option else None


def apply(fields, decisions, standing, role_key):
    """The plan with the left fields the saved answers cover turned into «regla» fills; the rest unchanged."""
    standing = clean(standing)
    out = []
    for field, decision in zip(fields, decisions):
        reason = decision.get("reason") if decision["action"] == "leave" else None
        found = None
        if reason == "consentimiento":
            found = _consent(field, standing)
        elif reason == "demografica":
            found = _demographic(field, standing)
        elif reason == "sueldo":
            found = _salary(field, standing, role_key)
        out.append(found or decision)
    return out
