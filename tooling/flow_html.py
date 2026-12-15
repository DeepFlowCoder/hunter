"""HTML for the application packet, the first-call figure, En curso's rows, a role's stage and the Sunday letter."""
import datetime
import urllib.parse
import zoneinfo
try:
    import funnel_metrics
    import mail_replies
    import workflow
    import applications
    import outreach
    import interviews
    import documents
    import bank_ui
    import prep
    import prefill_ui
    import ui_text
    from ui_base import _e, _hidden, _is_linkedin, _safe_href
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import funnel_metrics, mail_replies, workflow, applications, outreach, interviews, documents, bank_ui, prep, prefill_ui, ui_text
    from tooling.ui_base import _e, _hidden, _is_linkedin, _safe_href


def packet_html(row, res, csrf):
    try:
        return _packet_html(row, res, csrf)
    except (OSError, ValueError, KeyError):
        return '<p class=warn>No pude leer la carpeta preparada. Revisa sus archivos antes de continuar.</p>'


PREPARING = {"To Apply", "Ready to Apply", "Staged"}


def _packet_html(row, res, csrf):
    """Documents stay available without competing with the stage's next action."""
    if res["recommendation"] == "SKIP" and not row.get("status"):
        return '<p class=hint>Esta vacante no cumple tus preferencias para postular.</p>'
    k = urllib.parse.quote(row["key"], safe="")
    saved = applications.packet(row)
    out = []
    if saved:
        _, manifest = saved
        if manifest.get("variant") != applications.variant(row, res):
            out.append('<p class=warn>El CV preparado corresponde a otro tipo de puesto. Vuelve a preparar antes de continuar.</p>')
        root = documents.role_root(row)
        cv, note = documents.current_pdf(root, "cv"), documents.current_pdf(root, "nota")
        if cv and cv["state"] != "por_completar":
            out.append(bank_ui.pdf_actions(row, cv, csrf, "del CV") +
                       f'<p class=hint><a href="/postulacion/archivo?k={k}&amp;tipo=cv">Descargar el editable</a> '
                       'si quieres cambiar algo antes de enviarlo.</p>')
        elif manifest.get("cv") and applications.attachment(row, "cv").is_file():
            out.append(f'<a class=btn href="/postulacion/archivo?k={k}&amp;tipo=cv">Descargar CV</a> '
                       '<p class=hint>Tu variante no tiene versión en Markdown, así que Hunter no puede generar su PDF; '
                       'expórtalo desde Word o Pages.</p>')
        else:
            out.append('<p class=warn>Falta tu CV para este tipo de puesto. Agrégalo en Biblioteca → CV y vuelve a preparar.</p>')
        if note and note["state"] != "por_completar":
            out.append(bank_ui.pdf_actions(row, note, csrf, "de la nota"))
        else:
            out.append(f'<a class=btn href="/postulacion/archivo?k={k}&amp;tipo=nota">Descargar nota por completar</a>'
                       '<p class=hint>Su PDF se genera cuando la terminas: con el modelo en «Ajustar CV y nota», o en '
                       'Finder quitando «Nota por completar» del título.</p>')
    out.append(f'<p><a href="/documentos?k={k}">Revisar documentos y copias enviadas</a></p>'
               f'<p><a href="/borrador?k={k}">Ajustar CV y nota con el modelo</a></p>')
    if row.get("status") in PREPARING:
        out.append(f'<form method=post action=/postulacion>{_hidden(csrf, k=row["key"])}'
                   f'<button>{"Volver a preparar" if saved else "Preparar carpeta y CV"}</button>'
                   '<p class=hint>Se conservan tus cambios en los documentos ya preparados.</p></form>')
    return "".join(out)


