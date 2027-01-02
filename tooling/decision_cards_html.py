"""Decision cards as HTML (`decision_cards.build` decides which ones exist).

A card holds no logic of its own: each button is a form or link to the route its screen already uses
(`/etapa`, `/mensaje`, `/preparar`, the import flow) plus the two card-only routes that mark a mail or the set-up
list as dealt with. A card's main button is tinted; the first card of the page takes the screen's one filled
button (`card_html(main="p")`). A card's `back` is where its forms return (the home by default; a role's case
passes its own lane).
"""
import urllib.parse

from tooling import datos_ui, datos_zip, mail_replies, ui_text, workflow
from tooling.ui_base import _e, _hidden, _icon

WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
HOME = "/"
# What stands where a vacancy's score would: a line icon for the kind of thing the card asks about.
ICONS = {"sent": _icon('<path d="M4 12l16-7-6 16-3-6z"/>'),
         "gone": _icon('<path d="M6 4h9l3 3v13H6z"/><path d="M10 11l4 4M14 11l-4 4"/>'),
         "reply": _icon('<path d="M4 6h16v12H4z"/><path d="M4 7l8 6 8-6"/>'),
         "process": _icon('<path d="M4 6h16v12H4z"/><path d="M8 12l3 3 5-6"/>'),
         "assign": _icon('<path d="M4 6h16v12H4z"/><path d="M4 7l8 6 8-6"/><path d="M15 16h5M18 13l3 3-3 3"/>'),
         "offer": _icon('<path d="M6 4h9l3 3v13H6z"/><path d="M9 12h6M9 16h6"/>'),
         "opportunity": _icon('<path d="M4 6h16v12H4z"/><path d="M4 7l8 6 8-6"/><path d="M16 17l2 2 3-4"/>'),
         "interview": _icon('<path d="M5 6h14v14H5z"/><path d="M5 10h14M9 4v4M15 4v4"/>'),
         "stuck": _icon('<circle cx=12 cy=12 r=8 /><path d="M12 8v4l3 2"/>'),
         "bring": _icon('<path d="M12 4v10M8 10l4 4 4-4M5 19h14"/>'),
         "setup": _icon('<path d="M5 7l2 2 3-3M5 15l2 2 3-3M13 8h6M13 16h6"/>'),
         "revision": _icon('<path d="M5 5h14v14H5z"/><path d="M8 12l3 3 5-6"/>'),
         "search": _icon('<circle cx=11 cy=11 r=6 /><path d="M16 16l4 4"/>')}


def _k(row):
    return urllib.parse.quote(row["key"], safe="")


def _back(card):
    """-> (the card's return path, the same path quoted for a link's `volver`)."""
    back = card.get("back") or HOME
    return back, urllib.parse.quote(back, safe="")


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
    return f"el {WEEKDAYS[at.weekday()]}" if at and ago is not None and 1 < ago < 7 else f"el {ui_text.date(day)}"


def search_when(day, clock, today):
    """«de las 06:31» for a search of today, else «de ayer a las 06:31», «del lunes a las 06:31» or «del 3 dic 2026 a las
    06:31»: how the home's notice and Decidir's search box date a search. A day after today (a clock set back, or a
    test's fixed today) reads as today."""
    words = day_words(day, today) if day and day < today else "hoy"
    if words == "hoy":
        return f"de las {clock}"
    return f"{'del ' + words[3:] if words.startswith('el ') else 'de ' + words} a las {clock}"


def title_of(card, today):
    """The card's question or headline, as plain text."""
    kind, row = card["kind"], card.get("row") or {}
    if kind == "sent":
        return f"¿Enviaste tu postulación a {_role(row)}?"
    if kind == "gone":
        return f"Ya no está publicada: {_role(row)}"
    if kind == "reply":
        return f"{row.get('company') or card['mail'].get('company') or 'Una empresa'} respondió {day_words(card['mail'].get('at'), today)}"
    if kind == "offer":
        return f"¿Es una oferta? Un correo de {row.get('company') or card['mail'].get('company') or 'una empresa'} lo parece"
    if kind == "process":
        return f"¿Es tu proceso? {row.get('company') or 'Una empresa'} te escribió sobre {row.get('title') or 'una vacante'}"
    if kind == "assign":
        return f"¿De qué vacante es? {card['company']} te escribió"
    if kind == "opportunity":
        return "¿Es una oportunidad?"
    if kind == "interview":
        return f"Siguiente paso: entrevista con {row.get('company') or 'la empresa'}, {card['when']}"
    if kind == "stuck":
        c = card["clock"]
        return f"Siguiente paso: {row.get('company') or 'la empresa'} lleva {_n(c['age'] or 0, 'día', 'días')} en {c['label']}"
    if kind == "revision":
        return f"Revisión de {_role(row)}"
    return {"bring": "Empecemos", "setup": "Lo que falta", "search": "Buscar vacantes nuevas"}[kind]


