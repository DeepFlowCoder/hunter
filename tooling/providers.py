"""Model providers for the reviewed LLM calls: Anthropic (default) and DeepSeek.

The person chooses per use in Mi perfil (calificación, borradores, coaching,
preparación, perfil); the choice lives in second_reader's private state and everything
defaults to Anthropic with the models that were already in use. This module owns the
catalog (which company, which models, what each one costs), the Keychain
services and the transports. interview_coach.call_api remains the Anthropic
transport; the DeepSeek transport here mirrors its hardening one for one:
fixed endpoint, no redirects, bounded reads, redacted error fields, and the
same APIError type so callers keep their existing failure handling.
"""
import datetime as dt
import email.utils
import json
import urllib.error
import urllib.request

from tooling import claude_code, gmail_alerts, recordings as rec

# US$ per million tokens (input, output).
# Anthropic: verified 2026-12-21 against https://platform.claude.com/docs/en/about-claude/pricing
#   (base input for prompts up to 100K tokens on Haiku 5.5, standard output; CACHE_PRICES below from the same page).
# Opus 5.6, Sonnet 5.6 and Fable 5.2: verified 2027-01-01 against https://platform.claude.com/docs/en/about-claude/models/overview
#   (Fable 5.2 US$8 / US$40 and a cache read at 2.5% of input; Opus 5.6 and Sonnet 5.6 bill as their 5.5 predecessors).
# DeepSeek: verified 2026-12-27 against https://api-docs.deepseek.com/quick_start/pricing
#   (peak cache-miss input and peak output: the conservative rate, so the daily
#   budget never underestimates; off-peak and cache hits bill less).
# Review this table whenever changing a model; unknown prices block new budgeted calls.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00), "claude-opus-5-5": (4.00, 20.00),
          "claude-sonnet-5-6": (2.00, 10.00), "claude-opus-5-6": (4.00, 20.00), "claude-fable-5-2": (8.00, 40.00),
          "claude-haiku-4-5": (1.00, 5.00), "claude-sonnet-4-6": (3.00, 15.00),
          "deepseek-flash": (0.30, 1.20), "deepseek-v4-pro": (1.32, 3.96)}
# Anthropic prompt caching, US$ per million tokens (5-minute cache write, cache read): Opus 5.5 and Sonnet 5.5 read at
# 0.05x input, the others at 0.1x; every 5-minute write is 1.25x input. Models absent here bill cache writes at
# twice their input rate (the 1-hour write, the dearest) and reads at their input rate, so spend never runs low.
CACHE_PRICES = {"claude-haiku-5-5": (0.125, 0.01), "claude-sonnet-5-5": (2.50, 0.10), "claude-opus-5-5": (5.00, 0.20),
                "claude-sonnet-5-6": (2.50, 0.10), "claude-opus-5-6": (5.00, 0.20), "claude-fable-5-2": (10.00, 0.20),
                "claude-haiku-4-5": (1.25, 0.10), "claude-sonnet-4-6": (3.75, 0.30)}
CACHE_FIELDS = ("cache_creation_input_tokens", "cache_read_input_tokens")

DEEPSEEK_KEYCHAIN_SERVICE = "job-search-as-a-process.deepseek"
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"

