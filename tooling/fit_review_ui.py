"""Lo que busco › Encaje por rol: switch, lists, «Revisar K vacantes» and its permission screen.

Nothing here reads the Keychain or calls a model. The permission screen shows the exact text
of the first role; only the confirming POST starts the background run (fit_review.Run), whose
Caller reads the key on its first ask. `Views` is built and routed in app.make_handler.
"""
import math
import os
import secrets
import urllib.parse

try:
    import fit_review
    import fit_ui
    import profile_edit
    import providers
    import role_fit
    import second_reader
    import triage
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import fit_review, fit_ui, profile_edit, providers, role_fit, second_reader, triage
    from tooling.ui_base import _e, _hidden

STOPPED = {"cap": "Se detuvo al llegar al tope aprobado.", "stopped": "La detuviste.",
           "key": "No hay una clave que la app pueda usar en el Llavero (ver Claude y gastos).",
           "unpriced": "El modelo elegido no tiene precio conocido.",
           "failed": "El modelo falló dos veces seguidas (ver Claude y gastos)."}


def usd(value):
    """US$ rounded up to the cent: a nonzero charge is never shown as US$0.00."""
    return "precio no disponible" if value is None else f"US${math.ceil(round(value * 100, 6)) / 100:.2f}"


def _back(sel):
    return "/perfil?p=" + urllib.parse.quote(sel) if sel else "/perfil"


