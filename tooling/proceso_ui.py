"""What is in motion, as the home's En curso and Después lanes read it (`inicio_ui`): each role's group, reason
and next step, first what is yours to do.

`classify` sorts a role into «Te toca», «Esperando respuesta» or «En pausa» with its reason, and names the next step
that sets it apart (`step`): lateness is a caution chip with sign and words, deadlines read relative to today.
`groups` draws the lane from those steps: one group per step, in `STEPS` order, only the ones with rows, the roles
still to prepare as one row. Each role keeps the next step and the clock `flow_html.next_step` and `workflow.clock`
give the role's own page; nothing here decides a stage.
"""
import urllib.parse

try:
    import applications
    import documents
    import retro_watch
    import ui_text
    import workflow
    from app_core import db_rows
    from flow_html import PREPARING, _day, interview_sort, interview_when, next_step
    from ui_base import _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import applications, documents, retro_watch, ui_text, workflow
    from tooling.app_core import db_rows
    from tooling.flow_html import PREPARING, _day, interview_sort, interview_when, next_step
    from tooling.ui_base import _e

# The lane's groups in the order they ask for the person: an offer first, a nudge before the preparing.
STEPS = (("oferta", "Una oferta"), ("entrevista", "Entrevistas"), ("empujon", "Un empujón"),
         ("confirmar", "Por confirmar"), ("preparar", "Por preparar"), ("espera", "Esperando respuesta"))
BUNDLE = "por-preparar"  # the key of the one row that stands for every role still to prepare
STAGE_ONE = {"preparando": "Preparando", "postulada": "Postulada", "entrevista": "Entrevista", "oferta": "Oferta"}


def _days(a, b):
    """Whole days from b to a (negative when a is before b), or None when either is not a date."""
    da, db = workflow.date(a), workflow.date(b)
    return (da - db).days if da and db else None


def _deadline_words(due, today):
    """«vence mañana», «vence en 3 días» and «venció hace 11 días»: a deadline relative to today."""
    days = _days(due, today)
    if days is None:
        return ""
    if days > 1:
        return f"vence en {days} días"
    if days == 1:
        return "vence mañana"
    if days == 0:
        return "vence hoy"
    if days == -1:
        return "venció ayer"
    return f"venció hace {-days} días"


def _late_words(over):
    """Lateness in the caution chip's words, with the days it is over."""
    return "Plazo vencido ayer" if over == 1 else f"Plazo vencido hace {over} días"


def overdue(c, today):
    """Whole days past the due day of a stuck clock `c` (workflow.clock), else 0: En curso's and Historial's rule."""
    return (_days(today, c["due"]) or 0) if c["state"] == "stuck" and c["due"] else 0


def late_chip(due, over):
    return f'<span class="chip is-warn" title="{_e(ui_text.date(due))}">{_e(_late_words(over))}</span>'


def _why(i):
    """The row's reason as HTML: a classified item carries its own (with relative deadlines and chips), a plain
    item is escaped."""
    return i.get("why_html") or _e(i["why"])


def stage_of(status):
    if status in PREPARING:
        return "preparando"
    if status in ("Applied", "Submitted"):
        return "postulada"
    if status in workflow.INTERVIEWS:
        return "entrevista"
    return "oferta" if status == "Offer" else ""


def _preparing(row):
    """(why, button, step) for a role still being prepared: the application is missing («preparar»), or its CV waits
    for review or it is ready and only needs the person's word that it went out («confirmar»)."""
    try:
        if applications.packet(row) is None:
            return "Falta preparar tu CV y tu nota", "Continuar postulación", "preparar"
        cv = documents.current_pdf(documents.role_root(row), "cv")
        if cv and cv["state"] == "por_completar":
            return "Tu CV espera tu revisión", "Revisar CV", "confirmar"
    except (OSError, ValueError, KeyError):
        return "Falta preparar tu CV y tu nota", "Continuar postulación", "preparar"
    return "Tu postulación está lista; ¿ya la enviaste?", "Confirmar envío", "confirmar"


