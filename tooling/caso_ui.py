"""The finished case on a role's card, its one-time activation screen and the receipts of what the model received.

`block` draws what tooling/caso.py prepared for one role: the tailored CV, the changes to the variant, the cover note
and any answers, each marked by the gate that checked it on this very view (cv_gen.review, drafting.review), a failed
step with the reason it gives and the existing reviewed screen that repeats it, and «Aplicar». It reads drafts; it
never approves one. `Views` serves `/ajustes/caso-listo` (the activation and its switch) and `/caso/recibo` (the
exact text a step sent). The trigger rules and the worker are tooling/caso_auto.py.
"""
import math
import urllib.parse

try:
    import app_core as core
    import caso
    import caso_auto
    import cv_gen
    import drafting
    import prefill
    import providers
    import second_reader
    import state_file
    import ui_text
    from ui_base import _e, _hidden, datum_html, fill_here_html, head_html, ruler_html
except ImportError:
    from tooling import app_core as core, caso, caso_auto, cv_gen, drafting, prefill, providers, second_reader, state_file, ui_text
    from tooling.ui_base import _e, _hidden, datum_html, fill_here_html, head_html, ruler_html

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

PAGE = "/ajustes/caso-listo"
STEP_LABELS = {"cv": "CV completo", "nota": "Nota y cambios a tu variante", "respuestas": "Respuestas abiertas"}
READS = {
    "cv": "Tus instrucciones de estilo de Ajustes, tu CV maestro (sin tu nombre completo ni tus datos de contacto), tu "
          "variante y la descripción de la vacante. Nunca tu banco de historias, contactos, notas ni rutas.",
    "nota": "La descripción de la vacante, tu CV maestro, tu variante y las historias de tu banco, sin tus datos de "
            "contacto. Nunca contactos, notas ni grabaciones.",
    "respuestas": "Solo si la extensión anotó preguntas abiertas: esas preguntas, tu CV maestro, tus historias y la "
                  "descripción. Nunca elegibilidad, sueldo, datos demográficos, consentimientos ni uso de IA.",
}
REVIEWED = {"cv": ("/cv", "Redactar el CV con revisión"), "nota": ("/borrador", "Redactar la nota con revisión"),
            "respuestas": ("/borrador", "Redactar las respuestas con revisión")}
MODE_TEXT = {"antes": "Después de cada búsqueda, para las vacantes sin decidir que pasan tu puntaje de postular",
             "al_postular": "Justo después de que presionas Postular, solo para esa vacante"}


def _k(row):
    return urllib.parse.quote(row["key"], safe="")


def _chip(ok, good, bad):
    return (f'<span class="chip is-ok">{_e(good)}</span>' if ok else f'<span class="chip is-warn">{_e(bad)}</span>')


def _sentence_marks(checked):
    out = []
    for c in checked:
        mark = {"ok": ("is-ok", "respaldada"), "flag": ("is-warn", "sin respaldo")}.get(c["status"])
        out.append(f"{_e(c['text'])} " + (f'<span class="chip {mark[0]}">{mark[1]}</span>' if mark else ""))
    return "<br>".join(out)


def _latest(drafts):
    return drafts[-1] if drafts else None


# ---------- the role's card ----------
def _cv_part(row, saved):
    try:
        state = cv_gen.review(row, saved)
    except (ValueError, OSError, KeyError):
        return "<p class=warn>No pude revisar este CV ahora; ábrelo para verlo.</p>"
    flagged = sum(not line["ok"] for line in state["lines"])
    content = state["content"]
    approved = "<span class=\"chip is-ok\">Aprobado por ti</span> " if saved.get("approved") else ""
    return (approved + _chip(not state["blocked"], "Pasó su revisión", f"{ui_text.n(flagged, 'línea marcada', 'líneas marcadas')}")
            + f"<p><b>{_e(content['headline'])}</b><br>{_e(content['summary'])}</p>"
            f"<p><a href=\"/cv?k={_k(row)}\">Revisar y aprobar el CV</a></p>")


