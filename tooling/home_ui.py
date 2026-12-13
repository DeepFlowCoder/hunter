"""Tu semana, Resumen and Biblioteca. `Views` is built and routed in app.make_handler."""
import os
import urllib.parse
try:
    import funnel_metrics
    import pipeline_db
    import workflow
    import outreach
    import interviews
    import ui_text
    import app_core as core
    from app_core import db_rows
    from flow_html import first_calls_html, sunday_html
    from ui_base import LIBRARY, _e, _hidden, datum_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import funnel_metrics, pipeline_db, workflow, outreach, interviews, ui_text
    from tooling import app_core as core
    from tooling.app_core import db_rows
    from tooling.flow_html import first_calls_html, sunday_html
    from tooling.ui_base import LIBRARY, _e, _hidden, datum_html


class Views:
    def __init__(self, app, prep_views):
        self.app, self.prep_views = app, prep_views

    def embudo(self, h):
        rows = db_rows("SELECT * FROM opportunities")
        hist = workflow.history()
        s = funnel_metrics.summarize(rows, hist)
        selected = h.q.get("domingo") or funnel_metrics.sunday(core._today()).isoformat()
        day = workflow.date(selected)
        if not day or selected != day.isoformat() or day.weekday() != 6 or day > workflow.date(core._today()):
            return h._plain(400, "Elige un domingo que ya haya llegado.")
        decisions = db_rows("SELECT * FROM app_decisions") if os.path.isfile(pipeline_db.DB) else []
        weekly = funnel_metrics.weekly(rows, hist, outreach.records(), decisions, selected)
        letter = (f'<form method=get action=/embudo class="box row"><label for=domingo>Domingo del resumen</label>'
                  f'<input id=domingo type=date name=domingo value="{selected}" max="{funnel_metrics.sunday(core._today()).isoformat()}">'
                  '<button>Ver semana</button></form>' + sunday_html(weekly))
        labels = (("applied", "Aplicadas"), ("interview", "Entrevistas"),
                  ("offer", "Ofertas"), ("closed", "Cerradas"))
        boxes = "".join(f'<div class="box stat">{datum_html(label, s["stages"][k], "Vacantes en esta etapa", stamp="actual")}</div>'
                        for k, label in labels)
        metric = first_calls_html(s)
        h.page("/embudo", "Tu semana",
                  f"<h1>Tu semana</h1><p class=sub>De {ui_text.n(s['discovered'], 'vacante descubierta', 'vacantes descubiertas')}, "
                  f"lo que ya aplicaste y dónde está ahora: aplicada → entrevista → oferta → "
                  f"cerrada.</p>{letter}<details><summary>Todo el embudo · estado actual</summary><div class=grid4>{boxes}</div>{metric}</details>")

    def resumen(self, h):
        r = core.find_row(h.q.get("k", ""), self.app.targets_path)
        if r is None:
            return h._plain(404, "No encuentro esa vacante.")
        if r.get("status") not in interviews.STAGES:
            return h._plain(400, "El resumen corresponde a una etapa de entrevista.")
        c = workflow.clock(r, workflow.history(), core._today())
        nxt = workflow.NEXT[r["status"]]
        groups = [("mood", "1 · ¿Cómo te fue?", [(x, x) for x in interviews.MOODS]),
                  ("question", "2 · ¿Qué te preguntaron?", [(x, x) for x in interviews.QUESTIONS]),
                  ("weakness", "3 · ¿Qué quedó flojo?", [(x, x) for x in interviews.WEAKNESSES]),
                  ("next_step", "4 · ¿Siguiente paso?", [("wait", "No dijeron; esperar"), ("next", "Pasé a " + workflow.STAGES[nxt]),
                                                           ("rejected", "Me rechazaron"), ("close", "Decidí cerrar")]),
                  ("days", "5 · ¿Cuándo esperas respuesta?", [(str(n), f"En {n} días · {ui_text.date(workflow.deadline(workflow.date(core._today()), n).isoformat())}") for n in (3, 5, 7)])]
        body = [f'<h1>Resumen de 5 toques</h1><p class=sub>{_e(r["company"])} · {_e(r["title"])} · {_e(c["label"])}</p>'
                '<p>Elige una respuesta por paso. El quinto toque guarda el resumen; podrás revisar las cinco antes.</p>'
                f'<form class=box method=post action=/resumen data-debrief>{_hidden(h.sess["csrf"], k=r["key"], actual=r["status"], desde=c["since"])}']
        for name, label, options in groups:
            body.append(f'<fieldset><legend>{label}</legend><div class=choices>')
            body += [f'<label><input type=radio required name={name} value="{_e(value)}"><span>{_e(text)}</span></label>' for value, text in options]
            body.append('</div></fieldset>')
        body.append(self.prep_views.told(r))
        body.append('<button type=button data-review hidden>Revisar las cinco respuestas</button> <button>Guardar resumen</button>'
                    '<p class=hint>Sin JavaScript, responde las cinco y pulsa Guardar. Guardar no envía ningún agradecimiento.</p></form>')
        h.page("/en-curso", "Resumen", "".join(body))

    def guardar_resumen(self, h, form):
        try:
            changed = interviews.save(form.get("k", ""), form.get("actual", ""), form.get("desde", ""),
                                      form.get("mood", ""), form.get("question", ""), form.get("weakness", ""),
                                      form.get("next_step", ""), form.get("days", ""), core._today())
            told = self.prep_views.record_told(form, core._today())
            h._flash("ok", ("Resumen guardado. El siguiente reloj está puesto; el agradecimiento queda para copiar." if changed else "Ese resumen ya estaba guardado.")
                        + (f" Anoté {ui_text.n(told, 'historia', 'historias')} que contaste." if told else ""))
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect("/vacante?k=" + urllib.parse.quote(form.get("k", ""), safe=""))

    def biblioteca(self, h):
        rows = "".join(f'<a class=row-link href={href}><b>{label}</b><span class=hint>{hint}</span></a>'
                       for (href, label), hint in zip(LIBRARY, (
                           "Las que cuentas en las entrevistas, con su cifra.",
                           "Tu CV maestro, sus variantes y lo que mandaste a cada vacante.",
                           "Quién te puede referir en cada empresa.")))
        h.page("/biblioteca", "Biblioteca", f"<h1>Biblioteca</h1><p class=sub>Lo que tienes para buscar: "
                                               f"historias, CV y contactos.</p><div class=box>{rows}</div>")