PROVIDERS = {
    "anthropic": {
        "label": "Anthropic · Claude",
        "short": "Anthropic",
        "company": "Anthropic (EE. UU.)",
        "policy": "Por sus términos comerciales, Anthropic no usa lo que envías para entrenar modelos.",
        "keychain": (rec.KEYCHAIN_SERVICE, rec.KEYCHAIN_ACCOUNT),
        "models": ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-sonnet-5-6", "claude-opus-5-5", "claude-opus-5-6",
                   "claude-fable-5-2", "claude-haiku-4-5", "claude-sonnet-4-6"],
    },
    # The person's own Claude plan, reached only through the unmodified Claude Code program on their Mac
    # (claude_code.py): no key, no Keychain entry, no price per call. Models are Claude Code's aliases, never
    # Fable, which `claude -p` can bill as credits without asking. `uses` lists the only uses that accept it.
    "claude_plan": {
        "label": "Anthropic · tu suscripción de Claude",
        "short": "Anthropic (tu plan)",
        "company": "Anthropic (EE. UU.)",
        "policy": ("Anthropic, con tu plan, bajo sus términos de consumidor: Hunter no cobra por pregunta y gasta del "
                   "límite incluido de tu plan; si tu cuenta tiene el «uso adicional» encendido, Claude puede cobrar créditos al "
                   "acabarse, algo que Hunter no puede leer, así que, mientras no pueda comprobarlo, no envía preguntas. Un ajuste de tu cuenta de Claude decide si lo enviado entrena modelos. "
                   "Hunter solo lanza tu programa Claude Code, sin modificarlo; nunca pide, lee ni guarda tu sesión."),
        "keychain": None,
        "uses": ("asistente", "perfil", "calificacion", "correo"),
        "models": list(claude_code.MODELS),
    },
    "deepseek": {
        "label": "DeepSeek",
        "short": "DeepSeek",
        "company": "DeepSeek (Hangzhou, China)",
        "policy": ("Otra empresa, otra ley: tus textos se procesan y se almacenan en servidores en China y, "
                   "según su política de privacidad, DeepSeek puede usarlos para entrenar sus modelos salvo "
                   "que pidas lo contrario. Elige por uso qué te parece aceptable."),
        "keychain": (DEEPSEEK_KEYCHAIN_SERVICE, "api-key"),
        "models": ["deepseek-flash", "deepseek-v4-pro"],
    },
}


# One owner for how each model shows up in Ajustes: its real name, a tradeoff tag and one line. `successor` marks a
# model from an older generation and the newer one that replaces it; models without it are current.
CATALOG = {
    "claude-haiku-5-5": {"name": "Haiku 5.5", "tag": "Rápido y barato",
                         "line": "Lee mucho por poco; escribe con menos matiz."},
    "claude-sonnet-5-5": {"name": "Sonnet 5.5", "tag": "Equilibrado", "successor": "claude-sonnet-5-6",
                          "line": "Buen criterio y buena escritura a precio medio."},
    "claude-sonnet-5-6": {"name": "Sonnet 5.6", "tag": "Equilibrado",
                          "line": "Buen criterio y buena escritura a precio medio."},
    "claude-opus-5-5": {"name": "Opus 5.5", "tag": "El más cuidadoso", "successor": "claude-opus-5-6",
                        "line": "Para lo que más pesa; el más lento y caro."},
    "claude-opus-5-6": {"name": "Opus 5.6", "tag": "El más cuidadoso",
                        "line": "Para lo que más pesa; lento y caro. Exige que tu cuenta conserve lo enviado 30 días."},
    # Offered only where the person reads the result before anything is sent, and never as a factory model (`uses`).
    "claude-fable-5-2": {"name": "Fable 5.2", "tag": "El más capaz y caro", "uses": ("cv", "borradores"),
                         "line": "Para el CV y los borradores, con tu clave: US$8 de entrada y US$40 de salida por millón de tokens."},
    "claude-haiku-4-5": {"name": "Haiku 4.5", "tag": "Anterior", "successor": "claude-haiku-5-5",
                         "line": "Generación pasada; cuesta más que Haiku 5.5."},
    "claude-sonnet-4-6": {"name": "Sonnet 4.6", "tag": "Anterior", "successor": "claude-sonnet-5-6",
                          "line": "Generación pasada; cuesta más que Sonnet 5.6."},
    "sonnet": {"name": "Sonnet", "tag": "Equilibrado",
               "line": "Con tu suscripción: buen criterio y buena escritura, dentro del límite de tu plan."},
    "opus": {"name": "Opus", "tag": "El más cuidadoso",
             "line": "Con tu suscripción: el que más razona; gasta más de tu límite."},
    "haiku": {"name": "Haiku", "tag": "Rápido",
              "line": "Con tu suscripción: el más ligero para tu límite."},
    "deepseek-flash": {"name": "DeepSeek Flash", "tag": "Muy barato",
                       "line": "Tus textos se guardan en China y pueden entrenar sus modelos."},
    "deepseek-v4-pro": {"name": "DeepSeek V4 Pro", "tag": "Barato y capaz",
                        "line": "Tus textos se guardan en China y pueden entrenar sus modelos."},
}


