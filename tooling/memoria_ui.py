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
    import ui_text
    import voz_ui
    from ui_base import _e, _hidden, focus_bar_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import app_core as core, memoria, survey, ui_text, voz_ui
    from tooling.ui_base import _e, _hidden, focus_bar_html

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

CSS = """
.talk{display:grid;grid-template-columns:minmax(0,1fr) 20rem;gap:var(--sp-6);align-items:start;max-width:62rem;margin:0 auto}
.talk .line{display:flex;flex-direction:column;gap:var(--sp-3);min-width:0}
.hunter-line{max-width:var(--measure)}.hunter-line p{margin:0 0 var(--sp-2)}.hunter-line .ver{font-size:var(--t-sm)}
.talk .said{align-self:flex-end;max-width:88%;margin:0;padding:var(--sp-2) var(--sp-4);background:var(--chip);
border-radius:var(--r-3);white-space:pre-wrap;overflow-wrap:anywhere}
.talk .composer{margin:0;padding:0;border:0;background:none}.talk textarea{min-height:5rem}
.talk .options{display:flex;flex-wrap:wrap;gap:var(--sp-3);margin:var(--sp-2) 0}.talk .options form{margin:0}
.btn.quiet,button.quiet{background:none;border-color:transparent;color:var(--muted)}
.fbar .knows{display:inline-flex;align-items:center;min-height:44px;color:var(--bar);font-weight:500;white-space:nowrap}
.step-line{display:none}.recuerda{background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);
padding:var(--sp-4);position:sticky;top:var(--sp-4)}.recuerda h2{margin:0 0 var(--sp-1);font-size:var(--t-lg)}
.recuerda ul{list-style:none;margin:var(--sp-3) 0;padding:0;display:flex;flex-direction:column;gap:var(--sp-3)}
.recuerda li>b{display:block;font-size:var(--t-sm)}.recuerda li ul{margin:var(--sp-1) 0 0;gap:var(--sp-1)}
.recuerda li li{font-size:var(--t-sm);color:var(--muted)}.recuerda li.todo>b{font-weight:400;color:var(--muted)}
@media (max-width:760px){.talk{display:block}.recuerda{position:static;margin-top:var(--sp-5)}
.fbar>b{display:none}.fbar>.fmenu{grid-column:3}.step-line{display:block}}
"""
STEP = "Paso 1 de 3 · Habla con Hunter"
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


def _say(*paragraphs, extra="", focus=False):
    """Hunter's lines as plain text on the page: no box and no repeated name. `focus` takes the keyboard focus."""
    return (f"<div class=hunter-line{' tabindex=-1 autofocus' if focus else ''}>" + "".join(f"<p>{p}</p>" for p in paragraphs) + extra + "</div>")


def _focusing():
    """A `_say` that gives focus to the first line it writes: the first of the turn, where each answer is read from."""
    written = []

    def say(*paragraphs, extra=""):
        line = _say(*paragraphs, extra=extra, focus=not written)
        written.append(line)
        return line
    return say


def _bubble(text):
    return f"<p class=said>{_e(text)}</p>"


def note_items(text):
    """A note as a list: one item per line, and a leading «*» (the person's mark for a main one) becomes the chip."""
    items = []
    for line in str(text).splitlines():
        line = line.strip()
        if not line:
            continue
        main = line.startswith("*")
        items.append(f"<li>{_e(line.lstrip('*').strip())}" + (" <span class=chip>principal</span>" if main else "") + "</li>")
    return "<ul>" + "".join(items) + "</ul>"


def missing(mem):
    """The topics with no confirmed note, in the order Hunter asks them."""
    return [memoria.TOPIC_ES[t] for t in memoria.TOPICS if not mem["topics"][t]["notes"]]


