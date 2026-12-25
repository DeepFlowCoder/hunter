"""The request box inside an opportunity card, its activation screen and the routes that serve them.

`box_html` draws the box in a role's case (the home's En curso and Después, Decidir's Todas); `Views` owns
`GET /agente/activar`, `POST /agente/activar` and `POST /tarjeta/pedir`. The conversation lives in the session
(`agente_tarjeta.thread_for`), so a restart or closing the window forgets it. A proposal is drawn as a link or a form
to the route that already owns the step, so the box does nothing a screen would refuse. `pedir` runs outside the app
lock: the lock is taken only to find the role and, by the engine, to reserve and log the spend.
"""
import urllib.parse

try:
    import agente_tarjeta as agent
    import app_core as core
    import providers
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import agente_tarjeta as agent, app_core as core, providers
    from tooling.ui_base import _e, _hidden

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

LANES = ("curso", "despues", "todas")


def back_of(lane, key):
    """Where the box returns, built here from the lane and the role: a path the form carries is never trusted."""
    k = urllib.parse.quote(key, safe="")
    return f"/decidir?caso={k}" if lane == "todas" else f"/?carril={lane if lane in LANES else 'curso'}&k={k}"


def _usd(value):
    return "menos de 1 centavo" if value < 0.005 else f"≈ US${value:.2f}"


def _proposal(card, csrf, key):
    k = urllib.parse.quote(key, safe="")
    kind = card["kind"]
    if kind == "fecha":
        # The person's own hour, «(03:30 tu hora)», stays on one line: a phone would otherwise leave «hora)» alone.
        # No-break spaces, not a nowrap span: a button lays out each child as its own flex item.
        head, paren, mine = card["label"].rpartition(" (")
        label = _e(head + paren + mine.replace(" ", "\u00a0") if paren else card["label"])
        return (f"<form method=post action=/preparar/agenda>{_hidden(csrf, k=key, ronda=card['ronda'], fecha=card['fecha'], hora=card['hora'], zona=card['zona'])}"
                f"<button class=t>{label}</button></form>")
    query = f"?k={k}" + (f"&ronda={urllib.parse.quote(card['ronda'], safe='')}" if card.get("ronda") else "")
    href = card["href"] + ("" if card.get("plain") else query) + (f"#{card['anchor']}" if card.get("anchor") else "")
    return f"<a class=\"btn t\" href=\"{_e(href)}\">{_e(card['label'])}</a>"


CONSULTED = {"leer_vacante": "La vacante", "leer_cv_maestro": "Tu CV maestro", "leer_banco": "Tu banco de historias"}


def _turn_html(turn, csrf, key):
    """One turn in Conversación's chat: the person's words to the right, Hunter's answer in `.say-hunter`, the lookups
    as a faint line under it and, folded, exactly what the model received."""
    seen = "".join(f"<h4>{_e(label)}</h4><pre style=\"white-space:pre-wrap\">{_e(text)}</pre>" for label, text in turn["sent"])
    inner = "".join(f"<p>{_e(p)}</p>" for p in turn["paragraphs"]) or "<p class=hint>El modelo no dejó nada que pudiera mostrar.</p>"
    if turn["dropped"]:
        n = turn["dropped"]
        inner += (f"<p class=hint>Descarté {n} {'frase' if n == 1 else 'frases'} de la respuesta: llevaban una cifra, "
                  "un enlace o una etiqueta que no estaba en lo que se envió.</p>")
    if turn["proposals"]:
        inner += ("<div class=acts>" + "".join(_proposal(p, csrf, key) for p in turn["proposals"]) + "</div>"
                  "<p class=hint>Estos botones solo abren la pantalla de cada paso; ahí lo revisas y decides. "
                  "Hunter no guarda ni envía nada por sí solo.</p>")
    read = list(dict.fromkeys(CONSULTED[t] for t in turn["tools"] if t in CONSULTED))
    consulted = f"<p class=\"hint consulted\">Consultó: {_e(' · '.join(read))}</p>" if read else ""
    return (f"<div class=turn><p class=\"say me\">{_e(turn['person'])}</p>"
            f"<div class=say-hunter><p class=who>Hunter</p><div class=reply>{inner}</div></div>{consulted}"
            f"<details class=ver><summary>Ver lo que recibió {_e(turn['short'])}</summary>{seen}"
            f"<p class=hint>Esto salió a {_e(turn['company'])} ({_e(providers.model_name(turn['model']))}) con tu clave. Nada más.</p></details></div>")


