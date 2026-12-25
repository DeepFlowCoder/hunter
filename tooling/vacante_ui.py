"""Vacante, the application packet, outreach messages and stage changes. `Views` is built and routed in app.make_handler."""
import urllib.parse
try:
    import caso
    import caso_ui
    import deck_ui
    import failures
    import state_file
    import linkedin_alerts
    import mail_replies
    import second_reader
    import workflow
    import applications
    import outreach
    import referrals
    import fit_ui
    import evaluator
    import ui_text
    import uploads
    import app_core as core
    from app_core import append_decision
    from cards_html import _gate, contacts_html, criteria_html, notice_html, role_ref, rules_details_html, verdict_html, verdict_summary_html
    from decision import same_company
    from flow_html import PREPARING, _paste_box, apply_steps_html, closed_label, outreach_html, packet_html, stage_html
    from ui_base import APPLIED, REC_ES, _e, _fmt, _hidden, _is_linkedin, _safe_href
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import caso, caso_ui, deck_ui, failures, state_file, linkedin_alerts, mail_replies, second_reader, workflow, applications, outreach, referrals, fit_ui, evaluator, ui_text, uploads
    from tooling import app_core as core
    from tooling.app_core import append_decision
    from tooling.cards_html import _gate, contacts_html, criteria_html, notice_html, role_ref, rules_details_html, verdict_html, verdict_summary_html
    from tooling.decision import same_company
    from tooling.flow_html import PREPARING, _paste_box, apply_steps_html, closed_label, outreach_html, packet_html, stage_html
    from tooling.ui_base import APPLIED, REC_ES, _e, _fmt, _hidden, _is_linkedin, _safe_href


try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

STEP_LABELS = {"variante": "Variante", "cv": "CV", "nota": "Nota", "respuestas": "Respuestas"}


def _gate_text(step, gate):
    """The gate's counts in words; the counts are all the trajectory keeps of what the model wrote."""
    if not gate:
        return ""
    if step == "cv":
        return f"{gate.get('flagged', 0)} de {ui_text.n(gate.get('lines', 0), 'línea', 'líneas')} sin respaldo"
    if step == "nota":
        return (f"{gate.get('flagged', 0)} de {ui_text.n(gate.get('sentences', 0), 'frase', 'frases')} sin respaldo · "
                f"{gate.get('changes_failed', 0)} cambios y {gate.get('questions_failed', 0)} preguntas con problemas")
    if step == "respuestas":
        return (f"{gate.get('flagged', 0)} de {ui_text.n(gate.get('answers', 0), 'respuesta', 'respuestas')} sin "
                f"respaldo · {gate.get('empty', 0)} sin responder")
    return ""


def _outcome_text(entry):
    outcome = entry.get("outcome")
    if outcome == "chosen":
        return "Elegida"
    if outcome == "saved":
        return "Guardado · pasó su revisión"
    if outcome == "marked":
        return "Guardado con marcas: corrige lo marcado para poder aprobarlo"
    if outcome == "gate":
        return "No pasó su revisión: no se guardó nada"
    return {"budget": "Sin presupuesto", "refused": "No salió", "error": "Error"}.get(outcome, "—") + (
        f": {entry['error']}" if entry.get("error") else "")