class Views:
    def __init__(self, app):
        self.app = app

    def _profiles(self):
        return triage.load_profiles()

    def _scan(self):
        return fit_review.scan(self._profiles(), self.app.lock)

    def section(self, h, prof, sel, fields, area, num):
        """The «Encaje por rol» box and lists form of /perfil for the chosen profile."""
        on = role_fit.enabled()
        selection = second_reader.selection("calificacion")
        company = providers.PROVIDERS[selection["provider"]]["company"]
        limit = second_reader.daily_usage()["limit_usd"]
        csrf = h.sess["csrf"]
        if on:
            switch = (f"<form method=post action=/perfil/encaje class=row>{_hidden(csrf, p=sel, estado='off')}"
                      "<button>Apagar el encaje</button><span class=hint>Vuelve al sistema de reglas.</span></form>")
        else:
            switch = (f"<form method=post action=/perfil/encaje>{_hidden(csrf, p=sel, estado='on')}"
                      f"<label for=centavos>Presupuesto diario para leer vacantes nuevas solas, en centavos de dólar"
                      f"</label><input id=centavos name=centavos type=number min=0 step=1 required "
                      f"value=\"{round(limit * 100)}\"><p class=hint>Hoy vale {_e(usd(limit))} al día. Con el encaje "
                      f"encendido, cada búsqueda envía a {_e(company)} las vacantes nuevas, una vez cada una, hasta "
                      "ese tope. Lo que releer cuesta tras cambiar tus listas siempre te lo pregunta.</p>"
                      "<button class=t>Encender el encaje</button></form>")
        found = self._scan()
        ready = any(role_fit.ready(role_fit.prefs(p)) for _, p in self._profiles())
        out = [f"<h2>Encaje por rol</h2><div class=box><p><b>{'Encendido' if on else 'Apagado'}.</b> El modelo lee qué harías "
               "de verdad en cada vacante y la app calcula el encaje con tus listas; sin encaje cuenta el sistema de reglas.</p>"
               + switch]
        if not ready:
            out.append("<p class=warn>Ningún perfil tiene todavía sus listas: escribe al menos lo que quieres hacer y "
                       "tus fortalezas.</p>")
        else:
            todo = len(found["roles"])
            line = (f"<p><b>{found['passing']}</b> pasan tus filtros · <b>{found['current']}</b> con lectura vigente · "
                    f"<b>{todo}</b> sin lectura</p>")
            snap = fit_review.snapshot(found, selection)
            if found["stale"]:
                each = fit_review.each_usd(selection)
                line += (f"<p class=warn>{found['stale']} lectura(s) quedaron viejas porque cambiaron tus listas o el "
                         f"modelo; renovarlas cuesta ≈{_e(usd(each * found['stale'] if each is not None else None))}. "
                         "No se relee nada sin que lo pidas aquí.</p>")
            out.append(line)
            if snap:
                out.append(f"<form method=post action=/perfil/encaje/revisar>{_hidden(csrf, p=sel)}"
                           f"<button class=t>Revisar {snap['count']} vacantes (≈{_e(usd(snap['typical']))})</button></form>")
        out.append(self.progress(csrf, sel))
        out.append("</div>")
        lists = (f"<form class=box method=post action=/perfil/encaje/listas>{_hidden(csrf, p=sel)}"
                 + fit_ui.form_html(prof, fields, area, num)
                 + "<div class=row><button class=t>Guardar listas</button><span class=hint>Guardar no envía nada ni "
                   "lee vacantes. Se conserva una copia de la versión anterior.</span></div></form>")
        return "".join(out) + lists

    def progress(self, csrf, sel):
        st = self.app.fit_review.status
        if st["running"]:
            return (f"<p role=status>Revisando vacantes… {st['done']} de {st['total']} · {_e(usd(st['spent']))} de "
                    f"{_e(usd(st['cap']))}. Puedes seguir usando la app; recarga para ver el avance.</p>"
                    f"<form method=post action=/perfil/encaje/detener class=row>{_hidden(csrf, p=sel)}"
                    "<button>Detener</button></form>")
        if st["finished"]:
            why = STOPPED.get(st["reason"]) or (f"Se detuvo por un error ({_e(st['reason'])})." if st["reason"] else "")
            return (f"<p role=status>Revisión terminada a las {_e(st['finished'])}: {st['done']} de {st['total']} "
                    f"vacante(s), costo real {_e(usd(st['spent']))} de un tope de {_e(usd(st['cap']))}"
                    + (f", {st['failed']} sin lectura" if st["failed"] else "") + f". {why}</p>")
        return ""

    # ---------- POST handlers ----------
    def switch(self, h, form):
        sel = form.get("p", "")
        try:
            if form.get("estado") == "on":
                cents = (form.get("centavos") or "").strip()
                if not cents.isdigit():
                    raise ValueError("Escribe el presupuesto diario en centavos, un número entero de cero en adelante.")
                with self.app.lock:
                    second_reader.set_daily_budget(str(int(cents) / 100))
                    role_fit.set_enabled(True)
                h._flash("ok", f"Encaje encendido: cada búsqueda lee solas las vacantes nuevas hasta "
                               f"{usd(int(cents) / 100)} al día.")
            else:
                with self.app.lock:
                    role_fit.set_enabled(False)
                h._flash("ok", "Encaje apagado: el sistema de reglas, como siempre.")
        except (ValueError, OSError) as error:
            h._flash("err", str(error))
        h._redirect(_back(sel))

    def lists(self, h, form):
        paths = {os.path.basename(p): p for p in profile_edit.private_profiles()}
        sel = form.get("p", "")
        try:
            path = paths.get(sel)
            if path is None:
                raise ValueError("No encontré ese perfil.")
            with self.app.lock:
                saved = fit_ui.apply_form(triage.load_profile(path), form)
                profile_edit.save_profile(path, saved)
                if form.get("fit_todos") and "fit" in saved:
                    for other in paths.values():
                        if other != path:
                            profile_edit.save_profile(other, {**triage.load_profile(other), "fit": saved["fit"]})
            found = self._scan()
            each = fit_review.each_usd(second_reader.selection("calificacion"))
            note = (f" {found['stale']} lectura(s) quedaron viejas; renovarlas cuesta "
                    f"≈{usd(each * found['stale'] if each is not None else None)}. No se leyó nada."
                    if found["stale"] else " No se leyó nada.")
            h._flash("ok", "Listas guardadas." + note)
        except (ValueError, OSError) as error:
            h._flash("err", str(error))
        h._redirect(_back(sel))

    def review(self, h, form):
        sel = form.get("p", "")
        selection = second_reader.selection("calificacion")
        snap = fit_review.snapshot(self._scan(), selection)
        if snap is None:
            h._flash("err", "No hay vacantes que revisar, o el modelo no tiene precio conocido.")
            return h._redirect(_back(sel))
        token = secrets.token_urlsafe(18)
        h.sess["fit_preview"] = (token, snap)
        provider = providers.PROVIDERS[snap["provider"]]
        body = (f"<h1>Revisar antes de enviar</h1><p class=sub>{snap['count']} vacantes · {_e(snap['model'])}</p>"
                f"<div class=box><p>Por cada vacante saldrán a <b>{_e(provider['company'])}</b>, con el modelo "
                f"<b>{_e(snap['model'])}</b> y tu clave del Llavero, solo la empresa, el puesto, la ubicación y la "
                "descripción, y tus cuatro listas sin ★ ni pesos. Nunca salen tu CV, la encuesta, el sueldo, los "
                "lugares, los pesos, los contactos, las notas ni las grabaciones.</p>"
                f"<p>Costo típico: <b>≈{_e(usd(snap['typical']))}</b> (promedio de tus lecturas recientes). Tope de esta "
                f"corrida: <b>{_e(usd(snap['cap']))}</b>: no gasta más de eso y no usa tu presupuesto diario.</p>"
                "<p class=hint>La clave se lee solo al confirmar. Puedes detener la corrida; lo ya leído se conserva.</p>"
                f"<details><summary>Ver el texto exacto de la primera vacante</summary><p class=hint>Instrucción fija</p>"
                f"<pre>{_e(snap['system'])}</pre><p class=hint>Mensaje</p><pre>{_e(snap['text'])}</pre></details></div>"
                f"<form class=box method=post action=/perfil/encaje/leer>{_hidden(h.sess['csrf'], p=sel, revision=token)}"
                "<label><input style=\"width:auto\" type=checkbox name=confirmo value=si required> Revisé lo que se "
                "enviará.</label>"
                f"<button class=p>Enviar a {_e(provider['label'])} y revisar {snap['count']} vacantes</button>"
                f"<a class=btn href=\"{_e(_back(sel))}\">Cancelar</a></form>")
        h.page("/perfil", "Revisar antes de enviar", body)

    def read(self, h, form):
        sel = form.get("p", "")
        try:
            preview = h.sess.get("fit_preview")
            if not preview or preview[0] != form.get("revision"):
                raise ValueError("La revisión venció; vuelve a revisar lo que se enviará.")
            if form.get("confirmo") != "si":
                raise ValueError("Marca «Revisé lo que se enviará» para continuar.")
            snap, selection = preview[1], second_reader.selection("calificacion")
            found = self._scan()
            if not fit_review.matches(snap, found, selection):
                raise ValueError("Cambiaron las vacantes, tus listas o el modelo desde que revisaste; revisa de nuevo.")
            caller = self.app.fit_caller(lock=self.app.lock, cap=second_reader.RunCap(snap["cap"]))
            if not self.app.fit_review.start(found["roles"], caller, caller.cap):
                raise ValueError("Ya hay una revisión en curso.")
            h.sess.pop("fit_preview", None)
            h._flash("ok", f"Revisando {len(found['roles'])} vacante(s) en segundo plano, con un tope de "
                           f"{usd(snap['cap'])}.")
        except ValueError as error:
            h._flash("err", str(error))
        h._redirect(_back(sel))

    def stop(self, h, form):
        self.app.fit_review.stop()
        h._flash("ok", "Deteniendo: termina la vacante en curso y no pide más.")
        h._redirect(_back(form.get("p", "")))
