"""HTML for Decidir's rows and case, the verdict header, the capture form, score breakdowns and the Claude and model boxes."""
import hashlib
import re
import urllib.parse
from tooling import mail_llm, claude_code, consent_ui, copiloto, evaluator, facts, providers, second_reader, triage, workflow, applications, fit_ui, ui_text, grouping, voz, agente_formulario, agente_tarjeta, negociacion_ai
from tooling.ui_base import DIM_ES, NEW_CHIP, REC_ES, _e, _fmt, _hidden, _is_linkedin, is_new, ruler_html


_LINK = re.compile(r"https?://[^\s<>]+")


def _field_note(field, reason, quiet=False):
    """The reason a field was refused, right under it and tied to it for a screen reader; a `quiet` one only asks
    for a second look at a value Hunter filled in."""
    kind = "hint" if quiet else "flash err"
    return f"<p class=\"{kind}\" id={field}-error>{_e(reason)}</p>" if reason else ""


def capture_form_html(csrf, draft, text, prefix="capture"):
    """The one form behind ＋, on its own page and in the sheet every page carries: one field to open with.

    Puesto, Empresa, Ubicación and Descripción come in only when Hunter could not read enough (`draft["faltan"]`),
    prefilled with what was read and each reason under its own field. The LinkedIn sentence shows for a LinkedIn link."""
    needs, error = bool(draft.get("faltan")), draft.get("error") or ""
    link = _LINK.search(text or "")
    linkedin = bool(link) and _is_linkedin(link.group(0).rstrip(".,;)"))
    reasons, filled = {}, {}
    link_error, by_field = draft.get("link_error") or "", bool(draft.get("campos"))
    if needs:
        jd = (draft.get("jd") or "").strip()
        if not (draft.get("title") or "").strip():
            reasons["title"] = "Falta el puesto."
        if not (draft.get("company") or "").strip():
            reasons["company"] = "Falta la empresa."
        if len(jd) < 80:
            reasons["jd"] = ("" if by_field else error) or "Pega la descripción de la vacante (al menos 80 caracteres)."
        if by_field:
            for name, note in (("title", "Llené «Puesto» con el título de la página: revísalo."),
                               ("company", "Llené «Empresa» con el título de la página: revísala.")):
                if name in (draft.get("hinted") or "").split(",") and name not in reasons:
                    filled[name] = note
    # A reason no field took (a long description whose title filled Puesto, say) shows once, under the main field.
    # When the form says every reason beside its field, the general sentence is not drawn again.
    main_reason = link_error or ("" if by_field and needs else error if error not in reasons.values() else "")
    attrs = f" aria-invalid=true aria-describedby={prefix}-text-error" if main_reason else ""
    def field(name, label, tag="input"):
        reason = reasons.get(name, "") or filled.get(name, "")
        mark = f" aria-invalid=true aria-describedby={prefix}-{name}-error" if name in reasons else ""
        value = _e(draft.get(name))
        control = (f"<textarea id={prefix}-{name} name={name}{mark}>{value}</textarea>" if tag == "textarea" else
                   f"<input id={prefix}-{name} name={name} value=\"{value}\"{mark}>")
        return f"<label for={prefix}-{name}>{label}</label>{control}{_field_note(f'{prefix}-{name}', reason, quiet=name in filled)}"
    more = ""
    if needs:
        more = ("<fieldset class=intake-more><legend>Completa lo que falta</legend>"
                f"<div class=two><div>{field('title', 'Puesto')}</div><div>{field('company', 'Empresa')}</div></div>"
                f"{field('location', 'Ubicación publicada')}{field('jd', 'Descripción', 'textarea')}</fieldset>")
    return (f"<div class=intake data-intake><form method=post action=/capturar data-intake-form>{_hidden(csrf)}"
            f"<label for={prefix}-text>Pega el enlace o el texto de la vacante</label>"
            f"<textarea id={prefix}-text name=texto required autofocus{attrs}>{_e(text)}</textarea>"
            f"{_field_note(f'{prefix}-text', main_reason)}"
            f"<p class=hint data-linkedin{'' if linkedin else ' hidden'}>LinkedIn nunca se abre: buscamos la vacante en su bolsa oficial.</p>"
            f"{more}<div class=row><button class=p>Mandar a Hunter</button></div></form></div>")


DELTA_ES = {"warm_path_bonus": "Contacto en la empresa", "brand_gate": "Empresa preferida",
            "adjacent_lane_cap": "Puesto afín: requiere una referencia"}


def criteria_data(res):
    """What `criteria_html` draws, as data: the section's title, one (label, points, maximum, shown points, shown
    maximum) per criterion, the quotes that back a model reading's points and its notes."""
    fit = res.get("fit") or {}
    quotes, notes = [], []
    shown = round  # the rules' points show rounded; the model's keep their decimals, as /vacante shows them
    if fit.get("status") == "ok":
        shown = _fmt
        got = fit["criteria"]
        top = fit.get("maxima") or evaluator.POINTS
        rows = [(evaluator.CRITERION_ES[name] + (f" · {got[name]['level']}" if name in got else ""),
                 float((got.get(name) or {}).get("points", 0)), float(top[name])) for name in evaluator.POINTS]
        quotes = [(evaluator.CRITERION_ES[n], got[n]["quote"]) for n in evaluator.POINTS if n in got and got[n]["quote"]]
        if fit.get("no_lists"):
            notes.append("Tu perfil no tiene listas: Rol, Fortalezas y Aprendizaje se calificaron con los puestos, habilidades y sectores de tu perfil.")
        title = "Encaje según la lectura"
    else:
        fr, dm = res.get("fractions") or {}, res.get("dim_max") or triage.DIM_MAX
        rows = [(DIM_ES[d], float(fr.get(d, 0)), float(dm[d])) for d in triage.DIMENSIONS]
        title = "Encaje con tus preferencias"
    return title, [(label, points, most, shown(points), shown(most)) for label, points, most in rows], quotes, notes


