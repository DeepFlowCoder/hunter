"""The profile conversation with Hunter (`/perfil/encuesta`) and «Lo que Hunter sabe de ti» (`/perfil/memoria`).

Full screen (Handler.focus): Hunter asks the eight topics of `memoria` one question at a time and the
person's answer is written to the private memory before Hunter replies. With no model activated Hunter asks the fixed
questions; after the person activates one (`voz_ui`) it answers in his voice. A note is saved only on «Sí, anótalo».
`Views` is built and routed in app.make_handler.
"""
try:
    import app_core as core
    import memoria
    import survey
    import voz_ui
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import app_core as core, memoria, survey, voz_ui
    from tooling.ui_base import _e, _hidden

CSS = """
.tbar{display:flex;align-items:center;justify-content:space-between;gap:var(--sp-3);max-width:62rem;margin:0 auto var(--sp-4);
padding:var(--sp-2) 0}.tbar a{display:inline-flex;align-items:center;min-height:44px}
.talk{display:grid;grid-template-columns:minmax(0,1fr) 20rem;gap:var(--sp-6);align-items:start;max-width:62rem;margin:0 auto}
.talk .line{display:flex;flex-direction:column;gap:var(--sp-4);min-width:0}
.talk .say-hunter{max-width:100%}.talk .say-hunter .reply p{margin:var(--sp-2) 0}
.talk .said{margin:0;padding:var(--sp-2) var(--sp-4);border-left:3px solid var(--bar);background:var(--sunken);white-space:pre-wrap}
.talk textarea{min-height:7rem}.recuerda{background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);
padding:var(--sp-4);position:sticky;top:var(--sp-4)}.recuerda h2{margin:0 0 var(--sp-1);font-size:var(--t-lg)}
.recuerda ul{list-style:none;margin:var(--sp-3) 0;padding:0;display:flex;flex-direction:column;gap:var(--sp-3)}
.recuerda li b{display:block;font-size:var(--t-sm)}.recuerda li span{font-size:var(--t-sm);color:var(--muted)}
.recuerda li.todo b{font-weight:400;color:var(--muted)}
@media (max-width:760px){.talk{display:block}.recuerda{position:static;margin-top:var(--sp-5)}}
"""
VALUE_WORDS = {"salary": lambda v: ("Lo leo como " + (f"{v['yearly']:,.0f} {v['currency']} al año." if v["yearly"]
                                                       else "sin mínimo: no voy a juzgar por sueldo.")),
               "new": lambda v: f"Lo leo como {v['new']:g} % nuevo."}


def _today():
    return str(core._today())


def _reading(kind, value):
    """What code read from the person's words, said back to them; empty for plain text."""
    if kind in VALUE_WORDS and value:
        return VALUE_WORDS[kind](value)
    if kind == "places" and value and value.get("mode"):
        return f"Modalidad: {value['mode'].replace('hibrido', 'híbrido')}."
    return ""


def _say(*paragraphs, extra=""):
    return ("<div class=say-hunter><p class=who>Hunter</p><div class=reply tabindex=-1 autofocus>"
            + "".join(f"<p>{p}</p>" for p in paragraphs) + extra + "</div></div>")


