"""«Hoy, Hunter» and «En curso» panels (no longer on the home): only counts Hunter already computes elsewhere."""
try:
    import workflow
    from ui_base import _e, is_new
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import workflow
    from tooling.ui_base import _e, is_new


def counts(rows, hist, candidates, today):
    """new = what Decidir's «Nuevas» counts; closed = the app's own 30-day closes since yesterday;
    stuck/waiting = the stage clocks of En curso (workflow.clock), live stages only."""
    day = workflow.date(today)
    clocks = [workflow.clock(r, hist, today) for r in rows if (r.get("status") or "") in workflow.STAGES]
    closed = {h["key"] for h in hist if h.get("op") == "app-auto-close-30d"
              and workflow.date(h.get("snapshot_date")) and 0 <= (day - workflow.date(h["snapshot_date"])).days <= 1}
    return {"new": sum(is_new(r, today) for r in candidates), "closed": len(closed),
            "stuck": sum(c["state"] == "stuck" for c in clocks), "waiting": sum(c["state"] == "waiting" for c in clocks)}


def _row(href, label, value, tone="apply"):
    return (f'<a class=prow href={href}><span class="dot {tone}" aria-hidden=true></span>'
            f'<span class=plabel>{_e(label)}</span><b class=pval>{_e(value)}</b></a>')


def panels_html(n, interview_when=None):
    """interview_when: «mañana, 10:00» of the interview that leads the home (flow_html.leading_interview), or None."""
    today = [_row("/decidir", "Encontró vacantes nuevas", n["new"])]
    if n["closed"]:
        today.append(_row("/en-curso", "Cerró sin respuesta", n["closed"], "idle"))
    course = [_row("/en-curso", "Toca un empujón", n["stuck"], "consider" if n["stuck"] else "apply"),
              _row("/en-curso", "Esperan respuesta", n["waiting"])]
    if interview_when:
        course.append(_row("/en-curso", "Entrevista", interview_when))
    return ('<aside class=panels aria-label="Hoy y en curso">'
            f'<section aria-labelledby=p-hoy><h2 id=p-hoy class=eyebrow>Hoy, Hunter</h2>{"".join(today)}</section>'
            f'<section aria-labelledby=p-curso><h2 id=p-curso class=eyebrow>En curso</h2>{"".join(course)}</section></aside>')
