"""Mandar una vacante: capture page and form, pasted descriptions, Buscar ahora and alerts. `Views` is built and routed in app.make_handler."""
import json
import urllib.parse
try:
    import linkedin_alerts
    import app_core as core
    from app_core import capture_one, paste_jd
    from cards_html import capture_form_html
    from ui_base import REC_ES, _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import linkedin_alerts
    from tooling import app_core as core
    from tooling.app_core import capture_one, paste_jd
    from tooling.cards_html import capture_form_html
    from tooling.ui_base import REC_ES, _e, _hidden


class Views:
    def __init__(self, app):
        self.app = app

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

    def guardar_captura(self, h, form):
        try:
            key = capture_one(form, h._profiles(), targets_path=self.app.targets_path,
                              http=self.app.capture_client_factory(), lock=self.app.lock)
            h._flash("ok", "Guardada: la mandaste tú. Revisa el puntaje o completa la descripción.")
            return h._redirect("/vacante?k=" + urllib.parse.quote(key, safe=""))
        except (OSError, ValueError) as exc:
            h.sess["capture_form"] = {k: form.get(k, "") for k in ("texto", "title", "company", "location", "jd")}
            h._flash("err", str(exc))
            h._redirect("/capturar")

    def pegar(self, h, form):
        with self.app.lock:
            r = core.find_row(form.get("k", ""), self.app.targets_path)
        if r is None:
            h._flash("err", "No encontré esa vacante.")
            return h._redirect("/decidir?vista=sin-descripcion")
        try:
            res = paste_jd(r, form.get("jd"), h._profiles(), lock=self.app.lock)
        except ValueError as e:
            h._flash("err", str(e))
            return h._redirect(h._back(form, "/decidir?vista=sin-descripcion"))
        h._flash("ok", f"Calificada: {round(res['final_score'])} · "
                          f"{REC_ES.get(res['recommendation'], res['recommendation'])}")
        h._redirect("/vacante?k=" + urllib.parse.quote(r["key"], safe=""))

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
            h._flash("err", f"No pude leer la alerta: {e}")
            return h._redirect("/fuentes")
        if not s["cards"]:
            h._flash("err", "No encontré vacantes en ese texto. Pega el correo original completo.")
            return h._redirect("/fuentes")
        h._flash("ok", f"{s['cards']} vacante(s) en la alerta: {len(s['new'])} nueva(s) "
                          f"({s['needs_jd']} sin descripción), {s['known'] + s['dup']} ya conocida(s).")
        h._redirect("/decidir?vista=sin-descripcion" if s["needs_jd"] else "/")