def criteria_html(res):
    """Each criterion's points out of its maximum, as rows. A criterion under half of its maximum takes the caution tone."""
    title, rows, quotes, notes = criteria_data(res)
    cited = [f"<li><b>{label}</b>: «{_e(quote)}»</li>" for label, quote in quotes]
    extra = f"<ul class=hint>{''.join(cited)}</ul>" if cited else ""
    extra += "".join(f"<p class=hint>{note}</p>" for note in notes)
    out = []
    for label, points, most, got, top in rows:
        pct = max(0.0, min(100.0, 100.0 * points / most)) if most else 0.0
        weak = points < most / 2
        out.append(f"<span>{_e(label)}</span><div class=bar><i{' class=is-warn' if weak else ''} style=\"width:{pct:.0f}%\"></i></div>"
                   f"<span class=\"num{' ojo' if weak else ''}\">{got} de {top}</span>")
    return f"<p class=eyebrow>{title}</p><div class=criteria>{''.join(out)}</div>{extra}"


def rules_details_html(res):
    rows = []
    maxima = res.get("dim_max") or triage.DIM_MAX
    for key in triage.DIMENSIONS:
        points = round((res.get("fractions") or {}).get(key, 0))
        evidence = '; '.join((res.get("evidence") or {}).get(key) or [])
        rows.append(f'<tr><td data-label="Criterio">{DIM_ES[key]}</td><td data-label="Puntos">{points} de {round(maxima[key])}</td>'
                    f'<td data-label="En la vacante">{_e(evidence) if evidence else "Sin coincidencias"}</td></tr>')
    adjustments = ''.join(f'<li>{DELTA_ES.get(d["name"], "Ajuste de tus preferencias")}: {round(d["points"]):+d} puntos</li>' for d in res.get("deltas") or [])
    return ('<table class=review-table><caption>Encaje con tus preferencias</caption><thead><tr><th>Criterio</th><th>Puntos</th><th>En la vacante</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table><p><b>Ajustes de la calificación</b></p><ul>'
            + (adjustments or '<li>Sin ajustes.</li>') + '</ul>')


def _score_class(rec):
    return {"APPLY": "a", "CONSIDER": "c"}.get(rec, "s")


def score_html(res):
    """The score in its square. The tint follows the verdict, which a screen reader hears as a word."""
    rec = res["recommendation"]
    return (f"<span class=\"score {_score_class(rec)}\"><span class=visually-hidden>{_e(REC_ES.get(rec, rec))} </span>"
            f"{_e(_fmt(round(res['final_score'])))}</span>")


def thresholds(res, profiles=()):
    """(consider from, apply from) of the profile that won this score; the defaults when it is not among `profiles`."""
    apply_at, consider = triage._thresholds(next((p for name, p in profiles if name == res.get("profile")), None))
    return consider, apply_at


def _marks(consider, apply_at):
    """The two thresholds as the ruler's marks. A name takes about a third of a phone's track, so it goes on the
    side of its mark where it stays on the track and clear of the other mark; thresholds that leave no such side
    show their numbers alone."""
    low, high = _fmt(consider), _fmt(apply_at)
    if consider >= 36 and apply_at <= 78:
        return (consider, f"considerar {low}", "before"), (apply_at, f"{high} postular", "after")
    if consider >= 36 and apply_at - consider >= 32:
        return (consider, f"considerar {low}", "before"), (apply_at, f"postular {high}", "before")
    return (consider, low, "before"), (apply_at, high, "after")


def score_ruler_html(res, profiles=()):
    """The score on the ruler, with the two lines it is read against: where considering starts and where applying does."""
    consider, apply_at = thresholds(res, profiles)
    score = round(res["final_score"])
    tone = {"APPLY": "", "CONSIDER": "warn"}.get(res["recommendation"], "off")
    return ruler_html(score, f"{score} de 100; considerar desde {_fmt(consider)}, postular desde {_fmt(apply_at)}",
                      marks=_marks(consider, apply_at), here="", tone=tone)


def adjustment_names(res):
    """What the app changed after the criteria, named in plain text: the points it added to or took from their sum,
    so the rows and the score above them agree, and a related role's cap, which holds the verdict at considerar
    without moving a point. Empty when no adjustment changed the score or the verdict."""
    named = []
    for d in res.get("deltas") or []:
        label = DELTA_ES.get(d["name"], "Ajuste de tus preferencias")
        if round(d["points"]):
            named.append(f"{label} {round(d['points']):+d}")
        elif d["name"] == "adjacent_lane_cap":
            named.append(label)
    return named


