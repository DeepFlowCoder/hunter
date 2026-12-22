"""Tu semana, Resumen and Biblioteca. `Views` is built and routed in app.make_handler."""
import datetime as dt
import os
import re
import urllib.parse

import yaml
from pathlib import Path
try:
    import funnel_metrics
    import pipeline_db
    import workflow
    import outreach
    import interviews
    import bank
    import documents
    import linkedin_connections
    import prep
    import referrals
    import referrals_ui
    import ui_text
    import app_core as core
    from app_core import db_rows
    from flow_html import first_calls_html, leading_interview, sunday_html
    from ui_base import _e, _hidden, datum_html, empty_html, head_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import funnel_metrics, pipeline_db, workflow, outreach, interviews, ui_text
    from tooling import bank, documents, linkedin_connections, prep, referrals, referrals_ui
    from tooling import app_core as core
    from tooling.app_core import db_rows
    from tooling.flow_html import first_calls_html, leading_interview, sunday_html
    from tooling.ui_base import _e, _hidden, datum_html, empty_html, head_html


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
        if (not s["submitted"] and not sum(weekly["discard_reasons"].values()) and not weekly["referral_reasons"]
                and not weekly["against_reasons"]):
            return h.page("/embudo", "Tu semana", empty_html(
                "/historial", "Tu semana",
                "Tu primera carta llega el domingo después de tu primera postulación.", heading="h1"))
        letter = (f'<form method=get action=/embudo class="box row"><label for=domingo>Domingo del resumen</label>'
                  f'<input id=domingo type=date name=domingo value="{selected}" max="{funnel_metrics.sunday(core._today()).isoformat()}">'
                  '<button>Ver semana</button></form>' + sunday_html(weekly))
        labels = (("applied", "Aplicadas"), ("interview", "Entrevistas"),
                  ("offer", "Ofertas"), ("closed", "Cerradas"))
        boxes = "".join(f'<div class="box stat">{datum_html(label, s["stages"][k], "Vacantes en esta etapa", stamp="actual")}</div>'
                        for k, label in labels)
        metric = first_calls_html(s)
        h.page("/embudo", "Tu semana",
               head_html("Tu semana", f"De {ui_text.n(s['discovered'], 'vacante descubierta', 'vacantes descubiertas')}, "
                                f"lo que ya aplicaste y dónde está ahora: aplicada → entrevista → oferta → cerrada.")
               + f"{letter}<details><summary>Todo el embudo · estado actual</summary><div class=grid4>{boxes}</div>{metric}</details>")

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
        body = [head_html("Resumen de 5 toques", f"{r['company']} · {r['title']} ({c['label']})")
                + '<p>Elige una respuesta por paso. El quinto toque guarda el resumen; podrás revisar las cinco antes.</p>'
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

    def library_facts(self):
        """What each shelf of the Biblioteca holds, as {shelf: facts}. A shelf whose module cannot say
        (a missing or unreadable private folder) is left out, never filled with a guess."""
        facts = {}
        try:
            stories = [r for r in bank.library() if r["kind"] == "story"]
            told = max(stories, key=lambda r: len(r.get("uses") or []), default=None)
            facts["historias"] = {
                "n": len(stories),
                "sin_cifra": sum(not re.search(r"\d", r.get("body", "")) for r in stories),
                "mas_contada": told if told and told.get("uses") else None}
        except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
            pass
        try:
            names = documents.files()
            master = Path(documents.CV_ROOT) / "maestro.md"
            stale = documents.stale_pdfs()
            facts["documentos"] = {
                "variantes": sum(n.startswith("variantes/") and n.endswith(".md") and documents.ARCHIVE not in n.split("/")
                                 for n in names),
                "maestro": dt.date.fromtimestamp(master.stat().st_mtime).isoformat() if "maestro.md" in names else None,
                "maestro_al_dia": "maestro.pdf" not in stale,
                "por_reimprimir": len(stale)}
        except (OSError, ValueError):
            pass
        try:
            rows = [r for r in db_rows("SELECT key, company, title, status, score, rec FROM opportunities")
                    if referrals_ui._counts(r)]
            rows.sort(key=lambda r: (-(r.get("score") or 0), (r.get("company") or "").casefold()))
            entries = referrals.company_map(
                rows, linkedin_connections.load(targets_path=self.app.targets_path), outreach.records(),
                referrals.load_manual(), core._today())
            facts["contactos"] = {
                "n": len({c["fp"] for e in entries for c in e["contacts"]}),
                "con_alguien": sum(bool(e["contacts"]) for e in entries), "empresas": len(entries),
                "por_confirmar": sum(a["state"] == "sent" for e in entries for r in e["roles"] for a in r["asks"]),
                "sin_exportacion": referrals.csv_age_days(today=core._today()) is None}
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return facts

    def library_counts(self):
        """The numbers the sidebar draws beside Historias, Documentos and Contactos."""
        f = self.library_facts()
        return {href: n for href, n in (("/banco", f.get("historias", {}).get("n")),
                                        ("/documentos", f.get("documentos", {}).get("variantes")),
                                        ("/contactos", f.get("contactos", {}).get("n"))) if n}

    def upcoming_interview(self):
        """(row, day label, story titles) of the next interview, only while it is still ahead."""
        rows = core.in_progress()
        lead = leading_interview(rows, workflow.history(), core._today())
        if not lead or not lead[3]:
            return None
        row, clock = lead[0], lead[1]
        start = prep.starts(clock["booking"]).astimezone()
        day = f"{prep.WEEKDAYS[start.weekday()]} {start.day} {prep.MONTHS[start.month - 1]}"
        try:
            full = core.find_row(row["key"], self.app.targets_path) or row
            chosen = self.prep_views.assemble(full, prep.round_for(full))["stories"]
        except (OSError, ValueError, KeyError):
            chosen = []
        return row, day, [s["title"] for s in chosen[:2]]

    def biblioteca(self, h):
        facts = self.library_facts()
        h.counts = {href: n for href, n in (("/banco", facts.get("historias", {}).get("n")),
                                            ("/documentos", facts.get("documentos", {}).get("variantes")),
                                            ("/contactos", facts.get("contactos", {}).get("n"))) if n}
        shelves = [x for x in (self._historias(facts.get("historias")), self._documentos(facts.get("documentos")),
                               self._contactos(facts.get("contactos"))) if x]
        h.page("/biblioteca", "Biblioteca", head_html("Biblioteca", "Lo que llevas a cada postulación.")
               + f"{self._interview_block()}<div class=shelves>{''.join(shelves)}</div>")

    def _interview_block(self):
        try:
            up = self.upcoming_interview()
        except (OSError, ValueError, KeyError):
            up = None
        if not up:
            return ""
        row, day, titles = up
        company = _e(row.get("company") or "la empresa")
        stories = (f"<p>Lleva {' y '.join(f'«{_e(t)}»' for t in titles)}.</p>" if titles else "")
        return (f'<section class="box hero"><h2>Para tu entrevista del {_e(day)} · {company}</h2>{stories}'
                f'<a class="btn p" href="/preparar?k={urllib.parse.quote(row["key"], safe="")}">Preparar entrevista</a></section>')

    @staticmethod
    def _shelf(title, big, lines, chips, href, action):
        chips = "".join(f'<span class="chip is-{tone}">{_e(text)}</span>' for tone, text in chips)
        count = f'<p class=big>{big}</p>' if big else ""
        return (f'<section class="box shelf"><h2>{title}</h2>{count}'
                + "".join(f"<p class=hint>{ln}</p>" for ln in lines)
                + (f"<div class=chips>{chips}</div>" if chips else "") + f'<a class="btn t" href={href}>{action}</a></section>')

    def _historias(self, f):
        if f is None:
            return ""
        if not f["n"]:
            return self._shelf("Historias", 0, ["Aquí guardas las historias, preguntas y casos de tu trabajo."], [],
                               "/banco", "Agrega tu primera historia")
        top = f["mas_contada"]
        lines = [f"La más contada: «{_e(top['title'])}», {ui_text.n(len(top['uses']), 'vez', 'veces')}."] if top else []
        chips = [("warn", f"{f['sin_cifra']} sin cifra")] if f["sin_cifra"] else [("ok", "Todas con cifra")]
        return self._shelf("Historias", f["n"], lines, chips, "/banco", "Abrir historias")

    def _documentos(self, f):
        if f is None:
            return ""
        if not f["variantes"]:
            return self._shelf("Documentos", 0, ["Aquí están tu CV maestro y sus variantes, con su PDF al día."], [],
                               "/documentos", "Abrir documentos")
        chips = []
        if f["maestro"]:
            chips.append(("ok", f"CV maestro al día · {ui_text.date(f['maestro'])}") if f["maestro_al_dia"]
                         else ("warn", f"CV maestro cambió · {ui_text.date(f['maestro'])}"))
        if f["por_reimprimir"]:
            chips.append(("warn", f"{ui_text.n(f['por_reimprimir'], 'PDF', 'PDF')} por reimprimir"))
        return self._shelf("Documentos", f["variantes"], ["variantes de tu CV"], chips, "/documentos", "Abrir documentos")

    def _contactos(self, f):
        if f is None:
            return ""
        if not f["n"]:
            action = "Elige tu Connections.csv" if f["sin_exportacion"] else "Abrir contactos"
            return self._shelf("Contactos", 0, ["Aquí ves a quién conoces en cada empresa."], [], "/contactos", action)
        lines = [f"Conocen a alguien en {f['con_alguien']} de tus {f['empresas']} empresas."]
        chips = ([("warn", f"{ui_text.n(f['por_confirmar'], 'referencia', 'referencias')} por confirmar")] if f["por_confirmar"] else [])
        if f["sin_exportacion"]:
            chips.append(("warn", "Sin Connections.csv"))
        return self._shelf("Contactos", f["n"], lines, chips, "/contactos", "Abrir contactos")
