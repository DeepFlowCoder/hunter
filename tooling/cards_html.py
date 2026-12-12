"""HTML for decision cards, the capture form, score breakdowns and the Claude and model boxes."""
import re
import urllib.parse
try:
    import providers
    import second_reader
    import triage
    import workflow
    import applications
    import fit_ui
    import ui_text
    import grouping
    from app_core import db_rows
    from ui_base import DIM_ES, NEW_CHIP, REC_ES, SECOND_ES, _e, _fmt, _hidden, is_new
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import providers, second_reader, triage, workflow, applications, fit_ui, ui_text, grouping
    from tooling.app_core import db_rows
    from tooling.ui_base import DIM_ES, NEW_CHIP, REC_ES, SECOND_ES, _e, _fmt, _hidden, is_new


def capture_form_html(csrf, draft, text, prefix="capture"):
    """The one form behind ＋: on its own page and in the sheet every page carries."""
    return (f"<form method=post action=/capturar>{_hidden(csrf)}"
            f"<label for={prefix}-text>Enlace o texto</label><textarea id={prefix}-text name=texto required>{_e(text)}</textarea>"
            "<p class=hint>LinkedIn nunca se abre: buscamos la vacante en su bolsa oficial. "
            "Si falta información, completa el puesto, la empresa y la descripción.</p>"
            f"<div class=two><div><label for={prefix}-title>Puesto</label><input id={prefix}-title name=title value=\"{_e(draft.get('title'))}\"></div>"
            f"<div><label for={prefix}-company>Empresa</label><input id={prefix}-company name=company value=\"{_e(draft.get('company'))}\"></div></div>"
            f"<label for={prefix}-location>Ubicación publicada</label><input id={prefix}-location name=location value=\"{_e(draft.get('location'))}\">"
            f"<label for={prefix}-jd>Descripción (si no se pudo leer)</label><textarea id={prefix}-jd name=jd>{_e(draft.get('jd'))}</textarea>"
            "<div class=row><button class=p>Calificar</button></div></form>")


def bars_html(res):
    fr, dm = res.get("fractions") or {}, res.get("dim_max") or triage.DIM_MAX
    out = []
    for d in triage.DIMENSIONS:
        v, mx = float(fr.get(d, 0)), float(dm[d]) or 1.0
        pct = max(0.0, min(100.0, 100.0 * v / mx))
        out.append(f"<span>{_e(DIM_ES[d])}</span><div class=bar><i style=\"width:{pct:.0f}%\"></i></div>"
                   f"<span>{_e(_fmt(round(v)))}/{_e(_fmt(round(mx)))}</span>")
    return f"<div class=bars>{''.join(out)}</div>"


def rules_details_html(res):
    rows = []
    maxima = res.get("dim_max") or triage.DIM_MAX
    for key in triage.DIMENSIONS:
        points = round((res.get("fractions") or {}).get(key, 0))
        evidence = '; '.join((res.get("evidence") or {}).get(key) or [])
        rows.append(f'<tr><td data-label="Criterio">{DIM_ES[key]}</td><td data-label="Puntos">{points} de {round(maxima[key])}</td>'
                    f'<td data-label="En la vacante">{_e(evidence) if evidence else "Sin coincidencias"}</td></tr>')
    changes = {"warm_path_bonus": "Contacto en la empresa", "brand_gate": "Empresa preferida",
               "adjacent_lane_cap": "Puesto afín: requiere una referencia", "second_reader": "Segunda lectura"}
    adjustments = ''.join(f'<li>{changes.get(d["name"], "Ajuste de tus preferencias")}: {round(d["points"]):+d} puntos</li>' for d in res.get("deltas") or [])
    return ('<table class=review-table><caption>Encaje con tus preferencias</caption><thead><tr><th>Criterio</th><th>Puntos</th><th>En la vacante</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table><p><b>Ajustes de la calificación</b></p><ul>'
            + (adjustments or '<li>Sin ajustes.</li>') + '</ul>')








def _score_class(rec):
    return {"APPLY": "a", "CONSIDER": "c"}.get(rec, "s")


