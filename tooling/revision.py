"""One role's review from end to end, by code over the records Hunter already keeps: no model, no block.

`avisos` answers what a role's evaluation, package, portal and mail leave doubtful, each as {stage, text, label, href}:
the stage it belongs to, a sentence and the button to the screen that owns the step. Nothing here writes, sends or reads a
key; `decision_cards.build` draws the notices in the role's case, after its own asks and with no counter of them anywhere.

Evaluación: a posting with no reading, or a doubtful one (low confidence, a criterion lost for a quote not in the posting,
or a score under 5 points below the winning profile's cutoffs). Paquete (while the role is in Preparando): the approved CV
or note was written by a model other than today's choice (`modelo_borrador.check`, read as built, never another rule), or
against another master CV or posting (the digests each new draft keeps as `sources`). Portal: the PDF Hunter would upload (in Preparando), or the last filled
form's, is not the approved CV's, and a press of Enviar nobody answered. Correo: a receipt that moved the stage, one it could
not tie to the person's click, none after a press, and the days Gmail has not followed the role.
"""
import datetime as dt
import urllib.parse
from pathlib import Path

from tooling import cv_gen, drafting, envio_auto, mail_replies, modelo_borrador, prefill, triage, ui_text, workflow

CUTS = (60, 75)  # the default cutoffs: consider_floor and apply of a profile that sets none
NEAR = 5
WAIT_DAYS = 2  # days after a recorded press with no receipt in the mail before the case says so
READINGS = ("no_evidence", "pending", "unreachable", "too_long")  # no verified reading of a role that has a posting
PREPARING = "/?carril=panorama&etapa=1"
WHAT = {"cv": ("El CV", "lo", "Rehacerlo", "Escribirlo"), "nota": ("La nota", "la", "Rehacerla", "Escribirla")}


def _k(row):
    return urllib.parse.quote(row["key"], safe="")


def _one(stage, text, label, href):
    return {"stage": stage, "text": text, "label": label, "href": href}


def _role(row):
    return f"/vacante?k={_k(row)}"


def cuts_of(result, profiles):
    """(consider floor, apply score) of the profile that won the role: the cutoffs its own score was judged by."""
    apply_at, floor = triage._thresholds(dict(profiles).get((result or {}).get("profile")))
    return floor, apply_at


def evaluation(row, result, evaluating, cuts=CUTS):
    """Avisos of the evaluation; none without a posting, and none when the evaluation is off. `cuts` are the winning
    profile's own cutoffs (the consider floor and the apply score)."""
    if not row.get("jd_path") or not evaluating or not result:
        return []
    fit, href = result.get("fit") or {}, _role(row)
    if fit.get("status") in READINGS:
        return [_one("Evaluación", "Hay descripción, pero ninguna lectura verificada: el puntaje sale de las reglas.",
                     "Ver el puntaje", href)]
    if fit.get("status") != "ok":
        return []
    why = []
    if fit.get("confidence") == "baja":
        why.append("la lectura tuvo poca confianza")
    if fit.get("dropped"):
        why.append("un criterio no contó porque su cita no está en la descripción")
    score = result.get("final_score")
    if isinstance(score, (int, float)) and any(0 < cut - score < NEAR for cut in cuts):
        why.append("el puntaje queda a menos de 5 puntos de un corte")
    return [_one("Evaluación", "Lectura dudosa: " + "; ".join(why) + ".", "Ver el puntaje", href)] if why else []


def _current_sources(row, result, step):
    try:
        m = cv_gen.context(row, result, None)[1] if step == "cv" else drafting.context(row, result, "application")[1]
        return drafting.sources_of(m)
    except (ValueError, OSError, KeyError):
        return None


def package(row, result):
    """Avisos of the CV and note that would go; only a role still in Preparando has a package to change."""
    if (row.get("status") or "") not in workflow.PREPARING:
        return []
    lines = modelo_borrador.check(row, lambda r: result)
    out = []
    for step, line in lines.items():
        article = WHAT[step][1]
        out.append(_one("Paquete", f"{line}. Hunter {article} rehace primero con el modelo de hoy.",
                        f"{WHAT[step][2]} en Preparando", PREPARING))
    try:
        cv = modelo_borrador._approved(cv_gen.drafts(row))
        note = modelo_borrador._approved(drafting.drafts(row, "application"))
    except (ValueError, OSError):
        return out
    k = _k(row)
    # A shortened CV (it has a `parent`) is not judged: its sources are its parent's, and a draft saved before Hunter kept
    # them (no `sources`) has nothing to compare.
    for step, saved, href in (("cv", cv, f"/cv?k={k}"), ("nota", note, f"/borrador?k={k}")):
        if saved is None or step in lines or not saved.get("sources") or saved.get("parent"):
            continue
        now = _current_sources(row, result, step)
        if now is None:
            continue
        changed = [name for key, name in (("master", "del CV maestro"), ("jd", "de la vacante")) if now[key] != saved["sources"].get(key)]
        if changed:
            out.append(_one("Paquete", f"{WHAT[step][0]} se escribió con otro texto {' y '.join(changed)} que el de hoy.",
                            f"{WHAT[step][3]} de nuevo", href))
    return out


