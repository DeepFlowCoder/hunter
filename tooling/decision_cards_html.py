"""The Conversación's decision cards as HTML (`decision_cards.build` decides which ones exist).

A card holds no logic of its own: each button is a form or link to the route its screen already uses
(`/disposicion`, `/etapa`, `/mensaje`, `/preparar`, the import flow) plus the two card-only routes that mark a
mail or the set-up list as dealt with. Tinted or plain buttons only: the screen's one filled button is the composer's.
"""
import datetime
import urllib.parse

try:
    import datos_ui
    import datos_zip
    import grouping
    import mail_replies
    import ui_text
    import workflow
    from cards_html import SAME_CONFIRM, _score_class, short_why
    from ui_base import _e, _fmt, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import datos_ui, datos_zip, grouping, mail_replies, ui_text, workflow
    from tooling.cards_html import SAME_CONFIRM, _score_class, short_why
    from tooling.ui_base import _e, _fmt, _hidden

WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
REASON_ES = {"sueldo": "Sueldo", "ubicación": "Ubicación", "nivel": "Nivel", "sector": "Sector", "no me llama": "No me llama"}
HOME = "/"


def _k(row):
    return urllib.parse.quote(row["key"], safe="")


def _role(row):
    return f"{row.get('title') or 'una vacante'} en {row.get('company') or 'la empresa'}"


def _n(count, one, many):
    return f"{count} {one if count == 1 else many}"


def day_words(day, today):
    """«hoy», «ayer», «el martes» within the last week, else «el 3 dic 2026»."""
    at, now = workflow.date(day), workflow.date(today)
    ago = (now - at).days if at and now else None
    if ago in (0, 1):
        return ("hoy", "ayer")[ago]
    return f"el {WEEKDAYS[at.weekday()]}" if ago is not None and 1 < ago < 7 else f"el {ui_text.date(day)}"


def title_of(card, today):
    """The card's question or headline, as plain text."""
    kind, row = card["kind"], card.get("row") or {}
    if kind == "apply":
        return f"¿Postulas a {_role(row)}?"
    if kind == "sent":
        return f"¿Enviaste tu postulación a {_role(row)}?"
    if kind == "reply":
        return f"{row.get('company') or card['mail'].get('company') or 'Una empresa'} respondió {day_words(card['mail'].get('at'), today)}"
    if kind == "interview":
        return f"Siguiente paso: entrevista con {row.get('company') or 'la empresa'}, {card['when']}"
    if kind == "stuck":
        c = card["clock"]
        return f"Siguiente paso: {row.get('company') or 'la empresa'} lleva {_n(c['age'] or 0, 'día', 'días')} en {c['label']}"
    return {"bring": "Trae tus datos", "setup": "Lo que falta", "search": "Buscar vacantes nuevas"}[kind]


def _stage_form(csrf, row, to, label, tinted=False):
    """One tap to the same stage handler the role's own screen posts to; `actual` makes a stale card a refusal."""
    return (f"<form method=post action=/etapa>{_hidden(csrf, k=row['key'], etapa=to, actual=row.get('status') or '', volver=HOME)}"
            f"<button{' class=t' if tinted else ''}>{_e(label)}</button></form>")