def apply_steps_html(row, res, csrf, step="1"):
    """Three explicit steps. Only the person can confirm the external submission."""
    step = step if step in {"1", "2", "3"} else "1"
    k = urllib.parse.quote(row["key"], safe="")
    base = f"/vacante?k={k}&amp;paso="
    names = (("1", "CV listo"), ("2", "Abre y llena"), ("3", "¿La enviaste?"))
    out = ['<section class=box><h2>Postular en 3 pasos</h2><ol class=apply-steps>']
    for n, label in names:
        out.append(f'<li><a href="{base}{n}"' + (' aria-current=step' if n == step else '') + f'>{label}</a></li>')
    out.append('</ol>')
    if step == "1":
        out.append('<h3>1. Revisa tu CV</h3>' + packet_html(row, res, csrf))
        out.append(f'<p><a class="btn p" href="{base}2">CV listo, continuar</a></p>')
    elif step == "2":
        out.append('<h3>2. Abre y llena</h3>')
        href = applications.official_url(row)
        if href:
            out.append(f'<p><a class="btn p" href="{_e(href)}" target=_blank rel="noopener noreferrer">Abrir página oficial ↗</a></p>'
                       '<p>En la página de la empresa, el icono Hunter de Chrome puede llenar tus datos y tu CV. '
                       'Revisa todo y pulsa Enviar cuando estés listo. Hunter nunca envía por ti.</p>'
                       '<p><a href=/prellenado>Revisar mis datos</a></p>')
        else:
            out.append('<p class=warn>No hay un enlace oficial verificado. Abre la página de la empresa en tu navegador.</p>')
        out.append(f'<p><a class="btn t" href="{base}3">Ya volví, continuar</a></p>')
    else:
        out.append('<h3>3. ¿La enviaste?</h3><p>Confirma solo si ya la mandaste en la página de la empresa.</p>'
                   f'<form method=post action=/etapa class=row>{_hidden(csrf, k=row["key"], actual=row["status"])}'
                   '<button class=p name=etapa value=Applied>Sí, hoy</button>'
                   f'<a class=btn href="{base}2">Todavía no</a></form>')
    return "".join(out) + '</section>'


CLOSED_ES = {"Ghosted": "Cerrada por silencio", "Withdrawn": "Cerrada", "Expired": "Caducada",
             "Rejected": "Rechazada", "Skipped": "Descartada", "Hold": "En pausa"}


def closed_label(status):
    return CLOSED_ES.get(status) or ("Rechazada" if status.startswith("Rejected") else status)


def folded_html(title, rows, note):
    """Closed or paused roles: one collapsed line each, out of the live list's way."""
    if not rows:
        return ""
    items = "".join(f'<li><a href="/vacante?k={urllib.parse.quote(r["key"], safe="")}">{_e(r.get("company"))} · '
                    f'{_e(r.get("title"))}</a> <span class=hint>{_e(note(r))}</span></li>' for r in rows)
    return f'<details class=box><summary>{_e(title)} · {len(rows)}</summary><ul>{items}</ul></details>'


def _n(count, one, many):
    return f"{count} {one if count == 1 else many}"


def week_sentence(hist, today):
    """One sentence about the person's own week: what they sent and who called back (no automatic moves)."""
    end = workflow.date(today)
    week = [h for h in hist if h.get("op") not in workflow.AUTOMATIC and workflow.date(h.get("snapshot_date"))
            and 0 <= (end - workflow.date(h["snapshot_date"])).days < 7]
    sent = len({h["key"] for h in week if h.get("status") in ("Applied", "Submitted")})
    called = len({h.get("company") or h["key"] for h in week if h.get("status") in workflow.INTERVIEWS})
    if called:
        return (f"Vas bien. Esta semana {'mandaste ' + _n(sent, 'postulación', 'postulaciones') + ' y ' if sent else ''}"
                f"te llamaron de {_n(called, 'empresa', 'empresas')}.")
    if sent:
        return f"Esta semana mandaste {_n(sent, 'postulación', 'postulaciones')}. Las respuestas suelen tardar unos días."
    return "Semana tranquila por ahora: todavía no hay postulaciones nuevas."


