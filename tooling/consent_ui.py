"""Claude y gastos as a table of consent: for each use of an AI, who receives data, what they read, what it costs and
whether it is on; and the one control of the daily cap, in dollars, which every other screen only shows.

Nothing here turns a use on. «Encender» is a link to the screen where that use is switched on, with its own
confirmation; «Apagar» is one click and posts to the routes that already existed.
"""
try:
    import agente_tarjeta
    import providers
    import second_reader
    import ui_text
    import voz
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import agente_tarjeta, providers, second_reader, ui_text, voz
    from tooling.ui_base import _e, _hidden

CAP_STEPS = (0.5, 1.0, 2.0, 5.0)  # the dollars the daily cap offers as one tap; «Otro» takes any other amount
# What each use reads, in one line the person sees without opening anything («Qué se envía» holds the whole list).
READS = {
    "calificacion": "la descripción de la vacante y lo que dicen tus perfiles; nunca tu lugar, tu sueldo ni tu CV",
    "borradores": "la vacante, tu CV maestro y tus historias, sin tu nombre completo ni tus datos de contacto",
    "cv": "tu CV maestro, sin tu nombre completo ni tus datos de contacto",
    "coaching": "la transcripción sin nombres que revisaste, su resumen y tus historias",
    "perfil": "lo que escribes en la conversación, las notas que confirmaste y tu CV maestro sin datos de contacto",
    "asistente": "lo que escribes en la tarjeta y, solo si el agente lo pide, la vacante, tu CV y tus historias",
    "preparacion": "la descripción de la vacante y tu banco de historias; nunca tu CV",
}
# Where each use that has a switch is turned on: the screen with its own confirmation. Uses not listed here are asked
# for one send at a time, at the button that sends.
ON_SCREEN = {"calificacion": "/ajustes/claude?evaluacion=1", "perfil": "/perfil/encuesta", "asistente": "/decidir"}


def is_on(use):
    """True or False for a use with a switch; None for a use that only sends when the person presses its button."""
    if use == "calificacion":
        return second_reader.enabled()
    if use == "perfil":
        return voz.any_activated()
    if use == "asistente":
        return agente_tarjeta.any_activated()
    return None


def state_chip(use):
    on = is_on(use)
    if on is None:
        return "<span class=chip>Solo si lo pides</span>"
    return "<span class=\"chip is-ok\">Encendido</span>" if on else "<span class=chip>Apagado</span>"


def consent_line(use, provider):
    """The line that is always visible under a use: the company that receives and what it reads."""
    company = providers.PROVIDERS[provider]["company"]
    return f"<p class=consent><b>{_e(company)}</b> recibe: {_e(READS[use])}.</p>"


def switch_html(csrf, use):
    """«Encender» (a link to its screen) while the use is off, «Apagar» (one click) for the evaluation while it is on;
    the voice and the card agent keep their own «Apagar» forms."""
    on = is_on(use)
    if on is None:
        return ""
    if not on:
        return f"<a class=\"btn t\" href=\"{_e(ON_SCREEN[use])}\">Encender</a>"
    if use == "calificacion":
        return (f"<form method=post action=/perfil/segundo-lector class=row>{_hidden(csrf, estado='off')}"
                "<button>Apagar la evaluación</button><span class=hint>Apagada: solo reglas por palabras clave.</span></form>")
    return ""


def limit_usd(budget=None):
    return float((budget or second_reader.shown_usage())["limit_usd"])


def cap_line(budget=None):
    """The cap where another screen names it: read-only, with the way to change it."""
    return f"Tope diario: {ui_text.usd(limit_usd(budget))} · <a href=/ajustes/claude#tope>Cambiar en Claude y gastos</a>"


def cap_html(csrf, budget):
    """The one place the daily cap is set: four steps in dollars and «Otro»; each posts to the budget route."""
    if budget.get("unreadable"):
        return ("<div class=cap id=tope><p>No pude leer tu archivo de presupuesto diario; hasta que se pueda leer no se hará "
                "ninguna llamada.</p></div>")
    limit = limit_usd(budget)
    steps = "".join(f"<button name=usd value={step:g} aria-pressed={'true' if abs(step - limit) < 0.005 else 'false'}"
                    f">{ui_text.usd(step)}</button>" for step in CAP_STEPS)
    return (f"<div class=cap id=tope><p><b>Tope diario: {ui_text.usd(limit)}</b> · hoy llevas {ui_text.usd(budget['usd'])}.</p>"
            f"<form class=row method=post action=/perfil/presupuesto>{_hidden(csrf)}<span role=group aria-label=\"Tope diario\" class=btnrow>{steps}</span></form>"
            f"<form class=row method=post action=/perfil/presupuesto>{_hidden(csrf)}"
            f"<label for=usd>Otro, en dólares (US$)</label><input id=usd type=number inputmode=decimal name=usd min=0 step=0.01 "
            f"value=\"{limit:.2f}\" required><button>Guardar</button></form>"
            "<p class=hint>Cero pausa nuevas lecturas, preparaciones y lo que preparas en Por enviar. Los borradores y CV que pides "
            "uno por uno y la revisión de entrevistas se cuentan en el gasto del mes, pero no consumen este tope.</p></div>")