def model_name(model):
    return CATALOG.get(model, {}).get("name", model)


def successor(model):
    """The newer model that replaces an older one, or None."""
    return CATALOG.get(model, {}).get("successor")

# What each use sends and a typical token size, only to show an estimated cost
# per use next to each option. Real billing is computed from uso.jsonl tokens.
USES = {
    "calificacion": {
        "name": "Calificar vacantes", "does": "Evalúa cada vacante contra tus perfiles y cita la vacante.", "unit": "por vacante",
        "data": "la descripción de la vacante y lo que dicen tus perfiles sobre puestos, nivel, habilidades, sectores, "
                "descalificadores, tus listas de encaje (lo que marcas con * va como «principal») y tu punto ideal de trabajo nuevo, "
                "sin tus datos de contacto (van como [phone], [email]…); al leer un enlace sin datos estructurados, también el texto público "
                "de esa página; nunca el lugar ni el sueldo de tus perfiles (la app los compara en tu Mac), tu CV, contactos, "
                "notas ni grabaciones",
        "tokens": (4000, 1500),
    },
    "borradores": {
        "name": "Borradores", "does": "CV ajustado, nota y mensajes.", "unit": "por borrador",
        "data": "la vacante, tu CV maestro y tus historias del banco, sin tu nombre completo ni tus datos de contacto (van como [phone], [email]…)",
        "tokens": (12000, 4000),
    },
    "cv": {
        "name": "CV completo", "does": "Tu CV desde el maestro.", "unit": "por CV",
        "data": "tu CV maestro con números de línea, la variante como guía de énfasis y, si lo pides desde una vacante, "
                "su descripción; sin tu nombre completo ni tus datos de contacto (van como [phone], [email]…); "
                "nunca historias del banco, contactos, notas ni rutas",
        "tokens": (8000, 3000),
    },
    "coaching": {
        "name": "Revisar entrevistas", "does": "Tu transcripción, sin nombres.", "unit": "por entrevista",
        "data": "la transcripción sin nombres que revisaste, el resumen, los comentarios locales y tus historias, todo sin "
                "nombres, datos de contacto ni enlaces (van entre corchetes, como [PRIVADO] o [enlace omitido])",
        "tokens": (45000, 1800),
    },
    "perfil": {
        "name": "Conversación de perfil con Hunter", "does": "Hunter te contesta con su voz y anota lo que confirmes.",
        "unit": "por respuesta",
        "data": "lo que escribes en la conversación, la memoria de Hunter (las notas que confirmaste), tu CV maestro "
                "sin tu nombre completo ni tus datos de contacto (van como [phone], [email]…) y los últimos turnos "
                "de esta visita; nunca tu correo ni tu teléfono. «Armar mis listas» usa la misma elección con solo "
                "tus respuestas 1 a 5. Tu perfil público envía tus notas sobre cómo te presentas, qué buscas, tu nivel, tus fortalezas y lo que quieres aprender, y tu CV maestro "
                "sin datos de contacto; nunca tu nombre completo, ciudad, sueldo, correo ni teléfono",
        "tokens": (4500, 500),
        "data_plan": "lo mismo que con una clave, enviado por tu programa Claude Code: lo que escribes en la conversación, "
                     "las notas que confirmaste, tu CV maestro sin datos de contacto y los últimos turnos de esta visita; "
                     "nunca tu correo ni tu teléfono. Va sin consultas: el programa no puede pedir nada más a Hunter",
    },
    "asistente": {
        "name": "Agente en la tarjeta", "does": "Contesta tus peticiones sobre una vacante y propone el siguiente paso.",
        "unit": "por petición",
        "data": "lo que escribes en la tarjeta, los últimos turnos de esa conversación y, solo si el agente lo pide, el "
                "texto de esa vacante con su empresa y puesto, tu CV maestro sin tu nombre completo ni tus datos de "
                "contacto (van como [phone], [email]…) y las historias de tu banco que encajan; nunca correos, notas sobre "
                "personas, grabaciones de entrevistas ni los nombres de tus contactos",
        # A typical request is three calls (15,000 tokens in, 2,000 out, reasoning included); see agente_key.py.
        "tokens": (15000, 2000),
    },
    "formulario": {
        "name": "Agente del formulario", "does": "Llena las preguntas de una solicitud que las reglas fijas no reconocen, con lo que ya guardaste.",
        "unit": "por formulario", "unmeasured": True,
        "data": "las preguntas y opciones de los controles que las reglas dejaron sin llenar, el tema que Hunter les asignó y los nombres "
                "de tus datos y de tus respuestas guardadas (solo el nombre del dato o «tu respuesta guardada», nunca su texto), sin tus datos "
                "de contacto (van como [phone], [email]…); nunca el valor de tus datos, preguntas demográficas, de sueldo, "
                "de consentimiento ni «¿usaste IA?», tu CV, correos ni contactos. No navega, no escribe texto propio ni envía la solicitud",
        # An assumed typical size (four requests over a 20-control outline), never shown as a price ("unmeasured") and never the
        # spend ceiling: `agente_key.reserve` prices the loop's worst case before the key is read.
        "tokens": (12000, 800),
    },
    "negociacion": {
        "name": "Redactar la contraoferta", "does": "Pone en palabras el mensaje; las cifras las pone Hunter.",
        "unit": "por borrador",
        "data": "qué términos de la oferta confirmaste (sueldo base, bono, aguinaldo, vacaciones) y qué eliges pedir, sin ninguna "
                "cifra: el modelo escribe el texto con marcas y tu Mac pone cada cifra; nunca el correo de la oferta, el nombre "
                "de la empresa o del puesto, tu nombre, CV, contactos ni notas",
        "tokens": (3500, 1300),
    },
    "correo": {
        "name": "Leer correos de tu proceso", "does": "Lee qué dice cada correo de una postulación o de un reclutador; Hunter comprueba cada cita.",
        "unit": "por correo",
        "data": "el asunto y el inicio del texto (hasta 4,000 caracteres) de los correos de empresas de tu búsqueda y de los "
                "mensajes de reclutadores que LinkedIn copia a Gmail, sin tus datos de contacto, sin enlaces ni códigos; nunca "
                "tus otros correos, adjuntos, contactos ni notas",
        "tokens": (2000, 350),
    },
    "preparacion": {
        "name": "Preparar entrevistas", "does": "Preguntas probables e historias.", "unit": "por preparación",
        "data": "la descripción de la vacante y tu banco completo (historias, preguntas y casos) y, si los agregaste, los consejos "
                "que pegaste y el texto de la página de la empresa, sin tu nombre completo ni tus datos de contacto (van como "
                "[phone], [email]…); nunca tu CV, contactos, notas, resúmenes ni grabaciones",
        "tokens": (20000, 2500),
    },
}


