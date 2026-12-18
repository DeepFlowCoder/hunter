"""Hunter's voice on the profile conversation: the activation, one answer per message and the notes he proposes.

`memoria_ui.Views` calls these functions; the routes stay `/perfil/encuesta`'s. The activation is one per provider
and model and is kept apart from the memory (`voz.activate`); the answer's text, Hunter's lines and the proposed
notes live in the session only. A message is always written to the memory before `take_turn` runs, so a refusal or a
failure loses nothing: the page says why and carries on with the fixed question («Sí, anótalo» notes the words as
written). `take_turn` runs outside the app lock; only the memory and the state files are written inside it.
"""
try:
    import memoria
    import providers
    import voz
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import memoria, providers, voz
    from tooling.ui_base import _e, _hidden


def _state(h):
    return h.sess.setdefault("voz", {"turns": [], "follow": {}, "reply": None, "fallback": None})


def _cents(value):
    return "menos de 1 centavo" if value < 0.005 else f"≈ US${value:.2f}"


def _usd(value):
    return f"US${value:.3f}" if value else "US$0"


def take_turn(h, app, topic, step, message_id, today):
    """Answer the message just written, or say why Hunter goes on with the fixed question. Never raises."""
    st = _state(h)
    st["reply"] = st["fallback"] = None
    if not voz.proposes_notes(topic, step):
        return
    with app.lock:
        try:
            mem = memoria.load()
        except memoria.state_file.Unreadable as exc:
            sel = voz.shown_selection()
            if voz.activated(sel["provider"], sel["model"]):
                st["fallback"] = {"message": message_id, "why": str(exc)}
            return
    try:
        reply = voz.answer(mem, topic, step, st["turns"], lock=app.lock)
    except voz.Unavailable as exc:
        sel = voz.shown_selection()
        if voz.activated(sel["provider"], sel["model"]):  # an unactivated model is explained by the activation box
            st["fallback"] = {"message": message_id, "why": str(exc)}
        return
    sel = voz.shown_selection()
    with app.lock:
        voz.note_provider(sel["provider"], sel["model"])
    follow = reply["seguimiento"] if not st["follow"].get(topic) else ""
    if follow:
        st["follow"][topic] = 1
    reply["seguimiento"] = follow
    spoken = " ".join(reply["reflexion"] + ([follow] if follow else []))
    said = next((m["text"] for m in mem["topics"][topic]["messages"] if m["id"] == message_id), "")
    st["turns"] = (st["turns"] + [{"topic": topic, "person": said, "hunter": spoken}])[-voz.TURNS:]
    st["reply"] = {"message": message_id, "topic": topic, **reply}


def fallback_html(h, message_id, say):
    fb = _state(h)["fallback"]
    if not fb or fb["message"] != message_id:
        return ""
    return say(_e(fb["why"]), "Sigo con mi pregunta fija; no perdiste nada de lo que escribiste.")


def reply_html(h, topic, message_id, say):
    """Hunter's lines for the person's latest message, with the exact text each one received; "" when he has none."""
    st = _state(h)
    reply = st["reply"]
    if not reply or reply["message"] != message_id or reply["topic"] != topic:
        return ""
    seen = (f"<details class=ver><summary>Ver lo que recibió {_e(reply['short'])}</summary>"
            f"<pre style=\"white-space:pre-wrap\">{_e(reply['sent'])}</pre>"
            f"<p class=hint>Esto salió a {_e(reply['company'])} ({_e(providers.model_name(reply['model']))}) con tu clave, "
            "junto con las instrucciones fijas de Hunter. Nada más.</p></details>")
    out = say(*[_e(s) for s in reply["reflexion"]], extra=seen)  # always: the person can read what left
    if reply["dropped"]:
        out += (f"<p class=hint>Descarté {reply['dropped']} {'cosa' if reply['dropped'] == 1 else 'cosas'} de lo que "
                "contestó el modelo: una nota que no sale de tus palabras, o una cifra o un enlace que no estaba en lo que se envió.</p>")
    if reply["notas"]:
        rows = "".join(f"<label class=row><input type=checkbox name=n{i} value=si checked style=\"width:auto\"> "
                       f"<span><b>{_e(n['text'])}</b><br><span class=hint>Tus palabras: «{_e(n['quote'])}»</span></span></label>"
                       for i, n in enumerate(reply["notas"]))
        out += (f"<form method=post action=/perfil/encuesta class=box>{_hidden(h.sess['csrf'], accion='anotar_ia', tema=topic)}"
                f"<p>¿Lo anoto así?</p>{rows}<div class=row><button class=\"btn p\">Sí, anótalo</button>"
                "<span class=hint>Desmarca lo que no quieras. Sin tu sí, no se guarda ninguna nota.</span></div></form>")
    if reply["seguimiento"]:
        out += say(_e(reply["seguimiento"]), "Puedes contestarme aquí abajo antes de anotar.", extra=seen)
    return out