def adjustments_html(res):
    """`adjustment_names` as the hint under the criteria; nothing when there are none."""
    named = adjustment_names(res)
    return f"<p class=hint>Ajustes: {' · '.join(_e(n) for n in named)}</p>" if named else ""


def verdict_head_html(res, profiles=()):
    """The top of the verdict: the score with «de 100» and where it came from beside it, its verdict as a state and
    the ruler with the thresholds."""
    return (f"<div class=verdict><p class=verdict-num>{_e(_fmt(round(res['final_score'])))}</p>"
            f"<span class=hint>de 100 · {_e(fit_ui.source_short(res))}</span>{verdict_chip_html(res)}</div>"
            f"{score_ruler_html(res, profiles)}")


def verdict_chip_html(res):
    rec = res["recommendation"]
    # The verdict is a state: postular reads as bien, considerar as ojo; one that does not pass stays neutral.
    state = {"APPLY": "chip is-ok", "CONSIDER": "chip is-warn"}.get(rec, "chip")
    return f"<span class=\"{state}\">{_e(REC_ES.get(rec, rec))}</span>"


def verdict_badge_html(res):
    """The verdict as its state chip and where the score came from, for a place that shows the score in its own
    square: «de 100» belongs beside the number, so it is left out here."""
    return f"{verdict_chip_html(res)}<span class=hint>{_e(fit_ui.source_short(res))}</span>"


def role_ref(key):
    """A role's short name in each request: keys can be long and a closing page's request must fit 64 KiB."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


WORKPLACE_ES = {"remote": "Remoto", "hybrid": "Híbrido", "on-site": "Presencial"}


def posting_text(row):
    """The posting's saved JD.md, header included; empty when the file is gone (the card is drawn without it)."""
    try:
        with open(row["jd_path"], encoding="utf-8", errors="replace") as f:
            return f.read()
    except (OSError, KeyError, TypeError):
        return ""


def _header_field(header, label):
    m = re.search(r"^- \*\*" + re.escape(label) + r":\*\* (.*)$", header, re.M)
    return m.group(1).strip() if m else ""


def _modality(row, header):
    published = (row.get("type") or "").strip().lower()
    if published in WORKPLACE_ES:
        return WORKPLACE_ES[published]
    head = _header_field(header, "Workplace").lower()
    if head.startswith("remote"):
        return WORKPLACE_ES["remote"]
    if head.startswith("hybrid"):
        return WORKPLACE_ES["hybrid"]
    if head.startswith("on-site") or head.startswith("on site") or head.startswith("onsite"):
        return WORKPLACE_ES["on-site"]
    return ""


def _salary(header, body):
    """The posting's published compensation field; failing that, the body's pay only when facts reads exactly one
    amount there (several mentions stay out, so a bonus or stipend is never shown as the salary)."""
    said = _header_field(header, "Compensation (published)")
    if said.lower() in {"", "not published", "not disclosed", "n/a"}:
        said = ""
    if said:
        return said
    one = "sueldo publicado: "
    found = facts.salary(body)
    return found[len(one):] if found.startswith(one) else ""


def _snippet(body, limit=240):
    """What the role does, in the posting's own words: its opening, cut at a sentence or a word within two lines."""
    text = " ".join((body or "").split())
    if not text or text.startswith("(empty description)"):
        return ""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if end >= limit // 2:
        return cut[:end + 1]
    space = cut.rfind(" ")
    return (cut[:space] if space > 0 else cut).rstrip(",;:") + "…"


def posting_meta(row, text):
    """The deck card's two muted lines (company · place, then modality · pay, only what the posting gives) and its
    two-line snippet, both read from the role's row and its saved posting."""
    if "\n---\n" in text:
        header, body = text.split("\n---\n", 1)
    else:
        header, body = "", text
    place = row.get("location") or _header_field(header, "Location")
    if place.lower() in {"not published", ""}:
        place = ""
    head = [x for x in (row.get("company"), place) if x]
    extra = [x for x in (_modality(row, header), _salary(header, body)) if x]
    # Without a place, the modality shares the first line with the company (one middle dot); anything left,
    # such as the pay, goes on the second line.
    if not place and head and extra:
        head.append(extra.pop(0))
    lines = [" · ".join(head)] if head else []
    if extra:
        lines.append(" · ".join(extra))
    return "\n".join(lines), _snippet(body)


def verdict_html(res, profiles=()):
    """The verdict header a case and a role's page share: the score, its verdict as a state, where it came from,
    the ruler with the thresholds, the criteria with their points and the adjustments on top of them."""
    return verdict_head_html(res, profiles) + criteria_html(res) + adjustments_html(res)


def verdict_summary_html(res):
    """One line for a role already chosen for Postular in the home's case: score, verdict and the first caution, above
    the full verdict header in its fold «Por qué la elegiste»."""
    rec = res["recommendation"]
    state = {"APPLY": "chip is-ok", "CONSIDER": "chip is-warn"}.get(rec, "chip")
    _, caution = why_parts(res)
    ojo = f' · <span class=ojo>Ojo: {_e(caution)}</span>' if caution else ""
    return (f'<p class=verdict-line><b>{_e(_fmt(round(res["final_score"])))}</b> · '
            f'<span class="{state}">{_e(REC_ES.get(rec, rec))}</span>{ojo}</p>')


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