def credit(provider):
    """The name a reading or send is credited to: the model family for Anthropic, the company otherwise."""
    return "Claude" if provider in (None, "", "anthropic") else PROVIDERS.get(provider, {}).get("short", "el modelo")


def model_label(provider, model):
    """«Claude Opus 5.5»: a model by its name and who makes it, never by its technical id."""
    name, who = model_name(model) or "", credit(provider)
    return name if name.startswith(who) else f"{who} {name}"


def accepts(provider, use):
    """Whether `provider` may serve `use`: a provider without a `uses` list serves every use."""
    return provider in PROVIDERS and use in PROVIDERS[provider].get("uses", USES)


def offers(provider, model, use):
    """Whether `model` of `provider` may be chosen for `use`: a model with its own `uses` in the catalog serves only those."""
    return accepts(provider, use) and use in CATALOG.get(model, {}).get("uses", USES)


# Models whose API answers 400 unless the account keeps what it sends for 30 days (the data-retention requirement).
RETENTION_30_DAYS = ("claude-opus-5-6", "claude-fable-5-2")
# The effort each use fixes, by use: absent means the request sends none and the model's own default applies.
EFFORT = {}
# The efforts a saved choice may carry (second_reader.set_selection): only the one "Comparar modelos" measures.
EFFORT_CHOICES = ("high",)
# Response ceiling in tokens by (use, model); absent means `DEFAULT_OUTPUT`, the 8,000 of every use today. Raise a
# value only from what "Medir la redacción" measures; tooling/caso.py's worst case keeps its own constants.
DEFAULT_OUTPUT = 8000
OUTPUT_CEILING = {}


