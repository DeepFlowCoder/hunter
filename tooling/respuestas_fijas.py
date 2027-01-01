"""Standing answers: what the person decides once, by type, for the questions `prefill.plan` always leaves to them.

Intent (the approved plan for the form window, part «Respuestas de una vez»): the person saves, under Mis datos, whether
the required consents and the truth certification are yes or no, each marketing, SMS and talent-pool opt-in (default no),
each demographic question («prefiero no decir» included) and a salary for one role. `apply` is a post-pass over the plan
the form window gets: a field left for reason consentimiento, demografica or sueldo becomes a fill with origin «regla»
only when the saved answer equals the one option of the page that says it (a lone checkbox is ticked, never typed; a saved
No is a box that must stay unticked). Nothing here decides for the person what they did not save, and nothing here reaches
the extension's /llenar/valores.

Never converted: «¿usaste IA?» and any legal text (arbitration, background check, non-compete, confidentiality), whatever
else the label says; a consent that is negated, names two types or no saved type; a certification that is not the whole
affirmative declaration that the application's information is true; a required-consent box the page does not mark
required; a label too long to read whole; a menu whose options the server cannot see, except Workday's own lists; free-text
salary; and any page that is not positively the role's own form or Workday step (the door decides that). A Workday list
shows its options only while it is open, so its conversion names the option texts that say the saved answer (`choices`) and
the browser chooses the one option of the list whose whole text is one of them, or nothing. Eligibility is saved through
`prefill.save_answer` with origin «regla», which only this window reads.
"""
import re

from tooling import prefill
from tooling import respuestas_datos
from tooling.respuestas_datos import CONSENTS, DEFAULTS, DEMOGRAPHICS, MAX_TEXT, ORIGIN, PREFER_NOT, clean  # noqa: F401


_N = respuestas_datos.N


def _rx(*words):
    return re.compile(r"\b(?:" + "|".join(words) + r")\b")


# A legal text with its own consequences: no standing answer covers it, whatever else the label says.
LEGAL = _rx(r"arbitrat\w*", r"arbitraje", r"background", r"antecedentes", r"non ?compete", r"competencia", r"confidential\w*",
            r"confidencial\w*", r"nda", r"waive\w*", r"renuncio", r"indemnif\w*", r"credit check", r"drug", r"polygraph",
            r"biometric\w*", r"biometri\w*", r"employment agreement", r"at will", r"intellectual property")
NEGATED = _rx(r"do not", r"don't", r"dont", r"not", r"never", r"no", r"opt out", r"unsubscribe", r"decline",
              r"no quiero", r"no deseo", r"no acepto", r"sin")
CERTIFY = _rx(r"certif\w*", r"declar\w*", r"attest\w*", r"affirm\w*", r"warrant\w*", r"represent\w*", r"swear")
DEMOGRAPHIC_WORDS = _rx(r"what", r"which", r"how", r"is", r"are", r"am", r"your", r"you", r"do", r"have", r"a", r"an", r"the", r"of",
                        r"please", r"select", r"choose", r"identify", r"yourself", r"as", r"self", r"identification", r"identity",
                        r"status", r"voluntary", r"optional", r"and", r"or", r"i", r"one", r"best", r"describes?",
                        r"cual", r"es", r"tu", r"eres", r"tienes", r"una", r"un", r"de", r"la", r"el", r"por", r"favor", r"selecciona",
                        r"estado", r"identidad", r"voluntario", r"opcional", r"y", r"o")
SALARY_WORDS = _rx(r"what", r"is", r"are", r"your", r"you", r"the", r"a", r"an", r"and", r"or", r"please", r"select", r"enter",
                   r"choose", r"range", r"ranges", r"annual", r"yearly", r"monthly", r"per", r"month", r"year", r"gross", r"base",
                   r"total", r"in", r"mxn", r"usd", r"currency", r"bracket", r"level", r"for", r"this", r"role", r"position",
                   r"job", r"cual", r"es", r"tu", r"rango", r"mensual", r"anual", r"bruto", r"neto", r"net")