def _signals(li):
    sig = li.get("signals") or []
    return (f"<div class=warm>● {_e(' · '.join(sig))} (LinkedIn): ¿alguien te puede referir?</div>"
            if sig else "")


def contacts_html(row):
    contacts = row.get("contacts") or []
    if not contacts:
        return ""
    people = "".join(f"<li>{_e(c['name'])} · {_e(c['position'] or 'puesto no indicado')}</li>"
                     for c in contacts)
    first = contacts[0]
    ask = (f"Hola {first['name']}, vi la vacante de {row.get('title') or 'este puesto'} en "
           f"{row.get('company') or first['company']}. ¿Me podrías referir o poner en contacto "
           "con quien lleva la contratación?")
    return (f"<div class=warm><b>Conoces en esta empresa</b><ul>{people}</ul>"
            f"<p>Podrías pedir apoyo a {_e(first['name'])}: su puesto orienta la sugerencia; "
            f"no confirma que lleve esta vacante.</p><p>{_e(ask)}</p>"
            "<span class=hint>Según tu exportación de conexiones; confirma que siga ahí. "
            "Contacto disponible; referencia aún no confirmada.</span></div>")


def _chips(r, res, today):
    rec = res["recommendation"]
    # The verdict is a state: postular reads as bien, considerar as ojo; one that does not pass stays neutral.
    state = {"APPLY": "chip is-ok", "CONSIDER": "chip is-warn"}.get(rec, "chip")
    chips = []
    if res.get("profile"):
        chips.append(ui_text.profile(res["profile"]))
    chips.append(r["source_es"])
    if r.get("captured"):
        chips.append("la mandaste tú")
    chips.append(fit_ui.chip(res, r.get("key")))
    return (f'<span class="{state}">{_e(REC_ES.get(rec, rec))}</span>'
            + "".join(f"<span class=chip>{_e(c)}</span>" for c in chips) + (NEW_CHIP if is_new(r, today) else ""))


def short_why(res):
    """The card's one line: what fits best and the weakest point. The whole case is in the sheet."""
    status = (res.get("fit") or {}).get("status")
    if status == "filtered":
        return fit_ui.why(res)
    if status == "ok":
        items = fit_ui.against(res)["items"]
        against = (f"En contra: {_e(items[0]['brief'])}." if items else "La lectura no encontró nada en contra.")
        return f"<p class=why>Puntaje de la lectura del modelo. {against}</p>"
    fr, mx = res.get("fractions") or {}, res.get("dim_max") or triage.DIM_MAX
    dims = sorted(triage.DIMENSIONS, key=lambda k: fr.get(k, 0) / (mx.get(k) or 1), reverse=True)
    best = " y ".join(DIM_ES[k].lower() for k in dims[:2])
    weak = dims[-1]
    ojo = (f" <span class=ojo>Ojo: {_e(DIM_ES[weak].lower())}.</span>"
           if fr.get(weak, 0) < (mx.get(weak) or 1) / 2 else "")
    return f"<p class=why>Encaja por {_e(best)}.{ojo}</p>"