def _edited(saved):
    return drafting.BASE_NAMES[saved.get("base", drafting.VARIANT_BASE)]


def _note_parts(row, result, saved):
    try:
        state = drafting.review(row, result, saved)
    except (ValueError, OSError, KeyError):
        return "<p class=warn>No pude revisar esta nota ahora; ábrela para verla.</p>", ""
    flagged = sum(c["status"] == "flag" for c in state["note"])
    approved = saved["approved"].get("note")
    changes = []
    for c in state["changes"]:
        changes.append(f"<li>{_chip(c['ok'], 'pasó', 'marcado')} <del>{_e(c['before'])}</del> → {_e(c['after'])}"
                       + ("" if c["ok"] else f"<br><span class=hint>{_e(' '.join(c['problems']))}</span>") + "</li>")
    changes_html = (f"<ul>{''.join(changes)}</ul>" if changes else f"<p class=hint>Sin cambios a {_edited(saved)}.</p>")
    note = (("<span class=\"chip is-ok\">Aprobada por ti</span> " if approved else "")
            + _chip(not flagged, "Pasó su revisión", f"{ui_text.n(flagged, 'frase sin respaldo', 'frases sin respaldo')}: "
                    "corrígela para poder aprobarla")
            + f"<p>{_sentence_marks(state['note'])}</p>")
    return (note + f"<p><a href=\"/borrador?k={_k(row)}\">Revisar y aprobar la nota</a></p>"), changes_html


def _answers_part(row, result, saved):
    try:
        state = drafting.review(row, result, saved)
    except (ValueError, OSError, KeyError):
        return "<p class=warn>No pude revisar estas respuestas ahora; ábrelas para verlas.</p>"
    rows = []
    for a in state["answers"]:
        rows.append(f"<li><b>{_e(a.get('question') or a['id'])}</b><br>{_e(a['text']) if a['text'] else '<i>Sin respuesta que tu CV respalde</i>'} "
                    + _chip(a["ok"], "pasó", "marcada") + (" <span class=\"chip is-ok\">Aprobada por ti</span>" if a["approved"] else "") + "</li>")
    return f"<ul>{''.join(rows)}</ul><p><a href=\"/borrador?k={_k(row)}\">Revisar y aprobar las respuestas</a></p>"


def _failures(row, run):
    """Each step of the latest run that saved nothing or stopped, with its reason and the reviewed screen that repeats it."""
    out = []
    for step in (run or {}).get("steps") or []:
        if step.get("step") not in caso.STEPS or step.get("outcome") in caso.SAVED:
            continue
        reason = step.get("error") or "No pasó su revisión: no se guardó nada."
        path, label = REVIEWED[step["step"]]
        out.append(f"<li><b>{_e(STEP_LABELS[step['step']])}:</b> {_e(reason)} "
                   f"<a href=\"{path}?k={_k(row)}\">{_e(label)}</a></li>")
    return f"<ul class=warn>{''.join(out)}</ul>" if out else ""


def _receipts(row, run):
    links = []
    for step in (run or {}).get("steps") or []:
        if step.get("receipt"):
            company = providers.PROVIDERS.get(step.get("provider"), {}).get("company", "el modelo")
            links.append(f"<li><a href=\"/caso/recibo?k={_k(row)}&amp;n={_e(step['receipt'])}\">Ver lo que recibió el modelo</a> · "
                         f"{_e(STEP_LABELS[step['step']])} · {_e(company)}</li>")
    return (f"<details class=ver><summary>Ver lo que recibió el modelo</summary><ul>{''.join(links)}</ul>"
            "<p class=hint>Es el texto exacto de cada petición, guardado en tu Mac; las instrucciones fijas de Hunter van aparte y "
            "no cambian. Si un paso falló, es lo que iba a salir.</p></details>"
            if links else "")


