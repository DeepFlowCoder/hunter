"""Historial: what happened. `Views` is built and routed in app.make_handler.

This week, Monday to today, sits on top with the numbers the home's sentence gives (`workflow.news`). Below, by
role (Ajustes' default): one line per role with its dated path and where it stands now, then its pager, the discards
as one row per reason with a link to each role and the paused roles as one row with their return dates, filtered by
`?filtro=`. By week, the event book: a header per week and one line per event, newest first, the day in the margin
and a link to its role. `?vista=` picks one of the two for a page; without it Ajustes' choice stands. A role still
being prepared never shows an overdue chip, the same rule En curso follows (`proceso_ui`, from `workflow.clock`).
Both read only records that exist (status_history, app_decisions, interview_debriefs); the Sunday letter is the
second view, «Tu semana» (/embudo).
"""
import datetime
import urllib.parse

try:
    import app_core as core
    import paging
    import proceso_ui
    import ui_text
    import vistas
    import workflow
    from app_core import db_rows
    from flow_html import closed_label
    from ui_base import _e, empty_html, head_html, segmented_html, tabs_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import app_core as core, paging, proceso_ui, ui_text, vistas, workflow
    from tooling.app_core import db_rows
    from tooling.flow_html import closed_label
    from tooling.ui_base import _e, empty_html, head_html, segmented_html, tabs_html

DISCARD_DAYS = 30
WEEKS_AT_A_TIME = 8
VIEWS = (("vacante", "Por vacante"), ("semana", "Por semana"))
FILTERS = (("todo", "Todo"), ("post", "Postulaciones"), ("desc", "Descartes"), ("desp", "Para después"))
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


def week_numbers(hist, decisions, since, until):
    """{applications, calls, discards, later} between two days, both included: the person's own moves only."""
    news = workflow.news(hist, since, until)
    pick = lambda d: since <= (_day(d["day"]) or datetime.date.min) <= until  # noqa: E731
    return {"applications": len(news["sent"]), "calls": len(news["called"]),
            "discards": sum(d["choice"] == "Skipped" and pick(d) for d in decisions),
            "later": sum(d["choice"] == "Hold" and pick(d) for d in decisions)}


