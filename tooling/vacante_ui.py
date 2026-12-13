"""Vacante, En curso, the application packet, outreach messages and stage changes. `Views` is built and routed in app.make_handler."""
import urllib.parse
try:
    import linkedin_alerts
    import mail_replies
    import second_reader
    import workflow
    import applications
    import outreach
    import referrals
    import fit_ui
    import role_fit
    import interviews
    import retro_watch
    import ui_text
    import grouping
    import paging
    import app_core as core
    from app_core import append_decision, db_rows
    from cards_html import SAME_CONFIRM, contacts_html, criteria_html, rules_details_html, same_company, second_html, verdict_html
    from flow_html import PREPARING, _paste_box, apply_steps_html, closed_label, folded_html, interview_sort, outreach_html, packet_html, progress_row_html, stage_html
    from ui_base import APPLIED, REC_ES, _e, _fmt, _hidden, _is_linkedin, _safe_href
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import linkedin_alerts, mail_replies, second_reader, workflow, applications, outreach, referrals, fit_ui, role_fit, interviews, retro_watch, ui_text, grouping, paging
    from tooling import app_core as core
    from tooling.app_core import append_decision, db_rows
    from tooling.cards_html import SAME_CONFIRM, contacts_html, criteria_html, rules_details_html, same_company, second_html, verdict_html
    from tooling.flow_html import PREPARING, _paste_box, apply_steps_html, closed_label, folded_html, interview_sort, outreach_html, packet_html, progress_row_html, stage_html
    from tooling.ui_base import APPLIED, REC_ES, _e, _fmt, _hidden, _is_linkedin, _safe_href