def _apply(row, result, csrf, nonce, back, mac, fill, apply=True):
    """Aplicar: an undecided role goes through Postular's own gate; a role already being prepared opens its form in
    Hunter's window, where the person presses Enviar."""
    status = row.get("status") or ""
    if status in prefill.PREPARING:
        if not fill:  # the page already leads with its own «Llenar en Hunter» step
            return ""
        opens = fill_here_html(row["key"], nonce) if mac and prefill.apply_url(row) else ""
        return opens or f"<p><a class=\"btn t\" href=\"/vacante?k={_k(row)}\">Abrir la vacante para aplicar</a></p>"
    if apply and not status and result.get("recommendation") == "APPLY":
        return (f"<form method=post action=/disposicion class=row>{_hidden(csrf, k=row['key'], volver=back)}"
                "<button name=d value=aplicar class=\"btn t\">Aplicar</button>"
                "<span class=hint>Es Postular: después abre la vacante, donde «Llenar en Hunter» abre el formulario con tus datos.</span></form>")
    return ""


def block(row, result, csrf, nonce, back, mac, fill=True, apply=True):
    """The role's finished case, or "" when Hunter prepared nothing for it. `apply=False` leaves out Aplicar where the
    page already has its own Postular (the deck's card)."""
    try:
        run = (caso.runs(row["key"]) or [None])[-1]
    except state_file.Unreadable:
        run = None
    cv = _latest(cv_gen.drafts(row))
    note = _latest(drafting.drafts(row, "application"))
    answers = _latest(drafting.drafts(row, drafting.ANSWERS))
    if not (cv or note or answers or run):
        return ""
    out = ["<section class=\"box caso-listo\" aria-label=\"Su caso, listo\"><h3>Su caso, listo</h3>"
           "<p class=hint>Son borradores: Hunter no envió nada ni aprobó nada. Cada uno se aprueba en su propia pantalla "
           "y tú presionas Enviar.</p>"]
    if cv:
        out.append(f"<h4>{STEP_LABELS['cv']}</h4>{_cv_part(row, cv)}")
    if note:
        note_html, changes_html = _note_parts(row, result, note)
        out.append(f"<h4>Cambios a {_edited(note)}</h4>{changes_html}<h4>Nota de presentación</h4>{note_html}")
    if answers:
        out.append(f"<h4>{STEP_LABELS['respuestas']}</h4>{_answers_part(row, result, answers)}")
    out.append(_failures(row, run))
    out.append(_receipts(row, run))
    out.append(_apply(row, result, csrf, nonce, back, mac, fill, apply))
    return "".join(out) + "</section>"


# ---------- the screens ----------
def _selections():
    return {step: second_reader.selection(caso.USE[step]) for step in caso.STEPS}


def _shown(selections):
    """The provider and model of each step as the screen showed them, carried by the activation form: activating checks
    them against the models chosen now, so a model changed in another tab is never activated unseen."""
    return ";".join(f"{step}={sel['provider']}/{sel['model']}" for step, sel in selections.items())


def _per_role(selections):
    total = 0.0
    for step, sel in selections.items():
        if step != "respuestas":  # answers only run for roles with open questions
            cost = providers.estimate(caso.USE[step], **sel)
            if cost is None:
                return None
            total += cost
    return total


def _steps_table(selections):
    rows = []
    for step, sel in selections.items():
        company = providers.PROVIDERS[sel["provider"]]["company"]
        rows.append(f"<tr><td data-label=Paso>{_e(STEP_LABELS[step])}</td>"
                    f"<td data-label=Modelo>{_e(providers.model_name(sel['model']))} · <b>{_e(company)}</b></td>"
                    f"<td data-label=\"Lo que lee\">{_e(READS[step])}</td></tr>")
    return ("<table class=review-table><thead><tr><th>Paso</th><th>Modelo y empresa</th><th>Lo que lee</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>")