def summary_html(numbers, monday, today):
    cells = (("applications", "postulaciones", "postulación"), ("calls", "llamadas", "llamada"),
             ("discards", "descartes", "descarte"), ("later", "para después", "para después"))
    boxes = "".join(f"<div><b>{numbers[k]}</b><span>{one if numbers[k] == 1 else many}</span></div>" for k, many, one in cells)
    return (f'<div class="box sum"><p class=eyebrow>Esta semana · desde el {_short(monday)}</p>'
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
    """The role's stage. Lateness is En curso's rule: only a role past its clock's due day that is not still being
    prepared (`proceso_ui.classify`), written in the same words."""
    c = workflow.clock(row, hist, today)
    status = row.get("status") or ""
    if c["state"] == "closed":
        return f'<span class=chip>{_e(closed_label(status))}</span>'
    over = (proceso_ui._days(today, c["due"]) or 0) if c["state"] == "stuck" and c["due"] else 0
    if over and status not in proceso_ui.PREPARING:
        return proceso_ui._late_chip(c["due"], over)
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
    """The discards as one row per reason («Sueldo · 3»), each with a link to every role discarded for it."""
    cut = today - datetime.timedelta(days=DISCARD_DAYS)
    mine = [d for d in decisions if d["choice"] == "Skipped" and _day(d["day"]) and (everything or _day(d["day"]) >= cut)]
    if not mine:
        return ""
    by = {}
    for d in mine:
        by.setdefault((d.get("reason") or "").strip().capitalize() or NO_REASON, []).append(d["key"])
    span = "" if everything else f" en {DISCARD_DAYS} días"
    out = [f'<div class=paso><div class=paso-role><b>{ui_text.n(len(mine), "descartada", "descartadas")}{span}</b></div></div>']
    for reason, keys in sorted(by.items(), key=lambda x: (-len(x[1]), x[0])):
        links = ", ".join(f'<a href="/vacante?k={urllib.parse.quote(k, safe="")}">{_e(names.get(k, k))}</a>'
                          for k in dict.fromkeys(keys))
        out.append(f'<div class=paso><div class=paso-role><b>{_e(reason)} · {len(keys)}</b>'
                   f'<details class=tap{" open" if tap else ""}><summary>Ver cuáles</summary><p>{links}</p></details></div></div>')
    return "".join(out)


def _later_html(rows, hist, today):
    held = [r for r in rows if r.get("status") == "Hold"]
    if not held:
        return ""
    held.sort(key=lambda r: str(workflow.hold_return(r, hist) or ""))
    who = "; ".join(f"{r.get('company')} ({r.get('title')})" + (f" vuelve el {_short(b)}" if (b := workflow.hold_return(r, hist)) else "")
                    for r in held)
    return (f'<div class=paso><div class=paso-role><b>{ui_text.n(len(held), "para después", "para después")}</b>'
            f'<p>{_e(who)}</p></div></div>')


def _events(rows, hist, decisions, debriefs):
    """[(monday, summary, [event])] newest week first, only the weeks in which something happened. An event is
    (day, text, key, detail) and a week's events run from the newest day to the oldest.

    Discards of one day are one event that names their reasons; its `key` is the list of roles, each linked."""
    names = {r["key"]: r.get("company") or "una empresa" for r in rows}
    titles = {r["key"]: r.get("title") or "" for r in rows}
    labels = _names(rows)
    until = {(h["key"], str(h.get("snapshot_date"))[:10]): h.get("due_on") for h in hist if h.get("status") == "Hold"}
    weeks = {}

    def add(day, kind, key, text):
        weeks.setdefault(workflow.week_start(day), []).append({"day": day, "kind": kind, "key": key, "text": text, "detail": titles.get(key, "")})

    seen = set()
    for day, key, status, op in moves(hist):
        if op in workflow.AUTOMATIC and status not in workflow.CLOSED:
            continue
        who = names.get(key, "una empresa")
        if status == "Offer" and ("offer", key) not in seen:
            seen.add(("offer", key))
            add(day, "offer", key, f"Oferta de {who}")
        elif status in workflow.CLOSED - {"Skipped", "Hold"} and op != "app-decision" and ("close", key) not in seen:
            seen.add(("close", key))
            add(day, "close", key, f"Se cerró {who}")
    # Sent and called are the home's count (`workflow.news`): the person's own moves, each role once a week.
    first = {}
    for day, key, status, op in moves(hist):
        if status in workflow.INTERVIEWS and op not in workflow.AUTOMATIC:
            first.setdefault((key, day), status)
    for week in {workflow.week_start(day) for day, *_ in moves(hist)}:
        news = workflow.news(hist, week, week + datetime.timedelta(days=6))
        for key, day in news["sent"].items():
            add(day, "apply", key, f"Postulaste a {names.get(key, 'una empresa')}")
        for key, day in news["called"].items():
            who = names.get(key, "una empresa")
            add(day, "call", key, {"Phone Screen": f"Te llamaron de {who}", "Technical": f"Pasaste a técnica con {who}",
                                   "Onsite": f"Pasaste a la final con {who}"}[first[(key, day)]])
    skips = {}
    for d in decisions:
        day = _day(d["day"])
        if not day:
            continue
        if d["choice"] == "To Apply":
            add(day, "decide", d["key"], f"Decidiste postular a {names.get(d['key'], 'una empresa')}")
        elif d["choice"] == "Skipped":
            skips.setdefault(day, []).append(d)
        elif d["choice"] == "Hold":
            back = _day(until.get((d["key"], str(d["day"])[:10])))
            add(day, "later", d["key"], f"Dejaste {names.get(d['key'], 'una vacante')}" + (f" para el {_short(back)}" if back else " para después"))
    for day, found in skips.items():
        reasons = {}
        for d in found:
            reason = (d.get("reason") or "").strip() or NO_REASON.lower()
            reasons[reason] = reasons.get(reason, 0) + 1
        weeks.setdefault(workflow.week_start(day), []).append({
            "day": day, "kind": "skip", "key": [d["key"] for d in found], "detail": "",
            "names": [(d["key"], labels.get(d["key"], d["key"])) for d in found],
            "text": f"Descartaste {len(found)} · " + ", ".join(r for r, _ in sorted(reasons.items(), key=lambda x: (-x[1], x[0])))})
    for b in debriefs:
        if _day(b["saved_on"]):
            add(_day(b["saved_on"]), "debrief", b["key"], f"Guardaste el resumen de tu entrevista con {names.get(b['key'], 'una empresa')}")
    out = []
    for monday_, events in sorted(weeks.items(), reverse=True):
        events.sort(key=lambda e: e["day"], reverse=True)
        count = lambda kind: len({str(e["key"]) for e in events if e["kind"] == kind}) if kind != "skip" else sum(  # noqa: E731
            len(e["key"]) for e in events if e["kind"] == "skip")
        parts = [(count("apply"), "postulación", "postulaciones"), (count("call"), "llamada", "llamadas"),
                 (count("skip"), "descarte", "descartes"), (count("later"), "para después", "para después"),
                 (count("close"), "cerrada", "cerradas")]
        out.append((monday_, " · ".join(f"{n} {one if n == 1 else many}" for n, one, many in parts if n), events))
    return out


def _week_title(monday, today):
    if monday == workflow.week_start(today):
        return "Esta semana"
    end = monday + datetime.timedelta(days=6)
    first = _short(monday)
    return f"Semana del {first.split()[0] if monday.month == end.month else first} al {_short(end)}"


def _event_html(e):
    day = f"<time datetime={e['day'].isoformat()}>{_e(_short(e['day']))}</time>"
    detail = f" <span>· {_e(e['detail'])}</span>" if e["detail"] else ""
    if isinstance(e["key"], list):  # one line for a day's discards, each role linked under it
        links = ", ".join(f'<a href="/vacante?k={urllib.parse.quote(k, safe="")}">{_e(names)}</a>' for k, names in e["names"])
        return f'<div class=ev>{day}<span>{_e(e["text"])}<br><span>{links}</span></span></div>'
    return f'<a class=ev href="/vacante?k={urllib.parse.quote(e["key"], safe="")}">{day}<span>{_e(e["text"])}{detail}</span></a>'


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
        monday = workflow.week_start(today)
        asked = h.q.get("vista") if h.q.get("vista") in dict(VIEWS) else ""
        mode = asked or vistas.historial_agrupar()
        switch = segmented_html("Ver el historial", [(f"/historial?vista={k}", label) for k, label in VIEWS], f"/historial?vista={mode}")
        top = (head_html("Historial", f"Lo que pasó, {'semana por semana' if mode == 'semana' else 'una línea por vacante'}.", action=switch)
               + summary_html(week_numbers(hist, decisions, monday, today), monday, today))
        body = (self._by_week(h, rows, hist, decisions, debriefs, today, asked) if mode == "semana"
                else self._by_role(h, rows, hist, decisions, today, asked))
        h.page("/historial", "Historial", top + body)

    def _by_week(self, h, rows, hist, decisions, debriefs, today, asked=""):
        """The event book: a header per week, then one line per event, newest first, each linked to its role."""
        weeks = _events(rows, hist, decisions, debriefs)
        n = paging.limit(h.q) // paging.STEP * WEEKS_AT_A_TIME
        out = "".join(f'<h2>{_e(_week_title(m, today))}</h2><p class=hint>{_e(summary)}</p>'
                      f'<div class=book>{"".join(_event_html(e) for e in events)}</div>' for m, summary, events in weeks[:n])
        more = (f'<p><a class=btn href="/historial?{urllib.parse.urlencode({**({"vista": asked} if asked else {}), "n": paging.limit(h.q) + paging.STEP})}">'
                'Ver más semanas</a></p>' if len(weeks) > n else "")
        return out + more

    def _by_role(self, h, rows, hist, decisions, today, asked=""):
        chosen = h.q.get("filtro") if h.q.get("filtro") in dict(FILTERS) else "todo"
        paths, names = role_paths(rows, hist), _names(rows)
        n = paging.limit(h.q)
        carry = {"vista": asked} if asked else {}

        def link(k):
            query = {**carry, **({} if k == "todo" else {"filtro": k})}
            return "/historial" + ("?" + urllib.parse.urlencode(query) if query else "")
        tabs = tabs_html("Filtrar el historial", [(link(k), label) for k, label in FILTERS], link(chosen))
        parts, shown, total = [], 0, 0
        if chosen in ("todo", "post"):
            html, shown, total = _role_rows(rows, paths, hist, today, chosen == "post", n)
            parts.append(html)
            # The pager sits right under the role rows, before the discards and the roles left for later.
            parts.append(paging.footer("/historial", {**carry, **({} if chosen == "todo" else {"filtro": chosen})}, shown, total, n))
        if chosen in ("todo", "desc"):
            parts.append(_discards_html(decisions, names, today, chosen == "desc", chosen == "desc"))
        if chosen in ("todo", "desp"):
            parts.append(_later_html(rows, hist, today))
        inner = "".join(parts) or "<p class=hint>Nada que mostrar con este filtro.</p>"
        return tabs + f'<div class=rows>{inner}</div>'
