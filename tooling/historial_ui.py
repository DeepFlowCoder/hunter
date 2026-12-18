"""Historial: what happened. `Views` is built and routed in app.make_handler.

A summary of the last seven days sits on top. Below, by role (Ajustes' default): one line per role with its dated
path and where it stands now, the discards as one row with a count per reason and the paused roles as one row with
their return dates, filtered by `?filtro=`. By week: one block per week with its numbers and short sentences. Both
read only records that exist (status_history, app_decisions, interview_debriefs); the Sunday letter is the
second view, «Tu semana» (/embudo).
"""
import datetime
import urllib.parse

try:
    import app_core as core
    import paging
    import ui_text
    import vistas
    import workflow
    from app_core import db_rows
    from flow_html import closed_label
    from ui_base import _e, empty_html, head_html, tabs_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import app_core as core, paging, ui_text, vistas, workflow
    from tooling.app_core import db_rows
    from tooling.flow_html import closed_label
    from tooling.ui_base import _e, empty_html, head_html, tabs_html

DISCARD_DAYS = 30
WEEKS_AT_A_TIME = 8
FILTERS = (("todo", "Todo"), ("post", "Postulaciones"), ("desc", "Descartes"), ("desp", "Para después"))
SENT = ("Applied", "Submitted")
# The label each stage move leaves in a role's path; the stages between «Decidiste postular» and «Postulada» are
# one step for the person, so they leave none.
PATH = {"To Apply": "Decidiste postular", "Applied": "Postulada", "Submitted": "Postulada",
        "Phone Screen": "Primera llamada", "Technical": "Técnica", "Onsite": "Final", "Offer": "Oferta",
        "Ghosted": "Cerrada sin respuesta", "Withdrawn": "Cerrada", "Expired": "Caducada"}
NO_REASON = "Sin motivo"


def _day(value):
    return workflow.date(str(value or "")[:10])


def _short(day):
    """«14 dic»: a date without its year."""
    return ui_text.date(day.isoformat()).rsplit(" ", 1)[0]


def _names(rows):
    return {r["key"]: f"{r.get('company') or 'una empresa'} · {r.get('title') or ''}".strip(" ·") for r in rows}


def _list(names, cap=4):
    names = list(dict.fromkeys(names))
    if len(names) > cap:
        names = names[:cap] + [f"{len(names) - cap} más"]
    return ", ".join(names[:-1]) + " y " + names[-1] if len(names) > 1 else (names[0] if names else "")


def moves(hist):
    """[(day, key, status, op)] of every stage move with a day, oldest first; the app's own closures stay in
    (a role that went silent is part of its path) and are told apart by `op`."""
    return [(_day(h.get("snapshot_date")), h["key"], h.get("status") or "", h.get("op") or "")
            for h in hist if _day(h.get("snapshot_date")) and h.get("status")]


def person_moves(hist):
    return [m for m in moves(hist) if m[3] not in workflow.AUTOMATIC]


def week_numbers(hist, decisions, since, until):
    """{applications, calls, discards, later} between two days, both included: the person's own moves only."""
    own = [m for m in person_moves(hist) if since <= m[0] <= until]
    pick = lambda d: since <= (_day(d["day"]) or datetime.date.min) <= until  # noqa: E731
    return {"applications": len({m[1] for m in own if m[2] in SENT}),
            "calls": len({m[1] for m in own if m[2] in workflow.INTERVIEWS}),
            "discards": sum(d["choice"] == "Skipped" and pick(d) for d in decisions),
            "later": sum(d["choice"] == "Hold" and pick(d) for d in decisions)}


def summary_html(numbers, since, until):
    cells = (("applications", "postulaciones", "postulación"), ("calls", "llamadas", "llamada"),
             ("discards", "descartes", "descarte"), ("later", "para después", "para después"))
    boxes = "".join(f"<div><b>{numbers[k]}</b><span>{one if numbers[k] == 1 else many}</span></div>" for k, many, one in cells)
    return (f'<div class="box sum"><p class=eyebrow>Últimos 7 días · del {_short(since)} al {_short(until)}</p>'
            f'<div class=sum-grid>{boxes}</div></div>')


def role_paths(rows, hist):
    """{key: {"path": [(label, day)], "last": day}} for each role that has one: decided to apply or moved on.

    A role the person only discarded or paused has no path; those are the discard and later rows."""
    by_key = {}
    for day, key, status, _ in moves(hist):
        label = PATH.get(status) or ("Rechazada" if status.startswith("Rejected") else "")
        if not label:
            continue
        steps = by_key.setdefault(key, [])
        if not steps or steps[-1][0] != label:
            steps.append((label, day))
    return {r["key"]: {"path": by_key[r["key"]], "last": by_key[r["key"]][-1][1]} for r in rows if r["key"] in by_key}


def _path_html(path):
    return "<ol class=path>" + "".join(f"<li>{_e(label)}<time>{_e(_short(day))}</time></li>" for label, day in path) + "</ol>"