UNDO_MS = 8000


def _stage_form(csrf, row, to, label, tone="", back=HOME, say=""):
    """One tap to the same stage handler the role's own screen posts to; `actual` makes a stale card a refusal.
    With `say`, a script waits UNDO_MS with Deshacer before posting (ui_base.UNDO_STAGE_SCRIPT)."""
    wait = f" data-undo={UNDO_MS} data-say=\"{_e(say)}\"" if say else ""
    return (f"<form method=post action=/etapa{wait}>{_hidden(csrf, k=row['key'], etapa=to, actual=row.get('status') or '', volver=back)}"
            f"<button{f' class={tone}' if tone else ''}>{_e(label)}</button></form>")


def _sent(card, csrf, today, main):
    row, back = card["row"], _back(card)[0]
    since = f"Elegiste postular el {ui_text.date(card['since'])}. " if card.get("since") else ""
    return (f"<p class=hint>{_e(since)}Hunter no envía por su cuenta: la mandas tú en la página de la empresa; el permiso de esa vacante en la ventana de Hunter por ahora solo la deja lista.</p>"
            f"<div class=\"acts acts-sent\">{_stage_form(csrf, row, 'Applied', 'Sí, la envié', main, back, 'Se marcará como enviada en unos segundos.')}"
            f"<a class=\"btn continuar\" href=\"/vacante?k={_k(row)}\">Continuar postulación</a>"
            f"{_stage_form(csrf, row, 'Withdrawn', 'Ya no voy a postular', back=back, say='Dejarás de postular en unos segundos.')}</div>")


def _gone(card, csrf, today, main):
    row, back = card["row"], _back(card)[0]
    return (f"<p>Hunter revisó su sitio {_e(day_words(card['checked_on'], today))} y la vacante ya no aparece. Si la "
            "enviaste antes de que cerrara, márcala como enviada; si no, ciérrala.</p>"
            f"<div class=acts>{_stage_form(csrf, row, 'Withdrawn', 'Cerrar', main, back, 'Se cerrará en unos segundos.')}"
            f"{_stage_form(csrf, row, 'Applied', 'Sí, la envié', back=back, say='Se marcará como enviada en unos segundos.')}"
            f"<a class=btn href=\"/vacante?k={_k(row)}\">Abrir la vacante</a></div>")


def _reply(card, csrf, today, main):
    row, mail = card["row"], card["mail"]
    kind, status = mail["kind"], row.get("status") or ""
    back, volver = _back(card)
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

    def mark(what, label, tone=""):
        return (f"<form method=post action=/conversacion/correo>{_hidden(csrf, id=mail.get('id') or '', que=what, actual=status, volver=back)}"
                f"<button{f' class={tone}' if tone else ''}>{label}</button></form>")
    gmail = (f"<a class=btn href=\"{_e(mail_replies.gmail_url(mail))}\" target=_blank rel=\"noopener noreferrer\">Abrir Gmail ↗</a>")
    if kind == "rejection":
        buttons = mark("cerrar", "Cerrar", main) + gmail
    else:
        prepare = (f"<a class=\"btn {main}\" href=\"/preparar?k={_k(row)}\">Preparar entrevista</a>"
                   if kind == "invite" and card["live"] else "")
        write = (f"<a class=\"btn{'' if prepare else ' ' + main}\" href=\"/mensaje?k={_k(row)}&amp;tipo=reply&amp;"
                 f"correo={urllib.parse.quote(str(mail.get('id') or ''), safe='')}&amp;volver={volver}\">Escribir respuesta</a>" if card["draft"] else "")
        buttons = prepare + write + gmail + mark("respondido", "Ya respondí")
    return (f"<p>{text}</p><p class=hint>Hunter guarda solo que llegó y cuándo; el texto está en tu Gmail.</p>"
            f"<div class=acts>{buttons}</div>")


def _offer(card, csrf, today, main):
    row = card["row"]
    form = lambda action, label, tone: (f"<form method=post action=/oferta/{action}>{_hidden(csrf)}"  # noqa: E731
                                        f"<input type=hidden name=k value=\"{_e(row['key'])}\"><input type=hidden name=id value=\"{_e(card['mail']['id'])}\">"
                                        f"<button class=\"btn {tone}\">{label}</button></form>")
    return (f"<p>Es del {_e(ui_text.date(card['mail'].get('at')))}. Si dices que sí, Hunter lo lee una vez en tu Gmail y lo guarda "
            f"cifrado en este Mac y la vacante pasa a Oferta. <a href=\"/oferta?k={_k(row)}\">Ver cómo se guarda</a></p>"
            f"<div class=acts>{form('guardar', 'Sí, guardarla cifrada', main)}{form('descartar', 'No es una oferta', '')}</div>")


