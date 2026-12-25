"""«Tu perfil público» (`/perfil/publico`): the text Hunter drafts from the memory, read, approved and only then shared.

The screen shows the exact text with one checkbox per section. «Aprobar este texto» records the time and the hash of
that text (`perfil_publico`); a change to the text or to the memory voids it and the screen asks again. Copy, the web
page and the Markdown file are offered only for an approved text. The model call (when Hunter's voice is activated)
runs outside the app lock; every write to the private file happens inside it. `Views` is built and routed in app.make_handler.
"""
import datetime as dt

try:
    import app_core as core
    import datos
    import memoria
    import perfil_publico as pub
    import providers
    from por_enviar_ui import COPY_SCRIPT
    import voz
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import app_core as core, datos, memoria, perfil_publico as pub, providers, voz
    from tooling.por_enviar_ui import COPY_SCRIPT
    from tooling.ui_base import _e, _hidden

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

BACK = "/perfil/publico"
PAGE = BACK  # a view of Biblioteca (ui_base.LIBRARY)


def _today():
    return str(core._today())


def _now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _material(app):
    """(memory, master CV, Mis datos) as they are now; the memory is read strictly and never set aside here."""
    with app.lock:
        mem = memoria.load()
        return mem, pub.master_text(), datos.current()


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/perfil/publico", self.vista),
            rutas.Route("GET", "/perfil/publico/pagina", self.pagina_html),
            rutas.Route("GET", "/perfil/publico/md", self.markdown),
            rutas.Route("POST", "/perfil/publico", self.responder, lock="own"),
        ]

    def __init__(self, app):
        self.app = app

    def vista(self, h):
        try:
            mem, master, data = _material(self.app)
        except pub.state_file.Unreadable:
            mem, master, data = memoria.shown(), pub.master_text(), datos.current()
        with self.app.lock:
            state = pub.shown()
        csrf = h.sess["csrf"]
        body = ["<h1>Tu perfil público</h1><p class=sub>Hunter lo redacta con lo que anotó de ti y con tu CV maestro. "
                "Tú lees el texto exacto y lo apruebas; solo el texto aprobado puede salir.</p>"
                + self._facts()]
        if not any(pub.public_notes(mem).values()):
            body.append("<p>Hunter todavía no tiene notas tuyas para escribirlo. "
                        "<a class=\"btn t\" href=/perfil/encuesta>Hablar con Hunter</a></p>")
            return h.page(PAGE, "Tu perfil público", "".join(body))
        body.append(self._make(h, csrf, state))
        if state["draft"] is not None:
            body.append(self._draft(h, csrf, state, mem, master, data))
        body.append("<p><a href=/perfil/memoria>Lo que Hunter sabe de ti</a></p>")
        h.page(PAGE, "Tu perfil público", "".join(body) + f"<script nonce=\"{h.nonce}\">{COPY_SCRIPT}</script>")

    def _facts(self):
        """What the screen reads, what never leaves and who receives it, always visible and said from what is true now."""
        sel = voz.shown_selection()
        if voz.activated(sel["provider"], sel["model"]):
            receives = (f"{_e(sel['company'])} recibe, solo si pulsas «Redactarlo», tus notas y tu CV maestro sin datos de contacto. "
                        "Nadie más. Hunter no abre LinkedIn ni publica nada: lo copias o lo descargas tú.")
        else:
            receives = "Nadie. Hunter no abre LinkedIn ni publica nada: lo copias o lo descargas tú."
        return ("<dl class=hechos><dt>Qué lee</dt><dd>Tus notas confirmadas y tu CV maestro.</dd>"
                f"<dt>Qué nunca sale</dt><dd>{_e(pub.NEVER)}</dd><dt>Quién lo recibe</dt><dd>{receives}</dd></dl>")

    def _make(self, h, csrf, state):
        """The two ways to draft: from the notes as written, or with Hunter's voice when it is activated."""
        sel = voz.shown_selection()
        again = state["draft"] is not None
        buttons = (f"<form method=post action={BACK} class=row>{_hidden(csrf, accion='armar')}"
                   f"<button class=\"btn {'t' if again or voz.activated(sel['provider'], sel['model']) else 'p'}\">"
                   f"{'Armarlo otra vez' if again else 'Armarlo'} con mis notas, sin IA</button></form>")
        if voz.activated(sel["provider"], sel["model"]):
            each = voz.per_answer(sel["provider"], sel["model"])
            cost = "" if each is None else f" Cuesta ≈ US${each:.3f}."
            buttons += (f"<form method=post action={BACK} class=row>{_hidden(csrf, accion='redactar')}"
                        f"<button class=\"btn {'t' if again else 'p'}\">{'Redactarlo otra vez' if again else 'Redactarlo'} con Hunter ({_e(sel['short'])})</button>"
                        f"<span class=hint>Envía a {_e(sel['company'])} tus notas y tu CV maestro sin datos de contacto; "
                        f"nunca tu nombre completo, tu ciudad, tu correo ni tu teléfono.{cost}</span></form>")
        else:
            buttons += ("<p class=hint>Para que Hunter lo redacte con IA, actívalo antes en "
                        "<a href=/perfil/encuesta>la conversación</a>.</p>")
        return f"<div class=box>{buttons}</div>"

    def _draft(self, h, csrf, state, mem, master, data):
        draft = state["draft"]
        shown = pub.text(state, data)
        status = pub.status(state, mem, master, data)
        rows = []
        for section in pub.SECTIONS:
            items = draft["sections"][section]
            if items:
                checked = " checked" if draft["include"].get(section) else ""
                rows.append(f"<label class=row><input type=checkbox name=s_{section} value=si{checked} style=\"width:auto\"> "
                            f"<span><b>{_e(pub.TITLES[section])}</b><br><span class=hint>{_e(' · '.join(items))}</span></span></label>")
            else:
                rows.append(f"<p class=hint><b>{_e(pub.TITLES[section])}</b>: Hunter no tiene de dónde escribirla.</p>")
        out = ["<h2>El texto</h2>"]
        if draft["dropped"]:
            n = draft["dropped"]
            out.append(f"<p class=hint>Descarté {n} {'frase' if n == 1 else 'frases'} que no salen de tus notas ni de tu CV, "
                       "o que llevaban sueldo, correo, teléfono o el nombre de otra persona.</p>")
        if pub.stale(state, mem, master):
            out.append("<p class=\"flash err\">Tus notas o tu CV cambiaron desde que armé este texto. Pídeme que lo arme otra vez.</p>")
        out.append(f"<form method=post action={BACK} class=box>{_hidden(csrf, accion='incluir')}{''.join(rows)}"
                   "<div class=row><button class=\"btn t\">Mostrar solo lo marcado</button></div></form>")
        out.append(f"<pre class=said style=\"white-space:pre-wrap\">{_e(shown) if shown else 'Nada marcado todavía.'}</pre>")
        out.append(self._approval(csrf, state, shown, status))
        sent = h.sess.get("publico_enviado")
        if sent and draft["via"] == "ia":
            out.append(f"<details class=ver><summary>Ver lo que recibió {_e(sent['short'])}</summary>"
                       f"<pre style=\"white-space:pre-wrap\">{_e(sent['text'])}</pre>"
                       f"<p class=hint>Esto salió a {_e(sent['company'])} ({_e(providers.model_name(sent['model']))}) "
                       "con tu clave, junto con las instrucciones fijas de Hunter. Nada más.</p></details>")
        return "".join(out)

    def _approval(self, csrf, state, shown, status):
        if not shown:
            return ""
        if status == "valid":
            approved = state["approved"]
            return (f"<div class=box><p><b>Aprobado</b> el {_e(approved['at'])}. Este es el texto que puede salir.</p>"
                    f"<textarea id=aprobado readonly rows=8>{_e(approved['text'])}</textarea>"
                    "<div class=row><button class=\"btn p\" type=button data-copy-from=aprobado>Copiar texto</button>"
                    f"<a class=\"btn t\" href={BACK}/pagina>Descargar página</a>"
                    f"<a class=\"btn t\" href={BACK}/md>Descargar .md</a></div></div>")
        note = ("<p class=\"flash err\">Cambió el texto o tu memoria desde que lo aprobaste. "
                "Léelo y apruébalo otra vez; mientras tanto no sale nada.</p>" if status == "void" else "")
        return (note + f"<form method=post action={BACK}>{_hidden(csrf, accion='aprobar', hash=pub.sha(shown))}"
                "<button class=\"btn p\">Aprobar este texto</button>"
                "<p class=hint>Se guarda la hora y la huella de este texto exacto. Sin tu aprobación no se puede copiar ni descargar.</p></form>")

    def responder(self, h, form):
        action = form.get("accion")
        try:
            if action in ("armar", "redactar"):
                self._draft_text(h, action)
            elif action == "incluir":
                with self.app.lock:
                    pub.include(pub.load_for_write(), {s for s in pub.SECTIONS if form.get(f"s_{s}") == "si"}, datos.current())
            elif action == "aprobar":
                mem, master, data = _material(self.app)
                with self.app.lock:
                    pub.approve(pub.load_for_write(), form.get("hash") or "", mem, master, data, _now())
                h._flash("ok", "Aprobé este texto.")
        except voz.Unavailable as exc:
            h._flash("err", f"{exc} No cambié nada.")
        except (ValueError, OSError) as e:
            h._flash("err", str(e))
        h._redirect(BACK)

    def _draft_text(self, h, action):
        mem, master, data = _material(self.app)
        if not any(pub.public_notes(mem).values()):
            raise ValueError("Hunter todavía no tiene notas tuyas para escribirlo.")
        if action == "armar":
            sections, via, model, sent = pub.from_notes(mem), "notas", "", None
        else:
            made = pub.draft_with_model(mem, master, data, lock=self.app.lock)
            sections, via, model = made["sections"], "ia", made["model"]
            sent = {"text": made["sent"], "company": made["company"], "short": made["short"], "model": made["model"]}
        with self.app.lock:
            state = pub.load_for_write()
            dropped = pub.build(state, mem, master, data, sections, via=via, model=model, today=_today())
        h.sess["publico_enviado"] = sent
        h._flash("ok", "Armé el texto." + (f" Descarté {dropped} {'frase' if dropped == 1 else 'frases'}." if dropped else ""))

    def descargar(self, h, kind):
        """The approved text as a file; anything else is refused, never the draft."""
        try:
            mem, master, data = _material(self.app)
            with self.app.lock:
                approved = pub.approved_text(pub.load(), mem, master, data)
        except pub.state_file.Unreadable as exc:
            h._flash("err", str(exc))
            return h._redirect(BACK)
        if approved is None:
            h._flash("err", "Ese texto no está aprobado: léelo y apruébalo primero.")
            return h._redirect(BACK)
        body, ctype = ((pub.page(approved), "text/html; charset=utf-8") if kind == "html"
                       else (approved, "text/markdown; charset=utf-8"))
        h._send(200, body, ctype, [("Content-Disposition", f'attachment; filename="{pub.FILENAMES[kind]}"')])

    def pagina_html(self, h):
        self.descargar(h, "html")

    def markdown(self, h):
        self.descargar(h, "md")