def _stage_chip(row, hist, today):
    c = workflow.clock(row, hist, today)
    status = row.get("status") or ""
    if c["state"] == "closed":
        return f'<span class=chip>{_e(closed_label(status))}</span>'
    if c["state"] == "stuck":
        return '<span class="chip is-warn">Plazo vencido</span>'
    ok = " is-ok" if status in workflow.INTERVIEWS or status == "Offer" else ""
    return f'<span class="chip{ok}">{_e(c["label"])}</span>'


def _role_rows(rows, paths, hist, today, only_sent, n):
    chosen = sorted((r for r in rows if r["key"] in paths
                     and (not only_sent or any(label == "Postulada" for label, _ in paths[r["key"]]["path"]))),
                    key=lambda r: paths[r["key"]]["last"], reverse=True)
    shown, _ = paging.take(chosen, n)
    html = "".join(
        f'{paging.marker(i)}<div class=paso><div class=paso-role><a href="/vacante?k={urllib.parse.quote(r["key"], safe="")}">'
        f'<b>{_e(r.get("title") or "(sin título)")}</b> <span>· {_e(r.get("company"))}</span></a>'
        f'{_path_html(paths[r["key"]]["path"])}</div>{_stage_chip(r, hist, today)}</div>' for i, r in enumerate(shown))
    return html, len(shown), len(chosen)


def _discards_html(decisions, names, today, everything, tap):
    cut = today - datetime.timedelta(days=DISCARD_DAYS)
    mine = [d for d in decisions if d["choice"] == "Skipped" and _day(d["day"]) and (everything or _day(d["day"]) >= cut)]
    if not mine:
        return ""
    by = {}
    for d in mine:
        by.setdefault((d.get("reason") or "").strip().capitalize() or NO_REASON, []).append(names.get(d["key"], d["key"]))
    counts = " ".join(f'<span class=chip>{_e(r)} {len(v)}</span>' for r, v in sorted(by.items(), key=lambda x: -len(x[1])))
    who = "".join(f"<p><b>{_e(r)}:</b> {_e(', '.join(v))}</p>" for r, v in sorted(by.items(), key=lambda x: -len(x[1])))
    span = "" if everything else f" en {DISCARD_DAYS} días"
    return (f'<div class=paso><div class=paso-role><b>{ui_text.n(len(mine), "descartada", "descartadas")}{span}</b>'
            f'<p>{counts}</p><details class=tap{" open" if tap else ""}><summary>Ver cuáles</summary>{who}</details></div></div>')


def _later_html(rows, hist, today):
    held = [r for r in rows if r.get("status") == "Hold"]
    if not held:
        return ""
    held.sort(key=lambda r: str(workflow.hold_return(r, hist) or ""))
    who = "; ".join(f"{r.get('company')} ({r.get('title')})" + (f" vuelve el {_short(b)}" if (b := workflow.hold_return(r, hist)) else "")
                    for r in held)
    return (f'<div class=paso><div class=paso-role><b>{ui_text.n(len(held), "para después", "para después")}</b>'
            f'<p>{_e(who)}</p></div></div>')


def _weeks(rows, hist, decisions, debriefs, today):
    """[(monday, summary, [sentences])] newest first, only the weeks in which something happened."""
    names = {r["key"]: r.get("company") or "una empresa" for r in rows}
    monday = lambda d: d - datetime.timedelta(days=d.weekday())  # noqa: E731
    weeks, until = {}, {(h["key"], str(h.get("snapshot_date"))[:10]): h.get("due_on") for h in hist if h.get("status") == "Hold"}

    def week(day):
        return weeks.setdefault(monday(day), {"apply": [], "call": [], "decide": [], "skip": [], "later": [], "close": [], "debrief": 0})

    first_sent, first_call = {}, {}
    for day, key, status, op in moves(hist):
        w = week(day)
        if op in workflow.AUTOMATIC and status not in workflow.CLOSED:
            continue
        if status in SENT and key not in first_sent:
            first_sent[key] = day
            w["apply"].append(key)
        elif status in workflow.INTERVIEWS and key not in first_call:
            first_call[key] = day
            w["call"].append((key, day))
        elif status in workflow.CLOSED - {"Skipped", "Hold"} and op != "app-decision":
            w["close"].append(key)
    for d in decisions:
        day = _day(d["day"])
        if not day:
            continue
        if d["choice"] == "To Apply":
            week(day)["decide"].append(d["key"])
        elif d["choice"] == "Skipped":
            week(day)["skip"].append((d.get("reason") or "").strip() or NO_REASON.lower())
        elif d["choice"] == "Hold":
            back = _day(until.get((d["key"], str(d["day"])[:10])))
            week(day)["later"].append((d["key"], back))
    for b in debriefs:
        if _day(b["saved_on"]):
            week(_day(b["saved_on"]))["debrief"] += 1
    out = []
    for monday_, w in sorted(weeks.items(), reverse=True):
        parts = [(len(set(w["apply"])), "postulación", "postulaciones"), (len(w["call"]), "llamada", "llamadas"),
                 (len(w["skip"]), "descarte", "descartes"), (len(w["later"]), "para después", "para después"),
                 (len(set(w["close"])), "cerrada", "cerradas")]
        summary = " · ".join(f"{n} {one if n == 1 else many}" for n, one, many in parts if n)
        lines = []
        if w["call"]:
            lines.append("Te llamaron de " + _list(f"{names.get(k)} ({_short(d)})" for k, d in w["call"]) + ".")
        if w["apply"]:
            lines.append("Postulaste a " + _list(names.get(k, "una empresa") for k in w["apply"]) + ".")
        if w["decide"]:
            lines.append("Decidiste postular a " + _list(names.get(k, "una empresa") for k in w["decide"]) + ".")
        if w["skip"]:
            reasons = {}
            for r in w["skip"]:
                reasons[r] = reasons.get(r, 0) + 1
            lines.append(f"Descartaste {len(w['skip'])}: " + ", ".join(f"{r} {n}" for r, n in sorted(reasons.items(), key=lambda x: -x[1])) + ".")
        for key, back in w["later"]:
            lines.append(f"Dejaste {names.get(key, 'una vacante')}" + (f" para el {_short(back)}." if back else " para después."))
        if w["close"]:
            lines.append("Se cerró " + _list(names.get(k, "una vacante") for k in w["close"]) + ".")
        if w["debrief"]:
            lines.append(f"Guardaste {ui_text.n(w['debrief'], 'resumen', 'resúmenes')} de entrevista.")
        if lines:
            out.append((monday_, summary, lines))
    return out