def _chips(r, res, today, new=True):
    """What a case says beside its verdict: a model reading's source when there is one, the profile, the source,
    the posting's age or what its site said, and who you know there; a rules score gets its quiet line in
    `case_html` instead."""
    chips = []
    if res.get("profile"):
        chips.append(ui_text.profile(res["profile"]))
    source = fit_ui.source_text(res, r.get("key"))
    if not source.startswith("Puntaje por reglas"):
        chips.append(source)
    chips.append(r["source_es"])
    if r.get("captured"):
        chips.append("la mandaste tú")
    people = r.get("contacts") or []
    people_chip = (f"Conoces a {len(people)} · {people[0]['name']}"
                   + (f" ({people[0]['position']})" if people[0].get("position") else "")) if people else ""
    return ("".join(f"<span class=chip>{_e(c)}</span>" for c in chips) + posting_chip(r)
            + (f"<span class=chip>{_e(people_chip)}</span>" if people_chip else "")
            + (NEW_CHIP if new and is_new(r, today) else ""))


def _rules_fit(res):
    """(the two criteria that fit best, the weakest one when it is under half of its maximum) by the rules."""
    fr, mx = res.get("fractions") or {}, res.get("dim_max") or triage.DIM_MAX
    dims = sorted(triage.DIMENSIONS, key=lambda k: fr.get(k, 0) / (mx.get(k) or 1), reverse=True)
    weak = dims[-1]
    return (" y ".join(DIM_ES[k].lower() for k in dims[:2]),
            DIM_ES[weak].lower() if fr.get(weak, 0) < (mx.get(weak) or 1) / 2 else "")


def short_why(res):
    """A card's one line: what fits best and the weakest point. The whole case is one tap away."""
    status = (res.get("fit") or {}).get("status")
    if status == "filtered":
        return fit_ui.why(res)
    if status == "ok":
        items = fit_ui.against(res)["items"]
        against = (f"En contra: {_e(items[0]['brief'])}." if items else "La lectura no encontró nada en contra.")
        return f"<p class=why>Puntaje de la lectura del modelo. {against}</p>"
    best, weak = _rules_fit(res)
    ojo = f" <span class=ojo>Ojo: {_e(weak)}.</span>" if weak else ""
    return f"<p class=why>Encaja por {_e(best)}.{ojo}</p>"


def why_parts(res):
    """A row's reason and its caution, as plain text; either may be empty."""
    status = (res.get("fit") or {}).get("status")
    if status in ("ok", "filtered"):
        items = fit_ui.against(res)["items"]
        reason = "" if status == "filtered" else "Lectura del modelo" if items else "La lectura no encontró nada en contra"
        return reason, items[0]["brief"] if items else ""
    best, weak = _rules_fit(res)
    return f"Encaja por {best}", weak


def caution_label(res):
    """The first caution of a model reading in Hunter's own words (a criterion's name and level), never the model's reason
    or a quote; empty without a reading or an item."""
    if (res.get("fit") or {}).get("status") not in ("ok", "filtered"):
        return ""
    items = fit_ui.against(res)["items"]
    return items[0].get("label") or items[0]["brief"] if items else ""


def gate_sentence(r):
    """What stands between a role and Postular, in a sentence; empty when nothing does. The gate's own hint and the
    deck's spring-back say the same words, with the cause `ui_text` gives: a related role or the threshold."""
    res = r["result"]
    rec = res["recommendation"]
    if rec == "SKIP":
        return "No pasa tu puntaje mínimo. Revisa el desglose o ajusta tu perfil."
    if rec != "CONSIDER":
        return ""
    if r.get("ref_state") == "confirmed":
        return ui_text.referral_confirmed(res)
    need = ui_text.referral_requirement(res)
    if r.get("ref_state") == "sent":
        return f"Pediste una referencia y estás esperando respuesta. {need}"
    return f"{need} Una referencia nunca anula los descalificadores duros."


def notice_html(deck=False):
    """The notice the deck, Todas' case and the role page share: what was decided, its undo, and why asked after.
    Only the deck handles Z, so only its undo advertises the shortcut."""
    reasons = "".join(f"<option>{_e(x)}</option>" for x in workflow.DISCARD_REASONS)
    shortcut = " aria-keyshortcuts=z" if deck else ""
    return ("<div class=deck-notice role=status aria-live=polite><span class=deck-say></span>"
            "<label class=\"hint deck-why\" hidden>¿Por qué? (opcional)<select><option value='' selected>Sin indicar</option>"
            f"{reasons}</select></label>"
            "<label class=\"hint deck-when\" hidden>¿Cuándo vuelve?<select><option value='' selected>En 7 días</option>"
            "<option value=3>En 3 días</option><option value=14>En 14 días</option>"
            "<option value=27>En 27 días</option></select></label>"
            f"<button type=button class=t data-undo hidden{shortcut}>Deshacer</button>"
            "<a class=deck-open hidden>Abrir ahora</a><a class=deck-recover hidden>Retomar la preparación</a></div>")


REASON = ("<label class=hint>Razón de una línea (obligatoria; sale en la carta del domingo)"
          "<input name=motivo maxlength=140></label>")


