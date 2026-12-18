"""Proceso, «En marcha»: what is in motion, first what is yours to do. `Views` is built and routed in app.make_handler.

One compact line counts the roles by stage (each count filters with `?etapa=`), a second line says how
many applications reached an interview, and below it the roles in motion come grouped by urgency («Te toca»,
«Esperando respuesta», «En pausa») or, when Ajustes says so, in one column per stage. Lateness is a caution chip with
sign and words, deadlines read relative to today, and the roles still being prepared fold into one row. Each role
keeps the next step and the clock `flow_html.next_step` and `workflow.clock` give the role's own page; nothing here
decides a stage.
"""
import urllib.parse

try:
    import app_core as core
    import applications
    import documents
    import funnel_metrics
    import interviews
    import outreach
    import retro_watch
    import ui_text
    import vistas
    import workflow
    from app_core import db_rows
    from flow_html import PREPARING, _day, closed_label, folded_html, interview_sort, interview_when, next_step
    from ui_base import _e, empty_html, head_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import (app_core as core, applications, documents, funnel_metrics, interviews, outreach, retro_watch,
                         ui_text, vistas, workflow)
    from tooling.app_core import db_rows
    from tooling.flow_html import PREPARING, _day, closed_label, folded_html, interview_sort, interview_when, next_step
    from tooling.ui_base import _e, empty_html, head_html

GROUP_ROWS = 3
TOCA_ROWS = 8  # «Te toca» shows every remaining row (six fit on the Mac); its link appears only beyond eight
GROUPS = (("toca", "Te toca"), ("espera", "Esperando respuesta"), ("pausa", "En pausa"))
STAGES = (("preparando", "Preparando"), ("postulada", "Postuladas"), ("entrevista", "Entrevistas"), ("oferta", "Ofertas"))
STAGE_NAMES = dict(STAGES)
STAGE_COUNTS = (("preparando", "preparando", "preparando"), ("postulada", "postulada", "postuladas"),
                ("entrevista", "entrevista", "entrevistas"), ("oferta", "oferta", "ofertas"))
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


def _late_chip(due, over):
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
    """(why, button) for a role still being prepared: the application is missing, its CV waits for review, or
    it is ready and only needs the person's word that it went out."""
    try:
        if applications.packet(row) is None:
            return "Falta preparar tu CV y tu nota", "Continuar postulación"
        cv = documents.current_pdf(documents.role_root(row), "cv")
        if cv and cv["state"] == "por_completar":
            return "Tu CV espera tu revisión", "Revisar CV"
    except (OSError, ValueError, KeyError):
        return "Falta preparar tu CV y tu nota", "Continuar postulación"
    return "Tu postulación está lista; ¿ya la enviaste?", "Confirmar envío"