def effort(use):
    return EFFORT.get(use)


def output_ceiling(use, model):
    return OUTPUT_CEILING.get((use, model), DEFAULT_OUTPUT)


def case_reserve(model):
    """US$ a case (CV, note and answers) reserves with `model` at the typical sizes of `USES` and the full output
    ceiling, the way tooling/caso.py's worst case is built; None when the model is unpriced."""
    price = PRICES.get(model)
    if price is None:
        return None
    write = CACHE_PRICES.get(model, (2 * price[0],))[0]
    steps = ("cv", "borradores", "borradores")
    return sum(USES[u]["tokens"][0] * max(price[0], write) + DEFAULT_OUTPUT * price[1] for u in steps) / 1e6


def uses_key(provider):
    return PROVIDERS[provider]["keychain"] is not None


def known(provider, model):
    return provider in PROVIDERS and model in PROVIDERS[provider]["models"]


def cost(model, usage):
    """US$ of one call from the tokens its answer reported (a usage dict or a uso.jsonl line): uncached input,
    output, cache writes and cache reads. None when the model is unpriced."""
    price = PRICES.get(model)
    if price is None:
        return None
    write, read = CACHE_PRICES.get(model, (2 * price[0], price[0]))
    tokens = [int(usage.get(name) or 0) for name in ("input_tokens", "output_tokens", *CACHE_FIELDS)]
    return sum(n * rate for n, rate in zip(tokens, (*price, write, read))) / 1e6


def estimate(use, provider, model):
    """Estimated US$ of one call of `use` with `model`, or None when unpriced."""
    price = PRICES.get(model)
    if provider == "claude_plan":
        return 0.0
    if price is None or use not in USES:
        return None
    input_tokens, output_tokens = USES[use]["tokens"]
    return (input_tokens * price[0] + output_tokens * price[1]) / 1e6


def _coach():
    from tooling import interview_coach
    return interview_coach


class Key(str):
    """A key as read from the Keychain, naming the provider it belongs to. Every transport refuses a Key for another
    provider (`_owned_by`), so a provider chosen in Ajustes between reading a key and sending cannot carry one
    company's key to the other."""

    provider: str

    def __new__(cls, secret, provider):
        key = super().__new__(cls, secret)
        key.provider = provider
        return key


def _owned_by(key, provider):
    """Refuse a Key read for another provider before any byte leaves; a plain string names none."""
    owner = getattr(key, "provider", None)
    if owner is not None and owner != provider:
        raise _coach()._provider_error("key_mismatch", "La clave leída es de otro proveedor.", provider)


def api_key(provider, keychain=None):
    """The person's own key for one provider as a Key, read only at the moment of an approved send."""
    if provider == "anthropic":
        return Key(_coach().api_key(keychain), provider)  # keeps the single Anthropic reader and its tests
    if not uses_key(provider):
        raise ValueError("Esta opción no usa clave de API.")
    service, account = PROVIDERS[provider]["keychain"]
    try:
        store = keychain or gmail_alerts.Keychain(service=service)
        key = store.get(account)
    except gmail_alerts.GmailError:
        raise ValueError(f'No pude leer la clave de {PROVIDERS[provider]["company"]} del Llavero. '
                         'No se envió texto.') from None
    if not key:
        raise _coach().NoKey(f'Falta tu clave de {PROVIDERS[provider]["company"]} en el Llavero; '
                             'guárdala desde Mi perfil.')
    return Key(key, provider)