def _anyway(same):
    """«Postular de todos modos»: the person's own way past a SKIP verdict, or a CONSIDER one without a confirmed
    referral. Folded and never filled, so the gate's own step stays the one in sight; `contra` tells the server
    (decision.decide) the Postular goes against the verdict on purpose."""
    guard = f"<p class=warn>{_e(grouping.warning(same))}</p>{SAME_CONFIRM}" if same else ""
    return ("<details class=anyway><summary>Postular de todos modos</summary>"
            "<p class=hint>Hunter no la recomienda. Si postulas igual, queda anotado con tu razón.</p>"
            f"{guard}{REASON}<input type=hidden name=contra value=1>"
            "<button name=d value=aplicar>Postular de todos modos</button></details>")


def _gate(r, csrf, back):
    """A decision's buttons behind their gates: the one filled button is Postular, or the step that unlocks it."""
    res, k = r["result"], urllib.parse.quote(r["key"], safe="")
    rec = res["recommendation"]
    ask = f'<a class="btn p" href="/mensaje?k={k}&amp;tipo=referral">Pedir referencia</a>'
    later = "<button name=d value=despues formnovalidate>En 7 días</button>"
    drop = "<button name=d value=descartar formnovalidate>Descartar</button>"
    sentence = _e(gate_sentence(r))
    same = r.get("same")
    anyway = ""
    if rec == "SKIP":
        hint = f"<p class=warn>{sentence}</p>"
        buttons, after, anyway = drop, "<a href=/perfil>Ajustar mi perfil</a>", _anyway(same)
    elif rec == "CONSIDER" and r.get("ref_state") == "confirmed":
        hint = f"<p class=hint>{sentence}</p>"
        buttons = REASON + "<button name=d value=aplicar class=p>Postular con referencia</button>" + later + drop
        after = ""
    elif rec == "CONSIDER":
        hint = f"<p class=hint>{sentence}</p>"
        buttons, after = ("" if r.get("ref_state") == "sent" else ask) + later + drop, ""
        anyway = _anyway(same)
    else:
        hint = ""
        buttons, after = "<button name=d value=aplicar class=p>Postular</button>" + later + drop, ""
    if same and "value=aplicar" in buttons:
        # Soft guard: the person confirms here; nothing is blocked or sent.
        hint = f"<p class=warn>{_e(grouping.warning(same))}</p>" + hint
        buttons = SAME_CONFIRM + buttons
    form = (f"<form class=btns method=post action=/disposicion>{_hidden(csrf, k=r['key'], volver=back)}{buttons}"
            f"{anyway}</form>")
    return hint + form + after


SAME_CONFIRM = ("<label class=confirm><input type=checkbox name=misma_empresa value=1 required> "
                "Sí, postular también a esta</label>")


def posting_chip(r):
    """How long the role's posting has been up, or what its site said, as a chip (`expiry.status`); a warning when it
    may be closed or its site no longer publishes it. Empty when there is nothing to say."""
    posting = r.get("posting") or {}
    if not posting.get("text"):
        return ""
    return f"<span class=\"chip{' is-warn' if posting.get('warn') else ''}\">{_e(posting['text'])}</span>"


def same_badge(r):
    return f"<span class=\"chip is-warn\">{_e(grouping.badge(r['same']))}</span>" if r.get("same") else ""


def row_html(r, today, href, chosen="", new=True):
    """A role as one row of Decidir's list: its score, its title, then company, city, the reason and the caution.

    The whole row is the link that opens its case. `chosen` is "current" for the role the person picked and
    "default" for the one the list shows a case for on its own.
    """
    res = r["result"]
    reason, caution = why_parts(res)
    where = " · ".join(_e(x) for x in (r.get("company"), r.get("location")) if x)
    why = f"<span>{_e(reason)}.</span>" if reason else ""
    ojo = f"<span class=ojo>Ojo: {_e(caution)}.</span>" if caution else ""
    # The list keeps only the warning; the age itself waits in the case.
    marks = (NEW_CHIP if new and is_new(r, today) else "") + same_badge(r) + (posting_chip(r) if (r.get("posting") or {}).get("warn") else "")
    state = {"current": "class=item aria-current=true", "default": "class=\"item on\""}.get(chosen, "class=item")
    return (f"<a {state} href=\"{href}\" data-row>{score_html(res)}"
            f"<span class=item-main><span class=item-t><span>{_e(r.get('title') or '(sin título)')}</span>{marks}</span>"
            f"<span class=item-s><span>{where}</span>{why}{ojo}</span></span></a>")