# A permission is one whole statement and nothing else: an optional lead («I agree to»), the act of receiving, what is received
# and, for the sender only, «from <who>». A second statement, a purpose, another channel or a job offer is outside these shapes,
# so the saved answer does not cover it and the person decides.
_LEAD = (r"(?:(?:(?:i|we) (?:would like to|want to|agree to|consent to|accept|hereby agree to)|will you (?:accept|agree to)|"
         r"would you like to|please|yes|opt in to|acepto|quiero|deseo|autorizo) )*")
_DET = r"(?:(?:the|our|your|some|any|all|new|special|exclusive) )*"
_MSG = r"(?:e ?mails?|mail|newsletters?|messages?|communications?|updates?|offers?|materials?|news|content|alerts?)"
_RECEIVE = r"(?:receiv(?:e|ing)|subscrib(?:e|ing) to|be subscribed to|send me|sign me up for|recibir|suscribirme a)"
_MARKETING = (_DET + r"(?:(?:marketing|promotional) " + _MSG + r"|newsletters?|promotions?|promociones|"
              r"(?:correos?|mensajes|comunicaciones|novedades|ofertas|boletin\w*) (?:de )?marketing)")
_SMS = r"(?:sms|text messages?|whatsapp|mensajes de texto)"
_SMS_KIND = r"(?:updates?|messages?|alerts?|notifications?|reminders?|notices?)"
_SMS_ITEM = _DET + r"(?:" + _SMS + r" " + _SMS_KIND + r"|" + _SMS_KIND + r" (?:by|via|through) " + _SMS + r")"
_APPLICATION = r"(?: about (?:my|your|the) application(?: status| process)?)?"
_TALENT = (r"(?:(?:the|our|your) )?(?:talent (?:community|pool|network)|future (?:\w+ )?(?:opportunities|openings|roles|positions)|"
           r"job alerts?|oportunidades futuras|vacantes futuras)")
OPTINS = (
    ("sms", re.compile(r"^" + _LEAD + r"(?:" + _RECEIVE + r" (?:" + _SMS_ITEM + r"|" + _SMS
                       + r")|(?:notify|text|message) me (?:by|via|through) " + _SMS + r")" + _APPLICATION + r"$")),
    ("marketing", re.compile(r"^" + _LEAD + _RECEIVE + r" " + _MARKETING + r"(?:(?: and | or |, ?| ?& ?)" + _MARKETING + r")*"
                             r"(?: about (?:new |our |future |other )?(?:roles|jobs|opportunities|openings|positions|products|services))?$")),
    ("talent_pool", re.compile(r"^" + _LEAD + r"(?:keep me (?:in|on|informed about|updated about) |add me to |join |be added to |stay in |be contacted about |"
                               r"contact me about |receiv(?:e|ing) |be notified (?:of|about) |keep my (?:application|profile|resume|cv) (?:on file )?for )" + _TALENT
                               + r"(?: for " + _TALENT + r")?$")),
)
# A required consent is an act of accepting or agreeing, besides the policy it names.
CONSENT_ACT = _rx(r"agree\w*", r"accept\w*", r"consent\w*", r"acknowledg\w*", r"authori[sz]\w*", r"acepto", r"autorizo",
                  r"reconozco", r"doy mi consentimiento")
# The required consent is the statement made only of these words that names a policy.
POLICY = _rx(r"privacy", r"privacidad", r"gdpr", r"terms", r"terminos", r"data processing", r"tratamiento de (?:mis )?datos",
             r"consent to (?:the )?(?:processing|collection)")
CONSENT_WORDS = _rx(r"i", r"we", r"have", r"read", r"and", r"accept", r"agree", r"acknowledge", r"consent", r"to", r"the", r"of",
                    r"use", r"my", r"our", r"that", r"understand", r"policy", r"policies", r"notice", r"statement", r"conditions",
                    r"data", r"processing", r"personal", r"information", r"terms", r"privacy", r"gdpr", r"he", r"leido", r"acepto",
                    r"la", r"el", r"los", r"las", r"de", r"y", r"politica", r"privacidad", r"terminos", r"condiciones", r"aviso",
                    r"mis", r"doy", r"consentimiento", r"tratamiento", r"datos", r"del", r"a", r"e", r"reconozco", r"entiendo")
