"""HTML for the application packet, En curso's rows, a role's stage and the Sunday letter."""
import datetime
import urllib.parse
import zoneinfo
from tooling import mail_replies, workflow, applications, outreach, interviews, documents, bank_ui, prep, prefill, prefill_ui, ui_text
from tooling.ui_base import _e, _hidden, _is_linkedin, _safe_href, datum_html, fill_here_html


def packet_html(row, res, csrf, primary=False):
    try:
        return _packet_html(row, res, csrf, primary)
    except (OSError, ValueError, KeyError) as error:
        reason = str(error) if isinstance(error, ValueError) else error.__class__.__name__
        out = ['<p class=warn>No pude leer la carpeta preparada. Revisa sus archivos antes de continuar. '
               f'Motivo: {_e(reason)}</p>']
        if row.get("status") in PREPARING:
            out.append(_reprepare_html(row, csrf, True, primary))
        return "".join(out)


PREPARING = {"To Apply", "Ready to Apply", "Staged"}


def _packet_html(row, res, csrf, primary=False):
    """Documents stay available without competing with the stage's next action."""
    if res["recommendation"] == "SKIP" and not row.get("status"):
        return '<p class=hint>Esta vacante no cumple tus preferencias para postular.</p>'
    k = urllib.parse.quote(row["key"], safe="")
    saved = applications.packet(row)
    out = []
    if saved:
        _, manifest = saved
        chosen = applications.variant(row, res)
        if manifest.get("variant") != chosen:
            out.append('<p class=warn>El CV preparado corresponde a otro tipo de puesto. Vuelve a preparar antes de continuar.</p>')
        root = documents.role_root(row)
        cv, note = _cv_pdf(root), documents.current_pdf(root, "nota")
        if cv:
            out.append(bank_ui.pdf_actions(row, cv, csrf, "del CV") +
                       f'<p class=hint><a href="/postulacion/archivo?k={k}&amp;tipo=cv">Descargar el editable</a> '
                       'si quieres cambiar algo antes de enviarlo.</p>')
        elif _cv_file(row, manifest):
            out.append(f'<a class=btn href="/postulacion/archivo?k={k}&amp;tipo=cv">Descargar CV</a> '
                       '<p class=hint>Tu variante no tiene versión en Markdown, así que Hunter no puede generar su PDF; '
                       'expórtalo desde Word o Pages.</p>')
        else:
            out.append(f'<p class=warn>Falta tu CV para este tipo de puesto: tu variante «{_e(chosen)}». Agrégala en '
                       '<a href="/documentos?seccion=variantes">Biblioteca → Documentos → Variantes</a> '
                       'y vuelve a preparar.</p>')
        if note and note["state"] != "por_completar":
            out.append(bank_ui.pdf_actions(row, note, csrf, "de la nota"))
        else:
            out.append(f'<a class=btn href="/postulacion/archivo?k={k}&amp;tipo=nota">Descargar nota por completar</a>'
                       '<p class=hint>Su PDF se genera cuando la terminas: con el modelo en «Ajustar CV y nota», o en '
                       'Finder quitando «Nota por completar» del título.</p>')
    out.append(f'<p><a href="/documentos?k={k}">Revisar documentos y copias enviadas</a></p>'
               f'<p><a href="/borrador?k={k}">Ajustar CV y nota con el modelo</a></p>')
    if row.get("status") in PREPARING:
        out.append(_reprepare_html(row, csrf, bool(saved), primary))
    return "".join(out)


def _reprepare_html(row, csrf, saved, primary=False):
    return (f'<form method=post action=/postulacion>{_hidden(csrf, k=row["key"])}'
            f'<button{" class=p" if primary else ""}>{"Volver a preparar" if saved else "Preparar carpeta y CV"}</button>'
            '<p class=hint>Se conservan tus cambios en los documentos ya preparados.</p></form>')


def _cv_pdf(root):
    """The role's newest generated CV, unless it is still a template to complete."""
    cv = documents.current_pdf(root, "cv")
    return cv if cv and cv["state"] != "por_completar" else None


def _cv_file(row, manifest):
    """The packet still holds its copy of the variant: the role's only CV when no Markdown lets Hunter print one."""
    return bool(manifest.get("cv")) and applications.attachment(row, "cv").is_file()