def case_html(r, csrf, today, back, *, profiles=(), jd="", follow="", close=True, new=True, extra="", prepared=""):
    """A role's whole case: the pane beside the list on the desktop, a sheet over it on the phone.

    `jd` is the posting's text and `follow` the role's «Referencias y seguimiento», both folded. `close` draws the
    way back to the list, which a case the person did not ask for has no use for. `new` is the list's: where
    every role is new, none is marked. `extra` is a block drawn under the folds (the request box). `prepared` is the
    role's finished case (caso_ui.block), drawn under the verdict and the gate it leads to.
    """
    res = r["result"]
    k = urllib.parse.quote(r["key"], safe="")
    where = " · ".join(x for x in (r.get("company"), r.get("location")) if x)
    kind = r.get("type") or ""
    name = " — ".join(x for x in (r.get("company"), r.get("title")) if x)
    try:
        variant = f"<p class=hint>Si postulas: variante {_e(applications.variant(r, res))}, según tu perfil.</p>"
    except ValueError as exc:
        variant = f"<p class=warn>{_e(exc)}</p>"
    closer = f"<a class=btn href=\"{_e(back)}\" data-close-case>Cerrar</a>" if close else ""
    quotes = fit_ui.quotes(res)
    posting = (f"<details class=fold><summary>Descripción del puesto{', con las citas marcadas' if quotes else ''}</summary>"
               f"<pre>{fit_ui.mark_quotes(jd, quotes)}</pre></details>" if jd else "")
    people = contacts_html(r) + _signals(r.get("li") or {}) + follow
    disp = (f" data-disp data-k=\"{_e(r['key'])}\" data-ref=\"{role_ref(r['key'])}\" data-name=\"{_e(name)}\""
            " data-wait=8000")
    return (f"<a class=case-dim href=\"{_e(back)}\" tabindex=-1 aria-hidden=true></a>"
            f"<section class=case id=caso tabindex=-1 aria-labelledby=caso-t{disp}>"
            f"<div class=sheet-head><div><h2 id=caso-t>{_e(r.get('title') or '(sin título)')}</h2>"
            f"<div class=co>{_e(where)}</div>" + (f"<p class=hint>{_e(kind)}</p>" if kind else "") + f"</div>{closer}</div>"
            f"{verdict_html(res, profiles)}{fit_ui.why(res) or ''}"
            + ("<p class=hint>Puntaje por reglas.</p>" if fit_ui.source_text(res, r.get("key")).startswith("Puntaje por reglas") else "")
            + f"<div class=chips>{_chips(r, res, today, new)}{same_badge(r)}</div>"
            f"<div class=actions>{_gate(r, csrf, back)}{notice_html()}{variant}</div>{prepared}{posting}"
            + (f"<details class=fold><summary>Referencias y seguimiento</summary>{people}</details>" if people else "")
            + extra + f"<p><a href=\"/vacante?k={k}\">Abrir la vacante completa</a></p></section>")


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


def second_box_html(csrf, budget=None):
    """Lo que busco: the on/off switch, what leaves the Mac, this month's spend and the key status."""
    on = second_reader.enabled()
    use = second_reader.month_usage()
    budget = budget or second_reader.shown_usage()
    sel = second_reader.selection("calificacion")
    company = providers.PROVIDERS[sel["provider"]]["company"]
    key, when = second_reader.key_status(sel["provider"])
    last_error = second_reader.last_error()
    failed = f", {ui_text.n(use['failed'], 'consulta fallida', 'consultas fallidas')}" if use["failed"] else ""
    unpriced = (f" Sin precio conocido para {ui_text.n(len(use['unpriced']), 'opción', 'opciones')}: solo se cuentan tokens."
                if use["unpriced"] else "")
    warn = {"missing": f"No encontré tu clave de {_e(company)} en el Llavero ({_e(ui_text.date(when))}): por ahora solo reglas. "
                       "Guárdala desde esta misma página.",
            "error": f"No pude leer tu clave de {_e(company)} del Llavero ({_e(ui_text.date(when))}): por ahora solo reglas."}.get(key or "")
    plan = not providers.uses_key(sel["provider"])
    how = ("con tu suscripción de Claude, a través de tu programa Claude Code, sin costo por lectura y dentro del límite de tu plan "
           f"(hasta {second_reader.PLAN_DAILY_READINGS} lecturas al día)" if plan
           else "con tu clave del Llavero, dentro de tu tope diario")
    block = (f"<p class=warn>{_e(claude_code.QUOTA_BLOCK)}</p>" if plan and claude_code.QUOTA_BLOCK else "")
    spend = ("No pude leer tu archivo de presupuesto diario; hasta que se pueda leer no se hará ninguna llamada."
             if budget.get("unreadable") else
             f"Hoy llevas un gasto estimado de {_usd_exact(budget['usd'])} de tu tope de {_usd_exact(budget['limit_usd'])} "
             "(evaluación, preparación de entrevistas y lo que preparas en Por enviar). "
             + _pending_sentence(budget["pending"]))
    return (f"<div class=box><h3>Evaluación de vacantes · {_e(providers.credit(sel['provider']))}</h3>" + block +
            f"<p><b>{'Encendida' if on else 'Apagada'}.</b> {_e(providers.credit(sel['provider']))} lee cada vacante nueva con "
            "descripción, empezando por la más reciente, y califica cinco criterios contra tus perfiles: nivel y sector valen hasta 15 puntos cada uno y los otros "
            "70 se reparten entre rol, fortalezas y aprendizaje según los pesos de tu perfil. Claude pone los puntos de cada criterio y cita la línea de la vacante que los respalda; la app "
            "revisa la cita y, si no la encuentra, ese criterio cuenta 0, y suma los criterios verificados. El lugar y el sueldo los compara la app en tu Mac y nunca salen. Solo sale del Mac "
            f"la descripción de la vacante y lo que dicen tus perfiles sobre puestos, nivel, habilidades, sectores, listas de encaje (lo que marcas con * va como «principal») y tu punto ideal de trabajo nuevo, que recibe "
            f"{_e(company)} {how}; nunca tu CV, contactos, notas ni grabaciones. Cada vacante se lee una vez: se vuelve a pedir "
            "sola en la siguiente búsqueda si cambian su descripción, tus perfiles o el modelo. Sin lectura, cuentan las "
            "reglas por palabras clave y la pantalla lo dice.</p>"
            f"<p>{spend}</p>"
            + f"<p>Este mes, entre todos los modelos (evaluación, preparación, borradores y revisión de entrevistas): "
            f"{ui_text.n(use['calls'], 'consulta', 'consultas')} · "
            f"gasto estimado <b>{_usd_exact(use['usd'])}</b>{failed}. "
            f"{unpriced}</p>"
            + (f"<p class=warn>{warn}</p>" if warn and on else "")
            + (f"<p class=warn>Último error ({_e(ui_text.date(last_error.get('at')))}): "
               f"{_e(second_reader.error_message(last_error))}</p>" if last_error else "")
            + f"<p class=hint>{consent_ui.cap_line(budget)}</p>"
            + ("" if on else f"<form method=post action=/perfil/segundo-lector class=row>{_hidden(csrf, estado='on')}"
                              "<button>Encender la evaluación</button>"
                              "<span class=hint>Apagada: solo reglas por palabras clave.</span></form>")
            + "</div>")