def trajectory_html(key):
    """Read-only: how tooling/caso.py prepared this role, run by run, newest first; "" before any run."""
    try:
        runs = caso.runs(key)
    except state_file.Unreadable:
        return ("<details class=box><summary>Cómo la preparó Hunter</summary><p class=warn>No pude leer el registro "
                "de cómo se preparó esta vacante.</p></details>")
    if not runs:
        return ""
    out = [f"<details class=box><summary>Cómo la preparó Hunter ({ui_text.n(len(runs), 'vez', 'veces')})</summary>"
           "<p class=hint>Cada paso con su revisión, modelo, tokens y costo. No se guarda lo que se envió ni lo que "
           "escribió el modelo, solo sus huellas.</p>"]
    for run in reversed(runs):
        out.append(f"<h3>{_e(ui_text.date(str(run.get('at', ''))[:10]))} · variante {_e(run.get('variant'))} · "
                   f"apartó hasta {ui_text.usd(run.get('reserved_usd') or 0)}, gastó {ui_text.usd(run.get('spent_usd') or 0)}</h3>"
                   "<table class='review-table case-steps'><thead><tr><th>Paso</th><th>Herramienta</th><th>Modelo</th><th>Resultado</th>"
                   "<th>Tokens</th><th>Costo</th></tr></thead><tbody>")
        for entry in run.get("steps") or []:
            step, tokens = entry.get("step"), entry.get("tokens") or {}
            counts = (f"{tokens.get('input', 0):,} entrada · {tokens.get('output', 0):,} salida · "
                      f"{tokens.get('cache_write', 0):,} a caché · {tokens.get('cache_read', 0):,} de caché") if tokens else "—"
            result = _e(_outcome_text(entry)) + (f"<br><span class=hint>{_e(_gate_text(step, entry.get('gate')))}</span>"
                                                 if entry.get("gate") and step != "variante" else "")
            out.append(f"<tr><td data-label=Paso>{_e(STEP_LABELS.get(step, step))}</td>"
                       f"<td data-label=Herramienta><code>{_e(entry.get('tool'))}</code></td>"
                       f"<td data-label=Modelo>{_e(entry.get('model') or '—')}</td>"
                       f"<td data-label=Resultado>{result}</td>"
                       f"<td data-label=Tokens>{counts}</td>"
                       f"<td data-label=Costo>{ui_text.usd(entry['usd']) if 'usd' in entry else '—'}</td></tr>")
        out.append("</tbody></table>")
    return "".join(out) + "</details>"


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/vacante", self.vacante),
            rutas.Route("GET", "/postulacion/archivo", self.archivo_postulacion, lock="own"),
            rutas.Route("GET", "/mensaje", self.mensaje),
            rutas.Route("POST", "/postulacion", self.preparar_postulacion),
            rutas.Route("POST", "/mensaje/confirmar", self.confirmar_mensaje),
            rutas.Route("POST", "/etapa", self.etapa),
            rutas.Route("POST", "/vacante/leer", self.leer),
        ]

    def __init__(self, app, draft_views, jobs):
        self.app, self.draft_views, self.jobs = app, draft_views, jobs

    def leer(self, h, form):
        """«Leer con el modelo»: the model reads the description in the background; the page updates itself."""
        r = core.find_row(form.get("k", ""), self.app.targets_path)
        if r is None:
            return h._plain(404, "No encuentro esa vacante.")
        state = self.jobs.read_role(h, r["key"], h._profiles(), targets_path=self.app.targets_path)
        if state != "started":
            h._flash("err", {"busy": "Ya hay una lectura en curso. Espera a que termine.",
                             "no-description": "Sin descripción no hay nada que leer: pégala primero."}[state])
        h._redirect("/vacante?k=" + urllib.parse.quote(r["key"], safe=""))

    def _reading_status(self, h, r, res, unavailable):
        """The line under the score: a running read, the button to start one, or why there is none."""
        job = self.jobs.reading(h, r["key"])
        if job and job["running"]:
            h.quiet_claude_link = True  # this line already says it; page() would repeat it above the title
            return (f'<p role=status><b>{_e(job["label"])}</b> La página se actualiza sola.</p>'
                    f'<script nonce="{h.nonce}">setTimeout(() => location.reload(), 1500);</script>')
        if job and job.get("error"):
            return f'<p class=warn>{_e(job["error"])}</p>'
        if (res.get("fit") or {}).get("status") != "pending" or not evaluator.enabled():
            return ""
        reason = second_reader.pending_reason(r["key"])
        if reason == "unreadable":
            return ('<p class=hint>No pude leer el archivo de estado, así que no llamé al modelo ni gasté nada. '
                    'Revisa tus <a href=/ajustes/claude>ajustes</a>; el archivo no se sobrescribió.</p>')
        if unavailable:  # ahead of the budget: raising it would not help while no model can read
            return (f'<p class=hint><b>Ninguna IA lee esta vacante.</b> {_e(unavailable)} Guarda tu clave o elige otro '
                    'modelo en <a href=/ajustes/claude>Claude y gastos</a>; mientras, el puntaje es por reglas.</p>')
        if reason == "budget":
            return ('<p class=hint>El tope diario de gasto ya se usó. Súbelo en '
                    '<a href=/ajustes/claude>Claude y gastos</a> o espera a mañana.</p>')
        if reason == "unpriced":
            return ('<p class=hint>La app no tiene precio para este modelo y no gasta en él. Elige otro en '
                    '<a href=/ajustes/claude>Claude y gastos</a>.</p>')
        return (f'<form method=post action=/vacante/leer class=row>{_hidden(h.sess["csrf"], k=r["key"])}'
                '<button class=t>Leer con el modelo</button>'
                '<span class=hint>Lee la descripción en segundo plano; cuenta contra tu tope diario.</span></form>')

    def vacante(self, h):
        r = core.find_row(h.q.get("k", ""), self.app.targets_path)
        if r is None:
            return h._plain(404, "No encuentro esa vacante.")
        csrf, vol = h.sess["csrf"], "/vacante?k=" + urllib.parse.quote(r["key"], safe="")
        links = [f'<a href="/grabaciones?k={urllib.parse.quote(r["key"], safe="")}">Grabaciones y comentarios</a>', f'<a href="/preparar?k={urllib.parse.quote(r["key"], safe="")}">Preparar entrevista con tus historias</a>']
        href = applications.official_url(r)
        li_url = (r.get("li") or {}).get("url")
        if href and not _is_linkedin(href):
            links.append(f"<a href=\"{_e(href)}\" target=_blank rel=\"noopener noreferrer\">Vacante oficial ↗</a>")
        if _safe_href(li_url or (href if _is_linkedin(href) else "")):
            links.append(f"<a href=\"{_e(li_url or href)}\" target=_blank rel=\"noopener noreferrer\">"
                         f"Abrir en LinkedIn ↗</a>")
        decided = r.get("status") or ""
        if decided == "Offer" or any(e.get("offer") and e.get("key") == r["key"] for e in mail_replies.load_events()):
            links.insert(0, f'<a href="/oferta?k={urllib.parse.quote(r["key"], safe="")}">Oferta: guardarla y negociar</a>')
        parent = ("/?carril=curso", "En curso") if decided else ("/decidir", "Todas")
        disp = stage_html(r, csrf, workflow.history(), core._today()) if decided else ""
        log = "".join(f"<li>{_e(ui_text.date(x.get('snapshot_date')))} · {_e(workflow.STAGES.get(x.get('status')) or closed_label(x.get('status') or '') or 'Descubierta')}</li>" for x in workflow.history() if x["key"] == r["key"])
        where = " · ".join(x for x in (r.get("company"), r.get("location"), r.get("type")) if x)
        if not r["jd_path"]:
            stage = f'<section class=box><h2>Siguiente paso</h2>{disp}</section>' if decided in APPLIED else ''
            body = (f"<h1>{_e(r.get('title'))}</h1><p class=sub>{_e(where)} · sin descripción todavía</p>"
                    f"<p class=hint>Puntaje por reglas.</p>{stage}"
                    f"<div class=box>{self._capture_context(h, r)}{_paste_box(r, csrf, vol, primary=not stage)}</div>"
                    f"<details class=box><summary>Referencias y seguimiento</summary>{contacts_html(r)}"
                    f"{outreach_html(r, csrf, workflow.history(), core._today())}<div class=row>{' · '.join(links)}</div></details>")
            return h.page("/en-curso" if decided else "/decidir", r.get("title") or "Vacante", body, parent=parent)
        jd, res = core.score_row(r, h._profiles(), memo=self.app.scores)
        if not decided:
            r["result"] = res
            r["ref_state"] = outreach.referral_state(outreach.records(), r["key"])
            r["same"] = same_company(r, core._today())
            disp = _gate(r, csrf, vol)
        dqs = (f"<p><b>Descalificadores:</b> {_e(', '.join(res['disqualifiers']))}</p>"
               if res.get("disqualifiers") else "")
        jd_body = jd.split("\n---\n", 1)[-1].strip()
        current = res.get("current") or {}
        rules = {**res, "deltas": current.get("deltas", res["deltas"])}
        rules_html = rules_details_html(rules) + dqs
        unavailable = second_reader.unavailable("calificacion")
        fit = fit_ui.breakdown_html(res, unavailable=unavailable)
        read_ok = (res.get("fit") or {}).get("status") == "ok"
        reading = ""
        if read_ok:
            reading = fit_ui.evaluation_html(res)
            # The criteria lead the page with the verdict; where the verdict is hidden they wait here.
            fit = (f"<details class=box><summary>Cómo salió el puntaje</summary>"
                   f"{criteria_html(res) if decided in APPLIED else ''}{fit}</details>")
            rules_title = (f"Reglas por palabras clave: {_fmt(round(current.get('score', 0)))} · "
                           f"{REC_ES.get(current.get('recommendation'), '')}")
        else:
            rules_title, rules_html = "Reglas por palabras clave", (fit or "") + rules_html
            fit = ""
        against = fit_ui.against_html(res)
        rules_box = f"<details class=box><summary>{_e(rules_title)}</summary>{rules_html}</details>"
        referral_ask = bool(decided) or res["recommendation"] != "CONSIDER"
        context = (f"<details class=box><summary>Referencias y seguimiento</summary>"
                   f"{contacts_html(r)}{outreach_html(r, csrf, workflow.history(), core._today(), referral=referral_ask)}</details>"
                   f"<details class=box><summary>Documentos e historial</summary>"
                   f"{'' if decided in PREPARING else packet_html(r, res, csrf)}"
                   f"<div class=row>{' · '.join(links)}</div><ul>{log or '<li>Sin movimientos todavía.</li>'}</ul></details>")
        quotes = fit_ui.quotes(res)
        origin = fit_ui.source_text(res, r['key'])
        badge = (f"<p class=hint>{_e(origin)}</p>" if origin.startswith("Puntaje por reglas")
                 else f"<p><span class=chip>{_e(origin)}</span></p>")
        why = (badge + f"{self._reading_status(h, r, res, unavailable)}{reading}{against}")
        if decided in PREPARING:
            # After Postular the page leads with the three steps; the verdict shrinks to one line with its full
            # header behind «Ver por qué la elegiste».
            next_step = apply_steps_html(r, res, csrf, h.q.get("paso", "1"),
                                         None if h.sess.get("via") == "phone" else h.nonce)
            headline, lead = "", ""
            after = (verdict_summary_html(res)
                     + f"<details class=box><summary>Ver por qué la elegiste</summary>"
                       f"{verdict_html(res, h._profiles())}{why}</details>")
        elif decided in APPLIED:
            # An applied or interviewing role keeps its stage action first, as before the reading was shown.
            next_step = f"<section class=box><h2>Siguiente paso</h2>{disp}</section>"
            headline, lead, after = "", "", why
        else:
            if decided:
                next_step = f"<section class=box><h2>Siguiente paso</h2>{disp}</section>"
            else:
                name = " — ".join(x for x in (r.get("company"), r.get("title")) if x)
                tag = (f" data-disp data-k=\"{_e(r['key'])}\" data-ref=\"{role_ref(r['key'])}\""
                       f" data-name=\"{_e(name)}\" data-wait=8000")
                next_step = f"<section class=box{tag}><h2>Siguiente paso</h2>{disp}{notice_html()}</section>"
            headline, lead, after = verdict_html(res, h._profiles()), why, ""
        body = (f"<h1>{_e(r.get('title'))}</h1><p class=sub>{_e(where)}</p>{headline}{lead}"
                f"{next_step}{caso_ui.block(r, res, csrf, h.nonce, vol, h.sess.get('via') != 'phone', fill=decided not in PREPARING)}"
                f"{after}{self._capture_context(h, r)}{fit}{rules_box}"
                f"<details class=box><summary>Descripción del puesto{', con las citas marcadas' if quotes else ''}"
                f"</summary><pre>{fit_ui.mark_quotes(jd_body, quotes)}</pre></details>{context}{trajectory_html(r['key'])}")
        h.page("/en-curso" if decided else "/decidir", r.get("title") or "Vacante", body,
               script="" if decided else deck_ui.CASE_SCRIPT, parent=parent)

    def _capture_context(self, h, row):
        if not row.get("captured"):
            return ""
        entries, _ = linkedin_alerts.read_config(self.app.targets_path)
        follow = ""
        if not linkedin_alerts.match_company(row.get("company"), entries):
            href = "/fuentes?empresa=" + urllib.parse.quote(row.get("company") or "", safe="")
            follow = f'<p>Esta empresa no está en tu lista. <a href="{href}">¿Seguirla?</a></p>'
        return '<p><span class=chip>la mandaste tú</span></p>' + follow

    def archivo_postulacion(self, h):
        """Runs outside the app lock (its route is declared lock="own"): the lock covers finding the role and reading the file,
        and the answer goes out after it, so a reader that pauses the download keeps no screen waiting."""
        with self.app.lock:
            r = core.find_row(h.q.get("k", ""), self.app.targets_path)
            if r is None:
                return h._plain(404, "No encuentro esa vacante.")
            try:
                path = applications.attachment(r, h.q.get("tipo", ""))
                copy = uploads.snapshot(path)
            except (OSError, ValueError):
                return h._plain(404, "Ese archivo todavía no está preparado.")
        with copy:
            ctype = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                     ".md": "text/markdown; charset=utf-8"}[path.suffix]
            name = "CV" + path.suffix if h.q.get("tipo") == "cv" else "Nota.md"
            h._send(200, copy, ctype, [("Content-Disposition", f'attachment; filename="{name}"')])

    def mensaje(self, h):
        r = core.find_row(h.q.get("k", ""), self.app.targets_path)
        if r is None:
            return h._plain(404, "No encuentro esa vacante.")
        kind, hist = h.q.get("tipo", ""), workflow.history()
        mail = None
        try:
            if not outreach.allowed(r, kind, hist, core._today()):
                raise ValueError("Este mensaje ya no corresponde a la etapa actual.")
            if kind == "reply":
                mail = mail_replies.waiting(r["key"], h.q.get("correo", ""))
                if mail is None:
                    raise ValueError("Ese correo ya quedó respondido.")
            stage, since = outreach.scope(r, kind, hist)
            text = outreach.draft(r, kind)
        except ValueError as e:
            return h._plain(400, str(e))
        claude_text, claude_html = self.draft_views.nudge(h, r, kind, h.q.get("borrador", ""))
        text = claude_text or text
        contacts = r.get("contacts") or []
        huella = (referrals.fingerprint(contacts[0]["name"], r.get("company"))
                  if kind == "referral" and contacts else "")
        href = ("https://www.linkedin.com/messaging/" if kind.startswith("referral") else
                mail_replies.gmail_url(mail) if mail else
                "mailto:?" + urllib.parse.urlencode({"subject": "Seguimiento · " + r['title'], "body": text}, quote_via=urllib.parse.quote))
        where = "LinkedIn" if kind.startswith("referral") else "Gmail" if mail else "correo"
        back = h._back(h.q, "/vacante?k=" + urllib.parse.quote(r["key"], safe=""))
        unread = ("<p class=hint>Hunter no guarda el texto de su correo: léelo en Gmail y ajusta este borrador antes de pegarlo.</p>"
                  if mail else "")
        body = (f'<h1>Revisa tu mensaje</h1><p class=sub>{_e(r["company"])} · {_e(r["title"])}</p>'
                f'<div class=box><p>{"Borrador de " + second_reader.credit("borradores") + ", verificado" if claude_text else "Plantilla"} para revisar. Tú eliges el destinatario y lo envías.</p>{unread}'
                f'<label for=borrador>Borrador</label><textarea id=borrador readonly>{_e(text)}</textarea>'
                f'<p><button type=button data-copy-open="{_e(href)}">Copiar y abrir {where} ↗</button></p>'
                '<p id=copy-status class=hint role=status>También puedes seleccionar el texto y copiarlo manualmente.</p>'
                f'<a href="{_e(href)}" target=_blank rel="noopener noreferrer">Abrir sin copiar ↗</a></div>{claude_html}'
                f'<form method=post action=/mensaje/confirmar class=box>{_hidden(h.sess["csrf"], k=r["key"], tipo=kind, actual=stage, desde=since, huella=huella, correo=mail["id"] if mail else "", volver=back)}'
                '<h3>Al volver: ¿lo enviaste?</h3><div class=row><button class=p name=accion value=sent>Sí, lo envié</button>'
                f'<a class=btn href="{_e(back)}">Todavía no</a></div>'
                '<p class=hint>Copiar o abrir no registra ningún envío. La app nunca envía por ti.</p></form>')
        h.page("/en-curso", "Mensaje", body)

    def confirmar_mensaje(self, h, form):
        try:
            if form.get("tipo") == "reply":
                # A reply's receipt is the mail's own handled mark: one per mail, not one per stage.
                if form.get("accion") != "sent":
                    raise ValueError("Primero confirma que enviaste la respuesta.")
                mail = mail_replies.waiting(form.get("k", ""), form.get("correo", "")) if form.get("correo") else None
                if mail is None:
                    raise ValueError("Ese correo ya quedó respondido.")
                mail_replies.settle(mail["id"], "answered", core._today())
            else:
                outreach.confirm(form.get("k", ""), form.get("tipo", ""), form.get("actual", ""),
                                 form.get("desde", ""), form.get("accion", ""), core._today(),
                                 fp=form.get("huella", ""))
            h._flash("ok", "Confirmación guardada.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect(h._back(form, "/vacante?k=" + urllib.parse.quote(form.get("k", ""), safe="")))

    def preparar_postulacion(self, h, form):
        try:
            r = core.find_row(form.get("k", ""), self.app.targets_path)
            if r is None or not r.get("jd_path") or r.get("status") not in {"To Apply", "Ready to Apply", "Staged"}:
                raise ValueError("Elige Postular y pega la descripción antes de preparar la carpeta.")
            _, res = core.score_row(r, h._profiles())
            applications.prepare(r, res, core._today())
            h._flash("ok", "Carpeta preparada. Revisa los archivos y abre la página oficial; tú la envías.")
        except OSError as e:
            failures.record(failures.route(h), e)
            h._flash("err", "No pude preparar la carpeta; inténtalo otra vez.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect("/vacante?k=" + urllib.parse.quote(form.get("k", ""), safe=""))

    def move_stage(self, key, to, expected):
        """The person's own stage change, with its line in the role's log. -> False when it was already there; ValueError when stale."""
        with self.app.lock:
            changed = workflow.transition(key, to, expected, core._today())
            r = core.find_row(key, self.app.targets_path)
            if changed and r and r.get("folder"):
                append_decision(r["folder"], f"{core._today()} — {r['status']} — etapa en la app")
        return changed

    def _stage_note(self, form):
        """What the home's card said it would do, in its own words; any other form keeps the general line."""
        role = core.find_row(form.get("k", ""), self.app.targets_path) if (form.get("volver") or "").split("?")[0] == "/" else None
        company = (role or {}).get("company")
        return {"Applied": f"Anotado: la enviaste a {company}.",
                "Withdrawn": f"Anotado: ya no postulas a {company}."}.get(form.get("etapa", ""), "Etapa guardada.") if company else "Etapa guardada."

    def etapa(self, h, form):
        try:
            changed = self.move_stage(form.get("k", ""), form.get("etapa", ""), form.get("actual", ""))
            h._flash("ok", self._stage_note(form) if changed else "La etapa ya estaba guardada.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect(h._back(form, "/vacante?k=" + urllib.parse.quote(form.get("k", ""), safe="")))
