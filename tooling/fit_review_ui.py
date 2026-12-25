"""Lo que busco › the «Crea tu perfil de valor con IA» box and the lists form, also step 3 of 3 of that path
(/perfil/valor). The lists feed three of the evaluation's five criteria; whether Claude reads is the one switch of
Ajustes → Claude y gastos, and a saved list is read again in the next search, so nothing here calls a model.
`Views` is built and routed in app.make_handler.
"""
import os
import urllib.parse

try:
    import consent_ui
    import fit_ui
    import profile_edit
    import second_reader
    import survey
    import triage
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import consent_ui, fit_ui, profile_edit, second_reader, survey, triage
    from tooling.ui_base import _e, _hidden

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

FIX = ("Guarda tu clave o elige otro modelo en <a href=/ajustes/claude>Claude y gastos</a>; mientras, cuentan solo "
       "las reglas.")


def _back(sel, step=""):
    if step == "3":
        return "/perfil/valor?p=" + urllib.parse.quote(sel) if sel else "/perfil/valor"
    return "/perfil?p=" + urllib.parse.quote(sel) if sel else "/perfil"


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/perfil/valor", self.valor),
            rutas.Route("POST", "/perfil/encaje/listas", self.lists),
            rutas.Route("POST", "/perfil/encaje/restaurar", self.restore),
        ]

    def __init__(self, app):
        self.app = app

    def _profiles(self):
        return triage.load_profiles()

    def _head(self, on):
        why = second_reader.unavailable("calificacion") if on else ""
        if why:
            return f"<div class=box><p><b>Encendida, pero ninguna IA lee tus vacantes.</b> {_e(why)} {FIX}</p></div>"
        return (f"<div class=box><p><b>{'Encendida' if on else 'Apagada'}.</b> {'Claude' if on else 'La evaluación'} "
                "lee qué harías de verdad en cada vacante y la app suma los criterios con tus listas; sin lectura "
                "cuentan las reglas por palabras clave. Se enciende y se apaga en "
                "<a href=/ajustes/claude>Claude y gastos</a>.</p></div>")

    def restore_box(self, h, prof, sel):
        """With no list saved and an earlier copy that had some, the offer to bring them back; "" otherwise."""
        path = next((p for p in profile_edit.private_profiles() if os.path.basename(p) == sel), None)
        empty = not any((prof.get("fit") or {}).get(k) for k in ("do", "avoid", "strengths", "learn"))
        if not (path and empty and profile_edit.previous_lists(path)):
            return ""
        return ("<div class=box><p class=warn>Este perfil no tiene listas guardadas, pero Hunter conserva una copia "
                f"anterior que sí las tenía.</p><form method=post action=/perfil/encaje/restaurar>{_hidden(h.sess['csrf'], p=sel)}"
                "<button class=t>Restaurar mis listas</button><span class=hint> No envía nada ni lee vacantes.</span></form></div>")

    def weights_form(self, h, prof, sel, fields, num):
        """The weights and the ideal share of new work, under «Afinar la calificación»; the four lists travel hidden."""
        nudge = fit_ui.lists_nudge(prof)
        return (f"<form method=post action=/perfil/encaje/listas>{_hidden(h.sess['csrf'], p=sel)}"
                + "".join(f'<input type=hidden name={n} value="{_e(fields[n])}">' for n in fit_ui.FIELDS) + nudge
                + fit_ui.weights_html(prof, fields, num)
                + "<div class=row><button class=t>Guardar pesos</button><span class=hint>Guardar no envía nada ni "
                  "lee vacantes: se leen en la siguiente búsqueda, dentro del tope diario "
                  f"({consent_ui.cap_line()}). Se conserva una copia de la versión anterior.</span></div></form>")

    def box(self, sel):
        """The path with Hunter, under the profile: «Hablar con Hunter» is its one way in."""
        on, ready = survey.value_state(self._profiles())
        why = second_reader.unavailable("calificacion") if on else ""
        state = ("Claude lee tus vacantes con tus listas." if on and ready else
                 "Claude lee tus vacantes, pero ningún perfil tiene todavía sus listas." if on else
                 "La evaluación está apagada: cuentan solo las reglas.")
        invite = "Habla con Hunter, revisa tus listas y deja que el modelo lea tus vacantes con ellas."
        said = (f"<p><b>Ninguna IA lee tus vacantes.</b> {_e(why)} {FIX}</p><p>{invite}</p>" if why
                else f"<p><b>{_e(state)}</b> {invite}</p>")
        return (f"<div class=box><h3>Crea tu perfil de valor con IA</h3>{said}"
                "<div class=row><a class=\"btn t\" href=/perfil/encuesta>Hablar con Hunter</a>"
                "<a class=btn href=/perfil/memoria>Lo que Hunter sabe de ti</a></div></div>")

    def valor(self, h):
        """Paso 3 de 3: what the reading does once the lists are saved; the switch lives in Claude y gastos."""
        names = [os.path.basename(p) for p in profile_edit.private_profiles()]
        if not names:
            h._flash("err", "Todavía no tienes un perfil propio: créalo primero.")
            return h._redirect("/bienvenida")
        sel = h.q.get("p") if h.q.get("p") in names else names[0]
        on, ready = survey.value_state(self._profiles())
        nudge = ("" if ready else "<p class=hint>Primero guarda tus listas en el paso 2, o escríbelas tú.</p>")
        body = ("<p class=hint><b>Paso 3 de 3</b> · La IA lee tus vacantes · Crea tu perfil de valor con IA</p>"
                "<h1>La IA lee tus vacantes</h1><p class=sub>Con tus listas guardadas, Claude lee cada vacante en la "
                "siguiente búsqueda y califica cinco criterios con citas de la vacante. Lo que se envía y lo que cuesta "
                "está en Claude y gastos.</p>"
                + self._head(on) + nudge +
                "<div class=row><a class=btn href=/perfil/borrador>Volver al paso 2</a>"
                f"<a class=btn href=\"/perfil?p={_e(urllib.parse.quote(sel))}#encaje\">Escribir las listas yo</a>"
                f"<a class=btn href=\"/perfil?p={_e(urllib.parse.quote(sel))}\">Ir a Lo que busco</a></div>")
        h.page("/perfil", "La IA lee tus vacantes", body)

    def restore(self, h, form):
        paths = {os.path.basename(p): p for p in profile_edit.private_profiles()}
        sel = form.get("p", "")
        back = "/perfil?p=" + urllib.parse.quote(sel) if sel else "/perfil"
        path = paths.get(sel)
        try:
            with self.app.lock:
                lists = profile_edit.previous_lists(path) if path else {}
                prof = triage.load_profile(path) if path else {}
                if not lists or any((prof.get("fit") or {}).get(k) for k in lists):
                    raise ValueError("No hay listas anteriores que restaurar, o este perfil ya tiene las suyas.")
                profile_edit.save_profile(path, {**prof, "fit": {**(prof.get("fit") or {}), **lists}})
        except (ValueError, OSError) as error:
            h._flash("err", str(error))
            return h._redirect(back)
        h._flash("ok", "Listas restauradas desde la copia anterior. No se leyó nada: se leen en la siguiente búsqueda.")
        h._redirect(back)

    def lists(self, h, form):
        paths = {os.path.basename(p): p for p in profile_edit.private_profiles()}
        sel = form.get("p", "")
        path = paths.get(sel)
        back = "/perfil?p=" + urllib.parse.quote(sel) if sel else "/perfil"
        if path is None:
            h._flash("err", "No encontré ese perfil.")
            return h._redirect(back)
        try:
            with self.app.lock:
                saved = fit_ui.apply_form(triage.load_profile(path), form)
                profile_edit.save_profile(path, saved)
                if form.get("fit_todos") and "fit" in saved:
                    for other in paths.values():
                        if other != path:
                            profile_edit.save_profile(other, {**triage.load_profile(other), "fit": saved["fit"]})
        except (ValueError, OSError) as error:
            # profile_ui.perfil draws the page again from what was sent, with the refused field marked.
            h.sess["perfil_sent"] = {"p": sel, "form": {k: v for k, v in form.items() if k.startswith("fit_")},
                                     "error": str(error), "field": getattr(error, "field", None)}
            return h._redirect(back)
        h._flash("ok", "Listas guardadas. No se leyó nada: las vacantes se vuelven a leer en la siguiente búsqueda, "
                       "dentro de tu tope diario.")
        h._redirect(back)