# Staged setting modelos_anteriores: "plegados" keeps the older generation folded in the options, "visibles" opens it.
OLDER_FOLDED = True
# (group, title, warning chip, provider whose conditions the group shows): older models are all Anthropic's.
GROUPS = (("claude_plan", "Tu suscripción de Claude", "", "claude_plan"),
          ("anthropic", "Anthropic · EE. UU.", "", "anthropic"),
          ("deepseek", "DeepSeek · China", "Tus textos se guardan en China", "deepseek"),
          ("older", "Anteriores", "", "anthropic"))


def _group(model):
    """The option group of a model; a model outside the catalog (an environment override) belongs to none."""
    if providers.successor(model):
        return "older"
    return next((p for p, i in providers.PROVIDERS.items() if model in i["models"]), None)


def _chip(text, kind=""):
    return f"<span class='chip{' is-' + kind if kind else ''}'>{_e(text)}</span>"


def _cost(use, provider, model):
    if providers.USES[use].get("unmeasured"):
        return "sin medir"  # a figure from assumed sizes would read as a measurement
    return "en tu plan" if provider == "claude_plan" else ui_text.cents(providers.estimate(use, provider, model))


def _fine_print(use, model):
    """What a model's row must say before it can be chosen: a 30-day retention requirement and, for the dearest, what a
    case reserves against the daily budget."""
    parts = []
    if model in providers.RETENTION_30_DAYS:
        parts.append("Anthropic guarda 30 días lo que envías.")
    if "uses" in providers.CATALOG[model]:
        reserve = providers.case_reserve(model)
        if reserve is not None:
            daily = second_reader.DEFAULT_DAILY_USD
            parts.append(f"Un caso reserva cerca de US${reserve:.2f} frente al presupuesto diario de US${daily:.2f}; "
                         "nunca es modelo de fábrica.")
    return " ".join(parts)


def _option(use, provider, model, chosen):
    info = providers.CATALOG[model]
    factory = " " + _chip("De fábrica") if second_reader.factory_model(use) == model and provider == "anthropic" else ""
    return (f"<label class=opt><input type=radio name=opcion value=\"{_e(provider)}|{_e(model)}\""
            f"{' checked' if chosen else ''}><span class=opt-t><b>{_e(info['name'])}</b> · {_e(info['tag'])}{factory}</span>"
            f"<span class=opt-c>{_e(_cost(use, provider, model))}</span>"
            f"<span class='opt-l hint'>{_e((info['line'] + ' ' + _fine_print(use, model)).strip())}</span></label>")


def _options(use, sel):
    out = []
    for group, title, warn, owner in GROUPS:
        models = [(p, m) for p, i in providers.PROVIDERS.items() if providers.accepts(p, use)
                  for m in i["models"] if _group(m) == group and providers.offers(p, m, use)]
        if not models:
            continue
        body = "".join(_option(use, p, m, (p, m) == (sel["provider"], sel["model"])) for p, m in models)
        head = f"<div class=og>{_e(title)}{' ' + _chip(warn, 'warn') if warn else ''}</div>"
        head += f"<p class=hint>{_e(providers.PROVIDERS[owner]['policy'])}</p>"
        if group == "older":
            opened = not OLDER_FOLDED or _group(sel["model"]) == "older"
            out.append(f"<details class=older{' open' if opened else ''}><summary>"
                       f"{_e(ui_text.n(len(models), 'modelo anterior', 'modelos anteriores'))}</summary>{head}{body}</details>")
        else:
            out.append(head + body)
    return "".join(out)