def _packet_ready(row, res):
    """(prepared, with_cv): the role has a packet for the CV variant it scores with, and that packet has a CV to send.

    Step 1 is done only with both: the packet view warns «Falta tu CV» on the same two checks."""
    try:
        saved = applications.packet(row)
        if not saved or saved[1].get("variant") != applications.variant(row, res):
            return False, False
    except (OSError, ValueError, KeyError):
        return False, False
    try:
        return True, bool(_cv_pdf(documents.role_root(row))) or _cv_file(row, saved[1])
    except (OSError, ValueError, KeyError):
        return True, False


def apply_steps_html(row, res, csrf, step="1", nonce=None):
    """Three explicit steps. Only the person can confirm the external submission.

    Each step has one name in its tab and its heading; a done step shows a check in the stepper, each link lands on
    the flow itself, and the filled button is the one that moves the person forward."""
    step = step if step in {"1", "2", "3"} else "1"
    k = urllib.parse.quote(row["key"], safe="")
    base = f"/vacante?k={k}&amp;paso="
    prepared, with_cv = _packet_ready(row, res)
    done = {"1": with_cv, "2": prepared and step == "3", "3": False}
    names = (("1", "Revisa tu CV"), ("2", "Abre y llena"), ("3", "Confírmala"))
    out = ['<section class=box id=postular><h2>Postular en 3 pasos</h2><ol class=apply-steps>']
    for n, label in names:
        mark = '<span class=visually-hidden> (hecho)</span>' if done[n] else ""
        out.append(f'<li><a href="{base}{n}#postular"' + (' class=is-done' if done[n] else '')
                   + (' aria-current=step' if n == step else '') + f'>{label}{mark}</a></li>')
    out.append('</ol>')
    if step == "1":
        out.append('<h3>Revisa tu CV</h3>' + packet_html(row, res, csrf, primary=not with_cv))
        if prepared:
            out.append(f'<p><a class="btn {"p" if with_cv else "t"}" href="{base}2#postular">Listo, abrir la vacante</a></p>')
    elif step == "2":
        out.append('<h3>Abre y llena</h3><p>Aquí mandas tu postulación desde la página de la empresa: Hunter llena tus '
                   'datos, tu CV y, si ya la aprobaste, tu nota.</p>')
        href = applications.official_url(row)
        if nonce is not None and prefill.apply_url(row):  # nonce is None where the Mac window cannot be (the phone)
            out.append(fill_here_html(row["key"], nonce, primary=True))
        if href:
            out.append(f'<p><a class="btn p" data-secundario-en-ventana href="{_e(href)}" target=_blank rel="noopener noreferrer">Abrir página oficial ↗</a></p>'
                       '<p data-solo-navegador>En la página de la empresa, el icono Hunter de Chrome puede llenar tus datos y tu CV.</p>'
                       '<p>Revisa todo y pulsa Enviar cuando estés listo. Por ahora el clic de Enviar es siempre tuyo; el permiso de la ventana de Hunter solo deja lista la página.</p>'
                       '<p><a href=/prellenado>Revisar mis datos</a></p>')
        else:
            out.append('<p class=warn>No hay un enlace oficial verificado. Abre la página de la empresa en tu navegador.</p>')
        out.append(f'<p><a class="btn {"t" if href else "p"}" href="{base}3#postular">Ya volví, continuar</a></p>')
    else:
        out.append('<h3>Confírmala</h3><p>Confirma solo si ya la mandaste en la página de la empresa.</p>'
                   f'<form method=post action=/etapa class=row>{_hidden(csrf, k=row["key"], actual=row["status"])}'
                   '<button class=p name=etapa value=Applied>Sí, hoy</button>'
                   f'<a class=btn href="{base}2#postular">Todavía no</a></form>')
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
    """One sentence about the person's own week, Monday to today: the applications they sent and the calls they had,
    the numbers Historial gives for «Esta semana» (no automatic moves). Calls count roles, as Historial does, never
    companies: two roles at one company are two calls."""
    end = workflow.date(today)
    news = workflow.news(hist, workflow.week_start(end), end)
    sent, called = len(news["sent"]), len(news["called"])
    if called:
        return (f"Vas bien. Esta semana {'mandaste ' + _n(sent, 'postulación', 'postulaciones') + ' y ' if sent else ''}"
                f"tuviste {_n(called, 'llamada', 'llamadas')}.")
    if sent:
        return f"Esta semana mandaste {_n(sent, 'postulación', 'postulaciones')}. Las respuestas suelen tardar unos días."
    return "Semana tranquila por ahora: todavía no hay postulaciones nuevas."