def leading_interview(rows, hist, today):
    """(row, clock, when, ahead) for the interview that leads the home, or None.

    The soonest round booked in the next 7 days; otherwise one that took place
    in the last 2 days and still has no debrief («¿Cómo te fue?»).
    """
    coming, past = [], []
    for r in rows:
        if r.get("status") not in workflow.INTERVIEWS:
            continue
        c = workflow.clock(r, hist, today)
        if not c["booking"]:
            continue
        when, ahead = interview_when(c["booking"], today)
        days = (workflow.date(c["booking"]["date"]) - workflow.date(today)).days
        if ahead and days <= 7:
            coming.append((interview_sort(c["booking"]), r, c, when, True))
        elif not ahead and days >= -2 and not any(
                x["stage"] == r["status"] and x["saved_on"] >= c["since"] for x in interviews.records(r["key"])):
            past.append((interview_sort(c["booking"]), r, c, when, False))
    coming.sort(key=lambda x: x[0])
    past.sort(key=lambda x: x[0], reverse=True)
    best = coming[0] if coming else past[0] if past else None
    return best[1:] if best else None


def interview_card_html(lead):
    row, c, when, ahead = lead
    k = urllib.parse.quote(row["key"], safe="")
    company = row.get("company") or "la empresa"
    if ahead:
        return (f'<section class="box hero"><p class=eyebrow>Próxima entrevista</p>'
                f'<p class=big>{_e(when[:1].upper() + when[1:])}</p>'
                f'<p>{_e(company)} · {_e(row.get("title"))}<br><span class=hint>{_e(c["label"])}</span></p>'
                f'<a class="btn p" href="/preparar?k={k}">Preparar</a></section>')
    return (f'<section class="box hero"><p class=eyebrow>{_e(c["label"])} · {_e(when)}</p>'
            f'<p class=big>¿Cómo te fue con {_e(company)}?</p>'
            '<p class=hint>Cinco toques. Lo que anotes ahora te prepara para la siguiente ronda.</p>'
            f'<a class="btn p" href="/resumen?k={k}">¿Cómo te fue?</a></section>')


def first_call_figure_html(rows, hist, today, m=None):
    """The search's one figure, for the panel beside the conversation: how many applications reach a first call,
    then eight weeks of cohorts as columns. A column is that week's applications, its filled part the ones that
    got the call; each carries its count above and its Monday below."""
    m = m or funnel_metrics.summarize(rows, hist)
    if not m["submitted"]:
        return ('<section class=box><p class=eyebrow>Llegan a primera llamada</p>'
                '<p>Cuando postules, aquí verás cuántas de tus postulaciones llegan a primera llamada.</p></section>')
    weeks = funnel_metrics.screen_by_week(rows, hist, today)
    top = max([n for _, n, _ in weeks] + [1])
    columns, axis, said, month = [], [], [], None
    for monday, n, scr in weeks:
        day = f"{monday.day} {ui_text.MONTHS[monday.month - 1]}"
        if n:
            said.append(f"{day}: {n}" + (f", {scr} con primera llamada" if scr else ""))
        called = f'<i style="height:{100 * scr / n:.0f}%"></i>' if scr else ""
        columns.append(f'<span style="height:{100 * n / top:.0f}%" title="Semana del {day}: {scr} de {n}">'
                       + (f"<b>{n}</b>{called}" if n else "") + "</span>")
        axis.append(f"<span>{monday.day}<em>{ui_text.MONTHS[monday.month - 1] if monday.month != month else ''}</em></span>")
        month = monday.month
    summary = ("Ninguna postulación con fecha en las últimas 8 semanas." if not said else
               "Por semana en que postulaste, últimas 8 semanas. " + "; ".join(said) + ".")
    pct = round(100 * m["screened"] / m["submitted"])
    return (f'<section class=box><p class=eyebrow>Llegan a primera llamada</p>'
            f'<p class=datum-num>{m["screened"]} de {m["submitted"]} <span>· {pct}\u00a0%</span></p>'
            f'<div class=weeks role=img aria-label="{_e(summary)}">{"".join(columns)}</div>'
            f'<div class=weeks-axis aria-hidden=true>{"".join(axis)}</div>'
            '<p class=legend><span><i></i>Postulaciones</span><span><i class=on></i>Con primera llamada</span></p>'
            '<p class=hint>Por semana en que postulaste; las recientes aún pueden subir.</p></section>')


