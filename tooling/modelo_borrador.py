"""Which model wrote what would go out for a role: the one check Preparando's rows and the role's own case share.

A role is ready to open only when the CV and the note that would go were written by the model chosen today in Ajustes for
each text (`second_reader.selection`). A saved draft records its model (`cv_gen.draft`, `drafting.draft`); nothing else
decides here: no price, no successor, so today's own choice never differs, and a redo (which saves a draft by the chosen
model) clears the line. A CV the person saved themselves in the role's CV folder is never flagged. Pure reads: no model
is called and no key is read.
"""
from tooling import applications, cv_gen, drafting, prefill, providers, second_reader

USES = {"cv": "cv", "nota": "borradores"}  # caso's steps -> the model use that writes them
NONE_SAVED = "sin modelo anotado"


def _today(step):
    return second_reader.selection(USES[step])["model"]


def _approved(saved):
    approved = [d for d in saved if d.get("approved")]
    return approved[-1] if approved else None


def _differs(saved, step):
    """(differs, words) for one approved draft: `words` is «con Haiku 5.5» or «sin modelo anotado»."""
    model = saved.get("model") or ""
    if model == _today(step):
        return False, ""
    return True, f"con {providers.model_name(model)}" if model else NONE_SAVED


def check(row, score):
    """{step: line} for each step of the role whose saved draft differs from today's choice; {} when none does.
    `score` gives the role's triage result, which picks the variant whose PDF would go when no CV was made."""
    out = {}
    try:
        cv = _approved(cv_gen.drafts(row))
        note = _approved(drafting.drafts(row, "application"))
    except (ValueError, OSError):
        return out
    today = {step: providers.model_name(_today(step)) for step in USES}
    if cv is not None:
        differs, words = _differs(cv, "cv")
        if differs:
            out["cv"] = f"CV {words}; hoy usas {today['cv']}"
    else:
        try:
            saved = applications.packet(row)
            variant = saved[1]["variant"] if saved else applications.variant(row, score(row))
            source = prefill.choose_pdf(row, variant)[1]
        except (ValueError, OSError, KeyError):
            source = ""
        if source.startswith("PDF de la variante"):
            out["cv"] = "Va el CV de tu variante, sin ajustar"
    if note is not None:
        differs, words = _differs(note, "nota")
        if differs:
            out["nota"] = f"Nota {words}; hoy usas {today['nota']}"
    return out