def leading_interview(rows, hist, today):
    """(row, clock, when, ahead) for the interview that leads Biblioteca, or None.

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
        booked, today_day = workflow.date(c["booking"]["date"]), workflow.date(today)
        days = (booked - today_day).days if booked and today_day else None
        if ahead and days is not None and days <= 7:
            coming.append((interview_sort(c["booking"]), r, c, when, True))
        elif not ahead and days is not None and days >= -2 and not any(
                x["stage"] == r["status"] and x["saved_on"] >= c["since"] for x in interviews.records(r["key"])):
            past.append((interview_sort(c["booking"]), r, c, when, False))
    coming.sort(key=lambda x: x[0])
    past.sort(key=lambda x: x[0], reverse=True)
    best = coming[0] if coming else past[0] if past else None
    return best[1:] if best else None


def first_calls_html(s):
    """«Llegan a primera llamada por tipo de puesto» from funnel_metrics.summarize: the metric to watch, conversion
    and not volume."""
    if not s["submitted"]:
        return ("<div class=box><h3>Llegan a primera llamada por tipo de puesto</h3><p class=hint>Aún no hay "
                "vacantes aplicadas. Las etapas avanzan cuando registras el estado de cada "
                "vacante: postulada, primera llamada, técnica, final u oferta.</p></div>")
    lanes = "".join(
        f"<tr><td>{_e(ui_text.lane(k))}</td><td class=n>{n}</td><td class=n>{_e(ui_text.rate(scr, n))}</td>"
        f"<td style=\"width:24%\"><div class=bar><i style=\"width:{100 * scr / n:.0f}%\"></i></div></td></tr>"
        for k, (n, scr) in sorted(s["by_lane"].items(), key=lambda x: -x[1][0]))
    return (f"<div class=box><h3>Llegan a primera llamada por tipo de puesto</h3>"
            f"<p class=hint>De {ui_text.n(s['submitted'], 'postulación', 'postulaciones')}: "
            f"{_e(ui_text.rate(s['screened'], s['submitted']))} llegaron a primera llamada. "
            f"Es la métrica a vigilar: mide la conversión, no el volumen.</p>"
            f"<table><tr><th>Tipo de puesto</th><th>Aplicadas</th><th>Llegan a primera llamada</th>"
            f"<th></th></tr>{lanes}</table></div>")


def _sent_documents(row):
    """True when the role keeps a sent-PDF receipt; unreadable folders simply count as none."""
    try:
        return bool(row.get("folder") and documents.receipts(row))
    except (OSError, ValueError):
        return False


def _paste_box(r, csrf, volver, *, primary=True, sheet=False, siguiente=""):
    """The paste form of a role without its description. `sheet` is Decidir's sheet for the row picked: the opener
    and the instruction stay in the list's head. `siguiente` is where a qualified or discarded role hands over to."""
    url = r.get("url") or ""
    li_url = (r.get("li") or {}).get("url") or (url if _is_linkedin(url) else "")
    href = _safe_href(li_url or url)
    opener = ""
    if href and not sheet:
        label = "Abrir en LinkedIn ↗" if li_url else "Abrir la vacante ↗"
        opener = f"<a class=btn href=\"{_e(href)}\" target=_blank rel=\"noopener noreferrer\">{label}</a>"
    intro = "" if sheet else (f"<div class=row>{opener}<span class=hint>Ábrela en tu navegador, copia la descripción completa "
                              f"y pégala aquí: se califica al instante.</span></div>")
    nxt = _hidden(csrf, siguiente=siguiente) if siguiente else ""
    return (f"<form method=post action=/pegar>{_hidden(csrf, k=r['key'], volver=volver)}{nxt}{intro}"
            f"<textarea name=jd placeholder=\"Pega la descripción del puesto…\"></textarea>"
            f"<div class=row><button class={'p' if primary else 't'}>Calificar</button>"
            f"<button name=d value=descartar formaction=/disposicion>Descartar sin leer</button></div></form>")