def offer_days(events):
    """{role key: reply-by day} from the mail events: the day the person confirmed on an offer (`fecha-oferta:<key>`)."""
    return {e["key"]: e["date"] for e in events if str(e.get("id") or "").startswith("fecha-oferta:") and e.get("key") and e.get("date")}


def _offer_why(day, today):
    gap = _days(day, today)
    if gap is None:
        return "Aún sin fecha para responder"
    return f"Responde antes del {_day(day, today)}" if gap >= 0 else f"El plazo para responder venció el {_day(day, today)}"


def classify(row, hist, today, saved, debriefs, replies=None):
    """One role in motion -> {row, clock, group, step, stage, why, label, href, order}, or None when it is not in motion.

    `order` sorts a group: the soonest interview, then the longest overdue, then the nearest deadline. `replies` is
    `offer_days`: an offer's reply-by day is only the one the person confirmed, never the clock's own deadline."""
    status = row.get("status") or ""
    c = workflow.clock(row, hist, today)
    base = {"row": row, "clock": c, "stage": stage_of(status)}
    if status == "Hold":
        back = workflow.hold_return(row, hist)
        return {**base, "group": "pausa", "step": "pausa", "why": "Vuelve el " + _day(back.isoformat(), today) if back else "Vuelve en 7 días",
                "label": "", "href": "", "order": back.isoformat() if back else ""}
    if status not in workflow.STAGES:
        return None
    label, href = next_step(row, c, hist, today, saved)
    since = f"desde el {_day(c['since'], today)}" if c["since"] else ""
    late = c["state"] == "stuck"
    over = overdue(c, today)
    if status == "Offer":
        why = _offer_why((replies or {}).get(row["key"]), today)
        return {**base, "group": "toca", "step": "oferta", "why": why, "why_html": _e(why), "label": label, "href": href,
                "order": (replies or {}).get(row["key"]) or "~"}
    if status in PREPARING:
        why, label, step = _preparing(row)
        return {**base, "group": "toca", "step": step, "why": why, "why_html": _e(why), "label": label, "href": href,
                "order": "3" + c["since"]}
    if status in workflow.INTERVIEWS:
        when, ahead = interview_when(c["booking"], today) if c["booking"] else ("", False)
        done = any(x["key"] == row["key"] and x["stage"] == status and x["saved_on"] >= c["since"] for x in debriefs)
        if done and not ahead:
            why = f"Esperas la siguiente ronda {since}".strip()
            return {**base, "group": "espera", "step": "espera", "why": why, "why_html": _e(why),
                    "label": "", "href": href, "order": c["due"]}
        why = (when if ahead else f"{when}; cuéntanos cómo te fue" if when else "Aún sin fecha de entrevista")
        why_html = _e(why)
        if late and over:
            rest = "aún sin fecha" if not when else why
            why = f"{_late_words(over)} · {rest}"
            why_html = f"{late_chip(c['due'], over)} · {_e(rest)}"
        return {**base, "group": "toca", "step": "entrevista", "why": why, "why_html": why_html, "label": label,
                "href": href, "order": "1" + (interview_sort(c["booking"]) or "~")}
    if late and over:
        why = f"{_late_words(over)} · sin respuesta"
        return {**base, "group": "toca", "step": "empujon", "why": why,
                "why_html": f"{late_chip(c['due'], over)} · sin respuesta",
                "label": label, "href": href, "order": "2" + c["due"]}
    due_words = _deadline_words(c["due"], today)
    due_html = f'<span title="{_e(ui_text.date(c["due"]))}">{_e(due_words)}</span>' if due_words else ""
    why = " · ".join(x for x in (since.capitalize(), due_words) if x) or "Sin fecha registrada"
    why_html = " · ".join(x for x in (_e(since.capitalize()), due_html) if x) or "Sin fecha registrada"
    return {**base, "group": "espera", "step": "espera", "why": why, "why_html": why_html, "label": "", "href": href,
            "order": c["due"]}


def items(rows, hist, today, saved, debriefs, replies=None):
    out = [i for i in (classify(r, hist, today, saved, debriefs, replies) for r in rows) if i]
    return sorted(out, key=lambda i: (i["order"], i["row"].get("company") or ""))