def first_calls_html(s):
    """«Primera llamada por tipo de puesto» from funnel_metrics.summarize: the metric to watch, conversion and not volume."""
    if not s["submitted"]:
        return ("<div class=box><h3>Primera llamada por tipo de puesto</h3><p class=hint>Aún no hay "
                "vacantes aplicadas. Las etapas avanzan cuando registras el estado de cada "
                "vacante: postulada, primera llamada, técnica, final u oferta.</p></div>")
    lanes = "".join(
        f"<tr><td>{_e(ui_text.lane(k))}</td><td class=n>{n}</td><td class=n>{scr}</td>"
        f"<td class=n>{100 * scr / n:.0f}%</td>"
        f"<td style=\"width:24%\"><div class=bar><i style=\"width:{100 * scr / n:.0f}%\"></i></div></td></tr>"
        for k, (n, scr) in sorted(s["by_lane"].items(), key=lambda x: -x[1][0]))
    return (f"<div class=box><h3>Primera llamada por tipo de puesto</h3>"
            f"<p class=hint>De {ui_text.n(s['submitted'], 'postulación', 'postulaciones')}, {s['screened']} {'llegó' if s['screened'] == 1 else 'llegaron'} a "
            f"entrevista o más lejos ({100 * s['screened'] / s['submitted']:.0f}%). "
            f"Es la métrica a vigilar: mide la conversión, no el volumen.</p>"
            f"<table><tr><th>Tipo de puesto</th><th>Aplicadas</th><th>Con entrevista</th>"
            f"<th>Tasa</th><th></th></tr>{lanes}</table></div>")


def _sent_documents(row):
    """True when the role keeps a sent-PDF receipt; unreadable folders simply count as none."""
    try:
        return bool(row.get("folder") and documents.receipts(row))
    except (OSError, ValueError):
        return False


def _paste_box(r, csrf, volver, *, primary=True):
    url = r.get("url") or ""
    li_url = (r.get("li") or {}).get("url") or (url if _is_linkedin(url) else "")
    href = _safe_href(li_url or url)
    opener = ""
    if href:
        label = "Abrir en LinkedIn ↗" if li_url else "Abrir la vacante ↗"
        opener = f"<a class=btn href=\"{_e(href)}\" target=_blank rel=\"noopener noreferrer\">{label}</a>"
    return (f"<form method=post action=/pegar>{_hidden(csrf, k=r['key'], volver=volver)}"
            f"<div class=row>{opener}<span class=hint>Ábrela en tu navegador, copia la descripción completa "
            f"y pégala aquí: se califica al instante.</span></div>"
            f"<textarea name=jd placeholder=\"Pega la descripción del puesto…\"></textarea>"
            f"<div class=row><button class={'p' if primary else 't'}>Calificar</button>"
            f"<button name=d value=descartar formaction=/disposicion>Descartar sin leer</button></div></form>")


def interview_when(booking, today, now=None):
    """('mañana, 10:00', still ahead?) for an agenda entry, in this Mac's local time."""
    start = datetime.datetime.combine(datetime.date.fromisoformat(booking["date"]),
                                      datetime.time.fromisoformat(booking["time"]),
                                      zoneinfo.ZoneInfo(booking["zone"])).astimezone()
    day, today = start.date(), workflow.date(today)
    named = {0: "hoy", 1: "mañana", -1: "ayer"}.get((day - today).days)
    text = f"{named or prep.WEEKDAYS[day.weekday()] + ' ' + str(day.day) + ' ' + prep.MONTHS[day.month - 1]}, {start:%H:%M}"
    ahead = day > today if day != today else (now or datetime.datetime.now().astimezone()) < start
    return text, ahead