class Views:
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

    def _reading_status(self, h, r, res, key_missing):
        """The line under the score: a running read, the button to start one, or why there is none."""
        job = self.jobs.reading(h, r["key"])
        if job and job["running"]:
            h.quiet_claude_link = True  # this line already says it; page() would repeat it above the title
            return (f'<p role=status><b>{_e(job["label"])}</b> La página se actualiza sola.</p>'
                    f'<script nonce="{h.nonce}">setTimeout(() => location.reload(), 1500);</script>')
        if job and job.get("error"):
            return f'<p class=warn>{_e(job["error"])}</p>'
        if (res.get("fit") or {}).get("status") != "pending" or not role_fit.enabled():
            return ""
        reason = second_reader.pending_reason(r["key"])
        if reason == "budget":
            return ('<p class=hint>El tope diario de gasto ya se usó. Súbelo en '
                    '<a href=/ajustes/claude>Claude y gastos</a> o espera a mañana.</p>')
        if reason == "unpriced":
            return ('<p class=hint>La app no tiene precio para este modelo y no gasta en él. Elige otro en '
                    '<a href=/ajustes/claude>Claude y gastos</a>.</p>')
        if key_missing:
            return '<p class=hint>Falta la clave del modelo: agrégala en <a href=/ajustes/claude>Claude y gastos</a>.</p>'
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
        disp = (stage_html(r, csrf, workflow.history(), core._today()) if decided else
                f"<form method=post action=/disposicion class=row>{_hidden(csrf, k=r['key'], volver=vol)}"
                f"<button name=d value=aplicar class=p>Postular</button><button name=d value=despues>"
                f"En 7 días</button><button name=d value=descartar>Descartar</button></form>")
        log = "".join(f"<li>{_e(ui_text.date(x.get('snapshot_date')))} · {_e(workflow.STAGES.get(x.get('status')) or closed_label(x.get('status') or '') or 'Descubierta')}</li>" for x in workflow.history() if x["key"] == r["key"])
        where = " · ".join(x for x in (r.get("company"), r.get("location"), r.get("type")) if x)
        if not r["jd_path"]:
            stage = f'<section class=box><h2>Siguiente paso</h2>{disp}</section>' if decided in APPLIED else ''
            body = (f"<h1>{_e(r.get('title'))}</h1><p class=sub>{_e(where)} · sin descripción todavía</p>"
                    f"<p><span class=chip>Solo reglas · sin descripción</span></p>{stage}"
                    f"<div class=box>{self._capture_context(h, r)}{_paste_box(r, csrf, vol, primary=not stage)}</div>"
                    f"<details class=box><summary>Referencias y seguimiento</summary>{contacts_html(r)}"
                    f"{outreach_html(r, csrf, workflow.history(), core._today())}<div class=row>{' · '.join(links)}</div></details>")
            return h.page("/en-curso" if decided else "/decidir", r.get("title") or "Vacante", body)
        jd, res = core.score_row(r, h._profiles(), memo=self.app.scores)
        if not decided and res["recommendation"] == "SKIP":
            disp = (f'<form method=post action=/disposicion>{_hidden(csrf, k=r["key"], volver=vol)}'
                    '<button name=d value=descartar>Descartar</button> <a href=/perfil>Ajustar mi perfil</a></form>')
        elif not decided and res["recommendation"] == "CONSIDER":
            ask = outreach.receipt(r, "referral", workflow.history())
            if ask and ask["state"] == "confirmed":
                disp = (f'<form method=post action=/disposicion>{_hidden(csrf, k=r["key"], volver=vol)}'
                        '<p class=hint>Referencia confirmada: puedes postular bajo el umbral.</p>'
                        '<label class=hint>Razón de una línea (obligatoria; sale en la carta del domingo)'
                        '<input name=motivo maxlength=140></label><div class=row>'
                        '<button name=d value=aplicar class=p>Postular con referencia</button>'
                        '<button name=d value=despues>En 7 días</button>'
                        '<button name=d value=descartar>Descartar</button></div></form>')
            else:
                disp = (f'<form method=post action=/disposicion class=row>{_hidden(csrf, k=r["key"], volver=vol)}'
                        '<button name=d value=despues>En 7 días</button>'
                        '<button name=d value=descartar>Descartar</button></form>'
                        f'<p class=hint>{_e(ui_text.referral_requirement(res))} Request one under '
                        '«Referencias y seguimiento». A referral never overrides a hard disqualifier.</p>')
        same = None if decided else same_company(r, core._today())
        if same and "value=aplicar" in disp:
            disp = (f"<p class=warn>{_e(grouping.warning(same))}</p>"
                    + disp.replace("<button name=d value=aplicar", SAME_CONFIRM + "<button name=d value=aplicar", 1))
        dqs = (f"<p><b>Descalificadores:</b> {_e(', '.join(res['disqualifiers']))}</p>"
               if res.get("disqualifiers") else "")
        jd_body = jd.split("\n---\n", 1)[-1].strip()
        current = res.get("current") or {}
        rules = {**res, "deltas": [d for d in current.get("deltas", res["deltas"]) if d["name"] != "second_reader"]}
        rules_html = rules_details_html(rules) + dqs + second_html(res)
        sel = second_reader.selection("calificacion")
        key_missing = second_reader.key_missing(sel["provider"])
        fit = fit_ui.breakdown_html(res, key_missing=key_missing,
                                    responsibilities=(res.get("fit") or {}).get("status") != "ok")
        read_ok = (res.get("fit") or {}).get("status") == "ok"
        reading = ""
        if read_ok:
            reading = fit_ui.responsibilities_html(res)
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
        if decided in PREPARING:
            next_step = apply_steps_html(r, res, csrf, h.q.get("paso", "1"))
        else:
            next_step = f"<section class=box><h2>Siguiente paso</h2>{disp}</section>"
        context = (f"<details class=box><summary>Referencias y seguimiento</summary>"
                   f"{contacts_html(r)}{outreach_html(r, csrf, workflow.history(), core._today())}</details>"
                   f"<details class=box><summary>Documentos e historial</summary>"
                   f"{'' if decided in PREPARING else packet_html(r, res, csrf)}"
                   f"<div class=row>{' · '.join(links)}</div><ul>{log or '<li>Sin movimientos todavía.</li>'}</ul></details>")
        headline = "" if decided in APPLIED else verdict_html(res, h._profiles())
        quotes = [x["quote"] for x in res["fit"]["responsibilities"]] if read_ok else []
        why = (f"<p><span class=chip>{_e(fit_ui.chip(res, r['key']))}</span></p>"
               f"{self._reading_status(h, r, res, key_missing)}{reading}{against}")
        # An applied or interviewing role keeps its stage action first, as before the reading was shown.
        lead, after = ("", why) if decided in APPLIED else (why, "")
        body = (f"<h1>{_e(r.get('title'))}</h1><p class=sub>{_e(where)}</p>{headline}{lead}"
                f"{self._capture_context(h, r)}{next_step}{after}{fit}{rules_box}"
                f"<details class=box><summary>Descripción del puesto{', con las citas marcadas' if quotes else ''}"
                f"</summary><pre>{fit_ui.mark_quotes(jd_body, quotes)}</pre></details>{context}")
        h.page("/en-curso" if decided else "/decidir", r.get("title") or "Vacante", body)

    def _capture_context(self, h, row):
        if not row.get("captured"):
            return ""
        entries, _ = linkedin_alerts.read_config(self.app.targets_path)
        follow = ""
        if not linkedin_alerts.match_company(row.get("company"), entries):
            href = "/fuentes?empresa=" + urllib.parse.quote(row.get("company") or "", safe="")
            follow = f'<p>Esta empresa no está en tu lista. <a href="{href}">¿Seguirla?</a></p>'
        return '<p><span class=chip>la mandaste tú</span></p>' + follow

    def en_curso(self, h):
        hist, today = workflow.history(), core._today()
        rows, live = core.in_progress()
        clocks = {r["key"]: workflow.clock(r, hist, today) for r in rows}
        paused = [r for r in rows if r.get("status") == "Hold"]
        closed = [r for r in rows if r.get("status") and r["status"] not in workflow.STAGES and r["status"] != "Hold"]
        live.sort(key=lambda r: (clocks[r["key"]]["state"] != "stuck", r.get("company") or ""))
        # The interview leads: booked rounds first, soonest first; then everything else that is alive.
        talks = sorted((r for r in live if r.get("status") in interviews.STAGES),
                       key=lambda r: (not clocks[r["key"]]["booking"], interview_sort(clocks[r["key"]]["booking"])))
        live = [r for r in live if r not in talks]
        body = ["<div class=head><div><p class=eyebrow>Proceso</p><h1>En curso</h1></div><div class=btnrow>"
                "<p class=hint>Cada etapa tiene su reloj. Las postulaciones sin señal se cierran a los 30 días; "
                "las ofertas se conservan.</p><a class=btn href=/por-enviar>Por enviar</a></div></div>",
                self._retro_notice(h)]
        n = paging.limit(h.q)
        total = len(talks) + len(live)
        h.counts = {"/en-curso": total}
        shown_talks, used = paging.take(talks, n)
        shown_live, used = paging.take(live, n - used) if n > used else ([], used)
        saved = outreach.records()

        def group(title, note, shown, start):
            rows = "".join(paging.marker(i) + progress_row_html(r, hist, today, saved) for i, r in enumerate(shown, start))
            head = f"<div class=group-head><h2>{title}</h2><span class=hint>{note}</span></div>" if title else ""
            return f"{head}<div class=rows>{rows}</div>"
        if shown_talks:
            body.append(group("Próximas entrevistas", len(talks), shown_talks, 0))
        if shown_live:
            pushes = sum(1 for r in live if clocks[r["key"]]["state"] == "stuck")
            note = f"{len(live)} · las que piden un empujón, primero" if pushes else len(live)
            body.append(group("Lo demás" if talks else "", note, shown_live, len(shown_talks)))
        if not live and not talks:
            body.append("<div class=box>" + ("Nada en curso ahora." if rows else
                                             "Cuando elijas Postular, aquí podrás seguir su avance.") + "</div>")
        body.append(paging.footer("/en-curso", {}, len(shown_talks) + len(shown_live), total, n))
        body.append(folded_html("En pausa", paused, lambda r: "vuelve " + (
            ui_text.date(workflow.hold_return(r, hist).isoformat()) if workflow.hold_return(r, hist) else "en 7 días")))
        body.append(folded_html("Cerradas", closed, lambda r: f"{closed_label(r.get('status') or '')} · "
                                                          f"{ui_text.date(clocks[r['key']]['since'])}"))
        h.page("/en-curso", "En curso", "".join(body))

    def _retro_notice(self, h):
        """Transcripts waiting for their evaluation: a notice in En curso, folded, only when there are some."""
        scan = retro_watch.scan()
        labels = {"ready": "Lista para evaluar", "short": "Muy corta; usa tu resumen", "undated": "Sin fecha; revisa el nombre"}
        if not any(scan[x] for x in labels):
            return ""
        rows = db_rows("SELECT key, company, title FROM opportunities")
        out = [f'<details class=box><summary>Retro pendiente · {scan["retro_lag"]}</summary>'
               '<p class=hint>Las evaluadas ya no aparecen. Adjunta la transcripción a su vacante para revisarla y evaluarla localmente.</p>']
        for bucket, label in labels.items():
            for rec in scan[bucket]:
                links = [f'<a href="/grabaciones?k={urllib.parse.quote(r["key"], safe="")}">{_e(r["title"])}</a>'
                         for r in rows if retro_watch.norm(r["company"]) == retro_watch.norm(rec["company"])]
                out.append(f'<p><b>{_e(rec["company"])}</b> · {_e(ui_text.date(rec.get("date")))} · {rec["words"]} palabras<br>'
                           f'{label}<br>{" · ".join(links)}</p>')
        return "".join(out) + "</details>"

    def archivo_postulacion(self, h):
        r = core.find_row(h.q.get("k", ""), self.app.targets_path)
        if r is None:
            return h._plain(404, "No encuentro esa vacante.")
        try:
            path = applications.attachment(r, h.q.get("tipo", ""))
            content = path.read_bytes()
        except (OSError, ValueError):
            return h._plain(404, "Ese archivo todavía no está preparado.")
        ctype = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                 ".md": "text/markdown; charset=utf-8"}[path.suffix]
        name = "CV" + path.suffix if h.q.get("tipo") == "cv" else "Nota.md"
        h._send(200, content, ctype, [("Content-Disposition", f'attachment; filename="{name}"')])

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
        except (OSError, ValueError) as e:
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

    def etapa(self, h, form):
        try:
            changed = self.move_stage(form.get("k", ""), form.get("etapa", ""), form.get("actual", ""))
            h._flash("ok", "Etapa guardada." if changed else "La etapa ya estaba guardada.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect(h._back(form, "/vacante?k=" + urllib.parse.quote(form.get("k", ""), safe="")))