def _cost_html(cap, per_role, limit, left):
    """The most a day can cost: the roles the budget lets run (the cap, or fewer when the cap does not fit) times the
    estimated cost per role, ruled against the daily budget. A cap that does not fit says what it would cost and how
    many roles run before the budget stops Hunter. The figure multiplies the unrounded estimate, so the per-role price
    beside it reads «cerca de»."""
    if per_role is None:
        return ("<section class=caso-cost><p class=warn>La app no tiene precio para uno de los modelos elegidos, así que no "
                "puede prepararlas.</p></section>")
    total = cap * per_role
    fits = round(total, 8) <= round(limit, 8)
    runs = cap if fits else (math.floor(round(limit / per_role, 8)) if per_role > 0 else 0)
    shown = runs * per_role
    share = min(100, 100 * shown / limit) if limit > 0 else 100
    budget = f"Presupuesto diario {ui_text.usd(limit)}"
    out = ["<section class=\"box caso-cost\" aria-label=\"Lo más que puede costar al día\">",
           datum_html("Lo más que puede costar al día", ui_text.usd(shown),
                      f"{ui_text.n(runs, 'vacante', 'vacantes')} × cerca de {ui_text.usd(per_role)} por vacante", big=True),
           ruler_html(share, f"{ui_text.usd(shown)} de un presupuesto diario de {ui_text.usd(limit)}",
                      marks=((100, budget, "before"),), tone="" if fits else "warn")]
    if not fits:
        out.append("<p class=caso-stop><span class=\"chip is-warn\">No cabe</span>"
                   f"<span>Con {cap} serían {_e(ui_text.usd(total))}: Hunter prepara hasta {runs} y se detiene.</span></p>")
    out.append("<p class=hint>Antes de leer la clave, cada vacante aparta de tu presupuesto diario lo máximo que podría costar; "
               f"hoy te quedan {_e(ui_text.usd(max(0.0, left)))} de {_e(ui_text.usd(limit))} y, si ya no alcanza, Hunter se "
               "detiene.</p></section>")
    return "".join(out)


