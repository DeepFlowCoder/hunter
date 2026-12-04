"""Fit by role in the app: Claude y gastos lists and switch, the role's breakdown, and /comparar.

The comparison page reads the pipeline read-only and the fit cache. Only the
explicit «Leer con Claude» POST buys readings, for roles already decided in
Decidir, in a background thread through second_reader.Caller: the key is read
there, after that confirmation, and the daily money budget applies.
"""
import copy
import datetime
import html
import threading
import urllib.parse

try:
    import ui_text
except ImportError:
    from tooling import ui_text

try:
    import discover
    import fit_compare
    import pipeline_db
    import providers
    import role_fit
    import second_reader
    import triage
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, fit_compare, pipeline_db, providers, role_fit, second_reader, triage

PART_ES = {"role": "Rol", "strengths": "Fortalezas", "learning": "Aprendizaje"}
LIST_LABEL = {"do": "Lo que quiero hacer", "avoid": "Lo que quiero evitar", "strengths": "Lo que ya domino",
              "learn": "Lo que quiero aprender"}
LIST_SHORT = {"do": "hacer", "avoid": "evitar", "strengths": "fortalezas", "learn": "aprender"}
FILTER_ES = {"geography": "Ubicación", "salary": "Sueldo mínimo", "disqualifiers": "Descalificadores"}
STATE_ES = {"pass": "pasa", "fail": "no pasa", "unknown": "sin confirmar", "inactive": "sin configurar"}
STATUS_ES = {
    "no_lists": "Este perfil no tiene sus listas de encaje (Laboratorio): cuenta el sistema actual de reglas.",
    "pending": "Sin lectura de encaje todavía: se pide en la próxima búsqueda si hay clave y presupuesto. "
               "Mientras, cuenta el sistema actual de reglas.",
    "too_long": "La descripción es demasiado larga y no se envía cortada: cuenta el sistema actual de reglas.",
    "no_evidence": "Ninguna responsabilidad de la lectura citó la vacante tal cual: cuenta el sistema actual "
                   "de reglas.",
}
OUTCOME_ES = {"applied": "Postulaste", "skipped": "Descartaste", "hold": "En 7 días", "other": "Otra"}
REC_ES = {"APPLY": "APLICAR", "CONSIDER": "CONSIDERAR", "SKIP": "NO PASA"}
FIELDS = tuple(f"fit_{name}" for name in role_fit.LISTS)