def retro_notice():
    """Transcripts waiting for their evaluation: a notice, folded, only when there are some."""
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
            out.append(f'<p><b>{_e(rec["company"])}</b> · {_e(ui_text.date(rec.get("date")))}<br>{rec["words"]} palabras<br>'
                       f'{label}<br>{" · ".join(links)}</p>')
    return "".join(out) + "</details>"


def row_html(i, first):
    """A role in motion as one row that opens its page, with its next step as a button (filled for the `first`)."""
    if i.get("members"):
        return _bundle_row_html(i, first)
    r, k = i["row"], urllib.parse.quote(i["row"]["key"], safe="")
    stage = STAGE_ONE.get(i["stage"], "")
    if i["stage"] == "oferta":
        chip = '<span class="chip is-ok">Oferta</span>'
    elif stage:
        chip = f"<b class=stage>{_e(stage)}</b>"
    else:
        chip = ""
    button = (f'<a class="btn{" p" if first else " t"}" href="{_e(i["href"])}">{_e(i["label"])}</a>' if i["label"] else "")
    return (f'<div class=paso><div class=paso-role><a href="/vacante?k={k}"><b>{_e(r.get("title") or "(sin título)")}</b> '
            f'<span>· {_e(r.get("company"))}</span></a><p>{chip + " · " if chip else ""}{_why(i)}</p></div>'
            f'{button}<span class=chev aria-hidden=true>›</span></div>')


def _bundle(members, today):
    """The one row that stands for every role still to prepare, oldest first."""
    since = min((m["clock"]["since"] for m in members if m["clock"]["since"]), default="")
    n = len(members)
    first = (f"{n} postulaciones esperan su CV y su nota" if n != 1 else "1 postulación espera su CV y su nota")
    oldest = (f" · la más antigua desde el {_day(since, today)}" if n > 1 else f" · desde el {_day(since, today)}") if since else ""
    names = list(dict.fromkeys(m["row"].get("company") or "" for m in members if m["row"].get("company")))
    name = ", ".join(names[:2]) + (f" y {len(names) - 2} más" if len(names) > 2 else "")
    return {"row": {"key": BUNDLE, "company": "", "title": ""}, "name": name, "members": members, "stage": "preparando",
            "group": "toca", "step": "preparar", "clock": {}, "why": first + oldest, "why_html": _e(first + oldest),
            "label": "Preparar en orden", "href": "/por-enviar", "order": since}


def _wait_summary(members, today):
    """«Esperando respuesta · 13 · el plazo más próximo vence mañana»: the folded group's one line."""
    nearest = min((m["clock"]["due"] for m in members if m["clock"].get("due") and m["clock"]["due"] >= str(today)[:10]), default="")
    words = _deadline_words(nearest, today) if nearest else ""
    return f"Esperando respuesta · {len(members)}" + (f" · el plazo más próximo {words}" if words else "")


def groups(moving, today):
    """The lane as [{step, title, items, fold}] by next step, only the groups with rows. The roles to prepare are one
    item (`members` holds them) and «Esperando respuesta» carries `fold`, its summary line: it is folded."""
    out = []
    for step, title in STEPS:
        members = [i for i in moving if i["step"] == step]
        if not members:
            continue
        if step == "preparar":
            out.append({"step": step, "title": title, "items": [_bundle(members, today)], "fold": ""})
        else:
            out.append({"step": step, "title": title, "items": members, "fold": _wait_summary(members, today) if step == "espera" else ""})
    return out


def _bundle_row_html(i, first):
    """The roles still to prepare as one row to Por enviar, with the roles it stands for folded below it."""
    head, _, rest = i["why"].partition(" · ")
    members = "".join(row_html(m, False) for m in i["members"])
    return (f'<div class=paso><div class=paso-role><a href="/por-enviar"><b>{_e(head)}</b></a>'
            f'<p>{_e(" · ".join(x for x in (rest, i["name"]) if x))}</p></div>'
            f'<a class="btn{" p" if first else " t"}" href="/por-enviar">{_e(i["label"])}</a><span class=chev aria-hidden=true>›</span></div>'
            f'<details class=fold><summary>Ver las {len(i["members"])}</summary><div class=rows>{members}</div></details>')
