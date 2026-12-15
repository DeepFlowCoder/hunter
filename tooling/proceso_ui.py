"""Proceso, «En marcha»: what is in motion, first what is yours to do. `Views` is built and routed in app.make_handler.

A strip counts the roles by stage (each one filters with `?etapa=`; «Por decidir» goes to Decidir), one line says how
many applications reached an interview, and below it the roles in motion come grouped by urgency («Te toca»,
«Esperando respuesta», «En pausa») or, when Ajustes says so, in one column per stage. Each role keeps the next step
and the clock `flow_html.next_step` and `workflow.clock` give the role's own page; nothing here decides a stage.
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
    from ui_base import _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import (app_core as core, applications, documents, funnel_metrics, interviews, outreach, retro_watch,
                         ui_text, vistas, workflow)
    from tooling.app_core import db_rows
    from tooling.flow_html import PREPARING, _day, closed_label, folded_html, interview_sort, interview_when, next_step
    from tooling.ui_base import _e

GROUP_ROWS = 3
GROUPS = (("toca", "Te toca"), ("espera", "Esperando respuesta"), ("pausa", "En pausa"))
STAGES = (("preparando", "Preparando"), ("postulada", "Postuladas"), ("entrevista", "Entrevistas"), ("oferta", "Ofertas"))
STAGE_NAMES = dict(STAGES)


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
    plazo = f"plazo {_day(c['due'], today)}" if c["due"] else ""
    late = c["state"] == "stuck"
    if status in PREPARING:
        why, label = _preparing(row)
        return {**base, "group": "toca", "why": why, "label": label, "href": href, "order": "3" + c["since"]}
    if status in workflow.INTERVIEWS:
        when, ahead = interview_when(c["booking"], today) if c["booking"] else ("", False)
        done = any(x["key"] == row["key"] and x["stage"] == status and x["saved_on"] >= c["since"] for x in debriefs)
        if done and not ahead:
            return {**base, "group": "espera", "why": f"Esperas la siguiente ronda {since}".strip(),
                    "label": "", "href": href, "order": c["due"]}
        why = (f"Entrevista {when}" if ahead else f"Entrevista {when}; cuéntanos cómo te fue" if when else
               "Aún sin fecha de entrevista")
        return {**base, "group": "toca", "why": why, "label": label, "href": href,
                "order": "1" + (interview_sort(c["booking"]) or "~")}
    if late:
        return {**base, "group": "toca", "why": f"Venció el {_day(c['due'], today)} sin respuesta",
                "label": label, "href": href, "order": "2" + c["due"]}
    return {**base, "group": "espera", "why": (" · ".join(x for x in (since.capitalize(), plazo) if x)) or "Sin fecha registrada",
            "label": "", "href": href, "order": c["due"]}


def items(rows, hist, today, saved, debriefs):
    out = [i for i in (classify(r, hist, today, saved, debriefs) for r in rows) if i]
    return sorted(out, key=lambda i: (i["order"], i["row"].get("company") or ""))


class Views:
    def __init__(self, app):
        self.app = app

    def _strip(self, counts, decide, chosen):
        def box(cls, href, number, name, current=False):
            return (f'<a class="paso-etapa{cls}"{" aria-current=true" if current else ""} href="{href}">'
                    f'<b>{number}</b><span>{_e(name)}</span></a>')
        out = [box("", "/decidir", decide, "Por decidir")]
        for key, name in STAGES:
            href = "/proceso" if chosen == key else f"/proceso?etapa={key}"
            out.append(box("", href, counts.get(key, 0), name, chosen == key))
        return '<nav class=strip aria-label="Etapas">' + "".join(out) + "</nav>"

    def _rate(self, rows, hist, chosen):
        s = funnel_metrics.summarize(rows, hist)
        said = (f"Llegan a entrevista: <span class=num>{s['screened']} de {s['submitted']} · "
                f"{100 * s['screened'] / s['submitted']:.0f}&nbsp;%</span> · " if s["submitted"] else
                "Aún no hay postulaciones enviadas. ")
        clear = ' · <a href=/proceso>Quitar filtro</a>' if chosen else ""
        return f'<p class=hint>{said}<a href=/embudo>Ver tu semana</a>{clear}</p>'

    @staticmethod
    def _row(i, first):
        r, k = i["row"], urllib.parse.quote(i["row"]["key"], safe="")
        stage = STAGE_NAMES.get(i["stage"], "")
        late = i["group"] == "toca" and i["stage"] != "preparando" and i["clock"]["state"] == "stuck"
        chip = f'<b class="stage{" ojo" if late else ""}">{_e(stage)}</b> · ' if stage else ""
        button = (f'<a class="btn{" p" if first else " t"}" href="{_e(i["href"])}">{_e(i["label"])}</a>' if i["label"] else "")
        return (f'<div class=paso><div class=paso-role><a href="/vacante?k={k}"><b>{_e(r.get("title") or "(sin título)")}</b> '
                f'<span>· {_e(r.get("company"))}</span></a><p>{chip}{_e(i["why"])}</p></div>{button}</div>')

    def _group(self, key, title, shown, expand, chosen, first):
        if not shown:
            return ""
        more = key in expand
        rows = shown if more else shown[:GROUP_ROWS]
        body = "".join(self._row(i, first and n == 0) for n, i in enumerate(rows))
        rest = len(shown) - GROUP_ROWS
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
                f'<span>{_e(i["row"].get("company"))}</span><span>{"<mark>Te toca</mark> " if i["group"] == "toca" else ""}{_e(i["why"])}</span></a>'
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
                out.append(f'<p><b>{_e(rec["company"])}</b> · {_e(ui_text.date(rec.get("date")))} · {rec["words"]} palabras<br>'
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
        decide = h._view_counts("/proceso").get("/decidir", 0)
        closed = [r for r in rows if r.get("status") and r["status"] not in workflow.STAGES and r["status"] != "Hold"]
        body = ['<div class=head><h1>Proceso</h1><div class=btnrow>'
                '<a class=btn href=/por-enviar>Por enviar</a></div></div>'
                '<p class=sub>Lo que está en marcha. Primero lo que te toca.</p>',
                self._retro_notice(), self._strip(counts, decide, chosen), self._rate(rows, hist, chosen)]
        if not shown:
            body.append('<div class=box>' + ("Nada en esta etapa por ahora." if listed else
                                             'Nada en marcha ahora. Cuando elijas Postular en <a href=/decidir>Decidir</a>, '
                                             'aquí podrás seguir su avance.') + '</div>')
        elif vistas.proceso_orden() == "etapa":
            body.append(self._columns(shown))
            body.append(self._group("pausa", "En pausa", [i for i in shown if i["group"] == "pausa"], expand, chosen, False))
        else:
            for key, title in GROUPS:
                body.append(self._group(key, title, [i for i in shown if i["group"] == key], expand, chosen, key == "toca"))
        body.append(folded_html("Cerradas", closed, lambda r: f"{closed_label(r.get('status') or '')} · "
                                f"{ui_text.date(workflow.clock(r, hist, today)['since'])}"))
        h.page("/proceso", "Proceso", "".join(body))
