"""Lo que busco, encuesta y borrador screens. `Views` is built and routed in app.make_handler.

Nothing here reaches the network or a model: the survey is saved in the private folder and the draft only
writes into the private profiles when «Guardar en mis perfiles» is pressed.
"""
import os
import urllib.parse
try:
    import documents
    import role_fit
    import survey
    import triage
    from fit_ui import LIST_LABEL
    from profile_edit import private_profiles, profile_label
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import documents, role_fit, survey, triage
    from tooling.fit_ui import LIST_LABEL
    from tooling.profile_edit import private_profiles, profile_label
    from tooling.ui_base import _e, _hidden

CV_SHOWN = 20000
MODE_ES = {"remoto": "Remoto", "hibrido": "Híbrido", "presencial": "Presencial"}


def _master_cv():
    try:
        return (documents.CV_ROOT / "maestro.md").read_text(encoding="utf-8")[:CV_SHOWN]
    except OSError:
        return ""


def _profiles():
    """[(file name, label, profile)] in scoring order."""
    return [(os.path.basename(p), profile_label(triage.load_profile(p), i), triage.load_profile(p))
            for i, p in enumerate(private_profiles())]


def _show(change, value):
    if change == "places":
        return ", ".join(value) or "(vacío)"
    if change == "salary":
        return f"{value:,.0f}" if value else "sin mínimo"
    return ", ".join(value) or "(vacío)"


