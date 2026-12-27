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
required; a label too long to read whole; a menu whose options the server cannot see; free-text salary; and any page that
is not positively the role's own form (the door decides that). Eligibility is saved through `prefill.save_answer` with
origin «regla», which only this window reads.
"""
import re
import unicodedata

from tooling import prefill
from tooling.respuestas_datos import CONSENTS, DEFAULTS, DEMOGRAPHICS, MAX_TEXT, ORIGIN, PREFER_NOT, clean  # noqa: F401


def _N(text):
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


def _rx(*words):
    return re.compile(r"\b(?:" + "|".join(words) + r")\b")


# A legal text with its own consequences: no standing answer covers it, whatever else the label says.
LEGAL = _rx(r"arbitrat\w*", r"arbitraje", r"background", r"antecedentes", r"non ?compete", r"competencia", r"confidential\w*",
            r"confidencial\w*", r"nda", r"waive\w*", r"renuncio", r"indemnif\w*", r"credit check", r"drug", r"polygraph",
            r"biometric\w*", r"biometri\w*", r"employment agreement", r"at will", r"intellectual property")
NEGATED = _rx(r"do not", r"don't", r"dont", r"not", r"never", r"no", r"opt out", r"unsubscribe", r"decline",
              r"no quiero", r"no deseo", r"no acepto", r"sin")
CERTIFY = _rx(r"certif\w*", r"declar\w*", r"attest\w*", r"affirm\w*", r"warrant\w*", r"represent\w*", r"swear")
# A consent states an act of agreeing, receiving or being kept: a question about marketing experience is not one.
CONSENT_ACT = _rx(r"agree\w*", r"accept\w*", r"consent\w*", r"acknowledg\w*", r"authori[sz]\w*", r"allow\w*", r"permit\w*",
                  r"opt in", r"receiv(?:e|ing)", r"subscrib\w*", r"keep me", r"send me", r"contact me", r"notify me",
                  r"acepto", r"autorizo", r"recibir", r"suscrib\w*", r"deseo")
# An opt-in is the act of receiving, subscribing or being kept informed: agreeing to something else is not an opt-in, and
# «would you like to be in marketing» asks about a career, not about messages.
OPTIN_ACT = _rx(r"receiv(?:e|ing)", r"subscrib\w*", r"suscrib\w*", r"recibir", r"opt in", r"keep me", r"send me", r"contact me",
                r"notify me", r"be contacted", r"stay in touch")
# A type is named by its object (marketing, SMS, the talent community), never by a verb such as subscribe or contact me:
# the verbs only act on an object, which OPTIN_ACT checks, so «subscribe to updates about my application» names no type.
# Every word of a required consent's own statement: anything else in the label is a further obligation the person decides.
CONSENT_WORDS = _rx(r"i", r"we", r"have", r"read", r"and", r"accept", r"agree", r"acknowledge", r"consent", r"to", r"the", r"of",
                    r"use", r"my", r"our", r"that", r"understand", r"policy", r"policies", r"notice", r"statement", r"conditions",
                    r"data", r"processing", r"personal", r"information", r"terms", r"privacy", r"gdpr", r"he", r"leido", r"acepto",
                    r"la", r"el", r"los", r"las", r"de", r"y", r"politica", r"privacidad", r"terminos", r"condiciones", r"aviso",
                    r"mis", r"doy", r"consentimiento", r"tratamiento", r"datos", r"del", r"a", r"e", r"reconozco", r"entiendo")
# An opt-in states its permission from the start: an optional lead («I agree to») and then the act of receiving, subscribing or
# being kept informed. A question about the past or a purpose clause that mentions subscribing later is another statement.
OPTIN_LEAD = r"(?:(?:i|we|will you|would you|do you|can we|may we|yes|please|hereby|agree|agrees|consent|accept|opt in|authori[sz]e|would like|want|to|for|acepto|autorizo|deseo|quiero|si|y)\s+)*"
OPTIN_START = re.compile(r"^" + OPTIN_LEAD + r"(?:receiv(?:e|ing)|subscrib(?:e|ing)|be subscribed|be contacted|be notified|get|send me|keep me|"
                         r"contact me|notify me|stay in touch|opt in|recibir|suscrib\w*)\b")
DEMOGRAPHIC_WORDS = _rx(r"what", r"which", r"how", r"is", r"are", r"am", r"your", r"you", r"do", r"have", r"a", r"an", r"the", r"of",
                        r"please", r"select", r"choose", r"identify", r"yourself", r"as", r"self", r"identification", r"identity",
                        r"status", r"voluntary", r"optional", r"and", r"or", r"i", r"one", r"best", r"describes?",
                        r"cual", r"es", r"tu", r"eres", r"tienes", r"una", r"un", r"de", r"la", r"el", r"por", r"favor", r"selecciona",
                        r"estado", r"identidad", r"voluntario", r"opcional", r"y", r"o")
SALARY_WORDS = _rx(r"what", r"is", r"are", r"your", r"you", r"the", r"a", r"an", r"and", r"or", r"please", r"select", r"enter",
                   r"choose", r"range", r"ranges", r"annual", r"yearly", r"monthly", r"per", r"month", r"year", r"gross", r"base",
                   r"total", r"in", r"mxn", r"usd", r"currency", r"bracket", r"level", r"for", r"this", r"role", r"position",
                   r"job", r"cual", r"es", r"tu", r"rango", r"mensual", r"anual", r"bruto", r"neto", r"net")
# The rest of an opt-in's own statement («I would like to receive marketing emails from you»): anything outside these words
# and the type's own terms is another question or another obligation, which the person decides.
OPTIN_WORDS = _rx(r"would", r"will", r"you", r"your", r"keep", r"application", r"applications", r"like", r"me", r"us", r"from", r"about", r"by", r"via", r"on", r"in", r"for", r"with", r"be", r"keep",
                  r"may", r"can", r"also", r"yes", r"please", r"emails?", r"e mails?", r"mail", r"updates?", r"news", r"offers?",
                  r"messages?", r"communications?", r"comunicaciones", r"our", r"company", r"new", r"other", r"related", r"stay", r"touch",
                  r"informed", r"notified", r"opportunities", r"jobs?", r"roles?", r"openings?", r"positions?", r"future",
                  r"talent", r"community", r"pool", r"network", r"alerts?", r"promotions?", r"promotional", r"communications?",
                  r"correos?", r"novedades", r"ofertas", r"mensajes", r"quiero", r"me", r"gustaria", r"con", r"sobre", r"por",
                  r"nuestras?", r"nuestros?", r"empresa", r"futuras?", r"vacantes", r"oportunidades", r"informacion", r"informado")
# The things an opt-in may list after «and»: what is received, never what is done with the application.
OBJECT_WORDS = _rx(r"emails?", r"e mails?", r"mail", r"updates?", r"news", r"offers?", r"messages?", r"communications?", r"alerts?",
                   r"promotions?", r"promotional", r"opportunities", r"jobs?", r"roles?", r"openings?", r"positions?", r"correos?",
                   r"novedades", r"ofertas", r"mensajes", r"comunicaciones", r"oportunidades", r"vacantes", r"other", r"new", r"future")
TRUTH = re.compile(
    r"^(?:(?:i|we) )?(?:hereby )?(?:certify|declare|confirm|attest|affirm)(?: that)?(?: all)?(?: the)? "
    r"(?:information|answers|statements|details)(?: (?:(?:i|you) have )?(?:provided|given|entered|submitted))?"
    r"(?: (?:in|on|for))?(?: (?:this|my|the))?(?: job)?(?: (?:application|form))? (?:is|are) (?:true|accurate|correct|truthful)"
    r"(?: and (?:true|accurate|correct|complete|truthful))*(?: to the best of my knowledge)?$"
    r"|^certifico que (?:toda )?la informacion(?: proporcionada| de esta solicitud)? es (?:verdadera|veraz|cierta|correcta)"
    r"(?: y (?:completa|veraz|correcta))?$")
MARKETING_MESSAGES = re.compile(r"\bmarketing (?:e ?mails?|mail|messages?|communications?|updates?|offers?|materials?|news|content)\b|\bnewsletters?\b|"
                                r"\bpromotional\b|\bpromociones\b|\b(?:correos?|mensajes|comunicaciones|novedades|ofertas|boletin\w*) (?:de )?marketing\b")
MARKETING_ACT = re.compile(r"^" + OPTIN_LEAD + r"(?:receiv(?:e|ing)|subscrib(?:e|ing)|be subscribed|send me|opt in|recibir|suscrib\w*)\b")
# What a marketing opt-in may list after «and»: more messages of the same kind, never a job offer.
MARKETING_PARTS = _rx(r"e ?mails?", r"mail", r"updates?", r"news", r"offers?", r"messages?", r"communications?", r"alerts?", r"promotions?",
                      r"promotional", r"newsletters?", r"marketing", r"correos?", r"novedades", r"ofertas", r"mensajes", r"comunicaciones",
                      r"the", r"our", r"your", r"some", r"any", r"all", r"other", r"new", r"special", r"exclusive", r"y", r"de", r"to", r"me", r"us", r"from")
SMS_VIA = _rx(r"by", r"via", r"through")
# What an SMS permission may name as received: messages of the channel, never promotions, offers or news (marketing and the talent pool are saved apart).
SMS_OBJECT = _rx(r"updates?", r"messages?", r"alerts?", r"notifications?", r"texts?", r"notices?", r"reminders?", r"the", r"our", r"your", r"some", r"any", r"all", r"new", r"me", r"us", r"to", r"y", r"de")
SMS_TOPIC = _rx(r"my", r"your", r"the", r"application", r"applications", r"status", r"process", r"and", r"y", r"mi", r"solicitud", r"estado")
CHANNELS = (_rx(r"sms", r"text messages?", r"whatsapp", r"mensajes de texto", r"texting"), _rx(r"e ?mails?", r"mail", r"correos?"),
            _rx(r"calls?", r"phone", r"llamadas?"), _rx(r"push"))
CONSENT_TYPES = (
    ("sms", _rx(r"sms", r"text messages?", r"whatsapp", r"mensajes de texto", r"texting")),
    ("talent_pool", _rx(r"talent (?:community|pool|network)", r"future (?:\w+ )?(?:opportunities|openings|roles|positions)",
                        r"oportunidades futuras", r"vacantes futuras", r"job alerts?")),
    ("marketing", _rx(r"marketing", r"newsletter", r"promotional", r"promociones")),
    ("consent_required", _rx(r"privacy", r"privacidad", r"gdpr", r"terms", r"terminos", r"data processing",
                             r"tratamiento de (?:mis )?datos", r"consent to (?:the )?(?:processing|collection)")),
)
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
DECLINE = {_N(x) for x in (
    "Prefer not to say", "I prefer not to say", "Prefer not to answer", "I prefer not to answer",
    "I do not wish to answer", "I don't wish to answer", "I don't want to answer", "Decline to self identify",
    "I decline to self identify", "I do not want to answer", "Decline to answer",
    "Choose not to disclose", "I choose not to disclose", "Prefiero no decir", "Prefiero no responder",
    "Prefiero no contestar", "No deseo responder", "Rather not say")}
YES = {_N(x) for x in ("Yes", "Sí", "Si", "I agree", "Agree", "I consent", "I accept", "Accept", "Acepto", "I acknowledge")}
NO = {_N(x) for x in ("No", "I do not agree", "I disagree", "Disagree", "I do not consent", "Decline", "No acepto")}
EXPECTED = _rx(r"expected", r"desired", r"target", r"esperad\w*", r"deseado", r"pretension\w*", r"expectativas?", r"expectations?")
SALARY_TERMS = _rx(r"salar\w*", r"sueldo\w*", r"compensation", r"compensacion", r"remuneraci\w*", r"pay", r"expectativas? economicas?")
PRESENT = _rx(r"current", r"present", r"previous", r"last", r"actual", r"anterior")
CHOICE = {"select", "radio", "buttons"}  # a menu's options are drawn by the page and unseen here: never filled from a rule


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
# A name never holds a pronoun or a function word: «Us For A Fee» is capitalised words, not a company.
NOT_A_NAME = _rx(r"us", r"we", r"you", r"your", r"my", r"our", r"them", r"for", r"a", r"an", r"to", r"of", r"in", r"on", r"at", r"by",
                 r"and", r"or", r"plus", r"with", r"fee", r"free", r"charge", r"cost", r"paid")


def _sender(label, tail):
    """Whether the words after «from» are only who sends: the company itself or a capitalised name."""
    if tail in SELF_SENDERS:
        return True
    named = re.search(r"\bfrom\s+((?:[A-Z][\w&.'-]*\s+){0,3}[A-Z][\w&.'-]*)[\s*\u2731.!?:]*$", str(label))
    return bool(named) and _N(named.group(1)) == tail and not NOT_A_NAME.search(tail)


# The verbs of agreeing, apart from the act of receiving: an opt-in states at most one, before what it receives.
AGREE_VERBS = _rx(r"agree\w*", r"accept\w*", r"consent\w*", r"acknowledg\w*", r"authori[sz]\w*", r"allow\w*", r"permit\w*",
                  r"acepto", r"autorizo", r"deseo")


def _one_statement(sender):
    """An opt-in is one sentence: «agree to receive …». A second agreement («… and allow you to keep my application») or one
    after the receiving is another permission."""
    agrees = [m.start() for m in AGREE_VERBS.finditer(sender)]
    receiving = OPTIN_ACT.search(sender)
    return len(agrees) <= 1 and (not agrees or not receiving or agrees[0] < receiving.start())


def consent_kind(label, *, required=True):
    """Which saved type a consent's text belongs to, or None: the person decides a legal text, a negated sentence, one
    naming two types, an unknown one, and a required-consent box the page does not mark required."""
    text = _N(label)
    if LEGAL.search(text) or NEGATED.search(text):
        return None
    if TRUTH.match(text):
        return "certify_truth"
    if CERTIFY.search(text):
        return None
    tail = re.search(r"\bfrom ((?:\w+ ){0,3}\w+)$", text)  # who sends: a company name, a few words at the end
    sender = text[:tail.start()] if tail else text
    if tail and not _sender(label, tail.group(1)):
        return None  # «from us for a fee» is a condition, not a sender: the saved yes does not accept charges
    # The type is named by what is asked for, never by the sender: «from Example Marketing» says nothing about the object.
    kinds = {kind for kind, rx in CONSENT_TYPES if rx.search(sender)}
    # «from us and SMS alerts» asks for a second thing: a conjunction in the tail, or a type the sender part lacks, leaves it.
    if tail and (re.search(r"\b(?:and|or|plus|with|also|as|well|including|include|y|o|e|con)\b|[&+,/]", tail.group(1)) or any(rx.search(tail.group(1)) and k not in kinds for k, rx in CONSENT_TYPES)):
        return None
    # A channel only the part after «from» names («from us by phone») is a permission of its own, not a sender.
    if tail and any(rx.search(tail.group(1)) and not rx.search(sender) for rx in CHANNELS):
        return None
    # Mis datos saves one permission per channel: a sentence naming two channels anywhere, the part after «from» included, asks for two permissions.
    if sum(bool(rx.search(text)) for rx in CHANNELS) > 1:
        return None
    kind = next(iter(kinds)) if len(kinds) == 1 else None
    if kind and kind != "consent_required" and re.search(r"[.!?;:]\s+\w|\s[-\u2013\u2014]\s+\w", str(label).strip()):
        return None  # a second sentence is a second statement, and the saved yes covers one
    # A required consent names its own policy («Terms of Use and Data Processing»): the doing-something-with-my-data reading is only for opt-ins.
    if kind != "consent_required" and re.search(r"\b(?:keep|use|share|retain|store|reuse|forward|consider)\s+(?:\w+\s+){0,2}(?:applications?|information|data|details|profile|cv|resume)\b", sender):
        return None  # doing something with the application or the person's data is not receiving: «keep my application to receive marketing emails»
    if kind != "consent_required" and kind and (re.search(r"[()\[\]]", text) or re.search(r"\b(?:use|share|sell|disclose|process)\s+(?:\w+\s+){0,2}(?:information|data|details|profile|cv|resume)\b", sender)):
        return None  # an aside or a use of the person's data is a second permission
    act = MARKETING_ACT.match(sender)
    # The object is what the act receives; «about …» only gives its topic, so the type is told from the object alone.
    if kind == "marketing" and not (act and MARKETING_MESSAGES.search(re.split(r"\babout\b", sender[act.end():])[0]) and all(
            _only(re.split(r"\babout\b", part)[0], MARKETING_PARTS)  # «about new roles» is the topic of the messages, not another thing received
            for part in re.split(r"\b(?:and|or|plus|y|o)\b|[,&+/]", sender[act.end():]))):
        return None  # marketing must be what is received («receive marketing emails [and offers]»): not a job area, a request to be contacted, or a job offer added to the list
    # SMS: the object received (before «about») must itself name the SMS channel and hold only messages of that kind, and the topic
    # after «about» may only be the application: «about job offers» is the talent-pool permission saved apart, and «news about
    # WhatsApp» names the channel as a topic, not as the way it is sent.
    if kind == "sms":
        head, _, topic = sender.partition(" about ")
        if not (CHANNELS[0].search(head) and _only(topic, SMS_TOPIC) and all(
                _only(part, CONSENT_ACT, SMS_OBJECT, CHANNELS[0], CONSENT_WORDS, SMS_VIA)  # the act first: «notify me» is one phrase, «me» alone is not
                for part in re.split(r"\b(?:and|or|plus|y|o)\b|[,&+/]", head))):
            return None
    if kind and not CONSENT_ACT.search(text):
        return None
    # What follows «and» is only another thing to receive; a second clause («and use my application for other jobs») is another permission.
    if kind and kind != "consent_required" and any(
            re.search(r"\w", part) and not _only(part, OBJECT_WORDS, *(rx for _, rx in CONSENT_TYPES))
            for part in re.split(r"\b(?:and|or|plus|y|o)\b|[,&+/]", sender)[1:]):
        return None
    if kind and kind != "consent_required" and not (OPTIN_START.match(sender) and OPTIN_ACT.search(text) and _one_statement(sender)):
        return None
    if kind and kind != "consent_required" and not _only(sender, CONSENT_ACT, CONSENT_WORDS, OPTIN_WORDS, *(rx for _, rx in CONSENT_TYPES), *([SMS_TOPIC, SMS_VIA] if kind == "sms" else [])):
        return None
    if kind == "consent_required" and not (required and _only(text, CONSENT_WORDS)):
        return None
    return kind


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


def _vetoed(label):
    text = prefill._clean(label)
    return bool(LEGAL.search(_N(label)) or (prefill.AI_TERMS.search(text) and prefill.AI_USE.search(text)))


def _consent(field, standing, reason):
    marked = bool(field.get("required")) or str(field["label"]).rstrip().endswith(("*", "\u2731"))
    kind = consent_kind(field["label"], required=marked)
    if reason == "desconocida" and kind != "certify_truth":
        return None  # only the certification is recognised outside the plan's own consent words
    answer = consent_setting(standing, kind) if kind else None
    if answer is None:
        return None
    if field["kind"] == "checkbox" and not field["options"] and field["type"] == "checkbox":
        return _converted(field, action="tick" if answer == "yes" else "off", category=kind)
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
    if (not text or not (SALARY_TERMS.search(label) and EXPECTED.search(label)) or PRESENT.search(label)
            or not _only(re.sub(r"[^\w]+", " ", label), SALARY_TERMS, EXPECTED, SALARY_WORDS)):
        return None
    option = _option(field["options"], {_N(text)}) if field["kind"] in CHOICE else None
    return _converted(field, action="fill", value=option, category="sueldo") if option else None


def _eligibility(field, answers):
    """A rule-saved eligibility answer for the very question the page asks, when exactly one option equals it."""
    if field["kind"] not in CHOICE:
        return None
    for saved in reversed(answers):
        if saved.get("kind") == "choice" and _N(saved.get("question")) == _N(field["label"]):
            option = _option(field["options"], {_N(saved.get("answer"))})
            return _converted(field, action="fill", value=option, category="elegibilidad") if option else None
    return None


def apply(fields, decisions, standing, role_key, answers=()):
    """The plan with the left fields the saved answers cover turned into «regla» fills; the rest unchanged. The vetoes
    (AI use, legal texts, a label cut short) come before every conversion."""
    standing = clean(standing)
    out = []
    for field, decision in zip(fields, decisions):
        reason = decision.get("reason") if decision["action"] == "leave" else None
        found = None
        if reason and not field.get("cut") and not _vetoed(field["label"]):
            if reason in {"consentimiento", "desconocida"}:
                found = _consent(field, standing, reason)
            elif reason == "demografica":
                found = _demographic(field, standing)
            elif reason == "sueldo":
                found = _salary(field, standing, role_key)

            if not found and reason in {"elegibilidad", "opcion", "desconocida"}:
                found = _eligibility(field, answers)
        out.append(found or decision)
    return out


def conflicts(fields, decisions, answers):
    """Labels where the plan already filled an ordinary saved answer and a window rule for the same question differs: the
    ordinary answer wins (Chrome's behaviour is unchanged) and the person is told, to keep one of them."""
    out = []
    for field, decision in zip(fields, decisions):
        if decision["action"] != "fill" or decision.get("origin"):
            continue
        for saved in answers:
            same = _N(saved.get("question")) == _N(field["label"])
            if same and field["kind"] in CHOICE and _N(saved.get("answer")) != _N(decision.get("value")):
                out.append(field["label"])
                break
    return out