def models_box_html(csrf, budget=None):
    """Claude y gastos: one row per use with its model, tradeoff and cost; «Cambiar» opens the grouped options."""
    uses = []
    for use, meta in providers.USES.items():
        sel = second_reader.selection(use)
        info = providers.CATALOG.get(sel["model"], {})  # empty for a model set only through the environment
        chosen = providers.PROVIDERS[sel["provider"]]
        flag = " " + _chip("China", "warn") if sel["provider"] == "deepseek" else ""
        newer = providers.successor(sel["model"])
        upgrade = (f"<p class=hint>{_e(providers.model_name(newer))}, más nuevo, cuesta "
                   f"{_e(ui_text.cents(providers.estimate(use, 'anthropic', newer)))} {_e(meta['unit'])}.</p>" if newer and not meta.get("unmeasured") else "")
        uses.append(
            f"<div class=mrow><div class=mhead><div class=mwho><b>{_e(meta['name'])}</b><span class=hint>{_e(meta['does'])}</span></div>"
            f"<div class=mnow><b>{_e(providers.model_name(sel['model']))}</b>{flag}<span class=hint>{_e(info.get('tag', ''))}</span></div>"
            f"<div class=mcost>{_e(_cost(use, sel['provider'], sel['model']))}"
            f"<span class=hint>{_e(meta['unit'])}</span></div><div class=mstate>{consent_ui.state_chip(use)}</div></div>"
            f"{consent_ui.consent_line(use, sel['provider'])}{upgrade}"
            f"<div class=mfoot>{consent_ui.switch_html(csrf, use)}<details class=mchange><summary>Cambiar</summary><form method=post action=/perfil/modelo>{_hidden(csrf, uso=use)}"
            f"<div class=opts role=radiogroup aria-label=\"Modelo para {_e(meta['name'])}\">{_options(use, sel)}</div>"
            f"<div class=row><button class=t>Guardar</button></div></form></details>"
            + (f"<form method=post action=/perfil/modelo>{_hidden(csrf, uso=use, apagar_voz=1)}"
               "<div class=row><button>Apagar la voz de Hunter</button><span class=hint>Hunter sigue con las preguntas fijas y "
               "no envía nada; tu memoria no se toca.</span></div></form>" if use == "perfil" and voz.any_activated() else "")
            + (f"<form method=post action=/perfil/modelo>{_hidden(csrf, uso=use, apagar_agente=1)}"
               "<div class=row><button>Apagar el agente de las tarjetas</button><span class=hint>Las tarjetas dejan de "
               "ofrecer la caja de peticiones y no se envía nada; tus datos no se tocan.</span></div></form>"
               if use == copiloto.USE and agente_tarjeta.any_activated() else "")
            + (f"<form method=post action=/perfil/modelo>{_hidden(csrf, uso=use, apagar_negociacion=1)}"
               "<div class=row><button>Apagar la redacción de la contraoferta</button><span class=hint>Hunter sigue con la "
               "plantilla y no envía nada; tus ofertas y términos no se tocan.</span></div></form>"
               if use == negociacion_ai.USE and negociacion_ai.any_activated() else "")
            + (f"<form method=post action=/perfil/modelo>{_hidden(csrf, uso=use, apagar_formulario=1)}"
               "<div class=row><button>Apagar el agente del formulario</button><span class=hint>La ventana de Hunter llena solo "
               "con las reglas y no se envía nada; tus datos no se tocan.</span></div></form>"
               if use == agente_formulario.USE and agente_formulario.any_activated() else "")
            + (f"<form method=post action=/perfil/modelo>{_hidden(csrf, uso=use, apagar_correo=1)}"
               "<div class=row><button>Apagar la lectura del correo</button><span class=hint>Hunter sigue con sus reglas y "
               "no envía nada; tus correos y avisos no se tocan.</span></div></form>"
               if use == mail_llm.USE and mail_llm.any_activated() else "")
            + f"<details class=msend><summary>Qué se envía</summary><p class=hint>Lo recibe <b>{_e(chosen['company'])}</b>. "
            f"{_e(chosen['policy'])}</p></details></div></div>")
    keys = []
    for p, info in providers.PROVIDERS.items():
        if not providers.uses_key(p):
            continue
        status, when = second_reader.key_status(p)
        saved = second_reader.key_saved_at(p)
        estado = [f"guardada desde la app el {_e(ui_text.date(saved))}"] if saved else []
        extra = {"missing": f"la última consulta no la encontró en el Llavero ({_e(ui_text.date(when))})",
                 "error": f"la última consulta no pudo leerla ({_e(ui_text.date(when))})",
                 "ok": "la última consulta la usó sin problema"}.get(status or "")
        if extra:
            estado.append(extra)
        hint = " · ".join(estado) or "todavía no registrada"
        keys.append(f"<form method=post action=/perfil/clave>{_hidden(csrf, proveedor=p)}"
                    f"<label>Clave de {_e(info['company'])} <span class=hint>{hint}</span></label>"
                    f"<input type=password name=clave autocomplete=off>"
                    f"<div class=row><button>Guardar clave</button><button name=borrar value=1>Borrar</button>"
                    f"<span class=hint>Queda en tu Llavero; nunca en un archivo.</span></div></form>")
    budget = budget or second_reader.shown_usage()
    return ("<div class='box models'><h3>Modelos de IA</h3>"
            + consent_ui.cap_html(csrf, budget) +
            "<p class=hint>Cada fila dice quién recibe tus datos, qué lee, cuánto cuesta y si está encendida. "
            "¢ = centavos de dólar, estimados por cada vez. "
            "Por defecto todo sigue con Anthropic; cada uso puede ir con otra empresa.</p>"
            + "".join(uses) + "</div>"
            + "<details class=box><summary>Claves de Anthropic y DeepSeek</summary>" + "".join(keys) + "</details>")