def interview_sort(booking):
    """Sort key for an agenda entry: its start as an aware datetime string, '' when unbooked."""
    if not booking:
        return ""
    return prep.starts(booking).astimezone(datetime.timezone.utc).isoformat()


STATE_ES = {"moving": "Se mueve", "waiting": "Espera a tiempo", "stuck": "Toca un empujón", "closed": "Cerrada"}
MAIL_ES = {"reply": "Respondieron por correo", "rejection": "Rechazo detectado en el correo",
           "invite": "Invitación detectada en el correo"}


def _day(value, today):
    """«20 nov»: a day without its year while that year is today's."""
    text = ui_text.date(value)
    return text.rsplit(" ", 1)[0] if str(value)[:4] == str(today)[:4] else text


def clock_html(c, today):
    """A stage's clock: how much of the time from the day it started to its deadline has gone, with both days.

    Past the deadline the bar is full, in the caution colour, and the second day reads «venció». A stage with no
    deadline (a role still to decide) has no time to measure: its day alone, without an empty bar."""
    if not c["since"]:
        return "<div class=clock><p><span>sin fecha registrada</span></p></div>"
    start = f"<span>desde {_e(_day(c['since'], today))}</span>"
    if not c["due"]:
        return f"<div class=clock><p>{start}</p></div>"
    late = c["state"] == "stuck"
    since, due, now = workflow.date(c["since"]), workflow.date(c["due"]), workflow.date(today)
    span = (due - since).days
    gone = 100 if late else max(0, min(100, round(100 * (now - since).days / span))) if span > 0 else 0
    end = f"<span class=ojo>venció {_e(_day(c['due'], today))}</span>" if late else f"<span>plazo {_e(_day(c['due'], today))}</span>"
    return (f"<div class=clock><div class=bar aria-hidden=true><i{' class=is-warn' if late else ''} "
            f"style=\"width:{gone}%\"></i></div><p>{start}{end}</p></div>")


def progress_row_html(row, hist, today, saved=None):
    """One application in En curso: the role, its stage with its state in words, the stage's clock and its next step.

    The row offers one step and, quietly, the referral ask; everything else a stage can do is on the role's page.
    `saved` is outreach.records(), read once for the whole list."""
    c = workflow.clock(row, hist, today)
    k = urllib.parse.quote(row["key"], safe="")
    status = row.get("status") or ""
    when, ahead = interview_when(c["booking"], today) if c["booking"] else ("", False)
    tone = " is-warn" if c["state"] == "stuck" else " is-ok" if status in workflow.INTERVIEWS or status == "Offer" else ""
    mail = max(mail_replies.events_for(row["key"]), key=lambda e: str(e.get("at") or ""), default=None)
    note = (f"<span>✉ {_e(MAIL_ES.get(mail.get('kind'), mail.get('kind')))} · {_e(_day(mail.get('at'), today))}</span>"
            if mail else "")
    if status in PREPARING:
        step = f'<a class=btn href="/vacante?k={k}">Continuar postulación</a>'
    elif status in workflow.INTERVIEWS:
        step = (f'<a class="btn t" href="/resumen?k={k}">¿Cómo te fue?</a>' if when and not ahead else
                f'<a class="btn t" href="/preparar?k={k}">Preparar entrevista</a>')
    elif outreach.allowed(row, "followup", hist, today) and not outreach.receipt(row, "followup", hist, saved):
        step = f'<a class=btn href="/mensaje?k={k}&amp;tipo=followup&amp;volver=/en-curso">Dar seguimiento</a>'
    else:
        step = f'<a class=btn href="/vacante?k={k}">Ver siguiente paso</a>'
    ask = outreach.receipt(row, "referral", hist, saved)
    quiet = ""
    if ask and ask["state"] == "sent" and outreach.allowed(row, "referral_followup", hist, today) and not outreach.receipt(
            row, "referral_followup", hist, saved):
        quiet = f'<a href="/mensaje?k={k}&amp;tipo=referral_followup&amp;volver=/en-curso">Recordar la petición</a>'
    elif ask:
        quiet = ("<span class=hint>" + {"sent": "Petición enviada", "confirmed": "Referencia confirmada",
                                        "declined": "No hubo referencia"}[ask["state"]] + "</span>")
    elif outreach.allowed(row, "referral", hist, today):
        quiet = f'<a href="/mensaje?k={k}&amp;tipo=referral&amp;volver=/en-curso">Pedir referencia</a>'
    return (f'<div class=fila><a class=fila-role href="/vacante?k={k}"><b>{_e(row.get("title") or "(sin título)")}</b>'
            f'<span>{_e(row.get("company"))}</span>{note}</a>'
            f'<div class=fila-stage><span class="chip{tone}">{_e(c["label"])}</span>'
            f'<span>{_e(when) if when else STATE_ES[c["state"]]}</span></div>'
            f'{clock_html(c, today)}<div class=fila-acts>{quiet}{step}</div></div>')