def interview_when(booking, today, now=None):
    """('mañana, 10:00', still ahead?) for an agenda entry, in this Mac's local time."""
    start = datetime.datetime.combine(datetime.date.fromisoformat(booking["date"]),
                                      datetime.time.fromisoformat(booking["time"]),
                                      zoneinfo.ZoneInfo(booking["zone"])).astimezone()
    day, today = start.date(), workflow.date(today) or datetime.date.today()
    named = {0: "hoy", 1: "mañana", -1: "ayer"}.get((day - today).days)
    text = f"{named or prep.WEEKDAYS[day.weekday()] + ' ' + str(day.day) + ' ' + prep.MONTHS[day.month - 1]}, {start:%H:%M}"
    ahead = day > today if day != today else (now or datetime.datetime.now().astimezone()) < start
    return text, ahead


def interview_ahead(row, hist, today):
    """Whether an interview is still to come: a booked one that has not started, or a date a mail named."""
    booking = workflow.clock(row, hist, today)["booking"]
    if booking and interview_when(booking, today)[1]:
        return True
    return any(e["on"] == "interview" for e in mail_replies.dates_for(row["key"], today))


def offer_deadline_line(row, today):
    """«Responde antes del 12 dic 2026, en 5 días» from the reply-by date the person confirmed, or the words that say
    there is none yet."""
    dates = [e["date"] for e in mail_replies.dates_for(row["key"], today) if e["on"] == "deadline"]
    due = workflow.date(dates[0]) if dates else None
    if due is None:
        return "Sin fecha para responder todavía: ábrela y anótala."
    days = (due - (workflow.date(today) or datetime.date.today())).days
    return f"Responde antes del {ui_text.date(dates[0])}, " + ("hoy" if days == 0 else f"en {ui_text.n(days, 'día', 'días')}")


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


def next_step(row, c, hist, today, saved=None):
    """(label, href) of the one step a role in motion offers: continue the application, prepare or debrief the
    interview, follow up or open the role. `saved` is outreach.records(), read once for a whole list."""
    k = urllib.parse.quote(row["key"], safe="")
    status = row.get("status") or ""
    when, ahead = interview_when(c["booking"], today) if c["booking"] else ("", False)
    if status in PREPARING:
        return "Continuar postulación", f"/vacante?k={k}"
    if status in workflow.INTERVIEWS:
        return (("¿Cómo te fue?", f"/resumen?k={k}") if when and not ahead else
                ("Preparar entrevista", f"/preparar?k={k}"))
    if outreach.allowed(row, "followup", hist, today) and not outreach.receipt(row, "followup", hist, saved):
        return "Dar seguimiento", f"/mensaje?k={k}&tipo=followup&volver=%2F%3Fcarril%3Dcurso"
    return "Ver siguiente paso", f"/vacante?k={k}"