def e(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _pct(x):
    return f"{100 * float(x):.0f}%"


def _num(x):
    return f"{float(x):g}"


# ---------- Claude y gastos: the lists, kept in each private profile under `fit:` ----------
def form_fields(prof):
    p = role_fit.prefs(prof)
    out = {f"fit_{name}": "\n".join(("* " if top else "") + text for text, top in p[name])
           for name in role_fit.LISTS}
    out.update({f"fit_w_{part}": _num(w) for part, w in p["weights"].items()})
    out["fit_ideal"] = _num(p["ideal_new"])
    return out


def _number(text, what, low, high):
    try:
        value = float((text or "").replace(",", ".").strip())
    except ValueError:
        raise ValueError(f"{what}: escribe un número") from None
    if not low <= value <= high:
        raise ValueError(f"{what}: entre {low:g} y {high:g}")
    return int(value) if value.is_integer() else value


def apply_form(prof, form):
    """The profile with the form's `fit:` lists; untouched when the form has no fit fields at all."""
    if not any(name in form for name in FIELDS):
        return prof
    lists = {name: [ln.strip() for ln in (form.get(f"fit_{name}") or "").splitlines() if ln.strip()]
             for name in role_fit.LISTS}
    if not any(lists.values()) and "fit" not in prof:
        return prof
    weights = {part: _number(form.get(f"fit_w_{part}"), f"Peso de {PART_ES[part].lower()}", 0, 100)
               for part in role_fit.PARTS}
    if not sum(weights.values()):
        raise ValueError("Los pesos del encaje no pueden ser todos cero")
    p = copy.deepcopy(prof)
    p["fit"] = {**lists, "weights": weights,
                "ideal_new": _number(form.get("fit_ideal"), "Punto ideal de novedad", 5, 95)}
    return p


def form_html(prof, f, area, num):
    """The fit section inside Claude y gastos's profile form; `area`/`num` are the page's own field helpers."""
    p = role_fit.prefs(prof)
    wide = [LIST_LABEL[name].lower() for name in ("do", "strengths")
            if len(p[name]) > 6 and not any(top for _, top in p[name])]
    nudge = (f"<p class=warn>Marcaste casi todo en {e(' y '.join(wide))} y nada con *: "
             f"{'esas listas separan' if len(wide) > 1 else 'esa lista separa'} poco entre vacantes. Marca con * "
             "tus tres principales.</p>" if wide else "")
    return ("<h3 style=\"margin:16px 0 0\">Encaje por rol (en prueba)</h3>"
            "<p class=hint>Una por línea. Se envían tal cual al modelo, que las usa para etiquetar las "
            "responsabilidades de cada vacante. Marca con * tus principales: si una lista tiene alguna marcada, "
            f"lo demás de esa lista cuenta {_pct(role_fit.TOP_REST)}.</p>{nudge}"
            f"<div class=two><div>{area('fit_do', LIST_LABEL['do'])}</div>"
            f"<div>{area('fit_avoid', LIST_LABEL['avoid'])}</div></div>"
            f"<div class=two><div>{area('fit_strengths', LIST_LABEL['strengths'])}</div>"
            f"<div>{area('fit_learn', LIST_LABEL['learn'])}</div></div>"
            f"<div class=grid3>{num('fit_w_role', 'Peso del rol')}{num('fit_w_strengths', 'Peso de fortalezas')}"
            f"{num('fit_w_learning', 'Peso del aprendizaje')}</div>"
            f"<div class=grid3>{num('fit_ideal', 'Punto ideal de novedad (%)')}</div>"
            "<p class=hint>Aprendizaje puntúa más cuanto más cerca esté lo nuevo de la vacante de tu punto ideal, y "
            "menos hacia 0% o 100% nuevo. Pesos y punto ideal se recalculan sin volver a consultar.</p>"
            "<label><input type=checkbox name=fit_todos value=1 style=\"width:auto\"> Usar estas listas, pesos y "
            "punto ideal en todos mis perfiles</label>")


# ---------- a scored role ----------
def _fit(res):
    return res.get("fit") or {}


def chip(res):
    status = _fit(res).get("status")
    return {"ok": "Encaje", "filtered": "Filtrada"}.get(status, "Sistema actual" if status else None)


def bars(res, stacked=False):
    """Bars for a fit score (three per row on cards, one per row when stacked), or None to keep the rules bars."""
    fit = _fit(res)
    if fit.get("status") != "ok":
        return None
    out = []
    for part in role_fit.PARTS:
        value = fit["parts"][part]
        out.append(f"<span>{e(PART_ES[part])}</span><div class=bar><i style=\"width:{100 * value:.0f}%\"></i></div>"
                   f"<span>{e(_pct(value))}</span>")
    style = " style=\"grid-template-columns:90px minmax(0,1fr) 40px\"" if stacked else ""
    return f"<div class=bars{style}>{''.join(out)}</div>"


def _failed(fit):
    return [c for c in fit.get("filters") or [] if c["state"] == "fail"]


def why(res):
    """The card's «Por qué encaja» for a fit verdict, or None to keep the rules one."""
    fit = _fit(res)
    if fit.get("status") == "filtered":
        return "".join(f"<p class=warn>No pasa el filtro de {e(FILTER_ES[c['name']])}: {e(c['detail'])}.</p>"
                       for c in _failed(fit))
    if fit.get("status") != "ok":
        return None
    parts = "".join(f"<li>{e(PART_ES[k])}: {e(_pct(fit['parts'][k]))}</li>" for k in role_fit.PARTS)
    return (f"<p><b>Por qué encaja</b></p><ul>{parts}</ul>"
            f"<p class=hint>{e(_pct(fit['new']))} del trabajo es nuevo para ti (tu punto ideal: "
            f"{e(_num(fit['ideal_new']))}%). Confirma las frases citadas antes de postular.</p>")


def _filters_html(fit):
    return "<ul>" + "".join(
        f"<li>{e(FILTER_ES[c['name']])}: <b>{e(STATE_ES[c['state']])}</b>"
        + (f" <span class=hint>· {e(c['detail'])}</span>" if c["detail"] else "") + "</li>"
        for c in fit.get("filters") or []) + "</ul>"


def _resp_html(r):
    tags = " · ".join(f"{LIST_SHORT[name]}: {', '.join(r[name])}" for name in role_fit.LISTS if r.get(name))
    return (f"<li><b>{'central' if r['weight'] == 'central' else 'secundaria'}</b> {e(r['why'])}<br>"
            f"<span class=hint>Cita de la vacante: «{e(r['quote'])}»"
            + (f"<br>{e(tags)}" if tags else "<br>no toca ninguna de tus listas") + "</span></li>")


def breakdown_html(res, *, key_missing=False):
    """The role page's «Por qué este puntaje» when fit by role is on, or None when it is off."""
    fit = _fit(res)
    status = fit.get("status")
    if not status:
        return None
    head = "<p style=\"margin:8px 0 0\"><b>Filtros</b></p>" + _filters_html(fit)
    if status == "filtered":
        return (head + "".join(f"<p class=warn>No pasa el filtro de {e(FILTER_ES[c['name']])}: puntaje 0, "
                               "sin consultar al modelo.</p>" for c in _failed(fit)))
    if status != "ok":
        message = STATUS_ES.get(status, STATUS_ES["pending"])
        if status == "pending" and key_missing:
            message = ("No hay una clave que la app pueda usar en el Llavero (ver Claude y gastos): cuenta el sistema "
                       "actual de reglas.")
        return head + f"<p class=warn>Calificación por encaje no disponible. {e(message)}</p>"
    reading = res.get("fit_reading") or {}
    weights = fit["weights"]
    total = sum(weights.values()) or 1
    split = " · ".join(f"{PART_ES[k].lower()} {e(_pct(weights[k] / total))}" for k in role_fit.PARTS)
    out = [f"<p><b>Encaje {round(res['final_score'])}</b> <span class=hint>({split} · "
           f"{e(ui_text.date(reading.get('created')))})</span></p>",
           bars(res, stacked=True),
           f"<p class=hint>{e(_pct(fit['new']))} del trabajo es nuevo para ti (punto ideal "
           f"{e(_num(fit['ideal_new']))}%); de lo nuevo, {e(_pct(fit['wanted']))} está en lo que quieres "
           "aprender.</p>", head,
           "<p style=\"margin:8px 0 0\"><b>Lo que harías, según la vacante</b></p>",
           "<ul>" + "".join(_resp_html(r) for r in fit["responsibilities"]) + "</ul>"]
    if res.get("deltas"):
        out.append("<p class=hint>Ajustes: " + e(", ".join(f"{d['name']} {d['points']:+g}" for d in res["deltas"]))
                   + "</p>")
    if fit.get("dropped"):
        out.append("<p class=warn>Descartadas, no cuentan:</p><ul>" + "".join(
            f"<li>«{e(r['quote'])}» · {e(r['problem'])}</li>" for r in fit["dropped"]) + "</ul>")
    if fit.get("unknown"):
        out.append(f"<p class=hint>Nombres que no están en tus listas (no cuentan): "
                   f"{e(', '.join(fit['unknown']))}</p>")
    return "".join(out)


# ---------- /comparar ----------
class Run:
    """One background reading of the decided roles at a time; status lives in memory for the page."""

    def __init__(self):
        self.thread = None
        self.status = {"running": False, "done": 0, "total": 0, "finished": "", "summary": None, "error": ""}

    def start(self, rows, profiles, caller):
        if self.thread and self.thread.is_alive():
            return False
        self.status = {"running": True, "done": 0, "total": len(rows), "finished": "", "summary": None, "error": ""}
        self.thread = threading.Thread(target=self._run, args=(rows, profiles, caller), daemon=True)
        self.thread.start()
        return True

    def _run(self, rows, profiles, caller):
        try:
            for row in rows:
                fit_compare.score_role(row, profiles, caller)
                self.status["done"] += 1
        except Exception as error:  # the page must say it failed, never hang on "leyendo"
            self.status["error"] = f"{type(error).__name__}: {error}"
        finally:
            self.status["summary"] = caller.summary()
            self.status["running"] = False
            self.status["finished"] = datetime.datetime.now().strftime("%H:%M")


def _decided():
    return [r for r in fit_compare.decided(pipeline_db.DB, discover.OPPS_DIR, pipeline_db.load_fmap())
            if r["jd"] is not None]


def _metrics_row(label, m):
    def num(value):
        return "Sin datos" if value is None else str(round(value))
    values = [("Sistema", label), ("Separación", "Sin datos" if m["auc"] is None else f"{round(100 * m['auc'])} de 100"),
              ("Postuladas", num(m["mean_applied"])), ("Descartadas", num(m["mean_skipped"])),
              ("Pasan", f"{m['applied_pass']} de {m['applied']} postuladas"),
              ("Se detienen", f"{m['skipped_stopped']} de {m['skipped']} descartadas")]
    return '<tr>' + ''.join(f'<td data-label="{e(k)}">{e(v)}</td>' for k, v in values) + '</tr>'


def _cell(verdict, label):
    text = "Sin lectura" if not verdict else f"{round(verdict['score'])} · {REC_ES.get(verdict['rec'], '')}"
    return f'<td data-label="{e(label)}">{e(text)}</td>'


class Views:
    def __init__(self, lock, hidden, run):
        self.lock, self.hidden, self.run = lock, hidden, run

    def show(self, h):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        profiles = triage.load_profiles()
        ready = [name for name, prof in profiles if role_fit.ready(role_fit.prefs(prof))]
        report = fit_compare.evaluate(_decided(), profiles)
        sel = second_reader.selection("calificacion")
        company = providers.PROVIDERS[sel["provider"]]["company"]
        missing = sum(1 for r in report["roles"] if r["status"] == "pending" or not r["fit_only"])
        each = providers.estimate("calificacion", sel["provider"], sel["model"])
        cost = ui_text.money(each * missing if each is not None else None)
        out = ["<h1>Comparar con mis decisiones</h1><p class=sub>Cómo califica cada sistema las vacantes que ya "
               "decidiste en Decidir: lo que postulaste contra lo que descartaste. No cambia nada: el sistema por "
               "defecto sigue siendo el actual hasta que enciendas el encaje en Laboratorio.</p>"]
        if not ready:
            out.append("<div class=box><p class=warn>Ningún perfil tiene todavía sus listas de encaje. Escríbelas en "
                       "<a href=/ajustes/laboratorio>Laboratorio</a> (al menos lo que quieres hacer y tus fortalezas).</p></div>")
        st = self.run.status
        if st["running"]:
            out.append(f"<div class=box><p>Leyendo con el modelo… {st['done']} de {st['total']} vacante(s). "
                       "Recarga la página para ver el avance.</p></div>")
        elif st["finished"]:
            s = st["summary"] or {}
            out.append(f"<div class=box><p>Lectura terminada a las {e(st['finished'])}: {s.get('calls', 0)} "
                       f"consulta(s), {s.get('failed', 0)} fallida(s).</p>"
                       + (f"<p class=warn>{e(st['error'])}</p>" if st["error"] else "")
                       + ("<p class=warn>No hay una clave que la app pueda usar en el Llavero (ver Claude y gastos).</p>"
                          if s.get("key") in ("missing", "error") else "") + "</div>")
        if ready and missing and not st["running"]:
            out.append(f"<form method=post action=/comparar/leer class=box>{self.hidden(h.sess['csrf'])}"
                       f"<p>{missing} vacante(s) decidida(s) sin lectura de encaje. Al pulsar, la app lee tu clave del "
                       f"Llavero y envía a <b>{e(company)}</b> la descripción de cada una y tus cuatro listas "
                       f"({e(cost)} en total, dentro de tu presupuesto diario). No se envía tu CV, "
                       "contactos, notas ni grabaciones.</p><button class=p>Leer con el modelo</button></form>")
        sep = [("Sistema actual", report["current"]), ("Encaje con filtros", report["new"]),
               ("Encaje sin filtros", report["fit_only"])]
        out.append("<div class=box><h2>Qué tan bien separa cada sistema</h2>"
                   "<p class=hint>100 de 100 significa que todo lo que postulaste quedó por encima de lo que descartaste. "
                   "50 de 100 equivale al azar. Compara también el puntaje promedio de ambos grupos y cuántas decisiones respeta cada sistema.</p>"
                   "<table class=review-table><caption>Comparación de sistemas</caption><thead><tr><th>Sistema</th><th>Separación</th><th>Postuladas</th><th>Descartadas</th>"
                   "<th>Pasan</th><th>Se detienen</th></tr></thead><tbody>"
                   + "".join(_metrics_row(label, m) for label, m in sep) + "</tbody></table>"
                   + "<p class=hint>Rango de cada parte del encaje (si casi no se mueve, esa lista no separa): "
                   + e(" · ".join(f"{PART_ES[k].lower()} " + (f"{_pct(v[0])}–{_pct(v[1])}" if v else "—")
                                  for k, v in report["spread"].items())) + "</p></div>")
        rows = []
        per_page = 12
        pages = max(1, (len(report["roles"]) + per_page - 1) // per_page)
        try:
            page = max(1, min(pages, int(h.q.get("pagina", "1"))))
        except ValueError:
            page = 1
        for r in report["roles"][(page - 1) * per_page:page * per_page]:
            k = urllib.parse.quote(r["key"], safe="")
            note = "; ".join(r["failed"]) or ("" if r["new"] else STATUS_ES.get(r["status"], r["status"]))
            rows.append(f'<tr><td data-label="Decisión">{e(OUTCOME_ES[r["outcome"]])}</td>'
                        f'<td data-label="Vacante"><a href="/vacante?k={k}">{e(r["title"] or "Sin título")}</a>'
                        f'<br><span class=hint>{e(r["company"] or "")}</span></td>'
                        f'{_cell(r["current"], "Actual")}{_cell(r["new"], "Encaje")}{_cell(r["fit_only"], "Sin filtros")}'
                        f'<td data-label="Observaciones">{e(note)}</td></tr>')
        out.append('<div class=box><h2>Vacante por vacante</h2><table class=review-table><caption>Tus decisiones y los puntajes</caption><thead><tr><th>Decisión</th><th>Vacante</th>'
                   '<th>Actual</th><th>Encaje</th><th>Sin filtros</th><th>Observaciones</th></tr></thead><tbody>' + ''.join(rows)
                   + '</tbody></table>' + f'<p>Página {page} de {pages} · {len(report["roles"])} vacantes</p>'
                   + (f'<a class=btn href="/comparar?pagina={page - 1}">Anterior</a> ' if page > 1 else '')
                   + (f'<a class=btn href="/comparar?pagina={page + 1}">Siguiente</a>' if page < pages else '') + '</div>')
        out.append("<div class=box><h3>Limitaciones</h3><ul>"
                   + "".join(f"<li>{e(x)}</li>" for x in report["limitations"]) + "</ul></div>")
        h.page("/comparar", "Comparar con mis decisiones", "".join(out))

    def read(self, h, form):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        rows = _decided()
        if not rows:
            h._flash("err", "No hay vacantes decididas con descripción que leer.")
        elif self.run.start(rows, triage.load_profiles(), second_reader.Caller(lock=self.lock)):
            h._flash("ok", f"Leyendo {len(rows)} vacante(s) decidida(s); las que ya tienen lectura no se vuelven a "
                           "pedir.")
        else:
            h._flash("err", "Ya hay una lectura en curso.")
        h._redirect("/comparar")