def _opened(row):
    """What Hunter knows of the press: it measures Enviar only in the systems of `envio_auto`; elsewhere it knows the form was opened."""
    try:
        measured = prefill.route(prefill.apply_url(row))[0] in envio_auto.SYSTEMS
    except (ValueError, OSError):
        measured = False
    return "Presionaste Enviar en el formulario" if measured else "Abriste el formulario desde Hunter"


def portal(row, result, asked=False):
    """Avisos of the file the form would get (the approved CV's PDF, never another) and of a press of Enviar nobody answered."""
    href, out = f"/documentos?k={_k(row)}", []
    preparing = (row.get("status") or "") in workflow.PREPARING
    if asked and preparing:
        out.append(_one("Portal", f"{_opened(row)} y Hunter no pudo confirmar el envío: contesta «¿Enviaste…?».",
                        "Abrir la vacante", _role(row)))
    try:
        cv = modelo_borrador._approved(cv_gen.drafts(row))
        if cv is None or not cv.get("approved"):
            return out
        want = Path(cv["approved"]).with_suffix(".pdf").name
        chosen = prefill.choose_pdf(row, cv.get("variant") or "")[0] if preparing else want
        last = (prefill.receipts(row) or [None])[-1]
    except (ValueError, OSError, KeyError):
        return out
    if preparing and (chosen is None or Path(chosen).name != want):
        what = f"subiría {Path(chosen).name}" if chosen is not None else "no tiene un PDF que subir"
        out.append(_one("Portal", f"Hunter {what}, no el PDF de tu CV aprobado ({want}).", "Revisar los documentos", href))
    file = (last or {}).get("file") or {}
    if file and not str(file.get("source") or "").endswith(want):
        out.append(_one("Portal", f"El último formulario que Hunter llenó llevó «{file.get('source') or 'otro archivo'}», "
                                  f"no el CV aprobado ({want}).", "Revisar los documentos", href))
    return out


def mail(row, events, gmail, click=None, today=None):
    """Avisos of the mail. `click` is the day of the person's recorded press of Enviar, when the registry has one."""
    out, href = [], _role(row)
    status = row.get("status") or ""
    mine = [e for e in events if e.get("key") == row["key"] and not e.get("handled")]
    for e in mine:
        if e.get("acuse") == "ligado" and status in workflow.SENT:
            out.append(_one("Correo", f"Un acuse de recibo del {ui_text.date(e.get('at'))} movió la vacante a Postulada; "
                                      "si no la enviaste tú, cambia su etapa en esta pantalla.", "Abrir la vacante", href))
    doubtful = [e for e in mine if e.get("acuse") == "dudoso"]
    if doubtful and status in workflow.PREPARING:
        out.append(_one("Correo", f"Llegó un acuse de recibo el {ui_text.date(max(str(e.get('at') or '') for e in doubtful))}, "
                                  "pero Hunter no pudo ligarlo a tu clic: dime si la enviaste.", "Abrir la vacante", href))
    day, now = click, workflow.date(today) or dt.date.today()
    reading = bool((gmail or {}).get("connected")) and not (gmail or {}).get("needs_reconnect") and mail_replies.reads_company_mail(gmail or {})
    if (day and reading and status in workflow.STAGES and (status in workflow.PREPARING or status in workflow.SENT)
            and (now - day).days >= WAIT_DAYS and not any(e.get("ack") for e in events if e.get("key") == row["key"])):
        out.append(_one("Correo", f"Presionaste Enviar el {ui_text.date(day)} y el correo no trae ningún acuse de recibo.",
                        "Abrir la vacante", href))
    if (gmail or {}).get("needs_reconnect") and status in workflow.STAGES and status not in workflow.PREPARING:
        since = workflow.date((gmail or {}).get("last_sync"))
        out.append(_one("Correo", "Gmail está por reconectar: no hay seguimiento del correo de esta vacante"
                        + (f" desde el {ui_text.date(since)}." if since else "."), "Reconectar Gmail", "/fuentes"))
    return out


def avisos(row, result, *, evaluating, events=(), gmail=None, cuts=CUTS, asked=False, click=None, today=None):
    """Every notice of a role, in the order of its stages."""
    return (evaluation(row, result, evaluating, cuts) + package(row, result) + portal(row, result, asked)
            + mail(row, events, gmail, click, today))