def classify(row, hist, today, saved, debriefs):
    """One role in motion -> {row, clock, group, stage, why, label, href, order}, or None when it is not in motion.

    `order` sorts a group: the soonest interview, then the longest overdue, then the nearest deadline."""
    status = row.get("status") or ""
    c = workflow.clock(row, hist, today)
    base = {"row": row, "clock": c, "stage": stage_of(status)}
    if status == "Hold":
        back = workflow.hold_return(row, hist)
        return {**base, "group": "pausa", "why": "Vuelve el " + _day(back.isoformat(), today) if back else "Vuelve en 7 días",
                "label": "", "href": "", "order": back.isoformat() if back else ""}
    if status not in workflow.STAGES:
        return None
    label, href = next_step(row, c, hist, today, saved)
    since = f"desde el {_day(c['since'], today)}" if c["since"] else ""
    late = c["state"] == "stuck"
    over = (_days(today, c["due"]) or 0) if late and c["due"] else 0
    if status in PREPARING:
        why, label = _preparing(row)
        return {**base, "group": "toca", "why": why, "why_html": _e(why), "label": label, "href": href,
                "order": "3" + c["since"]}
    if status in workflow.INTERVIEWS:
        when, ahead = interview_when(c["booking"], today) if c["booking"] else ("", False)
        done = any(x["key"] == row["key"] and x["stage"] == status and x["saved_on"] >= c["since"] for x in debriefs)
        if done and not ahead:
            why = f"Esperas la siguiente ronda {since}".strip()
            return {**base, "group": "espera", "why": why, "why_html": _e(why),
                    "label": "", "href": href, "order": c["due"]}
        why = (when if ahead else f"{when}; cuéntanos cómo te fue" if when else "Aún sin fecha de entrevista")
        why_html = _e(why)
        if late and over:
            rest = "aún sin fecha" if not when else why
            why = f"{_late_words(over)} · {rest}"
            why_html = f"{_late_chip(c['due'], over)} · {_e(rest)}"
        return {**base, "group": "toca", "why": why, "why_html": why_html, "label": label, "href": href,
                "order": "1" + (interview_sort(c["booking"]) or "~")}
    if late and over:
        why = f"{_late_words(over)} · sin respuesta"
        return {**base, "group": "toca", "why": why,
                "why_html": f"{_late_chip(c['due'], over)} · sin respuesta",
                "label": label, "href": href, "order": "2" + c["due"]}
    due_words = _deadline_words(c["due"], today)
    due_html = f'<span title="{_e(ui_text.date(c["due"]))}">{_e(due_words)}</span>' if due_words else ""
    why = " · ".join(x for x in (since.capitalize(), due_words) if x) or "Sin fecha registrada"
    why_html = " · ".join(x for x in (_e(since.capitalize()), due_html) if x) or "Sin fecha registrada"
    return {**base, "group": "espera", "why": why, "why_html": why_html, "label": "", "href": href,
            "order": c["due"]}


def items(rows, hist, today, saved, debriefs):
    out = [i for i in (classify(r, hist, today, saved, debriefs) for r in rows) if i]
    return sorted(out, key=lambda i: (i["order"], i["row"].get("company") or ""))