def stage_html(row, csrf, hist, today):
    c = workflow.clock(row, hist, today)
    state = STATE_ES[c["state"]]
    when, ahead = interview_when(c["booking"], today) if c["booking"] else ("", False)
    text = (f"Desde {ui_text.date(c['since'])} · plazo normal hasta {ui_text.date(c['due'])}" if c["due"] else
            "Sin fecha registrada" if not c["since"] else f"Desde {ui_text.date(c['since'])}")
    out = [f"<p><b>{_e(c['label'])} · {_e(when) if when else state}</b><br><span class=hint>{_e(text)}</span></p>"]
    for e in mail_replies.events_for(row["key"])[-3:]:
        out.append(f"<p class=hint>✉ {_e(MAIL_ES.get(e.get('kind'), e.get('kind')))} · "
                   f"{_e(ui_text.date(e.get('at')))} <span class=ev>(solo se guarda el estado, no el texto)</span></p>")
    status = row.get("status") or ""
    nxt = workflow.NEXT.get(status)
    k = urllib.parse.quote(row["key"], safe="")
    saved = interviews.records(row["key"])
    labels = {"Phone Screen": "Tengo entrevista", "Technical": "Pasé a técnica", "Onsite": "Pasé a final", "Offer": "Tengo oferta"}
    if status in workflow.INTERVIEWS:
        # The interview leads: prepare before its hour, debrief after; moving on is a menu choice.
        debriefed = any(x["stage"] == status and x["saved_on"] >= c["since"] for x in saved)
        prepare = f'<a class="btn{" p" if ahead or not (when or debriefed) else ""}" href="/preparar?k={k}">Preparar entrevista</a>'
        debrief = f'<a class="btn{" p" if when and not ahead else ""}" href="/resumen?k={k}">¿Cómo te fue?</a>'
        buttons = prepare if ahead else debrief if when else "" if debriefed else prepare + debrief
        out.append(f'<div class=row>{buttons}</div>' if buttons else "")
        out.append(f'<details class=stage-menu><summary>{_e(labels[nxt])} o cerrar…</summary>'
                   f'<form method=post action=/etapa class=row>{_hidden(csrf, k=row["key"], actual=status)}'
                   f'<button name=etapa value="{nxt}">{labels[nxt]}</button>'
                   '<button name=etapa value=Withdrawn>Cerrar</button></form></details>')
    elif status in workflow.STAGES:
        out.append(f"<form method=post action=/etapa class=row>{_hidden(csrf, k=row['key'], actual=status)}")
        if nxt == "Applied":
            out.append("<b>¿La enviaste?</b><button class=p name=etapa value=Applied>Sí, hoy</button>"
                       "<a class=btn href=/en-curso>Todavía no</a>")
        elif nxt:
            out.append(f"<button class=p name=etapa value=\"{nxt}\">{labels[nxt]}</button>")
        out.append("<button name=etapa value=Withdrawn>Cerrar</button></form>")
    out.append(prefill_ui.freeze_html(row, csrf))
    out.append(f'<p><a href="/grabaciones?k={k}">Grabaciones y comentarios</a></p>')
    if status not in workflow.INTERVIEWS:
        out.append(f'<p><a href="/preparar?k={k}">Preparar entrevista con tus historias</a></p>')
    if saved:
        last = saved[-1]
        lesson = interviews.LESSONS.get(last["weakness"], last["weakness"])
        out.append(f'<p><b>De tu ronda anterior · {_e(workflow.STAGES[last["stage"]])} · {_e(ui_text.date(last["saved_on"]))}</b><br>'
                   f'{_e(lesson)}<br><span class=hint>Preguntaron: {_e(last["question"])} · {_e(last["mood"])}</span></p>')
    return "".join(out)


