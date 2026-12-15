"""Lo que busco, encuesta y borrador screens. `Views` is built and routed in app.make_handler.

The survey is saved in the private folder and nothing leaves the Mac unless the person confirms «Armar mis
listas con IA» on its review screen (survey_ai); the draft writes into the private profiles only when
«Guardar en mis perfiles» is pressed.
"""
import os
import secrets
import urllib.parse
try:
    import documents
    import providers
    import role_fit
    import survey
    import survey_ai
    import triage
    from fit_ui import LIST_LABEL
    from profile_edit import private_profiles, profile_label
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import documents, providers, role_fit, survey, survey_ai, triage
    from tooling.fit_ui import LIST_LABEL
    from tooling.profile_edit import private_profiles, profile_label
    from tooling.ui_base import _e, _hidden

CV_SHOWN = 20000
STEP_BAR = "<p class=hint><b>Paso %d de 3</b> · %s · Crea tu perfil de valor con IA</p>"
MODE_ES = {"remoto": "Remoto", "hibrido": "Híbrido", "presencial": "Presencial"}
NEW_QUESTION = "¿Cuánto de la vacante debe ser nuevo para ti?"
SALARY_QUESTION = "6. Sueldo mínimo anual"
IDEAL_QUESTION = "Cuánto debe ser nuevo (%)"


def _master_cv():
    try:
        return (documents.CV_ROOT / "maestro.md").read_text(encoding="utf-8")[:CV_SHOWN]
    except OSError:
        return ""


def _profiles():
    """[(file name, label, profile)] in scoring order."""
    return [(os.path.basename(p), profile_label(triage.load_profile(p), i), triage.load_profile(p))
            for i, p in enumerate(private_profiles())]


def _saved_answers(a):
    """The saved survey as the text its form fields hold."""
    out = {f"q_{name}": a.get(name) or "" for name in survey.TEXT_FIELDS}
    out["q_new"] = "" if a.get("new") is None else str(a["new"])
    out["q_salary"] = str(a.get("salary") or "")
    out["q_currency"], out["q_mode"] = a.get("currency") or survey.CURRENCIES[0], a.get("mode") or ""
    return out


def _kept(form, prefixes):
    """What a refused send typed, to draw again in place of the saved values (never the CSRF token)."""
    return {k: v for k, v in form.items() if k.startswith(prefixes)}


def _refused(sent, questions):
    """The note that opens a screen whose last send was refused: what to fix, and that nothing typed was lost."""
    if not sent:
        return ""
    field = sent["field"]
    what = (f"Corrige la pregunta «<a href=#{field}>{_e(questions[field])}</a>», marcada abajo."
            if field in questions else _e(sent["error"]))
    return f"<p class=\"flash err\">{what} No se guardó nada; lo que escribiste sigue aquí.</p>"


def _mark(sent, field):
    """(attributes, note) that tie the refused field to the reason beside it; empty for every other field."""
    if not sent or sent["field"] != field:
        return "", ""
    return (f" aria-invalid=true aria-describedby={field}-error",
            f"<p class=\"flash err\" id={field}-error>{_e(sent['error'])}</p>")


def _show(change, value):
    if change == "places":
        return ", ".join(value) or "(vacío)"
    if change == "salary":
        return f"{value:,.0f}" if value else "sin mínimo"
    return ", ".join(value) or "(vacío)"


