"""Mandar una vacante: capture page and form, pasted descriptions, Buscar ahora and alerts. `Views` is built and routed in app.make_handler."""
import json
import urllib.parse
from tooling import capture, mail_follow, discover, failures, gmail_alerts, linkedin_alerts, ui_text
from tooling import app_core as core
from tooling.app_core import capture_one, paste_jd
from tooling.deck_ui import ref as deck_ref
from tooling.cards_html import capture_form_html, score_html, verdict_badge_html
from tooling.ui_base import REC_ES, _e, _hidden


from tooling import rutas

class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/capturar", self.capturar),
            rutas.Route("POST", "/pegar", self.pegar, lock="own"),
            rutas.Route("POST", "/buscar", self.buscar),
            rutas.Route("POST", "/capturar", self.guardar_captura, lock="own"),
            rutas.Route("POST", "/capturar/navegador", self.navegador, mac_only="Esto solo se puede hacer desde la Mac."),
            rutas.Route("POST", "/alerta", self.alerta, lock="own"),
        ]

    def __init__(self, app, jobs):
        self.app, self.jobs = app, jobs

    def _read_state(self, h, key):
        """Rules are saved; the model reads the description in the background: "started", "busy" or "no-description"."""
        return self.jobs.read_role(h, key, h._profiles(), targets_path=self.app.targets_path)

    READ_SENTENCE = {"started": " El modelo está leyendo la descripción: la página se actualiza sola.",
                     "busy": " Ya hay otra lectura en curso, así que por ahora se queda con el puntaje de reglas.",
                     "no-description": " Sin descripción no hay nada que leer: pégala aquí."}

    def _answer(self, h, payload):
        h._send(200, json.dumps(payload, ensure_ascii=False), "application/json")

    def _form_again(self, h, draft):
        return capture_form_html(h.sess["csrf"], draft, draft.get("texto", ""), "sheet")

    def _result(self, h, key, reading):
        """What the sheet shows once the role is saved: its score, who it is, the verdict and the way to open it."""
        with self.app.lock:
            row = core.find_row(key, self.app.targets_path)
            if row is None:
                return "<p class=hint>La vacante se guardó, pero no pude abrirla aquí. Búscala en Oportunidades.</p>"
            _, res = core.score_row(row, h._profiles(), memo=self.app.scores)
        score = round(res["final_score"])
        verdict = REC_ES.get(res["recommendation"], res["recommendation"])
        later = " La lectura del modelo llega en un momento." if reading else ""
        # Only the window can fill a form, and only a role that passes the score and has its description may be
        # decided here; below the score «Postular de todos modos» keeps asking for its reason on the role's page.
        fill = ""
        if res["recommendation"] == "APPLY" and row.get("jd_path"):
            fill = (f'<div data-solo-ventana data-postular-llenar-caja><input type=hidden name=csrf value="{_e(h.sess["csrf"])}">'
                    f'<p><button type=button class="btn p" data-postular-llenar data-ref="{_e(deck_ref(key))}" data-visita=/formulario/visita '
                    f'data-clave="{_e(key)}">Postular y llenar en Hunter</button></p>'
                    '<p class=hint>Guarda tu decisión de postular y abre el formulario de la empresa en una ventana de Hunter. '
                    'Enviar sigue siendo tuyo.</p></div>')
        second = " data-secundario-en-ventana" if fill else ""
        return (f"<div class=intake-done role=status><div class=intake-role>{score_html(res)}"
                f"<div><b>{_e(row.get('title') or '(sin título)')} · {_e(row.get('company') or '')}</b>"
                f"<div>{verdict_badge_html(res)}</div></div></div>"
                f"<p class=hint>Mandada. Puntaje por reglas: {score} · {_e(verdict)}.{later}</p>"
                f"{fill}<p><a class=\"btn p\"{second} href=\"/vacante?k={urllib.parse.quote(key, safe='')}\">"
                "Abrir la vacante</a></p></div>")

    def estado(self, h):
        """`GET /capturar?estado=1`, asked by the sheet while it waits: where the link's reading stands."""
        with self.app.lock:
            job = h.sess.get("llm_job")
            if not job:
                return self._answer(h, {"estado": "nada"})
            if job["running"] and not job.get("key"):
                return self._answer(h, {"estado": "leyendo"})
            if job.get("error") and not job.get("key"):
                h.sess.pop("llm_job", None)
                draft = h.sess.pop("capture_form", {})
                draft.setdefault("error", job["error"])
                h.sess.pop("flash", None)
                return self._answer(h, {"estado": "error", "html": self._form_again(h, draft)})
            key, reading = job.get("key"), bool(job.get("key"))
            if not key:  # the capture finished and no reading was started: its own job ends here
                h.sess.pop("llm_job", None)
                key = (urllib.parse.parse_qs(urllib.parse.urlsplit(job.get("url") or "").query).get("k") or [""])[0]
            h.sess.pop("flash", None)  # the sheet already says it; the vacante's own page follows the reading
        if not key:
            return self._answer(h, {"estado": "nada"})
        return self._answer(h, {"estado": "listo", "html": self._result(h, key, reading)})

    def capturar(self, h):
        if h.q.get("estado"):
            return self.estado(h)
        draft = h.sess.pop("capture_form", {})
        flash = h.sess.get("flash")
        if flash and draft.get("error") and flash[1] == draft["error"]:
            h.sess.pop("flash")  # a reading that failed says its reason beside the field, not twice
        text = draft.get("texto", h.q.get("texto", ""))
        base = f"http://127.0.0.1:{self.app.port}/capturar?texto="
        script = ("javascript:(()=>{window.open(" + json.dumps(base)
                  + "+encodeURIComponent(location.href+' · '+document.title),'_blank','noopener')})()")
        phone = h.sess.get("via") == "phone"
        gmail = gmail_alerts.shown_state(self.app.gmail_state).get("connected")
        browser = ("<div class=box><h3>Desde el navegador</h3><p>Desde tu Mac: arrastra <b>★ Mandar a Hunter</b> a tus marcadores.</p></div>"
                   if phone else
                   f"<div class=box><h3>Desde el navegador</h3><p>Arrastra este enlace a tus marcadores: "
                   f"<a href=\"{_e(script)}\">★ Mandar a Hunter</a>.</p>"
                   "<p class=hint>El marcador abre esta pantalla con el enlace y el título. "
                   "Calificar requiere tu toque dentro de la app abierta.</p>"
                   "<p class=hint>El marcador corre en tu navegador, que necesita su propia sesión de Hunter: "
                   "ábrela una vez, desde aquí, mientras Hunter siga encendido.</p>"
                   f"<form method=post action=/capturar/navegador>{_hidden(h.sess['csrf'])}"
                   "<button class=\"btn t\">Abrir Hunter en mi navegador</button></form></div>")
        mail = ("<p>Mándate el enlace desde la cuenta de Gmail conectada, con asunto «Vacante Puesto at Empresa». "
                "Entra con Buscar ahora o la búsqueda diaria. El correo no se marca, mueve ni borra.</p>" if gmail else
                "<p>Conecta Gmail en <a href=/fuentes>Fuentes y conexiones</a> para mandarte vacantes por correo.</p>")
        body = ("<h1>Mandar una vacante</h1><p class=sub>Pega una vacante que encontraste tú; Hunter la califica con tus perfiles.</p>"
                f"<div class=box>{capture_form_html(h.sess['csrf'], draft, text)}</div>"
                + browser + f"<div class=box><h3>Por correo</h3>{mail}</div>"
                + f"<div class=box id=proceso><h3>Un proceso que ya llevas</h3>{self._followed(h)}</div>")
        h.page("/capturar", "Mandar vacante", h._example_warning() + body)

    @staticmethod
    def _followed(h):
        """One line for a company the person is already in a process with, so Hunter follows its mail."""
        names = mail_follow.names()
        listed = (f"<p class=hint>Hunter ya sigue el correo de: {_e(', '.join(names))}.</p>" if names else "")
        return ("<p>¿Postulaste fuera de Hunter, o una empresa te escribió? Escribe su nombre y Hunter sigue su correo. "
                "Nunca marca nada como postulado sin que lo confirmes tú.</p>"
                f"<form method=post action=/correo/empresa>{_hidden(h.sess['csrf'])}"
                "<label for=empresa-proceso>Empresa</label><input id=empresa-proceso name=empresa maxlength=60 required>"
                f"<div class=row><button class=\"btn t\">Seguir su correo</button></div></form>{listed}")

    def navegador(self, h, form):
        """A one-time entry link for the person's browser; the window opens `/entrar` links there.
        Mac sessions only: a paired phone must not mint a Mac-local session."""
        h._redirect("/entrar?t=" + self.app.mint_browser_entry())

    def _opens_a_page(self, form):
        """True for a link that is read over the network, which may wait on the page and the model."""
        try:
            url, _, _ = capture.fields(form.get("texto", ""))
            return bool(url) and not discover.is_never_fetch(url) and not (form.get("jd") or "").strip()
        except ValueError:
            return False

    def guardar_captura(self, h, form):
        profiles, sess, notes, saved = h._profiles(), h.sess, [], {}
        sheet = form.get("hoja") == "1"  # the sheet's script asks for JSON; without scripts every path redirects as before
        draft = {k: form.get(k, "") for k in ("texto", "title", "company", "location", "jd")}

        def refused(exc):
            """The form again, with what the link did give and the reason, which the page draws beside its field."""
            found = getattr(exc, "found", {})
            more = isinstance(exc, capture.NeedsMore)
            # An OSError's text can name a path or the page: only a ValueError's own sentence is the person's to read.
            sess["capture_form"] = {**{k: v or found.get(k, "") for k, v in draft.items()},
                                    "faltan": "1" if more else "",
                                    "error": str(exc) if isinstance(exc, ValueError) else "No pude guardar la vacante. Inténtalo otra vez.",
                                    "link_error": exc.link if more else "", "campos": "1" if more and exc.by_field else "",
                                    "hinted": ",".join(exc.hinted) if more else ""}

        def capture_it():
            http = self.app.capture_client_factory()
            try:
                saved["key"] = capture_one(form, profiles, targets_path=self.app.targets_path, http=http,
                                           lock=self.app.lock, read=False, notes=notes)
            except (OSError, ValueError) as exc:
                with self.app.lock:
                    refused(exc)
                raise
            return "/vacante?k=" + urllib.parse.quote(saved["key"], safe="")

        def then_read(leaving=False):
            state = self._read_state(h, saved["key"])
            if leaving and sess.get("llm_job") and sess["llm_job"].get("key") == saved["key"]:
                sess["llm_job"]["opens"] = True  # the form already left: /claude sends the person to the vacante
            sess["flash"] = ("ok", " ".join(notes + ["Guardada: la mandaste tú; el puntaje por ahora es de reglas."])
                             + self.READ_SENTENCE[state])
            return state

        if self._opens_a_page(form):
            # The page and the model can take many seconds: the form answers at once and the job
            # opens the vacante, which then shows the reading's own progress.
            try:
                with self.app.lock:
                    self.jobs.start(h, capture_it, label="Leyendo el enlace…", back="/capturar",
                                    after=lambda: then_read(leaving=True))
            except ValueError as exc:
                if sheet:
                    return self._answer(h, {"estado": "error", "html": self._form_again(h, {**draft, "error": str(exc)})})
                h._flash("err", str(exc))
                sess["capture_form"] = draft
                return h._redirect("/capturar")
            if sheet:
                return self._answer(h, {"estado": "leyendo"})
            return h._redirect("/claude")
        try:
            url = capture_it()
        except (OSError, ValueError):
            if sheet:
                return self._answer(h, {"estado": "error", "html": self._form_again(h, sess.pop("capture_form", draft))})
            return h._redirect("/capturar")
        started = then_read() == "started"
        if sheet:
            sess.pop("flash", None)
            return self._answer(h, {"estado": "listo", "html": self._result(h, saved["key"], started)})
        h._redirect(url)

    def pegar(self, h, form):
        with self.app.lock:
            r = core.find_row(form.get("k", ""), self.app.targets_path)
        if r is None:
            h._flash("err", "No encontré esa vacante.")
            return h._redirect("/decidir?vista=sin-descripcion")
        try:
            res = paste_jd(r, form.get("jd"), h._profiles(), lock=self.app.lock, read=False)
        except ValueError as e:
            h._flash("err", str(e))
            return h._redirect(h._back(form, "/decidir?vista=sin-descripcion"))
        h._flash("ok", f"Calificada por reglas: {round(res['final_score'])} · "
                       f"{REC_ES.get(res['recommendation'], res['recommendation'])}." + self.READ_SENTENCE[self._read_state(h, r["key"])])
        # Decidir's «Sin descripción» hands over to its next row; every other door lands on the role it qualified.
        h._redirect(h._back({"volver": form.get("siguiente")}, "/vacante?k=" + urllib.parse.quote(r["key"], safe="")))

    def buscar(self, h, form):
        if not self.app.search.start():
            h._flash("err", "Ya hay una búsqueda en curso.")
        h._redirect("/")

    def alerta(self, h, form):
        text = form.get("texto") or ""
        try:
            s = linkedin_alerts.run([text], targets_path=self.app.targets_path, client=self.app.client_factory(),
                                    lock=self.app.lock)
        except Exception as e:
            failures.record(failures.route(h), e)
            h._flash("err", f"No pude leer la alerta: {e}")
            return h._redirect("/fuentes?fuente=alerta")
        if not s["cards"]:
            h._flash("err", "No encontré vacantes en ese texto. Pega el correo original completo.")
            return h._redirect("/fuentes?fuente=alerta")
        h._flash("ok", f"{ui_text.n(s['cards'], 'vacante', 'vacantes')} en la alerta: {ui_text.n(len(s['new']), 'nueva', 'nuevas')} "
                          f"({s['needs_jd']} sin descripción), {ui_text.n(s['known'] + s['dup'], 'ya conocida', 'ya conocidas')}.")
        h._redirect("/decidir?vista=sin-descripcion" if s["needs_jd"] else "/")