def _interview(card, csrf, today, main):
    row, n = card["row"], len(card["stories"])
    stories = ("Tus historias para esta ronda están listas." if n else "Aún no hay historias elegidas para esta ronda.")
    return (f"<p>{_e(row.get('title') or '')} · {_e(card['clock']['label'])}. {stories}</p>"
            f"<div class=acts><a class=\"btn {main}\" href=\"/preparar?k={_k(row)}\">Preparar entrevista</a>"
            f"<a class=btn href=\"/preparar?k={_k(row)}&amp;vista=practicar\">Practicar</a></div>")


def _stuck(card, csrf, today, main):
    row, over = card["row"], card["over"]
    back, volver = _back(card)
    followed = (f" Diste seguimiento el {ui_text.date(card['followed'])} y sigue sin novedades." if card["followed"] else "")
    step = (f"<a class=\"btn {main}\" href=\"/mensaje?k={_k(row)}&amp;tipo=followup&amp;volver={volver}\">Dar seguimiento</a>" if card["follow"]
            else f"<a class=\"btn {main}\" href=\"/vacante?k={_k(row)}\">Abrir la vacante</a>")
    return (f"<p>{_e(row.get('title') or '')}. Su plazo venció hace {_n(over, 'día', 'días')}.{_e(followed)}</p>"
            f"<div class=acts>{step}{_stage_form(csrf, row, 'Withdrawn', 'Cerrar', back=back)}</div>")


def _revision(card, csrf, today, main):
    """Each notice with its stage, its sentence and a link to the screen of the step; the first link takes the card's tone."""
    items = "".join(f"<li><b>{_e(a['stage'])}.</b> {_e(a['text'])} "
                    f"<a class=\"btn {main if n == 0 else 't'}\" href=\"{_e(a['href'])}\">{_e(a['label'])}</a></li>"
                    for n, a in enumerate(card["avisos"]))
    return f"<ul class=revision>{items}</ul>"


def _bring(card, csrf, today, main):
    # A first start asks one thing: create the profile. Importing is for the few who already used Hunter, so it
    # sits in a fold of the same card, with both pickers and every import rule as they were.
    return ("<p>Tres pasos: tu CV o un ejemplo, dónde buscas y qué buscas. Después hago tu primera búsqueda.</p>"
            f"<div class=acts><a class=\"btn {main}\" href=/bienvenida>Crear mi perfil</a></div>"
            "<details><summary>¿Ya usabas Hunter? Trae tus datos</summary>"
            "<p class=hint>Si exportaste tus datos, o tienes la carpeta de datos de otra Hunter, tráelos y sigue donde "
            "te quedaste. Hunter te muestra qué trae antes de cambiar nada.</p>"
            f"{datos_ui.section_import(csrf)}</details>")


def _setup(card, csrf, today, main):
    # The link starts its own line: it is 44 px tall like every link, and inside a sentence it pushed that line apart.
    todo = "".join(f"<li><b>{_e(t)}</b>: {_e(why)}<br><a href=\"{_e(href)}\">{_e(label)}</a></li>"
                   for t, why, href, label in datos_zip.lo_que_falta())
    return (f"<p>Importaste tus datos el {_e(ui_text.date(card['imported_on']))}. Esto no viaja en el .zip; se pone en cada Mac:</p>"
            f"<ul>{todo}</ul><div class=acts><form method=post action=/conversacion/pendientes>{_hidden(csrf)}"
            f"<button class={main}>Ya quedó</button></form></div>")


def _search(card, csrf, today, main):
    return f"<p>{_e(card['text'])}</p><div class=acts><a class=\"btn {main}\" href=/fuentes>Ir a Fuentes y conexiones</a></div>"


def _process(card, csrf, today, main):
    row, mail = card["row"], card["mail"]
    back = _back(card)[0]
    status = row.get("status") or ""
    where = {"": "Por decidir", "To Apply": "Preparando", "Hold": "En pausa", "Expired": "Caducada"}.get(status, workflow.stage_label(status))
    what = ("te invita a una entrevista" if card["invite"] else "responde sobre una postulación")
    interview = (f" El correo dice: {_e(ui_text.mail_date(card['interview']))}." if card["interview"] else "")
    then = ("Primera llamada" if card["stage"] == "Phone Screen" else "Postulada")
    form = lambda answer, label, tone: (  # noqa: E731
        f"<form method=post action=/correo/proceso>{_hidden(csrf, k=row['key'], ids=','.join(card['ids']), responde=answer, actual=status, volver=back)}"
        f"<button class=\"btn {tone}\">{label}</button></form>")
    return (f"<p>Un correo de {_e(row.get('company') or 'la empresa')} del {_e(ui_text.date(mail.get('at')))} {what}.{interview} "
            f"Hunter tiene esta vacante en «{_e(where)}».</p>"
            f"<p class=hint>Si dices que sí, Hunter la pasa a «{then}» y anota que postulaste fuera de Hunter el "
            f"{_e(ui_text.date(card['applied_on']))}. No envía nada ni lee el texto del correo.</p>"
            f"<div class=acts>{form('si', 'Sí, es mi proceso', main)}{form('no', 'No es mío', '')}"
            f"<a class=btn href=\"/vacante?k={_k(row)}\">Ver la vacante</a>"
            f"<a class=btn href=\"{_e(mail_replies.gmail_url(mail))}\" target=_blank rel=\"noopener noreferrer\">Abrir Gmail ↗</a></div>")


