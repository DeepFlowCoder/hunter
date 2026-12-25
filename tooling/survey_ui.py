"""Lo que busco, borrador and «Armar mis listas con IA» screens (the questions are memoria_ui's conversation). `Views` is built and routed in app.make_handler.

What the person told Hunter stays in the private folder and nothing leaves the Mac unless the person confirms
«Armar mis listas con IA» on its review screen (survey_ai); the draft writes into the private profiles only when
«Guardar en mis perfiles» is pressed.
"""
import os
import secrets
import urllib.parse
try:
    import providers
    import role_fit
    import survey
    import survey_ai
    import triage
    from fit_ui import LIST_LABEL
    from profile_edit import private_profiles, profile_label
    from ui_base import _e, _hidden, field_mark, refused_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import providers, role_fit, survey, survey_ai, triage
    from tooling.fit_ui import LIST_LABEL
    from tooling.profile_edit import private_profiles, profile_label
    from tooling.ui_base import _e, _hidden, field_mark, refused_html

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

STEP_BAR = "<p class=hint><b>Paso %d de 3</b> · %s · Crea tu perfil de valor con IA</p>"
IDEAL_QUESTION = "Cuánto debe ser nuevo (%)"
FIX = "Corrige la pregunta «{}», marcada abajo."


def _profiles():
    """[(file name, label, profile)] in scoring order."""
    return [(os.path.basename(p), profile_label(triage.load_profile(p), i), triage.load_profile(p))
            for i, p in enumerate(private_profiles())]


def _kept(form, prefixes):
    """What a refused send typed, to draw again in place of the saved values (never the CSRF token)."""
    return {k: v for k, v in form.items() if k.startswith(prefixes)}