def _gate(r, csrf, back, case, full):
    """Decision buttons. On the short card (full=False) they are tinted or plain; the case sheet has the one filled button."""
    res, k = r["result"], urllib.parse.quote(r["key"], safe="")
    rec, main = res["recommendation"], " class=p" if full else " class=t"
    ask = f'<a class="btn{" p" if full else " t"}" href="/mensaje?k={k}&amp;tipo=referral">Pedir referencia</a>'
    later = "<button name=d value=despues>En 7 días</button>"
    reason = ("<label class=hint>Razón (opcional)<select name=razon><option value=''>Sin indicar</option>"
              + "".join(f'<option>{_e(x)}</option>' for x in workflow.DISCARD_REASONS) + "</select></label>") if full else ""
    drop = "<button name=d value=descartar>Descartar</button>" + reason
    if rec == "SKIP":
        hint = "<p class=warn>No pasa tu compuerta. Revisa el desglose o ajusta tu perfil.</p>"
        buttons, after = drop, ("<a href=/perfil>Ajustar mi perfil</a>" if full else "")
    elif rec == "CONSIDER" and r.get("ref_state") == "confirmed" and full:
        hint = "<p class=hint>Referencia confirmada: puedes postular bajo el umbral.</p>"
        buttons = ("<label class=hint>Razón de una línea (obligatoria; sale en la carta del domingo)"
                   "<input name=motivo maxlength=140></label>"
                   f"<button name=d value=aplicar{main}>Postular con referencia</button>" + later + drop)
        after = ""
    elif rec == "CONSIDER" and r.get("ref_state") == "confirmed":
        hint = "<p class=hint>Referencia confirmada: postula desde el caso, con una razón de una línea.</p>"
        buttons, after = f'<a class="btn t" href="{case}">Postular con referencia</a>' + drop, ""
    elif rec == "CONSIDER":
        waiting = r.get("ref_state") == "sent"
        hint = ("<p class=hint>Pediste la referencia; esperas respuesta. Bajo tu umbral solo puedes postular con "
                "una referencia confirmada.</p>" if waiting else
                "<p class=hint>Bajo tu umbral: solo puedes postular con una referencia confirmada; "
                "los descalificadores duros nunca se saltan.</p>")
        buttons, after = ("" if waiting else ask) + (later if waiting or full else "") + drop, ""
    else:
        hint = ""
        buttons, after = f"<button name=d value=aplicar{main}>Postular</button>" + later + drop, ""
    same = r.get("same")
    if same and "value=aplicar" in buttons:
        # Soft guard: the person confirms in the case; nothing is blocked or sent.
        hint = f"<p class=warn>{_e(grouping.warning(same))}</p>" + hint if full else hint
        buttons = (SAME_CONFIRM + buttons if full else
                   re.sub(r"<button name=d value=aplicar[^>]*>([^<]*)</button>",
                          lambda m: f'<a class="btn t" href="{case}">{m.group(1)}</a>', buttons))
    form = f"<form class=btns method=post action=/disposicion>{_hidden(csrf, k=r['key'], volver=back)}{buttons}</form>"
    return hint + form + after


SAME_CONFIRM = ("<label class=confirm><input type=checkbox name=misma_empresa value=1 required> "
                "Sí, postular también a esta</label>")


def applied_companies(today):
    """grouping.applied over the whole pipeline: the companies where the person already applied, or chose to."""
    return grouping.applied(db_rows("SELECT key, company, title, status, date_added FROM opportunities "
                                    "WHERE status IS NOT NULL AND status != ''"), workflow.history(), today)


def same_company(row, today):
    entry = applied_companies(today).get(grouping.company_key(row.get("company")))
    return entry if entry and entry["key"] != row["key"] else None


def same_badge(r):
    return f"<span class=\"chip is-warn\">{_e(grouping.badge(r['same']))}</span>" if r.get("same") else ""


def card_html(r, csrf, today, vista="todas"):
    """The short card: score, title (opens the case), one line of why, who you know, tinted buttons."""
    res = r["result"]
    rec = res["recommendation"]
    back = f"/decidir?vista={vista}"
    case = f"/decidir?vista={vista}&amp;caso={urllib.parse.quote(r['key'], safe='')}#caso"
    where = " · ".join(x for x in (r.get("company"), r.get("location")) if x)
    people = r.get("contacts") or []
    known = (f"<span class=chip>Conoces a {len(people)} · {_e(people[0]['name'])}"
             f"{' (' + _e(people[0]['position']) + ')' if people[0].get('position') else ''}</span>" if people else "")
    new = NEW_CHIP if vista != "nuevas" and is_new(r, today) else ""
    new += same_badge(r)
    return (f"<article class=card><div class=\"score {_score_class(rec)}\">{_e(_fmt(round(res['final_score'])))}</div>"
            f"<div><h2><a class=ttl href=\"{case}\">{_e(r.get('title') or '(sin título)')}</a></h2>"
            f"<div class=co>{_e(where)}</div>{short_why(res) or ''}"
            f"<div class=chips><span class=chip>{_e(fit_ui.chip(res, r['key']))}</span>{known}{new}</div></div>"
            f"<div class=gate>{_gate(r, csrf, back, case, False)}</div></article>")