class Views:
    def __init__(self, app, jobs):
        self.app, self.jobs = app, jobs

    def encuesta(self, h):
        sent = h.sess.pop("survey_sent", None)
        a = sent["form"] if sent else _saved_answers(survey.load())
        cv = _master_cv()
        new_attrs, new_note = _mark(sent, "q_new")
        salary_attrs, salary_note = _mark(sent, "q_salary")

        def area(name, label, hint):
            return (f"<label for=q_{name}>{_e(label)} <span class=hint>{_e(hint)}</span></label>"
                    f"<textarea id=q_{name} name=q_{name}>{_e(a.get(f'q_{name}', ''))}</textarea>")

        modes = "".join(f"<option value={m}{' selected' if a.get('q_mode') == m else ''}>{_e(t)}</option>"
                        for m, t in MODE_ES.items())
        money = "".join(f"<option{' selected' if a.get('q_currency') == c else ''}>{c}</option>"
                        for c in survey.CURRENCIES)
        cv_box = (f"<details open><summary>Tu CV maestro, para que lo tengas a un lado</summary>"
                  f"<pre style=\"white-space:pre-wrap;max-height:28rem;overflow:auto\">{_e(cv)}</pre></details>"
                  if cv else "<p class=hint>No encontré data/cv/maestro.md; puedes responder sin él.</p>")
        body = (f"{_refused(sent, {'q_new': NEW_QUESTION, 'q_salary': SALARY_QUESTION})}"
                f"{STEP_BAR % (1, 'Preguntas')}<h1>Encuesta</h1><p class=sub>Siete preguntas para armar tus listas. Se guardan en tu "
                f"carpeta privada, en tu Mac y no salen de ella: solo si en el paso 2 pides «Armar mis listas con IA» "
                f"y confirmas lo que sale, un modelo lee tus respuestas 1 a 5 (nunca sueldo, lugares ni tu CV). "
                f"Si escribes tú las listas, cuesta US$0.</p>"
                f"<form method=post action=/perfil/encuesta class=box>{_hidden(h.sess['csrf'])}"
                f"{area('do', '1. ¿Qué quieres hacer?', 'escríbelo con tus palabras, por ejemplo «Quiero analizar datos para decidir mejor y mejorar procesos de operación»')}"
                f"{area('avoid', '2. ¿Qué quieres evitar?', 'por ejemplo «Ventas en frío y trabajo sin autonomía»')}"
                f"{area('strengths', '3. ¿En qué eres fuerte?', 'por ejemplo «Soy fuerte en SQL, Python y coordinar equipos»; mira tu CV abajo')}"
                f"{cv_box}"
                f"{area('learn', '4. ¿Qué quieres aprender?', 'por ejemplo «Aprendizaje automático aplicado y producto»')}"
                f"<label for=q_new>{NEW_QUESTION} "
                f"<span class=hint>% entre 5 y 95; vacío = sin cambiar</span></label>"
                f"<input id=q_new name=q_new inputmode=decimal value=\"{_e(a.get('q_new', ''))}\"{new_attrs}>{new_note}"
                f"{area('level', '5. ¿Qué nivel y títulos aceptarías?', 'uno por línea, por ejemplo «senior», «lead»: alimenta tu filtro de nivel')}"
                f"<div class=two><div><label for=q_salary>{SALARY_QUESTION} "
                f"<span class=hint>0 = no juzgar</span></label>"
                f"<input id=q_salary name=q_salary inputmode=decimal value=\"{_e(a.get('q_salary', ''))}\"{salary_attrs}>"
                f"{salary_note}</div>"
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
            h.sess["survey_sent"] = {"form": _kept(form, "q_"), "error": str(e), "field": getattr(e, "field", None)}
            return h._redirect("/perfil/encuesta")
        h._flash("ok", "Encuesta guardada en tu Mac.")
        h._redirect("/perfil/borrador")

    def borrador(self, h):
        sent = h.sess.pop("draft_sent", None)
        a = survey.load()
        profiles = _profiles()
        if not a:
            h._flash("err", "Primero responde la encuesta.")
            return h._redirect("/perfil/encuesta")
        if not profiles:
            h._flash("err", "Todavía no tienes un perfil propio: créalo primero.")
            return h._redirect("/bienvenida")
        lists = survey.lists_text(a)
        proposal = survey_ai.current(a)
        if proposal:
            lists = {**lists, **{name: text for name, text in proposal["lists"].items() if text}}
        ideal = a.get("new") if a.get("new") is not None else survey.ideal_default(profiles[0][2])
        ideal = f"{float(ideal):g}"
        if sent:
            lists = {name: sent["form"].get(f"fit_{name}", "") for name in lists}
            ideal = sent["form"].get("fit_ideal", "")

        def checked(name):
            return " checked" if not sent or sent["form"].get(name) else ""
        ideal_attrs, ideal_note = _mark(sent, "fit_ideal")
        rows = []
        for change in survey.CHANGES:
            per = {label: survey.proposals(a, prof).get(change) for _, label, prof in profiles}
            per = {label: v for label, v in per.items() if v}
            if not per:
                continue
            rows.append(f"<li><label style=\"display:flex;align-items:center;gap:8px;font-weight:600\"><input type=checkbox name=cambio_{change} value=1{checked(f'cambio_{change}')} style=\"width:auto\"> "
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
        body = (f"{_refused(sent, {'fit_ideal': IDEAL_QUESTION})}{STEP_BAR % (2, 'Tus listas')}<h1>Borrador</h1><p class=sub>{origin} Escribe y "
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
            h.sess["draft_sent"] = {"form": _kept(form, ("fit_", "cambio_", "perfil_")), "error": str(e),
                                    "field": getattr(e, "field", None)}
            return h._redirect("/perfil/borrador")
        h._flash("ok", f"Listas guardadas en {len(names)} perfil{'es' if len(names) != 1 else ''}. "
                       "Queda la copia anterior de cada uno. Falta el paso 3.")
        h._redirect("/perfil/valor?p=" + urllib.parse.quote(names[0]))

    def ia_revisar(self, h, form):
        a = survey.load()
        if not a:
            h._flash("err", "Primero responde la encuesta.")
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