TRUTH = re.compile(
    r"^(?:(?:i|we) )?(?:hereby )?(?:certify|declare|confirm|attest|affirm)(?: that)?(?: all)?(?: the)? "
    r"(?:information|answers|statements|details)(?: (?:(?:i|you) have )?(?:provided|given|entered|submitted))?"
    r"(?: (?:in|on|for))?(?: (?:this|my|the))?(?: job)?(?: (?:application|form))? (?:is|are) (?:true|accurate|correct|truthful)"
    r"(?: and (?:true|accurate|correct|complete|truthful))*(?: to the best of my knowledge)?$"
    r"|^certifico que (?:toda )?la informacion(?: proporcionada| de esta solicitud)? es (?:verdadera|veraz|cierta|correcta)"
    r"(?: y (?:completa|veraz|correcta))?$")
# One question per type: a label naming two of them, or one that asks about accommodations, is not the saved question.
DEMOGRAPHIC_TYPES = (
    ("hispanic", _rx(r"hispanic", r"latin[oax]")),
    ("orientation", _rx(r"sexual orientation", r"orientacion sexual")),
    ("pronouns", _rx(r"pronouns?", r"pronombres?")),
    ("veteran", _rx(r"veteran\w*")),
    ("disability", _rx(r"disabilit\w*", r"discapacidad\w*", r"disabled")),
    ("race", _rx(r"race", r"raza", r"racial", r"ethnic\w*", r"etni\w*")),
    ("gender", _rx(r"gender\w*", r"genero", r"sex", r"sexo")),
)
ASKS_ELSE = _rx(r"accommodat\w*", r"adaptacion\w*", r"ajustes?", r"assistance", r"transgender", r"lgbt\w*", r"spouse", r"family")
DECLINE = (
    "Prefer not to say", "I prefer not to say", "Prefer not to answer", "I prefer not to answer",
    "I do not wish to answer", "I don't wish to answer", "I don't want to answer", "Decline to self identify",
    "I decline to self identify", "I do not want to answer", "Decline to answer",
    "Choose not to disclose", "I choose not to disclose", "Prefiero no decir", "Prefiero no responder",
    "Prefiero no contestar", "No deseo responder", "Rather not say")
YES = ("Yes", "Sí", "Si", "I agree", "Agree", "I consent", "I accept", "Accept", "Acepto", "I acknowledge")
NO = ("No", "I do not agree", "I disagree", "Disagree", "I do not consent", "Decline", "No acepto")
EXPECTED = _rx(r"expected", r"desired", r"target", r"esperad\w*", r"deseado", r"pretension\w*", r"expectativas?", r"expectations?")
SALARY_TERMS = _rx(r"salar\w*", r"sueldo\w*", r"compensation", r"compensacion", r"remuneraci\w*", r"pay", r"expectativas? economicas?")
PRESENT = _rx(r"current", r"present", r"previous", r"last", r"actual", r"anterior")
CHOICE = {"select", "radio", "buttons"}  # a menu's options are drawn by the page and unseen here: never filled from a rule, but see `_menu`


def consent_setting(standing, kind):
    return (standing.get("consents") or {}).get(kind) or DEFAULTS.get(kind)