def save_key(provider, secret):
    """Store a key from the app's own form; the secret never touches a file."""
    if provider not in PROVIDERS:
        raise ValueError("Proveedor desconocido.")
    if not uses_key(provider):
        raise ValueError("Esta opción no usa clave de API.")
    service, account = PROVIDERS[provider]["keychain"]
    try:
        gmail_alerts.Keychain(service=service).set(account, (secret or "").strip())
    except gmail_alerts.GmailError:
        raise ValueError("No pude guardar la clave en el Llavero; no se guardó en ningún otro lado.") from None


def delete_key(provider):
    if provider not in PROVIDERS:
        raise ValueError("Proveedor desconocido.")
    if not uses_key(provider):
        raise ValueError("Esta opción no usa clave de API.")
    service, account = PROVIDERS[provider]["keychain"]
    try:
        gmail_alerts.Keychain(service=service).delete(account)
    except gmail_alerts.GmailError:
        raise ValueError("No pude borrar la clave del Llavero.") from None


ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


def _exchange(request, text, key, opener, timeout, company, service):
    """One bounded JSON round trip with the hardening of the single-shot transports: no redirects, a 256 KB read,
    error fields stripped of the key and of every word of `text`, and the same APIError type for every failure."""
    coach = _coach()
    try:
        open_request = opener or urllib.request.build_opener(coach.NoRedirect()).open
        with open_request(request, timeout=timeout) as response:
            content = json.loads(response.read(256000))
        if not isinstance(content, dict):
            raise ValueError
        return content
    except urllib.error.HTTPError as error:
        try:
            with error:
                body = json.loads(error.read(16000))
            fields = body.get("error", {}) if isinstance(body, dict) else {}
            if not isinstance(fields, dict):
                fields = {}
        except (ValueError, OSError):
            fields = {}
        message = coach._safe_error_field(fields.get("message") or fields.get("type"), text, key) \
            or "Respuesta HTTP sin detalle legible."
        failure = coach.APIError("http", message, status=error.code,
                                 error_type=coach._safe_error_field(fields.get("type") or fields.get("code"), text, key),
                                 company=company, service=service)
        try:
            seconds = float(error.headers.get("Retry-After") or "") if error.headers else 0
        except (ValueError, TypeError):
            seconds = 0
        if seconds > 0:
            failure.details["retry_after"] = min(seconds, 86400)
        raise failure from None
    except (TimeoutError, urllib.error.URLError, OSError) as error:
        timed_out = isinstance(getattr(error, "reason", error), TimeoutError)
        raise coach.APIError("timeout" if timed_out else "network",
                             "Se agotó el tiempo de espera." if timed_out else
                             f"No se pudo conectar con {service} (red, DNS o TLS).",
                             company=company, service=service) from None
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise coach.APIError("invalid_response", f"{service} devolvió una respuesta que no pude leer.",
                             company=company, service=service) from None