def stage_html(row, csrf, hist, today):
    c = workflow.clock(row, hist, today)
    state = STATE_ES[c["state"]]
    when, ahead = interview_when(c["booking"], today) if c["booking"] else ("", False)
    text = (f"Desde {ui_text.date(c['since'])} · plazo normal hasta {ui_text.date(c['due'])}" if c["due"] else
            "Sin fecha registrada" if not c["since"] else f"Desde {ui_text.date(c['since'])}")
    out = [f"<p><b>{_e(c['label'])} · {_e(when) if when else state}</b><br><span class=hint>{_e(text)}</span></p>"]
    for e in mail_replies.events_for(row["key"])[-3:]:
        out.append(f"<p class=hint>✉ {_e(MAIL_ES.get(e.get('kind') or '', e.get('kind')))} · "
                   f"{_e(ui_text.date(e.get('at')))} <span class=ev>(solo se guarda el estado, no el texto)</span></p>")
    out += [f"<p class=hint>✉ Del correo: {_e(ui_text.mail_date(d))}</p>" for d in mail_replies.dates_for(row["key"], today)]
    status = row.get("status") or ""
    nxt = workflow.NEXT.get(status)
    k = urllib.parse.quote(row["key"], safe="")
    saved = interviews.records(row["key"])
    labels = {"Phone Screen": "Tengo entrevista", "Technical": "Pasé a técnica", "Onsite": "Pasé a final", "Offer": "Tengo oferta"}
    if status in workflow.INTERVIEWS:
        # The interview leads: prepare before its hour, debrief after; moving on is a menu choice.
        interview_next = workflow.NEXT[status]
        debriefed = any(x["stage"] == status and x["saved_on"] >= c["since"] for x in saved)
        prepare = f'<a class="btn{" p" if ahead or not (when or debriefed) else ""}" href="/preparar?k={k}">Preparar entrevista</a>'
        debrief = f'<a class="btn{" p" if when and not ahead else ""}" href="/resumen?k={k}">¿Cómo te fue?</a>'
        buttons = prepare if ahead else debrief if when else "" if debriefed else prepare + debrief
        out.append(f'<div class=row>{buttons}</div>' if buttons else "")
        out.append(f'<details class=stage-menu><summary>{_e(labels[interview_next])} o cerrar…</summary>'
                   f'<form method=post action=/etapa class=row>{_hidden(csrf, k=row["key"], actual=status)}'
                   f'<button name=etapa value="{interview_next}">{labels[interview_next]}</button>'
                   '<button name=etapa value=Withdrawn>Cerrar</button></form></details>')
    elif status == "Offer":
        out.append(f"<p><b>{_e(offer_deadline_line(row, today))}</b></p>"
                   f'<div class=row><a class="btn p" href="/oferta?k={k}">Abrir la oferta</a></div>'
                   f"<form method=post action=/etapa class=row>{_hidden(csrf, k=row['key'], actual=status)}"
                   "<button name=etapa value=Withdrawn>Cerrar</button></form>")
    elif status in workflow.STAGES:
        out.append(f"<form method=post action=/etapa class=row>{_hidden(csrf, k=row['key'], actual=status)}")
        if nxt == "Applied":
            out.append("<b>¿La enviaste?</b><button class=p name=etapa value=Applied>Sí, hoy</button>"
                       "<a class=btn href=\"/?carril=curso\">Todavía no</a>")
        elif nxt:
            out.append(f"<button class=p name=etapa value=\"{nxt}\">{labels[nxt]}</button>")
        out.append("<button name=etapa value=Withdrawn>Cerrar</button></form>")
    out.append(prefill_ui.freeze_html(row, csrf))
    out.append(f'<p><a href="/grabaciones?k={k}">Grabaciones y comentarios</a></p>')
    if status not in workflow.INTERVIEWS and interview_ahead(row, hist, today):
        out.append(f'<p><a href="/preparar?k={k}">Preparar entrevista con tus historias</a></p>')
    if saved:
        last = saved[-1]
        lesson = interviews.LESSONS.get(last["weakness"], last["weakness"])
        out.append(f'<p><b>De tu ronda anterior</b> · {_e(workflow.STAGES[last["stage"]])}<br>'
                   f'{_e(ui_text.date(last["saved_on"]))} · {_e(lesson)}<br>'
                   f'<span class=hint>Preguntaron: {_e(last["question"])} · {_e(last["mood"])}</span></p>')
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


def _span(start, end):
    """«16–22 nov», or «30 nov–6 dic» when the week crosses a month."""
    a, b = ui_text.short_date(start).split(), ui_text.short_date(end).split()
    return f"{a[0]}–{b[0]} {b[1]}" if a[1] == b[1] else f"{ui_text.short_date(start)}–{ui_text.short_date(end)}"


def week_stepper_html(selected, latest):
    """«‹ 9–15 nov  16–22 nov  ›»: the week of the Sunday in view with the weeks beside it, as links to ?domingo=.
    The arrow forward is off on the latest Sunday that has come."""
    sunday = datetime.date.fromisoformat(selected)
    week = lambda end: _span((end - datetime.timedelta(days=6)).isoformat(), end.isoformat())  # noqa: E731
    before = sunday - datetime.timedelta(days=7)
    after = sunday + datetime.timedelta(days=7)
    forward = (f'<a href="/embudo?domingo={after.isoformat()}" aria-label="Semana {week(after)}">{week(after)} ›</a>'
               if selected < latest else '<span class=off aria-disabled=true>›</span>')
    return (f'<nav class=stepper aria-label="Semana"><a href="/embudo?domingo={before.isoformat()}" '
            f'aria-label="Semana {week(before)}">‹ {week(before)}</a><b aria-current=page>{week(sunday)}</b>{forward}</nav>')