class Views:
    def __init__(self, app):
        self.app = app

    def _strip(self, counts, chosen):
        """One compact line of stage counts, each a filter link; «Por decidir» stays in the frame's tabs."""
        def link(key, one, many):
            n = counts.get(key, 0)
            href = "/proceso" if chosen == key else f"/proceso?etapa={key}"
            return (f'<a href="{href}"' + (" aria-current=true" if chosen == key else "")
                    + f'>{n} {one if n == 1 else many}</a>')
        parts = [link(key, one, many) for key, one, many in STAGE_COUNTS]
        return '<nav class=strip-line aria-label=Etapas>' + "".join(parts) + "</nav>"

    def _rate(self, rows, hist, chosen):
        s = funnel_metrics.summarize(rows, hist)
        said = (f"Llegan a primera llamada: <span class=num>{_e(ui_text.rate(s['screened'], s['submitted']))}</span> · "
                if s["submitted"] else "Aún no hay postulaciones enviadas. ")
        clear = ' · <a href=/proceso>Quitar filtro</a>' if chosen else ""
        return f'<p class=hint>{said}<a href=/embudo>Ver tu semana</a>{clear}</p>'

    @staticmethod
    def _row(i, first):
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

    def _preparing_row(self, prep, today, first=True):
        """The roles still being prepared, folded into one row with one way forward."""
        if not prep:
            return ""
        n = len(prep)
        title = f"{n} {'postulación' if n == 1 else 'postulaciones'} por preparar"
        since = min((i["clock"].get("since") for i in prep if i["clock"].get("since")), default="")
        oldest = f" · la más antigua desde el {_day(since, today)}" if since else ""
        button = f'<a class="btn{" p" if first else " t"}" href=/por-enviar>Preparar en orden</a>'
        return (f'<div class=paso data-preparando><div class=paso-role><p><b>{_e(title)}</b> '
                f'<span>{_e(oldest)}</span></p></div>{button}</div>')

    def _group(self, key, title, shown, expand, chosen, first, extra=""):
        if not shown:
            return ""
        folded = [i for i in shown if key == "toca" and i["stage"] == "preparando"]
        rows_all = [i for i in shown if i not in folded]
        more = key in expand
        cap = TOCA_ROWS if key == "toca" else GROUP_ROWS
        rows = rows_all if more else rows_all[:cap]
        body = extra + "".join(self._row(i, first and n == 0 and not extra) for n, i in enumerate(rows))
        rest = len(rows_all) - cap
        if rest > 0:
            now = [x for x in expand if x != key] if more else sorted(expand | {key})
            q = {**({"etapa": chosen} if chosen else {}), **({"ver": ",".join(now)} if now else {})}
            href = "/proceso" + ("?" + urllib.parse.urlencode(q) if q else "")
            body += f'<div class=paso><a href="{_e(href)}">{"Ver menos" if more else f"Ver {rest} más"}</a></div>'
        return f'<div class=group-head><h2>{_e(title)}</h2><span class=hint>{len(shown)}</span></div><div class=rows>{body}</div>'

    def _columns(self, listed):
        cols = []
        for key, name in STAGES:
            mine = [i for i in listed if i["stage"] == key and i["group"] != "pausa"]
            body = "".join(
                f'<a class=mini href="/vacante?k={urllib.parse.quote(i["row"]["key"], safe="")}"><b>{_e(i["row"].get("title") or "(sin título)")}</b>'
                f'<span>{_e(i["row"].get("company"))}</span><span>{"<mark>Te toca</mark> " if i["group"] == "toca" else ""}{_why(i)}</span></a>'
                for i in mine) or "<p class=hint>Ninguna.</p>"
            cols.append(f'<section class=col aria-label="{_e(name)}"><h3>{_e(name)} <span class=hint>{len(mine)}</span></h3>{body}</section>')
        return '<div class=cols>' + "".join(cols) + "</div>"

    def _retro_notice(self):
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

    def proceso(self, h):
        hist, today = workflow.history(), core._today()
        rows, _ = core.in_progress()
        listed = items(rows, hist, today, outreach.records(), interviews.records())
        counts = {}
        for i in listed:
            if i["stage"] and i["group"] != "pausa":
                counts[i["stage"]] = counts.get(i["stage"], 0) + 1
        chosen = h.q.get("etapa") if h.q.get("etapa") in STAGE_NAMES else ""
        shown = [i for i in listed if not chosen or i["stage"] == chosen]
        expand = {x for x in (h.q.get("ver") or "").split(",") if x in dict(GROUPS)}
        h.counts = {"/proceso": sum(i["group"] != "pausa" for i in listed)}
        closed = [r for r in rows if r.get("status") and r["status"] not in workflow.STAGES and r["status"] != "Hold"]
        body = [head_html("Proceso", "Lo que está en marcha. Primero lo que te toca."), self._retro_notice()]
        if not listed:
            body.append(empty_html("/proceso", "Nada en marcha",
                                   "Aquí sigues cada postulación: qué te toca, qué espera respuesta y qué está en pausa.",
                                   ("/decidir", "Ir a Decidir")))
        else:
            if any(counts.values()):
                body.append(self._strip(counts, chosen))
            body.append(self._rate(rows, hist, chosen))
            if not shown:
                body.append('<div class=box>Nada en esta etapa por ahora.</div>')
            elif vistas.proceso_orden() == "etapa":
                body.append(self._columns(shown))
                body.append(self._group("pausa", "En pausa", [i for i in shown if i["group"] == "pausa"], expand, chosen, False))
            else:
                for key, title in GROUPS:
                    group = [i for i in shown if i["group"] == key]
                    extra = (self._preparing_row([i for i in group if i["stage"] == "preparando"], today)
                             if key == "toca" and not chosen else "")
                    body.append(self._group(key, title, group, expand, chosen, key == "toca", extra))
        body.append(folded_html("Cerradas", closed, lambda r: f"{closed_label(r.get('status') or '')} · "
                                f"{ui_text.date(workflow.clock(r, hist, today)['since'])}"))
        h.page("/proceso", "Proceso", "".join(body))