def accept(h, app, form):
    """«Sí, anótalo» on Hunter's proposed notes: each checked one is saved with the person's own words as its quote."""
    reply = _state(h)["reply"]
    topic = form.get("tema") or ""
    if not reply or reply["topic"] != topic:
        raise ValueError("Esa propuesta ya no está; escríbeme otra vez.")
    chosen = [n for i, n in enumerate(reply["notas"]) if form.get(f"n{i}") == "si"]
    if not chosen:
        raise ValueError("No marcaste ninguna nota; no anoté nada.")
    with app.lock:
        mem = memoria.load_for_write()
        for note in chosen:
            memoria.confirm_proposed(mem, topic, note["text"], note["quote"])
    _state(h)["reply"] = None


def activate(h, app, form, today):
    sel = voz.shown_selection()
    if form.get("confirmo") != "si" or (form.get("proveedor"), form.get("modelo")) != (sel["provider"], sel["model"]):
        raise ValueError("Revisa de nuevo lo que se enviará y confirma antes de activar a Hunter con IA.")
    with app.lock:
        voz.activate(sel["provider"], sel["model"], today)


def deactivate(app):
    with app.lock:
        voz.deactivate()


def panel_html(h):
    """The status line when Hunter answers with a model, else the activation: what each answer sends and costs."""
    sel = voz.shown_selection()
    provider = providers.PROVIDERS[sel["provider"]]
    name = providers.model_name(sel["model"])
    answers, spent = voz.today_usage()
    each, whole = voz.per_answer(sel["provider"], sel["model"]), voz.per_conversation(sel["provider"], sel["model"])
    if voz.activated(sel["provider"], sel["model"]):
        last = voz.last_provider()
        switched = ""
        if last and (last["provider"], last["model"]) != (sel["provider"], sel["model"]):
            before = providers.model_name(last["model"])
            switched = (f"<p class=hint>Cambiaste a {_e(provider['short'])} · {_e(name)} (antes {_e(before)}). "
                        "Mi memoria sigue igual: la guardo yo en tu Mac y le mando lo mismo a cualquier modelo.</p>")
        return (f"<p class=hint>Hunter te contesta con IA: {_e(provider['short'])} · {_e(name)}. "
                f"Hoy {answers} de {voz.DAILY_CAP} respuestas · {_usd(spent)}. "
                "<a href=/ajustes/claude>Cambiar en Ajustes → Claude y gastos</a></p>"
                + switched
                + f"<form method=post action=/perfil/encuesta>{_hidden(h.sess['csrf'], accion='desactivar')}"
                  "<button class=btn>Sin IA: que Hunter pregunte sin enviar nada</button></form>")
    cost = ("el app no tiene precio para este modelo y no lo usa" if each is None else
            f"cada respuesta cuesta {_cents(each)} y una conversación entera ({voz.CONVERSATION_ANSWERS} respuestas) {_cents(whole)}")
    return (f"<details class=box><summary>Que Hunter te conteste con IA</summary>"
            f"<p>Hoy te hago las preguntas fijas y anoto tus palabras tal cual. Con IA, Hunter te contesta con su voz, "
            "te propone notas y recuerda tu perfil, sin importar qué modelo elijas.</p>"
            f"<p><b>{_e(provider['company'])}</b> · {_e(name)}. Cada respuesta que mandes envía: {_e(providers.USES['perfil']['data'])}.</p>"
            f"<p class=hint>{_e(provider['policy'])} La clave del Llavero se lee solo después de activar y en cada respuesta. "
            f"Tope: {voz.DAILY_CAP} respuestas al día; {_e(cost)}.</p>"
            + (f"<form method=post action=/perfil/encuesta>{_hidden(h.sess['csrf'], accion='activar', proveedor=sel['provider'], modelo=sel['model'])}"
               "<label><input style=\"width:auto\" type=checkbox name=confirmo value=si required> "
               f"Revisé lo que se enviará a {_e(provider['short'])}.</label>"
               f"<div class=row><button class=\"btn t\">Activar a Hunter con {_e(provider['short'])}</button></div></form>"
               if each is not None else "")
            + "<p class=hint>El modelo se elige por uso en Ajustes → Claude y gastos; cada modelo se activa una vez.</p></details>")