def _consent_html(selections):
    """What each step reads and never reads and who receives it: open, right above Activar."""
    companies = " y ".join(dict.fromkeys(providers.PROVIDERS[s["provider"]]["company"] for s in selections.values()))
    reads = "".join(f"<li><b>{_e(STEP_LABELS[step])}:</b> {_e(READS[step])}</li>" for step in selections)
    return (f"<div class=caso-consent><p class=hint>Lo que lee cada paso</p><ul>{reads}</ul>"
            f"<p>Lo recibe <b>{_e(companies)}</b> con tu clave del Llavero, que se lee solo cuando una vacante va a "
            "prepararse. Nada se envía a una empresa, ni se aprueba, ni se postula: son borradores que apruebas uno por uno. "
            "Cada petición deja un recibo que puedes abrir.</p></div>")


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/ajustes/caso-listo", self.pantalla),
            rutas.Route("GET", "/caso/recibo", self.recibo),
            rutas.Route("POST", "/ajustes/caso-listo", self.guardar),
        ]

    def __init__(self, app):
        self.app = app

    def pantalla(self, h):
        csrf, selections = h.sess["csrf"], _selections()
        saved, live = caso_auto.config(), caso_auto.active()
        budget = second_reader.shown_usage()
        cap = (saved or {}).get("tope", caso_auto.DEFAULT_CAP)
        chip = '<span class="chip is-ok">Encendido</span>' if live else "<span class=chip>Apagado</span>"
        if live:
            state = (f"<p>{_e(MODE_TEXT[live['modo']])}. "
                     + (f"Tope diario: {live['tope']} vacantes." if live["modo"] == "antes" else "") + "</p>"
                     f"<form method=post action={PAGE} class=row>{_hidden(csrf, accion='apagar')}"
                     "<button>Apagar</button><span class=hint>Deja de prepararlas; lo ya preparado se queda.</span></form>")
        elif saved:
            state = ("<p class=warn>Cambiaste el modelo de un paso desde que lo activaste, así que está apagado. "
                     "Revisa los modelos en «Qué hace con cada vacante» y vuelve a activarlo.</p>")
        else:
            state = "<p>Hunter no prepara nada por su cuenta hasta que lo actives aquí.</p>"
        modes = "".join(
            f'<label class=row><input type=radio name=modo value={m}{" checked" if (saved or {}).get("modo", "antes") == m else ""}'
            f' style="width:auto"> <span>{_e(MODE_TEXT[m])}</span></label>' for m in caso_auto.MODES)
        form = (f"<form method=post action={PAGE} class=\"box caso-form\">{_hidden(csrf, accion='activar', firma=_shown(selections))}"
                f"<fieldset><legend><b>Cuándo prepararlas</b></legend>{modes}</fieldset>"
                f"<label class=caso-cap for=tope>Hasta <input id=tope name=tope type=number min=1 max={caso_auto.MAX_CAP} "
                f"value={cap}> vacantes al día</label>"
                f"<p class=hint>Tope diario de 1 a {caso_auto.MAX_CAP}; solo cuenta con «después de cada búsqueda».</p>"
                + _consent_html(selections)
                + f"<div class=row><button class=p>{'Guardar' if live else 'Activar'}</button></div></form>")
        cost = _cost_html(cap, _per_role(selections), budget["limit_usd"],
                          budget["limit_usd"] - budget["usd"] - budget["reserved_usd"])
        steps = (f"<details class=\"box caso-steps\"{'' if live or not saved else ' open'}><summary>Qué hace con cada vacante</summary>"
                 "<p>Para cada vacante, Hunter hace sus pasos en este orden y cada uno pasa su propia revisión antes de "
                 "guardarse.</p>" + _steps_table(selections)
                 + "<p class=hint>Si cambias el modelo de un paso en <a href=/ajustes/claude>Claude y gastos</a>, esto se "
                   "apaga hasta que lo actives otra vez.</p></details>")
        head = (f"<div class=head><div><h1 class=caso-title>El caso, listo en cada vacante {chip}</h1>"
                "<p class=sub>Hunter escribe tu CV ajustado y tu nota antes de que los pidas.</p></div></div>")
        h.page("/ajustes/caso-listo", "El caso, listo", head + state + form + cost + steps, parent=("/ajustes", "Ajustes"))

    def guardar(self, h, form):
        action = form.get("accion")
        try:
            if action == "apagar":
                caso_auto.switch_off()
                h._flash("ok", "Apagado: Hunter no prepara nada por su cuenta.")
            elif action == "activar":
                if form.get("firma") != _shown(_selections()):
                    raise ValueError("Cambió el modelo de un paso desde que abriste esta pantalla. Revisa los modelos en "
                                     "«Qué hace con cada vacante» y vuelve a activarlo.")
                if _per_role(_selections()) is None:
                    raise ValueError("La app no tiene precio para un modelo elegido y no gasta en él. Elige otro en Claude y gastos.")
                caso_auto.activate(form.get("modo", ""), form.get("tope", ""), core._today())
                h._flash("ok", "Guardado: " + MODE_TEXT[form["modo"]].lower() + ".")
            else:
                raise ValueError("No entendí esa acción.")
        except (ValueError, OSError) as exc:
            h._flash("err", str(exc))
        h._redirect(PAGE)

    def recibo(self, h):
        row = core.find_row(h.q.get("k", ""), self.app.targets_path)
        text = caso.receipt(row["key"], h.q.get("n", "")) if row else None
        if row is None or text is None:
            return h._plain(404, "No encuentro ese recibo.")
        step = h.q["n"].rsplit("-", 1)[1].removesuffix(".txt")
        body = (head_html("Lo que recibió el modelo", f"{STEP_LABELS[step]} · {row.get('company')} — {row.get('title')}")
                + "<p class=hint>Este es el texto exacto de la petición, sin tus datos de contacto. Las instrucciones fijas de "
                  "Hunter van aparte y no cambian. Si el paso falló, es lo que iba a salir.</p>"
                + f"<pre style=\"white-space:pre-wrap\">{_e(text)}</pre>")
        h.page("/ajustes/caso-listo", "Lo que recibió el modelo", body,
               parent=(f"/vacante?k={_k(row)}", f"{row.get('company')} — {row.get('title')}"))