def _apply(card, csrf, today):
    row, res = card["row"], card["row"]["result"]
    hidden = _hidden(csrf, k=row["key"], volver=HOME)
    same = card.get("same")
    note = f"<p class=warn>{_e(grouping.warning(same))}</p>" if same else ""
    reason = ("<label class=hint>Razón de una línea (obligatoria; sale en la carta del domingo)"
              "<input name=motivo maxlength=140 required></label>" if card["referral"] else "")
    under = ("<p class=hint>Está debajo de tu umbral, pero tu referencia está confirmada: puedes postular con una razón.</p>"
             if card["referral"] else "")
    day = workflow.date(today)
    later = (f"<details><summary>Después</summary><form method=post action=/disposicion>{hidden}"
             f"<label>Volver a verla el <input type=date name=vuelve required value={(day + datetime.timedelta(days=7)).isoformat()} "
             f"min={(day + datetime.timedelta(days=1)).isoformat()} max={(day + datetime.timedelta(days=workflow.HOLD_MAX_DAYS)).isoformat()}></label>"
             "<button name=d value=despues>Guardar fecha</button></form></details>")
    reasons = "".join(f"<button name=razon value=\"{_e(r)}\">{_e(REASON_ES.get(r, r))}</button>" for r in workflow.DISCARD_REASONS)
    drop = (f"<details><summary>Descartar</summary><form method=post action=/disposicion>{hidden}"
            "<input type=hidden name=d value=descartar><p class=hint>¿Por qué? Un toque la descarta.</p>"
            f"<div class=acts>{reasons}<button name=razon value=\"\">Otro motivo</button></div></form></details>")
    return (f"{short_why(res) or ''}{under}"
            "<p class=hint>Si postulas, Hunter deja listos tu CV y tu nota y te abre la página de la empresa. Tú la envías.</p>"
            f"{note}<div class=acts><form method=post action=/disposicion>{hidden}<input type=hidden name=d value=aplicar>"
            f"{SAME_CONFIRM if same else ''}{reason}"
            f"<button class=t>{'Postular con referencia' if card['referral'] else 'Postular'}</button></form>{later}{drop}</div>")


def _sent(card, csrf, today):
    row = card["row"]
    since = f"Elegiste postular el {ui_text.date(card['since'])}. " if card.get("since") else ""
    return (f"<p class=hint>{_e(since)}Hunter no envía nada: la mandas tú en la página de la empresa.</p>"
            f"<div class=acts>{_stage_form(csrf, row, 'Applied', 'Sí, la envié', tinted=True)}"
            f"<a class=btn href=\"/vacante?k={_k(row)}\">Continuar postulación</a>"
            f"{_stage_form(csrf, row, 'Withdrawn', 'Ya no voy a postular')}</div>")


def _reply(card, csrf, today):
    row, mail = card["row"], card["mail"]
    kind, status = mail["kind"], row.get("status") or ""
    title = _e(row.get("title") or "tu vacante")
    stage = workflow.STAGES.get(status, "")
    if kind == "rejection":
        text = f"Parece un rechazo para {title}." + (
            " La vacante quedó como rechazada." if status.startswith("Rejected") else
            f" Sigue en «{_e(stage)}»: Cerrar la archiva." if card["live"] else "")
    elif kind == "invite":
        text = f"Parece una invitación a entrevista para {title}." + (
            f" La vacante está en «{_e(stage)}»." if status in workflow.INTERVIEWS else "")
    else:
        text = f"Te escribieron sobre {title}."

    def mark(what, label, tinted=False):
        return (f"<form method=post action=/conversacion/correo>{_hidden(csrf, id=mail.get('id') or '', que=what, actual=status)}"
                f"<button{' class=t' if tinted else ''}>{label}</button></form>")
    gmail = (f"<a class=btn href=\"{_e(mail_replies.gmail_url(mail))}\" target=_blank rel=\"noopener noreferrer\">Abrir Gmail ↗</a>")
    if kind == "rejection":
        buttons = mark("cerrar", "Cerrar", tinted=True) + gmail
    else:
        prepare = (f"<a class=\"btn t\" href=\"/preparar?k={_k(row)}\">Preparar entrevista</a>"
                   if kind == "invite" and card["live"] else "")
        write = (f"<a class=\"btn{'' if prepare else ' t'}\" href=\"/mensaje?k={_k(row)}&amp;tipo=reply&amp;"
                 f"correo={urllib.parse.quote(str(mail.get('id') or ''), safe='')}&amp;volver=/\">Escribir respuesta</a>" if card["draft"] else "")
        buttons = prepare + write + gmail + mark("respondido", "Ya respondí")
    return (f"<p>{text}</p><p class=hint>Hunter guarda solo que llegó y cuándo; el texto está en tu Gmail.</p>"
            f"<div class=acts>{buttons}</div>")