def _assign(card, csrf, today, main):
    back, ids = _back(card)[0], ",".join(card["ids"])
    text = (f"{_n(len(card['ids']), 'correo', 'correos')} de {_e(card['company'])}, el último del {_e(ui_text.date(card['mail']['at']))}, "
            "no dicen de qué vacante hablan, y adivinar movería la etapa de otra.")
    picks = "".join(
        f"<form method=post action=/correo/asignar>{_hidden(csrf, k=r['key'], ids=ids, volver=back)}"
        f"<button class=\"btn{' ' + main if n == 0 else ''}\">Es de {_e(r.get('title') or 'esta vacante')}</button></form>"
        for n, r in enumerate(card["roles"]))
    if not picks:
        picks = ("<a class=\"btn " + main + "\" href=/capturar>Añadir la vacante desde ＋</a>")
    more = (f"<p class=hint>Hay {_n(card['count'], 'vacante', 'vacantes')} de esta empresa; estas son las que Hunter "
            "tiene más cerca de tu proceso. Si no está, añádela desde ＋.</p>" if card["count"] > len(card["roles"]) else "")
    no = (f"<form method=post action=/correo/proceso>{_hidden(csrf, ids=ids, responde='no', volver=back)}"
          "<button class=btn>No es mío</button></form>")
    return f"<p>{text}</p>{more}<div class=acts>{picks}{no}</div>"


def _opportunity(card, csrf, today, main):
    back = _back(card)[0]
    mail = card["mail"]
    mid = str(mail.get("id") or "")
    uid = "op-" + "".join(ch if ch.isalnum() else "-" for ch in mid)[:40] + "-empresa"
    subject = card.get("subject") or mail.get("subject") or "(sin asunto)"
    company = card.get("company") or mail.get("company") or ""
    when = day_words(mail.get("at"), today)
    follow = (f"<form method=post action=/correo/oportunidad class=row>{_hidden(csrf, id=mid, volver=back)}"
              f"<label for={uid}>Empresa</label>"
              f"<input id={uid} name=empresa required maxlength=60 autocomplete=off value=\"{_e(company)}\">"
              f"<button class=\"btn {main}\">Seguir</button></form>")
    no = (f"<form method=post action=/correo/oportunidad>{_hidden(csrf, id=mid, responde='no', volver=back)}"
          f"<button class=btn>No me interesa</button></form>")
    gmail = f"<a class=btn href=\"{_e(mail_replies.gmail_url(mail))}\" target=_blank rel=\"noopener noreferrer\">Abrir Gmail ↗</a>"
    return (f"<p>Un reclutador te escribió por LinkedIn {_e(when)}. <b>Asunto:</b> {_e(subject)}</p>"
            "<p class=hint>Revisa o corrige la empresa y pulsa Seguir para crear la vacante y seguir el correo de su "
            "dominio. Hunter nunca abre LinkedIn ni guarda el texto del mensaje.</p>"
            f"{follow}<div class=acts>{no}{gmail}</div>")


BODIES = {"process": _process, "assign": _assign, "opportunity": _opportunity, "sent": _sent, "gone": _gone, "reply": _reply,
          "offer": _offer, "revision": _revision, "interview": _interview, "stuck": _stuck,
          "bring": _bring, "setup": _setup, "search": _search}


def card_html(card, csrf, today, n, main="t"):
    """One card, its kind's icon beside its title; `n` is its place on the page, for the heading's id. `main` is
    the class of the card's main button: "p" on the one card that holds the screen's filled button, tinted
    everywhere else."""
    kind = card["kind"]
    return (f"<article class=\"box dcard\" data-card={kind} id=carta-{n} aria-labelledby=carta-{n}-t>"
            f"<div class=dhead><span class=score aria-hidden=true>{ICONS[kind]}</span>"
            f"<div><h2 id=carta-{n}-t>{_e(title_of(card, today))}</h2></div></div>"
            f"{BODIES[kind](card, csrf, today, main)}</article>")