def case_html(r, csrf, today, back):
    """The whole case, one tap from the card: a sheet on the phone, the detail pane on the desktop."""
    res = r["result"]
    k = urllib.parse.quote(r["key"], safe="")
    where = " · ".join(x for x in (r.get("company"), r.get("location"), r.get("type")) if x)
    try:
        variant = f"<p class=hint>Si postulas: variante {_e(applications.variant(r, res))}, según tu perfil y carril.</p>"
    except ValueError as exc:
        variant = f"<p class=warn>{_e(exc)}</p>"
    return (f"<a class=case-dim href=\"{back}\" tabindex=-1 aria-hidden=true></a>"
            f"<section class=case id=caso tabindex=-1 aria-labelledby=caso-t>"
            f"<div class=sheet-head><div class=\"score {_score_class(res['recommendation'])}\">"
            f"{_e(_fmt(round(res['final_score'])))}</div>"
            f"<a class=btn href=\"{back}\" data-close-case>Cerrar</a></div>"
            f"<h2 id=caso-t>{_e(r.get('title') or '(sin título)')}</h2><div class=co>{_e(where)}</div>"
            f"<div class=chips>{_chips(r, res, today)}{same_badge(r)}</div>"
            f"{fit_ui.why(res) or fit_html(res)}<details><summary>Ver desglose</summary>"
            f"{fit_ui.bars(res, stacked=True) or bars_html(res)}</details>"
            f"{variant}{contacts_html(r)}{_signals(r.get('li') or {})}"
            f"<p><a href=\"/vacante?k={k}\">Abrir la vacante completa</a></p>"
            f"<div class=actions>{_gate(r, csrf, back, '', True)}</div></section>")


def _second_mine(res):
    """The winning profile's verified second reading, or None."""
    return ((res.get("second_reader") or {}).get("profiles") or {}).get(triage._label(res.get("profile")))


def _signed(points):
    return f"{'+' if points > 0 else ''}{_fmt(points)}"


def second_html(res):
    """The rules score, Claude's bounded adjustment and each quoted reason, kept apart."""
    reading = res.get("second_reader")
    if not reading:
        return ""
    who = providers.credit(reading.get("provider")) if reading.get("status") == "ok" else second_reader.credit("calificacion")
    head = f"<p style=\"margin:8px 0 0\"><b>Segundo lector · {_e(who)}</b></p>"
    mine = _second_mine(res)
    if mine is None:
        status = ("disqualified" if res.get("disqualifiers") else
                  "unreachable" if reading["status"] == "ok" else reading["status"])
        if status == "pending":
            sel = second_reader.selection("calificacion")
            if second_reader.key_status(sel["provider"])[0] in ("missing", "error"):
                return (head + f"<p class=hint>Solo reglas: no hay clave "
                               f"{_e(providers.PROVIDERS[sel['provider']]['short'])} que pueda usar en el Llavero "
                               "(ver Claude y gastos).</p>")
        return head + f"<p class=hint>{_e(SECOND_ES[status])}</p>"
    out = [head, f"<p>Reglas <b>{_e(_fmt(round(res.get('rules_score', res['final_score']))))}</b> · ajuste de {_e(who)} "
                 f"<b>{_e(_signed(mine['adjustment']))}</b> → <b>{_e(_fmt(round(res['final_score'])))}</b> "
                 f"<span class=hint>(acotado a ±{second_reader.MAX_ADJUST} · "
                 f"{_e(ui_text.date(reading.get('created')))})</span></p>"]
    if mine["reasons"]:
        out.append("<ul>" + "".join(f"<li><b>{_e(_signed(r['points']))}</b> {_e(r['why'])}<br>"
                                    f"<span class=hint>Cita de la vacante: «{_e(r['quote'])}»</span></li>"
                                    for r in mine["reasons"]) + "</ul>")
    else:
        out.append(f"<p class=hint>{_e(who)} no propuso cambios al puntaje de reglas.</p>")
    if mine["dropped"]:
        out.append("<p class=warn>Descartadas, no cuentan:</p><ul>" + "".join(
            f"<li>{_e(_signed(r['points']))} {_e(r['why'])} · «{_e(r['quote'])}» · {_e(r['problem'])}</li>"
            for r in mine["dropped"]) + "</ul>")
    return "".join(out)