def _week_title(monday, today):
    if monday == today - datetime.timedelta(days=today.weekday()):
        return f"Esta semana · desde el {_short(monday)}"
    return f"Semana del {_short(monday)} al {_short(monday + datetime.timedelta(days=6))}"


class Views:
    def __init__(self, app):
        self.app = app

    def historial(self, h):
        today = workflow.date(core._today())
        hist, rows = workflow.history(), db_rows("SELECT * FROM opportunities")
        decisions = db_rows("SELECT key, day, choice, reason FROM app_decisions")
        debriefs = db_rows("SELECT key, saved_on FROM interview_debriefs")
        if not decisions and not db_rows("SELECT 1 FROM status_history LIMIT 1"):
            return h.page("/historial", "Historial", empty_html(
                "/historial", "Aún no hay historial",
                "Aquí aparecerá cada decisión y cada cambio de etapa, semana por semana.",
                ("/decidir", "Ir a Decidir"), heading="h1"))
        since = today - datetime.timedelta(days=6)
        by_week = vistas.historial_agrupar() == "semana"
        top = (head_html("Historial", f"Lo que pasó, {'semana por semana' if by_week else 'una línea por vacante'}.")
               + summary_html(week_numbers(hist, decisions, since, today), since, today))
        body = self._by_week(h, rows, hist, decisions, debriefs, today) if by_week else self._by_role(h, rows, hist, decisions, today)
        h.page("/historial", "Historial", top + body)

    def _by_week(self, h, rows, hist, decisions, debriefs, today):
        weeks = _weeks(rows, hist, decisions, debriefs, today)
        n = paging.limit(h.q) // paging.STEP * WEEKS_AT_A_TIME
        out = "".join(f'<h2>{_e(_week_title(m, today))}</h2><div class=box><p><b>{_e(summary)}</b></p>'
                      + "".join(f"<p class=hint>{_e(line)}</p>" for line in lines) + "</div>" for m, summary, lines in weeks[:n])
        more = (f'<p><a class=btn href="/historial?n={paging.limit(h.q) + paging.STEP}">Ver más semanas</a></p>' if len(weeks) > n else "")
        return out + more

    def _by_role(self, h, rows, hist, decisions, today):
        chosen = h.q.get("filtro") if h.q.get("filtro") in dict(FILTERS) else "todo"
        paths, names = role_paths(rows, hist), _names(rows)
        n = paging.limit(h.q)
        tabs = tabs_html("Filtrar el historial", [("/historial" + ("" if k == "todo" else f"?filtro={k}"), label) for k, label in FILTERS],
                         "/historial" + ("" if chosen == "todo" else f"?filtro={chosen}"))
        parts, shown, total = [], 0, 0
        if chosen in ("todo", "post"):
            html, shown, total = _role_rows(rows, paths, hist, today, chosen == "post", n)
            parts.append(html)
        if chosen in ("todo", "desc"):
            parts.append(_discards_html(decisions, names, today, chosen == "desc", chosen == "desc"))
        if chosen in ("todo", "desp"):
            parts.append(_later_html(rows, hist, today))
        inner = "".join(parts) or "<p class=hint>Nada que mostrar con este filtro.</p>"
        query = {} if chosen == "todo" else {"filtro": chosen}
        return tabs + f'<div class=rows>{inner}</div>' + paging.footer("/historial", query, shown, total, n)
