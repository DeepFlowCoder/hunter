"""The form agent's own screen: the activation (one per provider and model), its switch and «Ver lo que recibió el modelo».

`GET /formulario/activar` shows who receives what and at what cost before any key is read; `POST /formulario/activar`
records the person's confirmation. The same screen lists the runs of this session with the content each request carried. The runs
themselves are asked by the form window (`formulario_ui`), never from this screen.
"""
from tooling import agente_formulario as agent, app_core as core, providers, rutas
from tooling.ui_base import _e, _hidden


def _run_html(record):
    seen = "".join(f"<h4>{_e(label)}</h4><pre style=\"white-space:pre-wrap\">{_e(text)}</pre>" for label, text in record["sent"])
    n = record["proposed"]
    return (f"<details class=ver><summary>Ver lo que recibió {_e(record['short'])} · {_e(record['at'])} · "
            f"{n} {'propuesta' if n == 1 else 'propuestas'} (Hunter decide y la página aplica cuáles se escriben)</summary>{seen}"
            f"<p class=hint>Cada intento de arriba se preparó para {_e(record['company'])} ({_e(providers.model_name(record['model']))}) con tu clave, "
            "con las instrucciones fijas y el contenido que se ve: tus datos ocultos, lo que respondió el modelo y lo que devolvió cada herramienta. "
            "Solo los marcados «respuesta recibida» tuvieron respuesta confirmada; uno «sin respuesta confirmada» pudo llegar o no si falló la red. "
            "Es el contenido que Hunter arma, no una copia de los bytes enviados.</p></details>")


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/formulario/activar", self.activar),
            rutas.Route("POST", "/formulario/activar", self.activate),
        ]

    def __init__(self, app):
        self.app = app

    def activar(self, h):
        sel = agent.shown_selection()
        provider, name = providers.PROVIDERS[sel["provider"]], providers.model_name(sel["model"])
        if not providers.accepts(sel["provider"], agent.USE) or not providers.uses_key(sel["provider"]):
            body = (f"<h1>Agente del formulario</h1><p class=warn>{_e(agent.plan_reason())}</p>"
                    "<p><a href=/ajustes/claude>Elegir el modelo</a></p>")
            return h.page("/perfil", "Agente del formulario", body)
        each = agent.per_run(sel["provider"], sel["model"])
        cost = ("la app no tiene precio para este modelo y no lo usa" if each is None else
                "todavía sin medición del gasto real de este agente. Antes de cada uso Hunter reserva el máximo de "
                f"{agent.MAX_TOOL_CALLS} herramientas y seis llamadas dentro de tu presupuesto diario, y el gasto real queda "
                "en Claude y gastos")
        on = agent.activated(sel["provider"], sel["model"])
        if on:
            action = "<p class=hint>Activado con este modelo. Lo apagas en Ajustes → Claude y gastos.</p>"
        elif each is None:
            action = "<p class=hint>Este modelo no tiene precio conocido, así que no se puede activar.</p>"
        elif not agent.has_key(sel["provider"]):
            action = (f"<div class=row><a class=\"btn p\" href=/ajustes/claude>Guardar mi clave de {_e(provider['short'])}</a></div>"
                      "<p class=hint>Sin clave guardada no se puede encender el agente.</p>")
        else:
            action = (f"<form method=post action=/formulario/activar>{_hidden(h.sess['csrf'], proveedor=sel['provider'], modelo=sel['model'])}"
                      f"<label><input style=\"width:auto\" type=checkbox name=confirmo value=si required> "
                      f"Revisé lo que se enviará a {_e(provider['short'])}.</label>"
                      "<div class=row><button class=\"btn p\">Activar el agente del formulario</button></div></form>")
        runs = "".join(_run_html(r) for runs in (agent.kept_runs(h.sid) if h.sess.get("via") != "phone" else []) for r in runs)
        body = ("<h1>Agente del formulario</h1><p class=sub>Llena las preguntas que las reglas de «Llenar en Hunter» no "
                "reconocen, solo con lo que ya guardaste. No envía la solicitud: tú revisas y pulsas Enviar. Al modelo sí van las preguntas y los nombres de tus datos, como dice abajo.</p>"
                "<div class=\"box act-box\"><dl class=act-rows>"
                "<div><dt>Lee</dt><dd>Las preguntas y opciones del formulario que las reglas dejaron sin llenar, el tema de cada una y los "
                "nombres de tus datos y de tus respuestas guardadas, sin tus datos de contacto.</dd></div>"
                "<div><dt>Nunca sale</dt><dd>El valor de tus datos, tu CV, tus correos, los nombres de tus contactos y el tuyo, y las preguntas "
                "de sueldo, demográficas, de consentimiento y «¿usaste IA?».</dd></div>"
                f"<div><dt>Lo recibe</dt><dd>{_e(provider['company'])}, {_e(name)}, con tu clave.</dd></div></dl>"
                "<details class=tap><summary>Cómo protege Hunter tus textos</summary>"
                f"<p>{_e(provider['policy'])}</p><p>Se lee, con tu clave del Llavero: {_e(providers.USES[agent.USE]['data'])}.</p>"
                "<p>El modelo solo puede nombrar una fuente de tus datos o una respuesta tuya del mismo tema que la pregunta; el valor "
                "lo pone Hunter. No puede abrir páginas, escribir texto propio, pasar al siguiente paso ni enviar.</p>"
                "<p>La clave se lee solo después de activar y de reservar el costo máximo. Cada ejecución guarda en esta visita "
                "el contenido que Hunter preparó y si hubo respuesta confirmada; no una copia de los bytes enviados.</p></details>"
                f"<p class=hint>{_e(cost[0].upper() + cost[1:])}.</p>{action}</div>"
                + (f"<div class=box><h3>Lo que recibió el modelo</h3>{runs}</div>" if runs else ""))
        h.page("/perfil", "Agente del formulario", body)

    def activate(self, h, form):
        sel = agent.shown_selection()
        try:
            if form.get("confirmo") != "si" or (form.get("proveedor"), form.get("modelo")) != (sel["provider"], sel["model"]):
                raise ValueError("Revisa de nuevo lo que se enviará y confirma antes de activar el agente.")
            if agent.per_run(sel["provider"], sel["model"]) is None or not agent.has_key(sel["provider"]):
                raise ValueError("Para activar el agente hace falta una clave guardada y un modelo con precio conocido.")
            with self.app.lock:
                agent.activate(sel["provider"], sel["model"], core._today())
            h._flash("ok", f"Agente del formulario activado con {sel['short']} · {providers.model_name(sel['model'])}.")
        except (ValueError, OSError) as exc:
            h._flash("err", str(exc))
        h._redirect("/formulario/activar")