def first_call_figure_html(s):
    """Columns by week: eight weeks ending at the one in view, each the week's applications as a whole with the ones
    that reached a first call filled, the count above and its Monday below. One image for a screen reader."""
    cutoff = datetime.date.fromisoformat(s["cutoff"])
    mondays = [cutoff - datetime.timedelta(days=6 + 7 * i) for i in range(7, -1, -1)]
    totals = {m.isoformat(): [0, 0] for m in mondays}
    for (week, _lane), groups in s["by_week"].items():
        if week in totals:
            for pair in groups.values():
                totals[week][0] += pair[0]
                totals[week][1] += pair[1]
    top = max((n for n, _ in totals.values()), default=0) or 1
    columns, axis, spoken, month = [], [], [], ""
    for m in mondays:
        n, called = totals[m.isoformat()]
        name = ui_text.MONTHS[m.month - 1]
        label = f"{m.day} {name}" if name != month else str(m.day)
        month = name
        columns.append(f'<li class=wk><span class=wk-n>{called}/{n}</span><div class=wk-whole>'
                       f'<span style="height:{100 * n / top:.0f}%"><i style="height:{100 * called / n if n else 0:.0f}%"></i></span></div></li>')
        axis.append(f"<span>{label}</span>")
        spoken.append(f"semana del {ui_text.short_date(m.isoformat())}: {called} de {n}")
    return (f'<div role=img aria-label="Primeras llamadas por semana de postulación. {_e("; ".join(spoken))}">'
            f'<ul class=weeks aria-hidden=true>{"".join(columns)}</ul>'
            f'<div class=weeks-axis aria-hidden=true>{"".join(axis)}</div></div>'
            '<p class=legend><span><i class=on></i>Llegaron a primera llamada</span><span><i></i>Postulaciones de esa semana</span></p>')


def letter_html(summary):
    """The Sunday letter itself, on Tu semana: three short sentences, dates without their year."""
    s = summary
    reasons = ", ".join(f"{reason}: {n}" for reason, n in sorted(s["discard_reasons"].items(), key=lambda x: (-x[1], x[0])))
    return (f'<section class="box letter"><h2>Carta del domingo <span class=hint style="display:block">{ui_text.short_date(s["cutoff"])}</span></h2>'
            f'<p>Del {ui_text.short_date(s["start"])} al {ui_text.short_date(s["cutoff"])}: {ui_text.n(s["applied_this_week"], "postulación", "postulaciones")} y '
            f'{ui_text.n(sum(s["discard_reasons"].values()), "descarte", "descartes")} con decisión registrada.</p>'
            f'<p>Descartes de la semana: {_e(reasons) if reasons else "sin descartes registrados"}.</p>'
            f'<p><b>Una sugerencia:</b> {_e(ui_text.sentence(s["suggestion"]))}</p></section>')


# What a Postular against the verdict went past, as the Sunday letter says it (app_decisions.against).
AGAINST_ES = {"SKIP": "no pasaba tu puntaje mínimo", "CONSIDER": "pedía una referencia confirmada"}