def form_to_standing(form, current, roles):
    """The screen's POST as new settings. Salary is saved for the one role named (`roles`: the keys that may be named)
    and never for all of them; an empty salary box changes nothing (a saved salary is removed by its own button)."""
    out = clean(current)
    for key in CONSENTS:
        value = str(form.get(f"consent_{key}") or "")
        if value in {"yes", "no"}:
            out["consents"][key] = value
        else:
            out["consents"].pop(key, None)
    for key, label in DEMOGRAPHICS.items():
        choice, text = str(form.get(f"demo_{key}") or ""), re.sub(r"\s+", " ", str(form.get(f"demo_{key}_text") or "")).strip()
        if choice == "text" and not text:
            raise ValueError(f"{label}: escribe la opción exacta o elige otra cosa. No guardé nada.")
        if choice == "text" and len(text) > MAX_TEXT:  # the text counts only with «Esta respuesta»: the explicit choice wins over what was typed before
            raise ValueError(f"{label}: máximo {MAX_TEXT} caracteres.")
        if choice == PREFER_NOT:
            out["demographic"][key] = PREFER_NOT
        elif choice == "text":
            out["demographic"][key] = text
        else:
            out["demographic"].pop(key, None)
    salary = re.sub(r"\s+", " ", str(form.get("salary") or "")).strip()
    if salary:
        if str(form.get("salary_scope") or "") not in roles:  # "all" is never a role key
            raise ValueError("El sueldo se guarda solo para una vacante: elige cuál. Nunca se reutiliza entre vacantes.")
        if len(salary) > MAX_TEXT:
            raise ValueError(f"El sueldo: máximo {MAX_TEXT} caracteres.")
        out["salary"][str(form["salary_scope"])] = salary
    return out


def delete_salary(current, role):
    out = clean(current)
    if role not in out["salary"]:
        raise ValueError("Ese sueldo ya no está guardado.")
    del out["salary"][role]
    return out


def _only(text, *vocab):
    """Whether every word of the comparison form is covered by the vocabularies: the whole statement, nothing more."""
    for rx in vocab:
        text = rx.sub(" ", text)
    return not re.search(r"\w", text)

SELF_SENDERS = {"us", "them", "our company", "the company", "this company", "our team"}


def _statement(label, text, company=""):
    """The statement of a permission without its sender, or None when what follows «from» is anything but the company itself
    or the vacancy's company: a partner, an affiliate or any other name would hand the person's data to someone else."""
    tail = re.search(r"\bfrom ((?:\w+ ){0,3}\w+)$", text)
    if not tail:
        return text
    who = tail.group(1)
    if who in SELF_SENDERS or (_N(company) and _N(company) == who):
        return text[:tail.start()].strip()
    return None
def consent_kind(label, *, required=True, company=""):
    """Which saved type a consent's text belongs to, or None: the person decides a legal text, a negated sentence, any
    statement that is not wholly one saved permission, and a required-consent box the page does not mark required."""
    text = _N(label)
    if LEGAL.search(text) or NEGATED.search(text):
        return None
    if TRUTH.match(text):
        return "certify_truth"
    if CERTIFY.search(text):
        return None
    statement = _statement(label, text, company)
    if statement is None:
        return None
    for kind, rx in OPTINS:
        if rx.match(statement):
            return kind
    return "consent_required" if required and CONSENT_ACT.search(text) and POLICY.search(text) and _only(text, CONSENT_WORDS) else None


def demographic_kind(field):
    text = _N(field["label"]) or _N(field["name"])
    if ASKS_ELSE.search(text):
        return None
    kinds = [(kind, rx) for kind, rx in DEMOGRAPHIC_TYPES if rx.search(text)]
    if len(kinds) != 1 or not _only(re.sub(r"[^\w]+", " ", text), kinds[0][1], DEMOGRAPHIC_WORDS):
        return None  # «Do you work with veterans?» is about something else than the person's own status
    return kinds[0][0]


def _option(options, wanted):
    """The one option whose comparison form is wanted; two such options, or none, mean the page is ambiguous."""
    found = [o for o in options if _N(o) in wanted and _N(o)]
    return found[0] if len(found) == 1 else None


def _converted(field, **extra):
    return {"id": field["id"], "label": field["label"], "origin": ORIGIN, **extra}


def _menu(field, menus):
    """Workday's own list (a button that opens it), whose options exist only while it is open: none reach the server."""
    return menus and field["kind"] == "menu" and field.get("type") == "listbox" and not field["options"]


