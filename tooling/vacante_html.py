"""A role's page folds its verdict and what hangs from it into one panel with hairlines between the folds. The first
fold's summary carries the score, the verdict and the first caution, so the answer shows without opening it. The
sheet is `vacante_css.CSS`."""
try:
    import fit_ui
    from cards_html import why_parts
    from ui_base import REC_ES, _e, _fmt
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import fit_ui
    from tooling.cards_html import why_parts
    from tooling.ui_base import REC_ES, _e, _fmt

def summary(res, label):
    """«68 · Considerar · Por qué la elegiste · Ojo: geografía · por reglas»: one line, never the criteria."""
    rec = res["recommendation"]
    state = {"APPLY": "chip is-ok", "CONSIDER": "chip is-warn"}.get(rec, "chip")
    _, caution = why_parts(res)
    ojo = f"<span>·</span><span class=ojo>Ojo: {_e(caution)}</span>" if caution else ""
    source = "por reglas" if fit_ui.source_short(res) == "por reglas" else "por el modelo"
    return (f'<span class=vsum><b>{_e(_fmt(round(res["final_score"])))}</b><span class="{state}">{_e(REC_ES.get(rec, rec))}</span>'
            f'<span>·</span><span class=vsum-why>{_e(label)}</span>{ojo}<span>·</span><span class=vsum-src>{source}</span></span>')


def fold(title, body, opened=False, sub=False):
    return f'<details{" class=vsub" if sub else ""}{" open" if opened else ""}><summary>{title}</summary>{body}</details>'


def panel(*folds):
    return f'<div class=vpanel>{"".join(f for f in folds if f)}</div>'