def outreach_html(row, csrf, hist, today, referral=True):
    """A role's requests to people: the referral ask and its answer, then the follow-ups its stage allows.

    `referral=False` leaves out the button that asks for a referral, where the screen's own gate already offers it."""
    saved = outreach.records()
    ask = outreach.receipt(row, "referral", hist, saved)
    k = urllib.parse.quote(row["key"], safe="")
    out = []
    if ask:
        label = {"sent": "Petición enviada; referencia aún no confirmada", "confirmed": "Referencia confirmada",
                 "declined": "No hubo referencia"}[ask["state"]]
        out.append(f'<p>{label} · {_e(ui_text.date(ask["sent_on"]))}</p>')
        if ask["state"] == "sent":
            out.append(f'<p class=hint>Plazo de respuesta: {ui_text.date(outreach.due(row, "referral", hist, today, saved))} (5 días).</p>')
            if outreach.allowed(row, "referral", hist, today):
                out.append(f'<form method=post action=/mensaje/confirmar class=row>{_hidden(csrf, k=row["key"], tipo="referral", actual="", desde="")}'
                           '<button name=accion value=confirmed>Sí, me refiere</button>'
                           '<button name=accion value=declined>No puede referirme</button></form>')
    elif referral and outreach.allowed(row, "referral", hist, today):
        out.append(f'<p><a class=btn href="/mensaje?k={k}&amp;tipo=referral">Pedir referencia</a></p>')
    for kind, label in (("referral_followup", "Recordar la petición"), ("followup", "Dar seguimiento"), ("thanks", "Agradecer la entrevista")):
        if not outreach.allowed(row, kind, hist, today):
            continue
        sent = outreach.receipt(row, kind, hist, saved)
        if sent:
            d = outreach.due(row, kind, hist, today, saved)
            out.append(f'<p class=hint>{label}: enviado el {_e(ui_text.date(sent["sent_on"]))} · revisar el {ui_text.date(d)}.</p>')
        else:
            out.append(f'<p><a class=btn href="/mensaje?k={k}&amp;tipo={kind}">{label}</a></p>')
            if kind == "thanks":
                out.append('<p class=hint>Procura enviarlo dentro de las 24 h siguientes a la entrevista.</p>')
    return "".join(out)


def _rate(pair):
    n, screened = pair
    return f"{screened}/{n} · {100 * screened / n:.0f}%" if n else "— · sin postulaciones"