class Views:
    def __init__(self, app):
        self.app = app

    def encuesta(self, h):
        a = survey.load()
        cv = _master_cv()

        def area(name, label, hint):
            return (f"<label for=q_{name}>{_e(label)} <span class=hint>{_e(hint)}</span></label>"
                    f"<textarea id=q_{name} name=q_{name}>{_e(a.get(name) or '')}</textarea>")

        modes = "".join(f"<option value={m}{' selected' if a.get('mode') == m else ''}>{_e(t)}</option>"
                        for m, t in MODE_ES.items())
        money = "".join(f"<option{' selected' if (a.get('currency') or 'MXN') == c else ''}>{c}</option>"
                        for c in survey.CURRENCIES)
        cv_box = (f"<details open><summary>Tu CV maestro, para que lo tengas a un lado</summary>"
                  f"<pre style=\"white-space:pre-wrap;max-height:28rem;overflow:auto\">{_e(cv)}</pre></details>"
                  if cv else "<p class=hint>No encontré data/cv/maestro.md; puedes responder sin él.</p>")
        body = (f"<h1>Encuesta</h1><p class=sub>Siete preguntas para armar tus listas. Se guardan en tu "
                f"carpeta privada, en tu Mac: <b>no se envían a ningún modelo</b> y cuestan US$0.</p>"
                f"<form method=post action=/perfil/encuesta class=box>{_hidden(h.sess['csrf'])}"
                f"{area('do', '1. ¿Qué quieres hacer?', 'una cosa por línea; empieza con * las tres principales')}"
                f"{area('avoid', '2. ¿Qué quieres evitar?', 'una por línea')}"
                f"{area('strengths', '3. ¿En qué eres fuerte?', 'una por línea; mira tu CV abajo')}"
                f"{cv_box}"
                f"{area('learn', '4. ¿Qué quieres aprender?', 'una por línea')}"
                f"<label for=q_new>¿Cuánto de la vacante debe ser nuevo para ti? "
                f"<span class=hint>% entre 5 y 95; vacío = sin cambiar</span></label>"
                f"<input id=q_new name=q_new inputmode=decimal value=\"{_e(a.get('new') if a.get('new') is not None else '')}\">"
                f"{area('level', '5. ¿Qué nivel y títulos aceptarías?', 'uno por línea, por ejemplo «senior», «lead»')}"
                f"<div class=two><div><label for=q_salary>6. Sueldo mínimo anual "
                f"<span class=hint>0 = no juzgar</span></label>"
                f"<input id=q_salary name=q_salary inputmode=decimal value=\"{_e(a.get('salary') or '')}\"></div>"
                f"<div><label for=q_currency>Moneda</label><select id=q_currency name=q_currency>{money}</select></div></div>"
                f"<div class=two><div><label for=q_mode>7. Modalidad</label><select id=q_mode name=q_mode>"
                f"<option value=\"\">Sin elegir</option>{modes}</select></div>"
                f"<div>{area('places', 'Dónde', 'una por línea, como aparece en las vacantes')}</div></div>"
                f"<div class=row><button class=p>Guardar y armar el borrador</button>"
                f"<span class=hint>Después revisas todo antes de tocar tus perfiles.</span></div></form>")
        h.page("/perfil", "Encuesta", body)

    def guardar_encuesta(self, h, form):
        try:
            with self.app.lock:
                survey.save_answers(survey.clean(form))
        except (ValueError, OSError) as e:
            h._flash("err", str(e))
            return h._redirect("/perfil/encuesta")
        h._flash("ok", "Encuesta guardada en tu Mac.")
        h._redirect("/perfil/borrador")

    def borrador(self, h):
        a = survey.load()
        profiles = _profiles()
        if not a:
            h._flash("err", "Primero responde la encuesta.")
            return h._redirect("/perfil/encuesta")
        if not profiles:
            h._flash("err", "Todavía no tienes un perfil propio: créalo primero.")
            return h._redirect("/bienvenida")
        lists = survey.lists_text(a)
        ideal = a.get("new") if a.get("new") is not None else survey.ideal_default(profiles[0][2])
        rows = []
        for change in survey.CHANGES:
            per = {label: survey.proposals(a, prof).get(change) for _, label, prof in profiles}
            per = {label: v for label, v in per.items() if v}
            if not per:
                continue
            rows.append(f"<li><label style=\"display:flex;align-items:center;gap:8px;font-weight:600\"><input type=checkbox name=cambio_{change} value=1 checked style=\"width:auto\"> "
                        f"<b>{_e(survey.CHANGE_ES[change])}</b></label><ul>"
                        + "".join(f"<li>{_e(label)}: {_e(_show(change, cur))} → <mark>{_e(_show(change, new))}</mark></li>"
                                  for label, (cur, new) in per.items()) + "</ul></li>")
        currency = f" (en {_e(a.get('currency'))}, sin convertir)" if a.get("salary") else ""
        changes = (f"<h3 style=\"margin-top:20px\">Cambios propuestos a tus filtros</h3><p class=hint>Acepta cada uno por separado{currency}.</p>"
                   f"<ul style=\"list-style:none;padding:0\">{''.join(rows)}</ul>" if rows else
                   "<p class=hint>Tus filtros de lugar, sueldo y nivel ya coinciden con tus respuestas.</p>")

        def area(name):
            return (f"<label for=fit_{name}>{_e(LIST_LABEL[name])}</label>"
                    f"<textarea id=fit_{name} name=fit_{name}>{_e(lists[name])}</textarea>")

        boxes = "".join(f"<label style=\"display:flex;align-items:center;gap:8px;font-weight:600\"><input type=checkbox name=perfil_{_e(n)} value=1 checked style=\"width:auto\"> "
                        f"{_e(label)}</label>" for n, label, _ in profiles)
        body = (f"<h1>Borrador</h1><p class=sub>Armado en tu Mac con tus respuestas; no salió nada. Escribe y "
                f"ajusta las cuatro listas: una cosa por línea y <b>*</b> al inicio para tus principales. "
                f"Nada se guarda hasta «Guardar en mis perfiles».</p>"
                f"<form method=post action=/perfil/borrador class=box>{_hidden(h.sess['csrf'])}"
                f"<div class=two><div>{area('do')}</div><div>{area('avoid')}</div></div>"
                f"<div class=two><div>{area('strengths')}</div><div>{area('learn')}</div></div>"
                f"<label for=fit_ideal>Cuánto debe ser nuevo (%) "
                f"<span class=hint>entre 5 y 95</span></label>"
                f"<input id=fit_ideal name=fit_ideal inputmode=decimal value=\"{_e(f'{float(ideal):g}')}\">"
                f"{changes}<h3 style=\"margin-top:20px\">Guardar en</h3>{boxes}"
                f"<div class=row><button class=p>Guardar en mis perfiles</button>"
                f"<a class=btn href=/perfil/encuesta>Volver a la encuesta</a>"
                f"<span class=hint>Se conserva una copia de la versión anterior de cada perfil.</span></div></form>")
        h.page("/perfil", "Borrador", body)

    def guardar_borrador(self, h, form):
        a = survey.load()
        paths = {os.path.basename(p): p for p in private_profiles()}
        try:
            with self.app.lock:
                names = survey.save(
                    paths, {n for n in paths if form.get(f"perfil_{n}")},
                    {name: form.get(f"fit_{name}") or "" for name in role_fit.LISTS},
                    form.get("fit_ideal"), a, {c for c in survey.CHANGES if form.get(f"cambio_{c}")})
        except (ValueError, OSError) as e:
            h._flash("err", str(e))
            return h._redirect("/perfil/borrador")
        h._flash("ok", f"Listas guardadas en {len(names)} perfil{'es' if len(names) != 1 else ''}. "
                       "Queda la copia anterior de cada uno.")
        h._redirect("/perfil?p=" + urllib.parse.quote(names[0]))