def _pick(field, menus, texts, **extra):
    """The fill that chooses the one option saying the saved answer, by its wordings `texts`: among the page's own options
    here, or for a Workday list in the browser, which keeps to `choices` and chooses nothing when no option or two say it."""
    texts = [t for t in texts if _N(t)]
    if texts and _menu(field, menus):
        return _converted(field, action="fill", value=texts[0], choices=texts, **extra)
    option = _option(field["options"], {_N(t) for t in texts}) if field["kind"] in CHOICE else None
    return _converted(field, action="fill", value=option, **extra) if option else None


def _vetoed(label):
    text = prefill._clean(label)
    return bool(LEGAL.search(_N(label)) or (prefill.AI_TERMS.search(text) and prefill.AI_USE.search(text)))


def _consent(field, standing, reason, company="", menus=False):
    marked = bool(field.get("required")) or str(field["label"]).rstrip().endswith(("*", "\u2731"))
    kind = consent_kind(field["label"], required=marked, company=company)
    if reason == "desconocida" and kind != "certify_truth":
        return None  # only the certification is recognised outside the plan's own consent words
    answer = consent_setting(standing, kind) if kind else None
    if answer is None:
        return None
    if field["kind"] == "checkbox" and not field["options"] and field["type"] == "checkbox":
        return _converted(field, action="tick" if answer == "yes" else "off", category=kind)
    return _pick(field, menus, YES if answer == "yes" else NO, category=kind)


def _demographic(field, standing, menus=False):
    kind = demographic_kind(field)
    saved = (standing.get("demographic") or {}).get(kind or "")
    if not saved:
        return None
    return _pick(field, menus, DECLINE if saved == PREFER_NOT else (saved,), category="demografica")


def _salary(field, standing, role_key, menus=False):
    text = (standing.get("salary") or {}).get(role_key)
    label = _N(field["label"])
    if (not text or not (SALARY_TERMS.search(label) and EXPECTED.search(label)) or PRESENT.search(label)
            or not _only(re.sub(r"[^\w]+", " ", label), SALARY_TERMS, EXPECTED, SALARY_WORDS)):
        return None
    return _pick(field, menus, (text,), category="sueldo")


def _eligibility(field, answers, menus=False):
    """A rule-saved eligibility answer for the very question the page asks, when exactly one option equals it."""
    if field["kind"] not in CHOICE and not _menu(field, menus):
        return None
    for saved in reversed(answers):
        if saved.get("kind") == "choice" and _N(saved.get("question")) == _N(field["label"]):
            return _pick(field, menus, (str(saved.get("answer") or ""),), category="elegibilidad")
    return None


def apply(fields, decisions, standing, role_key, answers=(), company="", menus=False):
    """The plan with the left fields the saved answers cover turned into «regla» fills; the rest unchanged. The vetoes
    (AI use, legal texts, a label cut short) come before every conversion. `menus`: the page is a Workday one, whose own
    lists the browser chooses in by exact option text (see `_pick`)."""
    standing = clean(standing)
    out = []
    for field, decision in zip(fields, decisions):
        reason = decision.get("reason") if decision["action"] == "leave" else None
        found = None
        if reason and not field.get("cut") and not _vetoed(field["label"]):
            if reason in {"consentimiento", "desconocida"}:
                found = _consent(field, standing, reason, company, menus)
            elif reason == "demografica":
                found = _demographic(field, standing, menus)
            elif reason == "sueldo":
                found = _salary(field, standing, role_key, menus)

            if not found and reason in {"elegibilidad", "opcion", "desconocida"}:
                found = _eligibility(field, answers, menus)
        out.append(found or decision)
    return out


def conflicts(fields, decisions, answers, menus=False):
    """Labels where the plan already filled an ordinary saved answer and a window rule for the same question differs: the
    ordinary answer wins (Chrome's behaviour is unchanged) and the person is told, to keep one of them."""
    out = []
    for field, decision in zip(fields, decisions):
        if decision["action"] != "fill" or decision.get("origin"):
            continue
        for saved in answers:
            same = _N(saved.get("question")) == _N(field["label"])
            if same and (field["kind"] in CHOICE or _menu(field, menus)) and _N(saved.get("answer")) != _N(decision.get("value")):
                out.append(field["label"])
                break
    return out