def _usd(amount):
    return ui_text.money(amount)


def _usd_exact(amount):
    return ui_text.usd(amount)


def _pending_sentence(pending):
    """What waits for a reading: none, or how many and why (budget, or a model without a known price)."""
    if not pending:
        return "No hay vacantes pendientes de leer."
    budget = sum(reason == "budget" for reason in pending.values())
    unpriced = sum(reason == "unpriced" for reason in pending.values())
    return (f"{ui_text.n(len(pending), 'vacante pendiente de leer', 'vacantes pendientes de leer')}: "
            f"{budget} por presupuesto insuficiente para otra lectura; {unpriced} por modelo sin precio conocido. "
            "Conservan el puntaje de reglas. Buscar ahora lee todas las que quepan; las demás esperan a otro día "
            "o a que aumentes el presupuesto.")


def second_box_html(csrf):
    """Lo que busco: the on/off switch, what leaves the Mac, this month's spend and the key status."""
    on = second_reader.enabled()
    use = second_reader.month_usage()
    budget = second_reader.daily_usage()
    sel = second_reader.selection("calificacion")
    company = providers.PROVIDERS[sel["provider"]]["company"]
    key, when = second_reader.key_status(sel["provider"])
    last_error = second_reader.last_error()
    failed = f", {ui_text.n(use['failed'], 'consulta fallida', 'consultas fallidas')}" if use["failed"] else ""
    unpriced = (f" Sin precio conocido para {ui_text.n(len(use['unpriced']), 'opción', 'opciones')}: solo se cuentan tokens."
                if use["unpriced"] else "")
    warn = {"missing": f"No encontré tu clave de {_e(company)} en el Llavero ({_e(ui_text.date(when))}): por ahora solo reglas. "
                       "Guárdala desde esta misma página.",
            "error": f"No pude leer tu clave de {_e(company)} del Llavero ({_e(ui_text.date(when))}): por ahora solo reglas."}.get(key)
    return (f"<div class=box><h3>Segundo lector · {_e(providers.credit(sel['provider']))}</h3>"
            f"<p><b>{'Encendido' if on else 'Apagado'}.</b> Encima de tus reglas, {_e(providers.credit(sel['provider']))} lee cada vacante con "
            f"descripción contra tus perfiles y propone un ajuste de hasta ±{second_reader.MAX_ADJUST} puntos. Cada "
            "razón cita la línea de la vacante que la justifica; la app descarta las que no encuentra. Solo sale del "
            f"Mac la descripción de la vacante y tus perfiles, que recibe {_e(company)} con tu clave del Llavero; "
            "nunca tu CV, contactos, notas ni grabaciones. Cada vacante se lee una vez: se vuelve a pedir solo si "
            "cambian su descripción, tus perfiles o el modelo.</p>"
            f"<p>Hoy llevas un gasto estimado de {_usd_exact(budget['usd'])} de tu tope de {_usd_exact(budget['limit_usd'])} "
            "(segundo lector, preparación de entrevistas y preguntas del copiloto). " + _pending_sentence(budget["pending"]) + "</p>"
            + f"<p>Este mes, entre todos los modelos (segundo lector, preparación, borradores, revisión de entrevistas y preguntas del copiloto): "
            f"{ui_text.n(use['calls'], 'consulta', 'consultas')} · "
            f"gasto estimado <b>{_usd_exact(use['usd'])}</b>{failed}. "
            f"{unpriced}</p>"
            + (f"<p class=warn>{warn}</p>" if warn and on else "")
            + (f"<p class=warn>Último error ({_e(ui_text.date(last_error.get('at')))}): "
               f"{_e(second_reader.error_message(last_error))}</p>" if last_error else "")
            + f"<form class=box method=post action=/perfil/presupuesto>{_hidden(csrf)}"
            f"<label for=usd>Presupuesto diario, en dólares (US$)</label><input id=usd type=number inputmode=decimal name=usd min=0 step=0.01 value=\"{budget['limit_usd']:.2f}\" required>"
            "<button>Guardar presupuesto</button><p class=hint>Cero pausa nuevas lecturas, preparaciones y preguntas del copiloto. Borradores y revisión de entrevistas se cuentan en el gasto del mes, pero no consumen este presupuesto.</p></form>"
            + f"<form method=post action=/perfil/segundo-lector class=row>{_hidden(csrf, estado='off' if on else 'on')}"
            f"<button>{'Apagar' if on else 'Encender'} el segundo lector</button>"
            "<span class=hint>Apagado: solo reglas, como antes.</span></form></div>")