def _interview(card, csrf, today):
    row, n = card["row"], len(card["stories"])
    stories = ("Tus historias para esta ronda están listas." if n else "Aún no hay historias elegidas para esta ronda.")
    return (f"<p>{_e(row.get('title') or '')} · {_e(card['clock']['label'])}. {stories}</p>"
            f"<div class=acts><a class=\"btn t\" href=\"/preparar?k={_k(row)}\">Preparar entrevista</a>"
            f"<a class=btn href=\"/preparar?k={_k(row)}&amp;vista=practicar\">Practicar</a></div>")


def _stuck(card, csrf, today):
    row, over = card["row"], card["over"]
    followed = (f" Diste seguimiento el {ui_text.date(card['followed'])} y sigue sin novedades." if card["followed"] else "")
    step = (f"<a class=\"btn t\" href=\"/mensaje?k={_k(row)}&amp;tipo=followup&amp;volver=/\">Dar seguimiento</a>" if card["follow"]
            else f"<a class=\"btn t\" href=\"/vacante?k={_k(row)}\">Abrir la vacante</a>")
    return (f"<p>{_e(row.get('title') or '')}. Su plazo venció hace {_n(over, 'día', 'días')}.{_e(followed)}</p>"
            f"<div class=acts>{step}{_stage_form(csrf, row, 'Withdrawn', 'Cerrar')}</div>")


def _bring(card, csrf, today):
    return ("<p>¿Ya usabas Hunter? Si exportaste tus datos, o tienes la carpeta de datos de otra Hunter, tráelos y sigue donde "
            "te quedaste. Hunter te muestra qué trae antes de cambiar nada.</p>"
            f"{datos_ui.section_import(csrf)}"
            "<p>¿Es tu primera vez con Hunter? Crea tu perfil en tres pasos.</p>"
            "<div class=acts><a class=\"btn t\" href=/bienvenida>Empezar de cero</a></div>")


def _setup(card, csrf, today):
    # The link starts its own line: it is 44 px tall like every link, and inside a sentence it pushed that line apart.
    todo = "".join(f"<li><b>{_e(t)}</b>: {_e(why)}<br><a href=\"{_e(href)}\">{_e(label)}</a></li>"
                   for t, why, href, label in datos_zip.lo_que_falta())
    return (f"<p>Importaste tus datos el {_e(ui_text.date(card['imported_on']))}. Esto no viaja en el .zip; se pone en cada Mac:</p>"
            f"<ul>{todo}</ul><div class=acts><form method=post action=/conversacion/pendientes>{_hidden(csrf)}"
            "<button class=t>Ya quedó</button></form></div>")


def _search(card, csrf, today):
    return f"<p>{_e(card['text'])}</p><div class=acts><a class=\"btn t\" href=/fuentes>Ir a Fuentes y conexiones</a></div>"


BODIES = {"apply": _apply, "sent": _sent, "reply": _reply, "interview": _interview, "stuck": _stuck,
          "bring": _bring, "setup": _setup, "search": _search}


def card_html(card, csrf, today, n):
    """One card; `n` is its place on the page, for the heading's id."""
    score = ""
    if card["kind"] == "apply":
        res = card["row"]["result"]
        score = f"<div class=\"score {_score_class(res['recommendation'])}\">{_e(_fmt(round(res['final_score'])))}</div>"
    return (f"<article class=\"box dcard\" data-card={card['kind']} id=carta-{n} aria-labelledby=carta-{n}-t>"
            f"<div class=dhead>{score}<h2 id=carta-{n}-t>{_e(title_of(card, today))}</h2></div>"
            f"{BODIES[card['kind']](card, csrf, today)}</article>")