def missing_line(mem):
    names = missing(mem)
    return f"<p class=hint>Faltan {len(names)}: {_e(', '.join(names))}.</p>" if names else ""


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/perfil/encuesta", self.conversacion),
            rutas.Route("GET", "/perfil/memoria", self.saber),
            rutas.Route("POST", "/perfil/encuesta", self.responder, lock="own"),
            rutas.Route("POST", "/perfil/memoria", self.guardar_saber),
        ]

    def __init__(self, app, jobs=None):
        self.app, self.jobs = app, jobs

    def _panel(self, mem, csrf, last):
        rows = []
        for topic in memoria.TOPICS:
            notes = mem["topics"][topic]["notes"]
            if notes:
                rows.append(f"<li><b>{_e(memoria.TOPIC_ES[topic])}</b>"
                            + "".join(note_items(n["text"]) for n in notes) + "</li>")
        total = len(memoria.TOPICS)
        pasar = ""
        if memoria.notes(mem):
            pasar = (f"<form method=post action=/perfil/encuesta>{_hidden(csrf, accion='pasar')}"
                     f"<button class=\"btn {'p' if last else 't'}\">Pasar a mis perfiles</button>"
                     "<p class=hint>Abre el borrador con lo que anoté. Nada cambia en tus perfiles hasta «Guardar en mis perfiles».</p></form>")
        return (f"<aside class=recuerda aria-label=\"Lo que Hunter recuerda\"><h2>Lo que Hunter recuerda</h2>"
                f"<p class=hint>{memoria.covered(mem)} de {total} temas</p><ul>{''.join(rows)}</ul>{missing_line(mem)}{pasar}"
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
        say = _focusing()  # Hunter's first line of this turn takes focus (its ring is hidden by ui_base)
        if cur is None:
            if memoria.pending(mem):
                lines.append(say("Dejé temas pendientes. Cuando quieras, los retomo.")
                             + f"<form method=post action=/perfil/encuesta>{_hidden(csrf, accion='retomar')}"
                               "<button class=\"btn p\">Retomar los pendientes</button></form>")
            else:
                lines.append(say("Ya tengo los ocho temas. Si quieres cambiar algo, lo corriges en Lo que Hunter sabe de ti."))
        else:
            lines.append(self._ask(h, mem, *cur, say=say))
        bar = focus_bar_html("/perfil", "Lo que busco", STEP,
                             '<a class=knows href=/perfil/memoria>Lo que sabe de ti</a>')
        body = (f"<h1 class=visually-hidden>Conversación con Hunter</h1><p class=\"hint step-line\">{STEP}</p><div class=talk><div class=line>{''.join(lines)}{voz_ui.panel_html(h)}</div>{self._panel(mem, csrf, cur is None)}</div>")
        h.focus("Conversación con Hunter", bar, body, css=CSS)

    def _ask(self, h, mem, topic, step, say=_say):
        csrf = h.sess["csrf"]
        message = memoria.unconfirmed(mem, topic, step)
        skip = (f"<form id=saltar method=post action=/perfil/encuesta>{_hidden(csrf, accion='saltar', tema=topic)}</form>")
        lone_skip = (f"<form method=post action=/perfil/encuesta>{_hidden(csrf, accion='saltar', tema=topic)}"
                     "<button class=\"btn quiet\">Saltar por ahora</button></form>")
        question = memoria.QUESTIONS[(topic, step)]
        options = self._options(csrf, topic) if step == "new" else ""
        if message and not h.q.get("corregir"):
            try:
                value = memoria.evaluate(topic, step, message["text"])
            except memoria.Rule as rule:
                return (say(_e(question), _e(str(rule)), "No perdí nada: lo que escribiste sigue en el campo.") + options
                        + self._form(csrf, topic, step, message["text"]) + skip)
            reading = _reading(step, value)
            heard = voz_ui.reply_html(h, topic, message["id"], say)
            if heard:
                return (_bubble(message["text"]) + heard
                        + f"<form method=post action=/perfil/encuesta class=row>{_hidden(csrf, accion='anotar', tema=topic, mensaje=message['id'])}"
                          "<button class=\"btn\">Anotar mis palabras tal cual</button>"
                          "<a class=btn href=\"/perfil/encuesta?corregir=1\">Corregir</a></form>"
                        + self._form(csrf, topic, step, "", primary=False) + skip)
            return (_bubble(message["text"]) + voz_ui.fallback_html(h, message["id"], say)
                    + say("Lo anoto tal cual." + (" " + _e(reading) if reading else ""))
                    + f"<form method=post action=/perfil/encuesta class=row>{_hidden(csrf, accion='anotar', tema=topic, mensaje=message['id'])}"
                      "<button class=\"btn p\">Sí, anótalo</button>"
                      f"<a class=btn href=\"/perfil/encuesta?corregir=1\">Corregir</a></form>" + lone_skip)
        return (say(_e(question)) + options + self._form(csrf, topic, step, message["text"] if message else "") + skip)

    def _options(self, csrf, topic):
        """The novelty question's three answers; code turns the picked one into 20, 50 or 80 (`memoria.NEW_CHOICES`)."""
        return ("<form class=options method=post action=/perfil/encuesta>" + _hidden(csrf, accion="opcion_nuevo", tema=topic)
                + "".join(f"<button class=\"btn t\" name=opcion value={key}>{_e(text)}</button>"
                          for key, text, _ in memoria.NEW_CHOICES) + "</form>")

    def _form(self, csrf, topic, step, text, primary=True):
        label = "Otro número" if step == "new" else "Tu respuesta"
        return (f"<form method=post action=/perfil/encuesta class=composer>{_hidden(csrf, accion='responder', tema=topic, paso=step)}"
                f"<label for=texto>{label}</label><textarea id=texto name=texto required>{_e(text)}</textarea>"
                f"<div class=row><button class=\"btn {'p' if primary else 't'}\">Enviar</button>"
                "<button form=saltar class=\"btn quiet\">Saltar por ahora</button>"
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
            elif action == "opcion_nuevo":
                if (topic, "new") not in memoria.QUESTIONS:
                    raise ValueError("Esa pregunta no tiene opciones.")
                text = memoria.choice_text(form.get("opcion"))
                with self.app.lock:
                    memoria.add_message(topic, "new", text, _today())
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
                    answers = memoria.answers(memoria.load())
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
                    f"<li class=nota><b class=nota-tema>{_e(memoria.TOPIC_ES[topic])}</b>"
                    f"<div class=nota-cuerpo><p class=nota-text>{_e(n['text'])}</p>"
                    f"<p class=hint>{_e(ui_text.date(n['at']))}{' · ' + _e(reading) if reading else ''}</p></div>"
                    "<details class=corregir><summary>Corregir</summary>"
                    f"<form method=post action=/perfil/memoria>{_hidden(csrf, accion='corregir', nota=n['id'])}"
                    f"<label for=n-{_e(n['id'])}>Tus palabras</label>"
                    f"<textarea id=n-{_e(n['id'])} name=texto>{_e(n['text'])}</textarea>"
                    "<div class=row><button class=\"btn t\">Guardar la corrección</button></div></form></details>"
                    "<details class=borrar><summary>Borrar</summary><span>¿Borrar esta nota y lo que dijiste para ella?</span>"
                    f"<form method=post action=/perfil/memoria>{_hidden(csrf, accion='borrar', nota=n['id'])}"
                    "<button class=\"btn\">Sí, borrar</button></form></details></li>")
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
                + self._notice(mem)
                + (("<h2>Notas</h2><ul class=notas>" + "".join(blocks) + "</ul>") if blocks else "<p>Hunter todavía no tiene notas tuyas.</p>")
                + (("<h2>Dicho y sin anotar</h2>" + "".join(loose)) if loose else "")
                + "<p class=row><a class=btn href=/perfil/publico>Tu perfil público</a></p>"
                + (f"<details class=box><summary>Borrar todo</summary><p>Borra las notas, lo que dijiste, tu perfil público y la encuesta anterior "
                   f"(data/encuesta.json). No se puede deshacer.</p>"
                   f"<form method=post action=/perfil/memoria>{_hidden(csrf, accion='borrar_todo')}"
                   "<label><input type=checkbox name=confirmo value=si required style=\"width:auto\"> Quiero que Hunter olvide todo.</label>"
                   "<div class=row><button class=\"btn\">Borrar todo</button></div></form></details>"
                   if blocks or loose or survey.load() else ""))
        h.page("/perfil", "Lo que Hunter sabe de ti", body)

    def _notice(self, mem):
        names = missing(mem)
        if not names:
            return ""
        return (f"<div class=faltan><p>Faltan {len(names)} {'tema' if len(names) == 1 else 'temas'}: {_e(', '.join(names))}.</p>"
                "<a class=\"btn t\" href=/perfil/encuesta>Seguir la conversación</a></div>")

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