def _show(change, value):
    if change == "places":
        return ", ".join(value) or "(vacío)"
    if change == "salary":
        return f"{value:,.0f}" if value else "sin mínimo"
    return ", ".join(value) or "(vacío)"


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/perfil/borrador", self.borrador),
            rutas.Route("POST", "/perfil/borrador", self.guardar_borrador),
            rutas.Route("POST", "/perfil/borrador/ia", self.ia_revisar),
            rutas.Route("POST", "/perfil/borrador/ia-armar", self.ia_armar),
        ]

    def __init__(self, app, jobs):
        self.app, self.jobs = app, jobs

    def borrador(self, h):
        sent = h.sess.pop("draft_sent", None)
        a = survey.load()
        profiles = _profiles()
        if not a:
            h._flash("err", "Primero cuéntale a Hunter lo que buscas.")
            return h._redirect("/perfil/encuesta")
        if not profiles:
            h._flash("err", "Todavía no tienes un perfil propio: créalo primero.")
            return h._redirect("/bienvenida")
        lists = survey.lists_text(a)
        proposal = survey_ai.current(a)
        if proposal:
            lists = {**lists, **{name: text for name, text in proposal["lists"].items() if text}}
        shared = survey.profile_lists([prof for _, _, prof in profiles])
        own = {name for name, text in lists.items() if not text.strip() and shared.get(name)}
        lists.update({name: shared[name] for name in own})
        ideal = a.get("new") if a.get("new") is not None else survey.ideal_default(profiles[0][2])
        ideal = f"{float(ideal):g}"
        if sent:
            lists = {name: sent["form"].get(f"fit_{name}", "") for name in lists}
            own = {name for name in lists if sent["form"].get(f"fit_{name}_perfil")}
            ideal = sent["form"].get("fit_ideal", "")

        def checked(name, first=True):
            # As the refused send left it, else `first`: a filter change replaces a whole list, so it arrives unticked.
            return " checked" if (sent["form"].get(name) if sent else first) else ""
        ideal_attrs, ideal_note = field_mark(sent, "fit_ideal")
        rows = []
        for change in survey.CHANGES:
            per = {label: survey.proposals(a, prof).get(change) for _, label, prof in profiles}
            per = {label: v for label, v in per.items() if v}
            if not per:
                continue
            rows.append(f"<li><label style=\"display:flex;align-items:center;gap:8px;font-weight:600\"><input type=checkbox name=cambio_{change} value=1{checked(f'cambio_{change}', first=False)} style=\"width:auto\"> "
                        f"<b>{_e(survey.CHANGE_ES[change])}</b></label><ul>"
                        + "".join(f"<li>{_e(label)}: {_e(_show(change, cur))} → <mark>{_e(_show(change, new))}</mark></li>"
                                  for label, (cur, new) in per.items()) + "</ul></li>")
        currency = f" (en {_e(a.get('currency'))}, sin convertir)" if a.get("salary") else ""
        changes = (f"<h3 style=\"margin-top:20px\">Cambios propuestos a tus filtros</h3><p class=hint>Acepta cada uno por separado{currency}; "
                   "lo que no marques se queda como está.</p>"
                   f"<ul style=\"list-style:none;padding:0\">{''.join(rows)}</ul>" if rows else
                   "<p class=hint>Tus filtros de lugar, sueldo y nivel ya coinciden con tus respuestas.</p>")

        whose = "de tus perfiles" if len(profiles) > 1 else "de tu perfil"

        def area(name):
            # The hidden field tells «Guardar en mis perfiles» that this list showed the profile's own, so emptying
            # it is on purpose.
            note, mark, described, below = "", "", "", ""
            if name in own:
                note, mark = f" <span class=hint>{whose}</span>", f"<input type=hidden name=fit_{name}_perfil value=1>"
            elif shared.get(name, "") is None and not lists[name].strip():
                # The sentence goes under the box: in the label it wraps and drops this box below its neighbour's.
                note = " <span class=hint>distinta en cada perfil</span>"
                described = f" aria-describedby=fit_{name}_nota"
                below = f"<p class=hint id=fit_{name}_nota>Si la dejas vacía, cada perfil conserva la suya.</p>"
            return (f"<label for=fit_{name}>{_e(LIST_LABEL[name])}{note}</label>{mark}"
                    f"<textarea id=fit_{name} name=fit_{name}{described}>{_e(lists[name])}</textarea>{below}")

        boxes = "".join(f"<label style=\"display:flex;align-items:center;gap:8px;font-weight:600\"><input type=checkbox name=perfil_{_e(n)} value=1{checked(f'perfil_{n}')} style=\"width:auto\"> "
                        f"{_e(label)}</label>" for n, label, _ in profiles)
        origin = (f"Armado con tus respuestas y {_e(providers.PROVIDERS[proposal['provider']]['short'])}; "
                  f"la app quitó {proposal['dropped']} elemento{'' if proposal['dropped'] == 1 else 's'} que no salían de tus respuestas. "
                  "Revisa y ajusta cada lista." if proposal else
                  "Armado en tu Mac con tus respuestas; no salió nada.")
        ai_box = (f"<form method=post action=/perfil/borrador/ia class=box>{_hidden(h.sess['csrf'])}"
                  f"<h3>Armar mis listas con IA</h3><p>Un modelo propone las listas con tus respuestas 1 a 5; "
                  f"antes de enviar ves exactamente qué sale, a qué empresa y cuánto cuesta.</p>"
                  f"<div class=row><button>Armar mis listas con IA</button>"
                  f"<a class=btn href=#fit_do>Escribirlas yo</a></div></form>")
        body = (f"{refused_html(sent, {'fit_ideal': IDEAL_QUESTION}, FIX)}{STEP_BAR % (2, 'Tus listas')}<h1>Borrador</h1><p class=sub>{origin} Escribe y "
                f"ajusta las cuatro listas: una cosa por línea y <b>*</b> al inicio para tus principales. "
                f"Nada se guarda hasta «Guardar en mis perfiles».</p>{ai_box}"
                f"<form method=post action=/perfil/borrador class=box>{_hidden(h.sess['csrf'])}"
                f"<div class=two><div>{area('do')}</div><div>{area('avoid')}</div></div>"
                f"<div class=two><div>{area('strengths')}</div><div>{area('learn')}</div></div>"
                f"<label for=fit_ideal>{IDEAL_QUESTION} "
                f"<span class=hint>entre 5 y 95</span></label>"
                f"<input id=fit_ideal name=fit_ideal inputmode=decimal value=\"{_e(ideal)}\"{ideal_attrs}>{ideal_note}"
                f"{changes}<h3 style=\"margin-top:20px\">Guardar en</h3>{boxes}"
                f"<div class=row><button class=p>Guardar en mis perfiles</button>"
                f"<a class=btn href=/perfil/encuesta>Volver con Hunter</a>"
                f"<span class=hint>Se conserva una copia de la versión anterior de cada perfil.</span></div></form>")
        h.page("/perfil", "Borrador", body)

    def guardar_borrador(self, h, form):
        a = survey.load()
        paths = {os.path.basename(p): p for p in private_profiles()}
        lists = {name: form.get(f"fit_{name}") or "" for name in role_fit.LISTS}
        cleared = {name for name, text in lists.items() if form.get(f"fit_{name}_perfil") and not text.strip()}
        try:
            with self.app.lock:
                names = survey.save(
                    paths, {n for n in paths if form.get(f"perfil_{n}")}, lists,
                    form.get("fit_ideal"), a, {c for c in survey.CHANGES if form.get(f"cambio_{c}")}, cleared)
        except (ValueError, OSError) as e:
            h.sess["draft_sent"] = {"form": _kept(form, ("fit_", "cambio_", "perfil_")), "error": str(e),
                                    "field": getattr(e, "field", None)}
            return h._redirect("/perfil/borrador")
        h._flash("ok", f"Listas guardadas en {len(names)} perfil{'es' if len(names) != 1 else ''}. "
                       "Queda la copia anterior de cada uno. Falta el paso 3.")
        h._redirect("/perfil/valor?p=" + urllib.parse.quote(names[0]))

    def ia_revisar(self, h, form):
        a = survey.load()
        if not a:
            h._flash("err", "Primero cuéntale a Hunter lo que buscas.")
            return h._redirect("/perfil/encuesta")
        try:
            snapshot = survey_ai.preview(a)
        except ValueError as e:
            h._flash("err", str(e))
            return h._redirect("/perfil/borrador")
        token = secrets.token_urlsafe(18)
        h.sess["survey_preview"] = (token, snapshot)
        company = providers.PROVIDERS[snapshot["provider"]]
        body = (f"<h1>Revisar antes de enviar</h1><p class=sub>{_e(company['company'])} · "
                f"{_e(snapshot['model'])} · costo estimado ≈ US${snapshot['cost']:.4f}</p>"
                f"<div class=box><p>Solo este texto saldrá a {_e(company['company'])} con tu clave del Llavero: tus "
                f"respuestas 1 a 5 ({snapshot['chars']} caracteres con las instrucciones). Sueldo, moneda, modalidad, "
                f"lugares y tu CV no salen.</p><p class=hint>{_e(company['policy'])} La clave se lee solo al confirmar. "
                f"El proveedor se elige en Claude y gastos.</p>"
                f"<details open><summary>El texto completo</summary><pre style=\"white-space:pre-wrap\">{_e(snapshot['text'])}</pre></details></div>"
                f"<form class=box method=post action=/perfil/borrador/ia-armar>{_hidden(h.sess['csrf'])}"
                f"<input type=hidden name=revision value=\"{_e(token)}\">"
                f"<label><input style=\"width:auto\" type=checkbox name=confirmo value=si required> Revisé lo que se enviará.</label>"
                f"<div class=row><button class=p>Enviar a {_e(company['short'])} y armar mis listas</button>"
                f"<a class=btn href=/perfil/borrador>Escribirlas yo</a></div>"
                f"<p class=hint>El resultado es un borrador: nada se guarda en tus perfiles hasta «Guardar en mis perfiles».</p></form>")
        h.page("/perfil", "Revisar antes de enviar", body)

    def ia_armar(self, h, form):
        a = survey.load()
        try:
            preview = h.sess.get("survey_preview")
            if not preview or preview[0] != form.get("revision"):
                raise ValueError("La revisión venció; vuelve a revisar lo que se enviará.")
            survey_ai.validate_preview(a, preview[1], form.get("confirmo") == "si")
            snapshot = preview[1]

            def work():
                survey_ai.propose(a, snapshot, True, lock=self.jobs.lock)
                return "/perfil/borrador"
            self.jobs.start(h, work, label="Armando tus listas…", back="/perfil/borrador")
            h.sess.pop("survey_preview", None)
        except ValueError as e:
            h._flash("err", str(e))
            return h._redirect("/perfil/borrador")
        h._redirect("/claude")
