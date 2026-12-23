"""Mandar una vacante: capture page and form, pasted descriptions, Buscar ahora and alerts. `Views` is built and routed in app.make_handler."""
import json
import urllib.parse
try:
    import capture
    import discover
    import failures
    import linkedin_alerts
    import app_core as core
    from app_core import capture_one, paste_jd
    from cards_html import capture_form_html
    import ui_text
    from ui_base import REC_ES, _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import capture, discover, failures, linkedin_alerts, ui_text
    from tooling import app_core as core
    from tooling.app_core import capture_one, paste_jd
    from tooling.cards_html import capture_form_html
    from tooling.ui_base import REC_ES, _e, _hidden


class Views:
    def __init__(self, app, jobs):
        self.app, self.jobs = app, jobs

    def _read_later(self, h, key):
        """Rules are saved; the model reads the description in the background. -> sentence for the flash."""
        state = self.jobs.read_role(h, key, h._profiles(), targets_path=self.app.targets_path)
        return {"started": " El modelo está leyendo la descripción: la página se actualiza sola.",
                "busy": " Ya hay otra lectura en curso, así que por ahora se queda con el puntaje de reglas.",
                "no-description": " Sin descripción no hay nada que leer: pégala aquí."}[state]

    def capturar(self, h):
        draft = h.sess.pop("capture_form", {})
        text = draft.get("texto", h.q.get("texto", ""))
        base = f"http://127.0.0.1:{self.app.port}/capturar?texto="
        script = ("javascript:(()=>{window.open(" + json.dumps(base)
                  + "+encodeURIComponent(location.href+' · '+document.title),'_blank','noopener')})()")
        body = ("<h1>Mandar una vacante</h1><p class=sub>La que encontraste tú siempre aparece. "
                "Se califica con todos tus perfiles y aparece con el chip «la mandaste tú».</p>"
                f"<div class=box>{capture_form_html(h.sess['csrf'], draft, text)}</div>"
                f"<div class=box><h3>Desde el navegador</h3><p>Arrastra este enlace a tus marcadores: "
                f"<a href=\"{_e(script)}\">★ Mandar a Hunter</a>.</p>"
                "<p class=hint>El marcador abre esta pantalla con el enlace y el título. "
                "Calificar requiere tu toque dentro de la app abierta.</p>"
                "<p class=hint>El marcador corre en tu navegador, que necesita su propia sesión de Hunter: "
                "ábrela una vez, desde aquí, mientras Hunter siga encendido.</p>"
                + ("" if h.sess.get("via") == "phone" else
                   f"<form method=post action=/capturar/navegador>{_hidden(h.sess['csrf'])}"
                   "<button class=\"btn t\">Abrir Hunter en mi navegador</button></form>")
                + "</div>"
                "<div class=box><h3>Por correo</h3><p>Mándate el enlace desde la cuenta de Gmail conectada, "
                "con asunto «Vacante Puesto at Empresa». Entra con Buscar ahora o la búsqueda diaria. "
                "El correo no se marca, mueve ni borra.</p></div>")
        h.page("/capturar", "Mandar vacante", h._example_warning() + body)

    def navegador(self, h, form):
        """A one-time entry link for the person's browser; the window opens `/entrar` links there.
        Mac sessions only: a paired phone must not mint a Mac-local session."""
        if h.sess.get("via") == "phone":
            return h._plain(403, "Esto solo se puede hacer desde la Mac.")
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
        draft = {k: form.get(k, "") for k in ("texto", "title", "company", "location", "jd")}

        def capture_it():
            http = self.app.capture_client_factory()
            try:
                saved["key"] = capture_one(form, profiles, targets_path=self.app.targets_path, http=http,
                                           lock=self.app.lock, read=False, notes=notes)
            except (OSError, ValueError) as exc:
                with self.app.lock:
                    # what the link did give, verified, saves retyping
                    sess["capture_form"] = {k: v or getattr(exc, "found", {}).get(k, "") for k, v in draft.items()}
                raise
            return "/vacante?k=" + urllib.parse.quote(saved["key"], safe="")

        def then_read(leaving=False):
            sentence = self._read_later(h, saved["key"])
            if leaving and sess.get("llm_job") and sess["llm_job"].get("key") == saved["key"]:
                sess["llm_job"]["opens"] = True  # the form already left: /claude sends the person to the vacante
            sess["flash"] = ("ok", " ".join(notes + ["Guardada: la mandaste tú; el puntaje por ahora es de reglas."])
                             + sentence)

        if self._opens_a_page(form):
            # The page and the model can take many seconds: the form answers at once and the job
            # opens the vacante, which then shows the reading's own progress.
            try:
                with self.app.lock:
                    self.jobs.start(h, capture_it, label="Leyendo el enlace…", back="/capturar",
                                    after=lambda: then_read(leaving=True))
            except ValueError as exc:
                h._flash("err", str(exc))
                sess["capture_form"] = draft
                return h._redirect("/capturar")
            return h._redirect("/claude")
        try:
            url = capture_it()
        except (OSError, ValueError) as exc:
            h._flash("err", str(exc))
            return h._redirect("/capturar")
        then_read()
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
                       f"{REC_ES.get(res['recommendation'], res['recommendation'])}." + self._read_later(h, r["key"]))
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
            return h._redirect("/fuentes")
        if not s["cards"]:
            h._flash("err", "No encontré vacantes en ese texto. Pega el correo original completo.")
            return h._redirect("/fuentes")
        h._flash("ok", f"{ui_text.n(s['cards'], 'vacante', 'vacantes')} en la alerta: {ui_text.n(len(s['new']), 'nueva', 'nuevas')} "
                          f"({s['needs_jd']} sin descripción), {ui_text.n(s['known'] + s['dup'], 'ya conocida', 'ya conocidas')}.")
        h._redirect("/decidir?vista=sin-descripcion" if s["needs_jd"] else "/")