class Views:
    def __init__(self, app, jobs=None):
        self.app, self.jobs = app, jobs

    def _panel(self, mem, csrf, last):
        rows = []
        for topic in memoria.TOPICS:
            notes = mem["topics"][topic]["notes"]
            if notes:
                rows.append(f"<li><b>{_e(memoria.TOPIC_ES[topic])}</b>"
                            + "".join(f"<span>{_e(n['text'])}</span><br>" for n in notes) + "</li>")
            else:
                rows.append(f"<li class=todo><b>{_e(memoria.TOPIC_ES[topic])}</b><span>Pendiente</span></li>")
        total = len(memoria.TOPICS)
        pasar = ""
        if memoria.notes(mem):
            pasar = (f"<form method=post action=/perfil/encuesta>{_hidden(csrf, accion='pasar')}"
                     f"<button class=\"btn {'p' if last else 't'}\">Pasar a mis perfiles</button>"
                     "<p class=hint>Abre el borrador con lo que anoté. Nada cambia en tus perfiles hasta «Guardar en mis perfiles».</p></form>")
        return (f"<aside class=recuerda aria-label=\"Lo que Hunter recuerda\"><h2>Lo que Hunter recuerda</h2>"
                f"<p class=hint>{memoria.covered(mem)} de {total} temas</p><ul>{''.join(rows)}</ul>{pasar}"
                f"<p><a href=/perfil/memoria>Lo que Hunter sabe de ti</a></p>"
                f"<p><a href=/perfil/publico>Tu perfil público</a></p></aside>")

    def conversacion(self, h):
        today = _today()
        with self.app.lock:
            mem, imported = memoria.shown_open(today)
        skipped = h.sess.get("memoria_saltados") or []
        csrf = h.sess["csrf"]
        lines = []
        old = mem["imported"] or {}
        if (imported or old.get("notes")) and not h.sess.get("memoria_visto"):
            h.sess["memoria_visto"] = True
            lines.append(_say(f"Traje {old['notes']} nota{'' if old['notes'] == 1 else 's'} de tu encuesta anterior. "
                              "Las ves a la derecha y puedes corregirlas o borrarlas."))
        cur = memoria.current(mem, skipped)
        if cur is None:
            if memoria.pending(mem):
                lines.append(_say("Dejé temas pendientes. Cuando quieras, los retomo.")
                             + f"<form method=post action=/perfil/encuesta>{_hidden(csrf, accion='retomar')}"
                               "<button class=\"btn p\">Retomar los pendientes</button></form>")
            else:
                lines.append(_say("Ya tengo los ocho temas. Si quieres cambiar algo, lo corriges en Lo que Hunter sabe de ti."))
        else:
            lines.append(self._ask(h, mem, *cur))
        bar = ("<header class=tbar><a href=/perfil>Volver a Lo que busco</a><b>Hunter</b>"
               "<a href=/perfil/memoria>Lo que Hunter sabe de ti</a></header>")
        lines.append(voz_ui.panel_html(h))
        body = (f"<h1 class=visually-hidden>Conversación con Hunter</h1><div class=talk><div class=line>{''.join(lines)}</div>{self._panel(mem, csrf, cur is None)}</div>")
        h.focus("Conversación con Hunter", bar, body, css=CSS)

    def _ask(self, h, mem, topic, step):
        csrf = h.sess["csrf"]
        message = memoria.unconfirmed(mem, topic, step)
        skip = (f"<form method=post action=/perfil/encuesta>{_hidden(csrf, accion='saltar', tema=topic)}"
                "<button class=\"btn\">Saltar por ahora</button></form>")
        question = memoria.QUESTIONS[(topic, step)]
        if message and not h.q.get("corregir"):
            try:
                value = memoria.evaluate(topic, step, message["text"])
            except memoria.Rule as rule:
                return (_say(_e(question), _e(str(rule)), "No perdí nada: lo que escribiste sigue en el campo.")
                        + self._form(csrf, topic, step, message["text"]) + skip)
            reading = _reading(step, value)
            heard = voz_ui.reply_html(h, topic, message["id"], _say)
            if heard:
                return (f"<p class=said>{_e(message['text'])}</p>" + heard
                        + f"<form method=post action=/perfil/encuesta class=row>{_hidden(csrf, accion='anotar', tema=topic, mensaje=message['id'])}"
                          "<button class=\"btn\">Anotar mis palabras tal cual</button>"
                          "<a class=btn href=\"/perfil/encuesta?corregir=1\">Corregir</a></form>"
                        + self._form(csrf, topic, step, "", primary=False) + skip)
            return (voz_ui.fallback_html(h, message["id"], _say) + _say("Lo anoto tal cual:") + f"<p class=said>{_e(message['text'])}</p>"
                    + (_say(_e(reading)) if reading else "")
                    + f"<form method=post action=/perfil/encuesta class=row>{_hidden(csrf, accion='anotar', tema=topic, mensaje=message['id'])}"
                      "<button class=\"btn p\">Sí, anótalo</button>"
                      f"<a class=btn href=\"/perfil/encuesta?corregir=1\">Corregir</a></form>" + skip)
        return (_say(_e(question)) + self._form(csrf, topic, step, message["text"] if message else "") + skip)

    def _form(self, csrf, topic, step, text, primary=True):
        return (f"<form method=post action=/perfil/encuesta class=box>{_hidden(csrf, accion='responder', tema=topic, paso=step)}"
                f"<label for=texto>Tu respuesta</label><textarea id=texto name=texto required>{_e(text)}</textarea>"
                f"<div class=row><button class=\"btn {'p' if primary else 't'}\">Enviar</button>"
                "<span class=hint>Se guarda en tu Mac antes de que yo conteste.</span></div></form>")

    def responder(self, h, form):
        action, topic = form.get("accion"), form.get("tema") or ""
        back = "/perfil/encuesta"
        try:
            if action == "responder":
                text = (form.get("texto") or "").strip()
                if not text:
                    h._flash("err", "Escríbeme algo, aunque sea corto.")
                    return h._redirect(back)
                with self.app.lock:
                    mid = memoria.add_message(topic, form.get("paso") or "", text, _today())
                voz_ui.take_turn(h, self.app, topic, form.get("paso") or "", mid, _today())
            elif action == "anotar":
                with self.app.lock:
                    memoria.confirm(memoria.load_for_write(), topic, form.get("mensaje"))
                h._flash("ok", "Anotado.")
            elif action == "activar":
                voz_ui.activate(h, self.app, form, _today())
                h._flash("ok", "Hunter te contestará con IA. Puedes cambiar de modelo cuando quieras; mi memoria sigue en tu Mac.")
            elif action == "desactivar":
                voz_ui.deactivate(self.app)
                h.sess.pop("voz", None)
                h._flash("ok", "Hunter ya no envía nada a ninguna IA. Tu memoria sigue en tu Mac.")
            elif action == "anotar_ia":
                voz_ui.accept(h, self.app, form)
                h._flash("ok", "Anotado.")
            elif action == "saltar":
                h.sess["memoria_saltados"] = [*(h.sess.get("memoria_saltados") or []), topic]
            elif action == "retomar":
                h.sess["memoria_saltados"] = []
            elif action == "pasar":
                with self.app.lock:
                    answers = memoria.answers(memoria.load_for_write())
                    if answers is None:
                        raise ValueError("Todavía no anoté nada.")
                    survey.save_answers(answers)
                h._flash("ok", "Abrí el borrador con lo que anoté.")
                back = "/perfil/borrador"
        except memoria.Rule:
            pass  # the message is already saved; the page says the rule and keeps the text
        except (ValueError, OSError) as e:
            h._flash("err", str(e))
        h._redirect(back)

    def saber(self, h):
        today = _today()
        with self.app.lock:
            mem, _ = memoria.shown_open(today)
        csrf = h.sess["csrf"]
        blocks = []
        for topic in memoria.TOPICS:
            for n in mem["topics"][topic]["notes"]:
                reading = _reading(n["kind"], n.get("value"))
                blocks.append(
                    f"<div class=box><h3>{_e(memoria.TOPIC_ES[topic])}</h3>"
                    f"<p class=hint>{_e(n['at'])}{' · ' + _e(reading) if reading else ''}</p>"
                    f"<form method=post action=/perfil/memoria>{_hidden(csrf, accion='corregir', nota=n['id'])}"
                    f"<label for=n-{_e(n['id'])}>Tus palabras</label>"
                    f"<textarea id=n-{_e(n['id'])} name=texto>{_e(n['text'])}</textarea>"
                    "<div class=row><button class=\"btn t\">Guardar la corrección</button></div></form>"
                    f"<form method=post action=/perfil/memoria>{_hidden(csrf, accion='borrar', nota=n['id'])}"
                    "<button class=\"btn\">Borrar esta nota</button></form></div>")
        loose = []
        for topic in memoria.TOPICS:
            for m in mem["topics"][topic]["messages"]:
                if not any(n.get("from") == m.get("id") for n in mem["topics"][topic]["notes"]):
                    loose.append(
                        f"<div class=box><h3>{_e(memoria.TOPIC_ES[topic])}</h3><p class=hint>{_e(m['at'])} · sin anotar</p>"
                        f"<p class=said>{_e(m['text'])}</p>"
                        f"<form method=post action=/perfil/memoria>{_hidden(csrf, accion='borrar_mensaje', tema=topic, mensaje=m['id'])}"
                        "<button class=\"btn\">Borrar este mensaje</button></form></div>")
        body = ("<h1>Lo que Hunter sabe de ti</h1><p class=sub>Esto es todo lo que Hunter guarda de tu perfil, en tu Mac. "
                "Son tus palabras, tal como las escribiste. Aquí las lees, las corriges o las borras.</p>"
                + (("<h2>Notas</h2>" + "".join(blocks)) if blocks else "<p>Hunter todavía no tiene notas tuyas.</p>")
                + (("<h2>Dicho y sin anotar</h2>" + "".join(loose)) if loose else "")
                + "<p class=row><a class=\"btn t\" href=/perfil/encuesta>Seguir la conversación</a>"
                "<a class=\"btn\" href=/perfil/publico>Tu perfil público</a></p>"
                + (f"<details class=box><summary>Borrar todo</summary><p>Borra las notas, lo que dijiste, tu perfil público y la encuesta anterior "
                   f"(data/encuesta.json). No se puede deshacer.</p>"
                   f"<form method=post action=/perfil/memoria>{_hidden(csrf, accion='borrar_todo')}"
                   "<label><input type=checkbox name=confirmo value=si required style=\"width:auto\"> Quiero que Hunter olvide todo.</label>"
                   "<div class=row><button class=\"btn\">Borrar todo</button></div></form></details>"
                   if blocks or loose or survey.load() else ""))
        h.page("/perfil", "Lo que Hunter sabe de ti", body)

    def guardar_saber(self, h, form):
        action = form.get("accion")
        h.sess.pop("voz", None)  # the turns held for the next answer must not carry words the person erases or replaces
        try:
            with self.app.lock:
                if action == "borrar_todo":
                    if form.get("confirmo") != "si":
                        raise ValueError("Marca la casilla para confirmar que quieres borrar todo.")
                    memoria.erase_all()
                    h._flash("ok", "Hunter olvidó todo.")
                    return h._redirect("/perfil/memoria")
                mem = memoria.load_for_write()
                if action == "corregir":
                    memoria.correct_note(mem, form.get("nota"), form.get("texto") or "", _today())
                    h._flash("ok", "Corregí la nota.")
                elif action == "borrar":
                    memoria.erase_note(mem, form.get("nota"))
                    h._flash("ok", "Borré la nota y lo que dijiste para ella.")
                elif action == "borrar_mensaje":
                    memoria.erase_message(mem, form.get("tema"), form.get("mensaje"))
                    h._flash("ok", "Borré el mensaje.")
        except (ValueError, OSError) as e:
            h._flash("err", f"{e} No cambié nada." if isinstance(e, memoria.Rule) else str(e))
        h._redirect("/perfil/memoria")