def letter_html(summary):
    """The Sunday letter itself: on Tu semana, and on the Conversación when the day is Sunday."""
    s = summary
    total = sum(p[0] for p in s["by_lane"].values())
    screened = sum(p[1] for p in s["by_lane"].values())
    reasons = ", ".join(f"{reason}: {n}" for reason, n in sorted(s["discard_reasons"].items(), key=lambda x: (-x[1], x[0])))
    return (f'<section class="box letter"><h2>Carta del domingo <span class=hint style="display:block">{ui_text.date(s["cutoff"])}</span></h2>'
            f'<p>Del {ui_text.date(s["start"])} al {ui_text.date(s["cutoff"])}: {s["applied_this_week"]} postulaciones y '
            f'{sum(s["discard_reasons"].values())} descartes con decisión registrada.</p>'
            f'<p>Hasta este domingo, {screened} de {total} postulaciones con fecha llegaron a primera llamada. '
            'Las cohortes recientes siguen esperando; sus tasas pueden cambiar.</p>'
            f'<p>Descartes de la semana: {_e(reasons) if reasons else "sin descartes registrados"}.</p>'
            f'<p><b>Una sugerencia:</b> {_e(ui_text.sentence(s["suggestion"]))}</p>'
            '<p class=hint>Comparación descriptiva, sin atribuir causas. Muestras menores de cinco son insuficientes para elegir tipo de puesto.</p></section>')


def sunday_html(summary):
    s = summary
    out = [letter_html(s), '<div class=box><h3>Primera llamada por tipo de puesto · al corte</h3>']
    if not s["by_lane"]:
        out.append('<p>No hay postulaciones con fecha hasta este domingo. Confirma las próximas desde ¿La enviaste? para que entren en su semana.</p>')
    for lane, pair in sorted(s["by_lane"].items()):
        out.append(f'<p><b>{_e(ui_text.lane(lane))}</b> · {_rate(pair)}'
                   f'{" · muestra pequeña" if pair[0] < 5 else ""}</p>')
    out.append('</div><div class=box><h3>Con referencia vs sin</h3>'
               '<p class=hint>Referencia confirmada al postular. Pedirla o tener contactos no cuenta; las confirmadas después se quedan en el grupo sin referencia al postular.</p>')
    for confirmed, label in ((True, "Con referencia confirmada"), (False, "Sin referencia confirmada")):
        pair = s["by_referral"][confirmed]
        out.append(f'<p>{label}: <b>{_rate(pair)}</b>{" · muestra pequeña" if 0 < pair[0] < 5 else ""}</p>')
    out.append('</div><div class=box><h3>Por semana de postulación y tipo de puesto</h3>'
               '<p class=hint>Semanas de lunes a domingo. Cada fila conserva sus primeras llamadas hasta el corte seleccionado.</p>')
    if s["by_week"]:
        out.append('<table><thead><tr><th>Semana y tipo de puesto</th><th>Con referencia</th><th>Sin referencia</th><th>Total</th></tr></thead><tbody>')
        for (week, lane), groups in sorted(s["by_week"].items(), reverse=True):
            pair = [sum(g[i] for g in groups.values()) for i in (0, 1)]
            out.append(f'<tr><td>{ui_text.date(week)}<br>{_e(ui_text.lane(lane))}</td><td>{_rate(groups[True])}</td>'
                       f'<td>{_rate(groups[False])}</td><td>{_rate(pair)}</td></tr>')
        out.append('</tbody></table>')
    else:
        out.append('<p>Aún no hay cohortes con fecha.</p>')
    out.append(f'<p class=hint>{s["undated"]} sin fecha de postulación registrada: fuera de las tasas históricas. '
               'La fecha de descubrimiento no sustituye a la de envío. Se usa el tipo de puesto registrado en el embudo.</p></div>')
    if s.get("referral_reasons"):
        items = "".join(f'<li>{_e(x["day"])} · <b>{_e(x["company"] or "—")}</b>: «{_e(x["reason"])}»</li>'
                        for x in s["referral_reasons"])
        # app_decisions keeps no verdict, so the hint names both rules that ask for a referral, never one per role.
        out.append('<div class=box><h3>Postulaciones que necesitaron una referencia confirmada</h3>'
                   '<p class=hint>Cada una de estas vacantes necesitaba una para postular: su puntaje estaba por debajo '
                   'del umbral de postular de tu perfil, o tu perfil la lista como puesto afín. Junto a cada una está la '
                   'razón de una línea que diste al postular.</p>'
                   f'<ul>{items}</ul></div>')
    return "".join(out)


# ---------- request handling ----------