def _costo_estimado(amount):
    if amount is None:
        return "precio no disponible"
    return ui_text.money(amount)


def models_box_html(csrf):
    """Lo que busco: per-use provider/model picker with estimated cost, data recipient and key forms."""
    uses = []
    for use, meta in providers.USES.items():
        sel = second_reader.selection(use)
        opts = "".join(
            f'<option value="{_e(p)}|{_e(m)}"{" selected" if p == sel["provider"] and m == sel["model"] else ""}>'
            f"{_e(ui_text.MODELS.get(m, 'Otra opción'))} ({_e(_costo_estimado(providers.estimate(use, p, m)))})</option>"
            for p, info in providers.PROVIDERS.items() for m in info["models"])
        chosen = providers.PROVIDERS[sel["provider"]]
        uses.append(f"<form method=post action=/perfil/modelo>{_hidden(csrf, uso=use)}"
                    f"<label>{_e(meta['label'])}</label>"
                    f"<div class=row><select name=opcion>{opts}</select><button>Guardar</button></div>"
                    f"<p class=hint>Recibe <b>{_e(chosen['company'])}</b>: {_e(meta['data'])}. "
                    f"{_e(chosen['policy'])}</p></form>")
    keys = []
    for p, info in providers.PROVIDERS.items():
        status, when = second_reader.key_status(p)
        saved = second_reader.key_saved_at(p)
        estado = [f"guardada desde la app el {_e(ui_text.date(saved))}"] if saved else []
        extra = {"missing": f"la última consulta no la encontró en el Llavero ({_e(ui_text.date(when))})",
                 "error": f"la última consulta no pudo leerla ({_e(ui_text.date(when))})",
                 "ok": "la última consulta la usó sin problema"}.get(status)
        if extra:
            estado.append(extra)
        hint = " · ".join(estado) or "todavía no registrada"
        keys.append(f"<form method=post action=/perfil/clave>{_hidden(csrf, proveedor=p)}"
                    f"<label>Clave de {_e(info['company'])} <span class=hint>{hint}</span></label>"
                    f"<input type=password name=clave autocomplete=off>"
                    f"<div class=row><button>Guardar clave</button><button name=borrar value=1>Borrar</button>"
                    f"<span class=hint>Queda en tu Llavero; nunca en un archivo.</span></div></form>")
    deepseek = providers.PROVIDERS["deepseek"]
    return ("<div class=box><h3>Modelos y proveedores</h3>"
            "<p>Por defecto todo sigue con Anthropic y los modelos de siempre. Aquí eliges por uso qué modelo "
            "consultar y qué empresa recibe esos datos; el costo junto a cada opción es una estimación por "
            "consulta (el gasto real se cuenta por uso, arriba).</p>"
            + "".join(uses)
            + f"<p class=warn>{_e(deepseek['company'])}: {_e(deepseek['policy'])}</p>"
            + "".join(keys) + "</div>")


def fit_html(res):
    fr, mx = res.get("fractions") or {}, res.get("dim_max") or triage.DIM_MAX
    dims = sorted(triage.DIMENSIONS, key=lambda k: fr.get(k, 0) / (mx.get(k) or 1), reverse=True)
    reasons = "".join(f"<li>{_e(DIM_ES[k])}: {_fmt(round(fr.get(k, 0)))}/{_fmt(mx[k])}</li>" for k in dims[:3])
    weak = dims[-1]
    return (f"<p><b>Por qué encaja</b></p><ul>{reasons}</ul>"
            f"<p class=hint>Lo más flojo: {_e(DIM_ES[weak])} · {_fmt(round(fr.get(weak, 0)))}/{_fmt(mx[weak])}. "
            "Confirma este punto antes de postular.</p>")