def sunday_html(summary):
    s = summary
    total = sum(p[0] for p in s["by_lane"].values())
    screened = sum(p[1] for p in s["by_lane"].values())
    warm = s["by_referral"][True][0] > 0  # the referral column and comparison exist only once one was confirmed
    out = []
    if total:
        out.append('<div class=box>' + datum_html(
            "Llegaron a primera llamada", f"{screened} de {total}",
            f"Postulaciones hasta el domingo {ui_text.short_date(s['cutoff'])}: {round(100 * screened / total)}\u00a0%. "
            "Las cohortes recientes siguen esperando; su tasa puede cambiar.", big=True)
            + first_call_figure_html(s) + "</div>")
    out.append(letter_html(s))
    out.append('<div class=box><h3>Por tipo de puesto</h3>')
    if not s["by_lane"]:
        out.append('<p>No hay postulaciones con fecha hasta este domingo. Confirma las próximas desde ¿La enviaste? para que entren en su semana.</p>')
    for lane, pair in sorted(s["by_lane"].items()):
        out.append(f'<div class=lane><b>{_e(ui_text.lane(lane))}</b><span>{_e(ui_text.rate(pair[1], pair[0]))}'
                   f'{" · muestra pequeña" if pair[0] < 5 else ""}</span>'
                   f'<div class=bar><i style="width:{100 * pair[1] / pair[0] if pair[0] else 0:.0f}%"></i></div></div>')
    out.append('</div>')
    if warm:
        out.append('<div class=box><h3>Con referencia vs sin</h3>')
        for confirmed, label in ((True, "Con referencia confirmada"), (False, "Sin referencia confirmada")):
            pair = s["by_referral"][confirmed]
            out.append(f'<p>{label}: <b>{_e(ui_text.rate(pair[1], pair[0]))}</b>{" · muestra pequeña" if 0 < pair[0] < 5 else ""}</p>')
        out.append('</div>')
    out.append('<div class=box><h3>Por semana de postulación y tipo de puesto</h3>')
    if not warm:
        out.append('<p class=hint>Ninguna postulación tuvo una referencia confirmada al postular; cuando la haya, '
                   'aquí verás la comparación con y sin referencia.</p>')
    if s["by_week"]:
        heads = ["Con referencia", "Sin referencia", "Total"] if warm else ["Llegaron a primera llamada"]
        out.append('<table class=review-table><thead><tr><th>Semana y tipo de puesto</th>'
                   + "".join(f"<th>{h}</th>" for h in heads) + '</tr></thead><tbody>')
        for (week, lane), groups in sorted(s["by_week"].items(), reverse=True):
            pair = [sum(g[i] for g in groups.values()) for i in (0, 1)]
            cells = ([(heads[0], groups[True]), (heads[1], groups[False]), (heads[2], pair)] if warm
                     else [(heads[0], pair)])
            out.append(f'<tr><td data-label="Semana">{ui_text.short_date(week)} <br>{_e(ui_text.lane(lane))}</td>'
                       + "".join(f'<td data-label="{h}">{_e(ui_text.rate(p[1], p[0]))}</td>' for h, p in cells) + '</tr>')
        out.append('</tbody></table>')
    else:
        out.append('<p>Aún no hay cohortes con fecha.</p>')
    out.append('</div>')
    if s.get("referral_reasons"):
        items = "".join(f'<li>{ui_text.short_date(x["day"])} · <b>{_e(x["company"] or "—")}</b>: «{_e(x["reason"])}»</li>'
                        for x in s["referral_reasons"])
        out.append(f'<div class=box><h3>Postulaciones que necesitaron una referencia confirmada</h3><ul>{items}</ul></div>')
    if s.get("against_reasons"):
        items = "".join(f'<li>{ui_text.short_date(x["day"])} · <b>{_e(x["company"] or "—")}</b> · '
                        f'{_e(AGAINST_ES.get(x["against"], ""))}: «{_e(x["reason"])}»</li>'
                        for x in s["against_reasons"])
        out.append(f'<div class=box><h3>Postulaciones contra la recomendación</h3><ul>{items}</ul></div>')
    notes = ["Comparación descriptiva, sin atribuir causas. Muestras menores de cinco son insuficientes para elegir tipo de puesto.",
             "Semanas de lunes a domingo. Cada fila conserva sus primeras llamadas hasta el corte seleccionado.",
             f"{s['undated']} sin fecha de postulación registrada: fuera de las tasas históricas. La fecha de descubrimiento "
             "no sustituye a la de envío. Se usa el tipo de puesto registrado en el embudo."]
    if warm:
        notes.insert(2, "Referencia confirmada al postular. Pedirla o tener contactos no cuenta; las confirmadas después "
                        "se quedan en el grupo sin referencia al postular.")
    if s.get("referral_reasons"):
        # app_decisions keeps no verdict, so the note names both rules that ask for a referral, never one per role.
        notes.append("Las postulaciones que necesitaron una referencia confirmada tenían un puntaje por debajo del umbral "
                     "de postular de tu perfil, o tu perfil las lista como puesto afín. Junto a cada una está la razón de "
                     "una línea que diste al postular.")
    if s.get("against_reasons"):
        notes.append("Las postulaciones contra la recomendación son vacantes a las que postulaste de todos modos, aunque "
                     "Hunter no las recomendaba, con la razón de una línea que diste.")
    out.append('<details class=box><summary>Cómo se cuenta</summary>' + "".join(f"<p class=hint>{_e(n)}</p>" for n in notes)
               + '</details>')
    return "".join(out)


# ---------- request handling ----------