def box_html(h, row, lane):
    """The request box of one role's card: the thread, the form, or why the box cannot answer."""
    csrf, key = h.sess["csrf"], row["key"]
    sel = agent.shown_selection()
    head = "<h3>Pídele algo a Hunter sobre esta vacante</h3>"
    if not providers.uses_key(sel["provider"]):
        return f"<details class=fold><summary>Pedirle algo a Hunter</summary>{head}<p class=warn>{_e(agent.plan_reason())}</p></details>"
    k = urllib.parse.quote(key, safe="")
    if not agent.activated(sel["provider"], sel["model"]):
        return (f"<details class=fold><summary>Pedirle algo a Hunter</summary>{head}"
                "<p>Escribes una petición sobre esta vacante (qué historia sirve para liderazgo, preparar la ronda técnica) y "
                "Hunter te contesta y te propone el siguiente paso; cada documento se redacta en su propia pantalla. "
                "Antes de empezar, activas el agente "
                "una vez y ves qué lee y quién lo recibe.</p>"
                f"<div class=acts><a class=\"btn t\" href=\"/agente/activar?k={k}&amp;carril={_e(lane)}\">Revisar y activar el agente</a></div></details>")
    thread = agent.thread_for(h.sess, key)
    turns = "".join(_turn_html(t, csrf, key) for t in thread.turns)
    failure = f"<p class=warn>{_e(thread.failure)} Lo que escribiste sigue abajo.</p>" if thread.failure else ""
    cost = agent.per_request(sel["provider"], sel["model"])
    form = (f"<form method=post action=/tarjeta/pedir>{_hidden(csrf, k=key, carril=lane)}"
            f"<label for=pedido-{_e(lane)}>Tu petición</label>"
            f"<textarea id=pedido-{_e(lane)} name=texto rows=3 maxlength={agent.MAX_REQUEST} required>{_e(thread.typed)}</textarea>"
            f"<div class=row><button class=\"btn t\">Pedir</button><span class=hint>Envía a {_e(sel['short'])} · "
            f"{_e(providers.model_name(sel['model']))} lo que lea para contestarte; cada petición cuesta "
            f"{_e(_usd(cost))}. Sin nombres de personas, por favor.</span></div></form>")
    forget = (f"<div class=row><form method=post action=/tarjeta/pedir>{_hidden(csrf, k=key, carril=lane, accion='olvidar')}"
              "<button class=btn>Borrar esta conversación</button></form></div>" if thread.turns else "")
    return (f"<details class=fold id=agente open><summary>Pedirle algo a Hunter</summary>{head}{turns}{failure}{form}{forget}"
            f"<p class=hint>La conversación vive solo en esta visita ({agent.TURNS} turnos, se olvida tras "
            f"{agent.IDLE_MINUTES} minutos sin usarla). <a href=/ajustes/claude>Cambiar el modelo o apagarlo en Ajustes</a></p></details>")


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/agente/activar", self.activar),
            rutas.Route("POST", "/agente/activar", self.activate),
            rutas.Route("POST", "/tarjeta/pedir", self.pedir, lock="own"),
        ]

    def __init__(self, app):
        self.app = app

    def _row(self, key):
        with self.app.lock:
            return core.find_row(key, self.app.targets_path)

    def activar(self, h):
        """The one-time screen: who receives what, at what cost, before any key is read."""
        row = self._row(h.q.get("k", ""))
        if row is None:
            return h._plain(404, "No encuentro esa vacante.")
        lane = h.q.get("carril", "curso")
        sel = agent.shown_selection()
        provider, back = providers.PROVIDERS[sel["provider"]], back_of(lane, row["key"])
        name = providers.model_name(sel["model"])
        if not providers.uses_key(sel["provider"]):
            body = (f"<h1>Agente en la tarjeta</h1><p class=warn>{_e(agent.plan_reason())}</p>"
                    f"<p><a href=/ajustes/claude>Elegir el modelo</a> · <a href=\"{_e(back)}\">Volver</a></p>")
            return h.page("/", "Agente en la tarjeta", body)
        each = agent.per_request(sel["provider"], sel["model"])
        cost = ("la app no tiene precio para este modelo y no lo usa" if each is None else
                f"cada petición cuesta {_usd(each)} (hasta ocho consultas y seis llamadas, dentro de tu presupuesto diario)")
        if each is None:
            action = "<p class=hint>Este modelo no tiene precio conocido, así que no se puede activar.</p>"
        elif not agent.has_key(sel["provider"]):
            # Switching on waits for a key: the way to save one comes first and there is no confirmation to give yet.
            action = (f"<div class=row><a class=\"btn p\" href=/ajustes/claude>Guardar mi clave de {_e(provider['short'])}</a>"
                      f"<a class=btn href=\"{_e(back)}\">Ahora no</a></div>"
                      "<p class=hint>Sin clave guardada no se puede encender el agente.</p>")
        else:
            action = (f"<form method=post action=/agente/activar>{_hidden(h.sess['csrf'], k=row['key'], carril=lane, proveedor=sel['provider'], modelo=sel['model'])}"
                      f"<label><input style=\"width:auto\" type=checkbox name=confirmo value=si required> "
                      f"Revisé lo que se enviará a {_e(provider['short'])}.</label>"
                      f"<div class=row><button class=\"btn p\">Activar el agente</button>"
                      f"<a class=btn href=\"{_e(back)}\">Ahora no</a></div></form>")
        body = (f"<h1>Agente en la tarjeta</h1><p class=sub>Escribes una petición sobre una vacante y Hunter contesta y "
                "propone; no guarda ni envía nada por su cuenta.</p>"
                "<div class=\"box act-box\"><dl class=act-rows>"
                "<div><dt>Lee</dt><dd>Lo que escribes en la tarjeta y, solo si el agente lo pide, la vacante, tu CV maestro sin "
                "datos de contacto y las historias de tu banco que encajan.</dd></div>"
                "<div><dt>Nunca sale</dt><dd>Tus correos, las grabaciones de tus entrevistas ni los nombres de tus contactos y el tuyo.</dd></div>"
                f"<div><dt>Lo recibe</dt><dd>{_e(provider['company'])}, {_e(name)}, con tu clave.</dd></div></dl>"
                "<details class=tap><summary>Cómo protege Hunter tus textos</summary>"
                f"<p>{_e(provider['policy'])}</p>"
                f"<p>Se lee, con tu clave del Llavero: {_e(providers.USES[agent.USE]['data'])}.</p>"
                "<p>Los correos, enlaces, teléfonos y los nombres de tus contactos y el tuyo se quitan de todo lo que sale. "
                "Un nombre que Hunter no conoce, en tu petición, en la vacante o en tus historias, sale tal como está escrito.</p>"
                f"<p>La clave se lee solo después de activar y en cada petición. Tope: {agent.MAX_TOOL_CALLS} herramientas por petición. "
                "Lo apagas en Ajustes → Claude y gastos, y cada respuesta trae «Ver lo que recibió el modelo».</p></details>"
                f"<p class=hint>{_e(cost[0].upper() + cost[1:])}.</p>"
                f"{action}</div>")
        h.page("/", "Agente en la tarjeta", body)

    def activate(self, h, form):
        sel = agent.shown_selection()
        row = self._row(form.get("k", ""))
        if row is None:
            return h._plain(404, "No encuentro esa vacante.")
        back = back_of(form.get("carril", ""), row["key"])
        try:
            if form.get("confirmo") != "si" or (form.get("proveedor"), form.get("modelo")) != (sel["provider"], sel["model"]):
                raise ValueError("Revisa de nuevo lo que se enviará y confirma antes de activar el agente.")
            with self.app.lock:
                agent.activate(sel["provider"], sel["model"], core._today())
            h._flash("ok", f"Agente activado con {sel['short']} · {providers.model_name(sel['model'])}.")
        except (ValueError, OSError) as exc:
            h._flash("err", str(exc))
        h._redirect(back)

    def pedir(self, h, form):
        """One request. The network runs outside the app lock; a failure keeps what the person typed."""
        row = self._row(form.get("k", ""))
        if row is None:
            return h._plain(404, "No encuentro esa vacante.")
        back = back_of(form.get("carril", ""), row["key"]) + "#agente"
        thread = agent.thread_for(h.sess, row["key"])
        if form.get("accion") == "olvidar":
            thread.turns, thread.failure, thread.typed = [], "", ""
            return h._redirect(back)
        try:
            agent.ask(row, form.get("texto", ""), thread, core._today(), lock=self.app.lock)
        except agent.Unavailable as exc:
            thread.failure, thread.typed = str(exc), (form.get("texto") or "")[:agent.MAX_REQUEST]
        h._redirect(back)