def tool_payload(history, tools, *, provider, model, system, max_tokens, last=False):
    """The request body of one tool-loop step on either wire format: what is sent and what the spend guard measures."""
    if provider == "anthropic":
        messages = []
        for m in history:
            if m["role"] == "user":
                messages.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                messages.append({"role": "assistant", "content": m["raw"]})
            else:
                messages.append({"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": r["id"], "content": r["text"], "is_error": bool(r["error"])}
                    for r in m["results"]]})
        payload = {"model": model, "max_tokens": max_tokens, "system": system, "messages": messages,
                   "tools": [{"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]}
                             for t in tools]}
        if last:
            payload["tool_choice"] = {"type": "none"}
        return payload
    if provider == "deepseek":
        messages = [{"role": "system", "content": system}]
        for m in history:
            if m["role"] == "user":
                messages.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                messages.append(m["raw"])
            else:
                messages += [{"role": "tool", "tool_call_id": r["id"], "content": r["text"]} for r in m["results"]]
        payload = {"model": model, "max_tokens": max_tokens, "messages": messages,
                   "tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                               "parameters": t["inputSchema"]}} for t in tools]}
        if last:
            payload["tool_choice"] = "none"
        return payload
    raise ValueError("Proveedor desconocido.")


def call_tools(history, tools, key, opener=None, *, provider, model, system, max_tokens, timeout=60,
               usage=None, last=False):
    """One step of a tool loop on either wire format -> {"text", "calls": [{"id", "name", "args"}], "raw"}.

    `history` is neutral: {"role": "user", "text"}, {"role": "assistant", "raw"} (what this function returned, sent
    back untouched so a model's own reasoning blocks stay valid) and {"role": "tool", "results": [{"id", "text",
    "error"}]}. `tools` are {"name", "description", "inputSchema"}. `last` forbids more tool calls, so the loop's final
    step always ends in text. No reasoning or temperature setting is sent: Sonnet 5.5 and Opus 5.5 reject a forced
    tool choice and cannot switch reasoning off."""
    coach = _coach()
    _owned_by(key, provider)
    question = next((m["text"] for m in history if m["role"] == "user"), "")
    payload = tool_payload(history, tools, provider=provider, model=model, system=system, max_tokens=max_tokens, last=last)
    if provider == "anthropic":
        request = urllib.request.Request(ANTHROPIC_URL, data=json.dumps(payload).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "x-api-key": key,
                                                  "anthropic-version": "2023-06-01"})
        company, service = "Anthropic", "Claude"
    else:
        request = urllib.request.Request(DEEPSEEK_URL, data=json.dumps(payload).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        company, service = "DeepSeek", "DeepSeek"
    content = _exchange(request, question, key, opener, timeout, company, service)
    try:
        if provider == "anthropic":
            if isinstance(content.get("usage"), dict) and usage is not None:
                usage.update({"input_tokens": content["usage"].get("input_tokens"),
                              "output_tokens": content["usage"].get("output_tokens")})
            if content.get("stop_reason") in {"max_tokens", "refusal"}:
                raise coach.stop_error(content["stop_reason"])
            blocks = content["content"]
            text = "\n".join(b["text"] for b in blocks if b.get("type") == "text")
            calls = [{"id": b["id"], "name": b["name"], "args": b.get("input") if isinstance(b.get("input"), dict) else {}}
                     for b in blocks if b.get("type") == "tool_use"]
            raw = blocks
        else:
            if isinstance(content.get("usage"), dict) and usage is not None:
                usage.update({"input_tokens": content["usage"].get("prompt_tokens"),
                              "output_tokens": content["usage"].get("completion_tokens")})
            choice = content["choices"][0]
            if choice.get("finish_reason") in {"length", "content_filter"}:
                raise ValueError("incomplete")
            raw = choice["message"]
            text = (raw.get("content") or "").strip()
            calls = []
            for c in raw.get("tool_calls") or []:
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                except ValueError:
                    args = {}
                calls.append({"id": c["id"], "name": c["function"]["name"], "args": args if isinstance(args, dict) else {}})
    except coach.APIError:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise coach.APIError("invalid_response", f"{service} devolvió una respuesta incompleta o que no pude leer.",
                             company=company, service=service) from None
    return {"text": text.strip(), "calls": calls, "raw": raw}


def call(text, key, opener=None, *, provider="anthropic", **kwargs):
    """Dispatch one reviewed call to the chosen provider; kwargs are call_api's."""
    _owned_by(key, provider)
    if provider == "anthropic":
        # Omit opener when unset: substitutes of call_api take (text, key, **kw)
        # and may forward an opener positionally themselves.
        transport = _coach().call_api
        return transport(text, key, opener, **kwargs) if opener is not None else transport(text, key, **kwargs)
    if provider == "deepseek":
        return _call_deepseek(text, key, opener, **kwargs)
    raise ValueError("Proveedor desconocido.")


def _call_deepseek(text, key, opener=None, *, system, max_tokens, schema=None, timeout=90,
                   model=None, usage=None, cache=(), effort=None):
    """DeepSeek's OpenAI-compatible chat endpoint, with call_api's hardening.

    `cache` (call_api's prompt-cache cuts) and `effort` are ignored: DeepSeek caches repeated prefixes on its own.

    There is no server-side JSON-schema mode: with a schema the answer is asked
    for as a JSON object and the schema travels inside the system prompt; the
    guarantee stays where it already was, the code-side validation and the
    quote checks, and a truncated or filtered answer is an error.
    """
    coach = _coach()
    if not model:
        raise ValueError("DeepSeek necesita un modelo concreto.")
    if schema:
        system = (system + "\n\nResponde únicamente con un objeto json válido, sin texto alrededor, que cumpla "
                  "este esquema json: " + json.dumps(schema, ensure_ascii=False))
    payload = {"model": model, "max_tokens": max_tokens,
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}]}
    if schema:
        payload["response_format"] = {"type": "json_object"}
    request = urllib.request.Request(DEEPSEEK_URL, data=json.dumps(payload).encode(), method="POST",
                                     headers={"Content-Type": "application/json",
                                              "Authorization": "Bearer " + key})
    try:
        open_request = opener or urllib.request.build_opener(coach.NoRedirect()).open
        with open_request(request, timeout=timeout) as response:
            content = json.loads(response.read(256000))
        if usage is not None and isinstance(content.get("usage"), dict):
            usage.update({"input_tokens": content["usage"].get("prompt_tokens"),
                          "output_tokens": content["usage"].get("completion_tokens")})
        choice = (content.get("choices") or [{}])[0]
        if schema and choice.get("finish_reason") in {"length", "content_filter"}:
            raise coach.APIError("invalid_response", "La respuesta quedó incompleta: " + choice["finish_reason"],
                                 company="DeepSeek", service="DeepSeek")
        answer = ((choice.get("message") or {}).get("content") or "").strip()
        if not answer:
            raise coach.APIError("invalid_response", "DeepSeek no devolvió texto.",
                                 company="DeepSeek", service="DeepSeek")
        return answer
    except urllib.error.HTTPError as error:
        try:
            with error:
                body = json.loads(error.read(16000))
            fields = body.get("error", {}) if isinstance(body, dict) else {}
            if not isinstance(fields, dict):
                fields = {}
        except (ValueError, OSError):
            fields = {}
        message = coach._safe_error_field(fields.get("type"), text, key) or "Respuesta HTTP sin detalle legible."
        error_type = coach._safe_error_field(fields.get("code"), text, key)
        failure = coach.APIError("http", message, status=error.code, error_type=error_type,
                                 company="DeepSeek", service="DeepSeek")
        retry_after = error.headers.get("Retry-After") if error.headers else None
        try:
            seconds = float(retry_after or "")
        except (ValueError, TypeError):
            try:
                seconds = (email.utils.parsedate_to_datetime(retry_after or "")
                           - dt.datetime.now(dt.timezone.utc)).total_seconds()
            except (ValueError, TypeError, OverflowError):
                seconds = 0
        if seconds > 0:
            failure.details["retry_after"] = min(seconds, 86400)
        raise failure from None
    except coach.APIError:
        raise
    except (TimeoutError, urllib.error.URLError, OSError) as error:
        reason = getattr(error, "reason", error)
        timed_out = isinstance(reason, TimeoutError)
        raise coach.APIError("timeout" if timed_out else "network",
                             "Se agotó el tiempo de espera." if timed_out else
                             "No se pudo conectar con DeepSeek (red, DNS o TLS).",
                             company="DeepSeek", service="DeepSeek") from None
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise coach.APIError("invalid_response", "DeepSeek devolvió una respuesta que no pude leer.",
                             company="DeepSeek", service="DeepSeek") from None
