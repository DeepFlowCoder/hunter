"""Decidir's map: role fit against learning, in four quadrants. Presentation only; it never changes a score.

X is the role fit, the evaluation's role and strengths points over their maxima (which carry the profile's own
weights). Y is its learning points over their maximum. Both are 0-100. Only roles with a verified evaluation (fit
status "ok") have those numbers; every other role stays off the map and the page says how many.

The map holds the roles still to decide (Decidir's list) and the ones the
person already decided, so it keeps its shape once the list is empty. A role
to decide is a circle and opens its case in Decidir; a decided one is a square
and opens the role's own page, since its case has left Decidir.

The quadrant lines sit at the middle of each scale (50), not at the medians:
a fixed line means a role keeps its quadrant from one day to the next, while
medians would move whenever roles arrive or leave. 50 on X means half the
points for what the person wants to do with their strengths; 50 on Y means half
of the learning points the profile can give.

Only the best roles of «Ve por ella» carry a name (the farthest into that corner), not the highest final scores.
A quadrant is a link (`?cuadrante=`) that chooses it and shows its list beside the plot, one list at a time; a dot is a
link to its case. With the page script (SCRIPT) the same quadrant links choose in place, and a click or tap on a dot marks
it, chooses its quadrant, highlights its row and opens a small card with «Abrir el caso» instead of leaving; pointing at
a dot shows its name. Decided squares are dimmed and a switch, «Mostrar decididas», hides them, in CSS. The legend sits
beside the plot.

Point size is the published salary's midpoint over the winning profile's
minimum (comp.hard_floor), when both are known, compared as written, like the
salary filter does. A circle's color is the recommendation, grey at companies
where the person already applied; a square's is the decision. A ring marks a
contact who could refer.
"""
import html
import urllib.parse

try:
    import pipeline_db
    import role_fit
    import triage
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import pipeline_db, role_fit, triage

LINE = 50
QUADRANTS = (("tr", "Ve por ella", "Encaja con el rol y te hace crecer."),
             ("br", "Buena, sin crecer", "Encaja con el rol, aprendes poco."),
             ("tl", "Apuesta de aprendizaje", "Creces mucho, encaja menos con el rol."),
             ("bl", "Déjala pasar", "Encaja poco y aprendes poco."))
STATUS_ES = {"a": "Postular", "c": "Considerar", "s": "No pasa, la mandaste tú", "g": "Ya postulaste en esa empresa",
             "y": "Decidiste postular", "p": "En pausa", "x": "Descartada"}
DECIDED = ("y", "p", "x")
LISTED = 10  # rows of a quadrant's list shown at once; the rest wait in a fold, so the page stays short
LABELS = 3  # direct labels: only the best few of «Ve por ella», so the cloud stays readable at 360 px


def e(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def salary_ratio(jd_text, profile):
    """Published salary midpoint over the profile's minimum, or None when either is unknown."""
    floor = float(((profile or {}).get("comp") or {}).get("hard_floor", 0) or 0)
    amounts = triage._comparable_amounts(profile, jd_text or "")
    if not floor or not amounts:
        return None
    return (min(amounts) + max(amounts)) / 2.0 / floor


def axes(res):
    """(role fit, learning) on 0-100 from a verified fit reading, or None without one."""
    fit = (res or {}).get("fit") or {}
    if fit.get("status") != "ok" or not isinstance(fit.get("parts"), dict):
        return None
    parts, w = fit["parts"], fit.get("maxima") or role_fit.DEFAULT_WEIGHTS
    total = (w.get("role") or 0) + (w.get("strengths") or 0)
    x = ((w.get("role") or 0) * parts.get("role", 0) + (w.get("strengths") or 0) * parts.get("strengths", 0)) / total \
        if total else (parts.get("role", 0) + parts.get("strengths", 0)) / 2
    clamp = lambda v: max(0.0, min(100.0, 100.0 * float(v)))  # noqa: E731
    return round(clamp(x), 1), round(clamp(parts.get("learning", 0)), 1)


def decision(status):
    """The person's decision about a role, from its status now: "y" they chose to apply (every later stage, closed
    ones too), "p" paused, "x" discarded. None when no decision of theirs stands: still to decide, or closed by the
    app before one (Expired)."""
    status = status or ""
    if status == "Skipped":
        return "x"
    if status in pipeline_db.PARKED:
        return "p"
    if status in pipeline_db.ACTIVE or status in ("Withdrawn", "Ghosted") or status.startswith("Rejected"):
        return "y"
    return None


def quadrant(x, y):
    return ("t" if y >= LINE else "b") + ("r" if x >= LINE else "l")


def points(rows, applied, company_key, decided=()):
    """-> (points, roles to decide left off the map, decided roles left off the map).

    `rows` are the roles still to decide, `decided` the ones with a decision (each with its `status`)."""
    out, missing, missing_decided = [], [], []
    marked = [(r, "g" if company_key(r.get("company")) in applied else
               {"APPLY": "a", "CONSIDER": "c"}.get(r["result"]["recommendation"], "s"), missing) for r in rows]
    marked += [(r, decision(r.get("status")), missing_decided) for r in decided]
    for r, status, left in marked:
        xy = axes(r["result"])
        if xy is None:
            left.append(r)
            continue
        out.append({"row": r, "x": xy[0], "y": xy[1], "q": quadrant(*xy), "status": status,
                    "decided": status in DECIDED,
                    "ring": bool(r.get("contacts")) or r.get("ref_state") in ("sent", "confirmed"),
                    "salary": r.get("salary_ratio")})
    return out, missing, missing_decided


def _size(ratio):
    """Dot diameter in px: 8 without a salary; area grows with the salary over the minimum."""
    if ratio is None:
        return 8
    return round(12 * max(0.6, min(3.0, ratio)) ** 0.5)


def html_map(rows, applied, company_key, case_href, fit_on=None, decided=(), selected=None, quad_href=None):
    """The figure, its legend and the chosen quadrant's list (the text alternative).

    `rows` are the roles still to decide, `decided` the ones already decided (core.decided). `selected` is the chosen
    quadrant's code (anything else is «Ve por ella»); `quad_href` gives each quadrant's link."""
    quad_href = quad_href or quad_link("mapa")
    selected = selected if selected in dict.fromkeys(q for q, _, _ in QUADRANTS) else "tr"
    pts, missing, missing_decided = points(rows, applied, company_key, decided)
    if not pts:
        fit_on = role_fit.enabled() if fit_on is None else fit_on
        why = ("Todavía no hay evaluaciones de Claude para las vacantes de esta lista."
               if fit_on else "La evaluación de Claude está apagada, así que ninguna vacante tiene esas dos cifras. "
               "Se enciende en Ajustes → Claude y gastos.")
        return (f"<div class=box><p><b>El mapa usa la evaluación de Claude: rol y fortalezas contra aprendizaje.</b></p>"
                f"<p>{why}</p><p><a href=\"/decidir?vista=todas\">Ver la lista completa</a></p></div>")
    todo = [p for p in pts if not p["decided"]]
    done = [p for p in pts if p["decided"]]
    for n, p in enumerate(pts):
        p["id"] = f"pt{n}"
    by_q = {q: [p for p in pts if p["q"] == q] for q, _, _ in QUADRANTS}
    top = sum(p["q"] == "tr" for p in todo)
    head = ("Ya no te queda ninguna vacante por decidir" if not todo else
            f"Tu única vacante por decidir {'cae' if top else 'no cae'} en «Ve por ella»" if len(todo) == 1 else
            f"{top} de {len(todo)} vacantes por decidir caen en «Ve por ella»" if top else
            f"Ninguna de {len(todo)} vacantes por decidir cae en «Ve por ella»")
    yours = "la que ya decidiste" if len(done) == 1 else f"las {len(done)} que ya decidiste"
    shapes = ("" if not done else f"Los círculos están por decidir; los cuadros son {yours}. " if todo else
              f"Los cuadros son {yours}. ")
    score = lambda p: p["row"]["result"]["final_score"]  # noqa: E731
    # The names go to the best roles of «Ve por ella» still to decide (the farthest into the corner); once none is left,
    # to the best decided ones there.
    pool = [p for p in (todo or done) if p["q"] == "tr"]
    labelled = {id(p) for p in sorted(pool, key=lambda p: (-(p["x"] + p["y"]), -score(p)))[:LABELS]}
    marks = []
    # Decided squares first, so the circles still to decide lie on top of them; within each, the best drawn last.
    for p in sorted(pts, key=lambda p: (not p["decided"], score(p))):
        r = p["row"]
        qname = next(name for q, name, _ in QUADRANTS if q == p["q"])
        salary = (f"sueldo {p['salary']:.1f} veces tu mínimo" if p["salary"] is not None else "sin sueldo publicado")
        state = ("ya decidida: " if p["decided"] else "") + STATUS_ES[p["status"]].lower()
        aria = (f"{r.get('company') or ''} · {r.get('title') or ''}: encaje con el rol {p['x']:.0f}, "
                f"aprendizaje {p['y']:.0f}, {qname}, {state}, {salary}"
                + (", conoces a alguien que puede referirte" if p["ring"] else ""))
        side = " izq" if p["x"] > 60 else ""
        lbl = f"<span class=\"lbl{side}\" aria-hidden=true>{e(r.get('company'))}</span>" if id(p) in labelled else ""
        cls = p["status"] + (" decided" if p["decided"] else "") + (" ring" if p["ring"] else "") \
            + (" top" if id(p) in labelled else "")
        edge = " izq" if p["x"] > 60 else " der" if p["x"] < 40 else ""
        tip = f"<span class=\"tip{edge}\" aria-hidden=true>{e(r.get('company'))} · {e(r.get('title'))}</span>"
        card = (f"data-n=\"{e(r.get('company'))}\" data-t=\"{e(r.get('title'))}\" data-x=\"{p['x']:.0f}\" "
                f"data-y=\"{p['y']:.0f}\" data-s=\"{e(state)}\" data-q=\"{p['q']}\" "
                f"data-o=\"{'Abrir la vacante' if p['decided'] else 'Abrir el caso'}\"")
        marks.append(f"<a class=\"pt {cls}\" href=\"{_href(p, case_href)}\" "
                     f"style=\"left:{p['x']:.1f}%;bottom:{p['y']:.1f}%;--d:{_size(p['salary'])}px\" "
                     f"aria-label=\"{e(aria)}\" id={p['id']} {card}>{lbl}{tip}</a>")
    counts = {}
    for q, _, _ in QUADRANTS:
        n_done = sum(p["decided"] for p in by_q[q])
        counts[q] = " · ".join(([f"{len(by_q[q]) - n_done}" + (" por decidir" if done else "")] if todo else [])
                               + ([f"{n_done} {'decidida' if n_done == 1 else 'decididas'}"] if done else []))
    quads = "".join(
        f"<a class=\"qq {q}{' on' if q == selected else ''}\" href=\"{quad_href(q)}\" data-q=\"{q}\" "
        f"aria-label=\"{e(name)} · {e(counts[q])}\"{' aria-current=true' if q == selected else ''}>"
        f"<span class=qn>{e(name)}</span></a>" for q, name, _ in QUADRANTS)
    ticks = ("<span class=\"tk x0\">0</span><span class=\"tk x5\">50</span><span class=\"tk x1\">100</span>"
             "<span class=\"tk y5\">50</span><span class=\"tk y1\">100</span>")
    keys = []
    if todo:
        keys.append("<span class=qkh>Por decidir</span><span><i class=\"sw a\"></i>Postular</span>"
                    "<span><i class=\"sw c\"></i>Considerar</span><span><i class=\"sw g\"></i>Ya postulaste en esa empresa</span>")
    if done:
        keys.append("<span class=qkh>Ya decididas</span>" + "".join(
            f"<span><i class=\"sw sq {k}\"></i>{e(STATUS_ES[k])}</span>" for k in DECIDED))
    keys[-1] += "<span><i class=\"sw ring\"></i>Conoces a alguien que puede referirte</span>"
    legend = ("".join(f"<p class=qkey>{k}</p>" for k in keys) + "<p class=hint>Punto más grande: sueldo publicado "
              "más alto frente a tu mínimo; punto chico: sin sueldo publicado.</p>")
    lists = []
    for q, name, gloss in QUADRANTS:
        mine = sorted(by_q[q], key=lambda p: (p["decided"], -score(p)))
        items = [
            f"<li data-pt={p['id']}><a href=\"{_href(p, case_href)}\">{e(p['row'].get('company'))} · {e(p['row'].get('title'))}</a> "
            f"<span class=hint>rol {p['x']:.0f} · aprendizaje {p['y']:.0f}"
            f"{' (' + e(STATUS_ES[p['status']].lower()) + ')' if p['status'] == 'g' or p['decided'] else ''}</span></li>"
            for p in mine]
        more = (f"<details class=qmore><summary>Ver {len(items) - LISTED} más</summary><ul>{''.join(items[LISTED:])}</ul></details>"
                if len(items) > LISTED else "")
        body = f"<ul>{''.join(items[:LISTED])}</ul>{more}" if items else "<p class=hint>Ninguna vacante cae aquí.</p>"
        lists.append(f"<section class=qlist data-q=\"{q}\"{'' if q == selected else ' hidden'}>"
                     f"<h2 class=group>{e(name)} · {e(counts[q])}</h2><p class=hint>{e(gloss)}</p>{body}</section>")
    off = (f"<p class=hint>{len(missing)} {'vacante no aparece' if len(missing) == 1 else 'vacantes no aparecen'}: "
           "les falta la evaluación de Claude. Están en <a href=\"/decidir?vista=todas\">Todas</a>.</p>"
           if missing else "")
    n = len(missing_decided)
    off += ("<p class=hint>1 vacante que ya decidiste no aparece: le falta la evaluación de Claude.</p>" if n == 1
            else f"<p class=hint>{n} vacantes que ya decidiste no aparecen: les falta la evaluación de Claude.</p>"
            if n else "")
    hint = "Elige un cuadrante o un punto."
    switch = ("<label class=qswitch><input type=checkbox checked> Mostrar decididas</label>" if done else "")
    return (f"<figure class=qmap aria-labelledby=qmap-t><figcaption><h2 id=qmap-t>{e(head)}</h2>"
            f"<p class=hint>Encaje con el rol (rol y fortalezas, según tus pesos) contra aprendizaje, de 0 a 100. "
            f"Las líneas están a la mitad de cada escala, en {LINE}. {shapes}{hint}</p>"
            f"{switch}</figcaption><div class=qwrap><div class=qplot><span class=qy aria-hidden=true>↑ Aprendizaje</span>"
            f"<div class=qarea>{quads}<span class=\"ql v\"></span><span class=\"ql h\"></span>{''.join(marks)}"
            f"<div class=qcard role=group aria-label=\"Detalle de la vacante\" tabindex=-1 hidden></div></div>"
            f"<div class=qticks aria-hidden=true>{ticks}</div>"
            f"<span class=qx aria-hidden=true>Encaje con el rol →</span></div>"
            f"<div class=qside>{legend}{''.join(lists)}</div></div></figure>{off}")


def _href(p, case_href):
    """A role still to decide opens its case in Decidir; a decided one is no longer there, so it opens its own page."""
    if p["decided"]:
        return f"/vacante?k={urllib.parse.quote(p['row']['key'], safe='')}"
    return case_href(p["row"])


def quad_link(view):
    def href(q):
        return f"/decidir?vista={view}&amp;cuadrante={q}"
    return href


def case_link(view):
    def href(r):
        return f"/decidir?vista={view}&amp;caso={urllib.parse.quote(r['key'], safe='')}#caso"
    return href


CSS = """
.qmap{margin:0 0 var(--sp-3)}.qmap figcaption h2{font:var(--type-section);margin:0 0 2px}
.qplot{position:relative;max-width:560px;margin:var(--sp-2) var(--sp-5) 0 var(--sp-6);padding:var(--sp-5) 0 var(--sp-7)}
.qarea{position:relative;aspect-ratio:1/1;background:var(--card);border-left:1px solid var(--field);
border-bottom:1px solid var(--field)}
.ql{position:absolute;background:var(--line)}.ql.v{left:50%;top:0;bottom:0;width:1px}.ql.h{bottom:50%;left:0;right:0;height:1px}
/* A quadrant is a link over its half of the plot, under the dots (no z-index, so its label can still sit above them). */
.qq{position:absolute;width:50%;height:50%;color:var(--muted);text-decoration:none}
.qq.tr{top:0;left:50%}.qq.tl{top:0;left:0}.qq.bl{top:50%;left:0}.qq.br{top:50%;left:50%}
.qq:hover{background:color-mix(in srgb,var(--bar) 6%,transparent)}
.qq.on{background:color-mix(in srgb,var(--bar) 10%,transparent);box-shadow:inset 0 0 0 2px var(--bar)}
.qq:focus-visible{outline:2px solid var(--bar);outline-offset:-2px}
.qn{position:absolute;max-width:92%;font:600 var(--t-xs)/1.2 var(--font-ui);z-index:4;pointer-events:none;
text-shadow:0 0 3px var(--card),0 0 3px var(--card),0 0 3px var(--card)}
.qq.tr .qn{top:6px;right:6px;text-align:right;color:var(--fg)}.qq.br .qn{bottom:6px;right:6px;text-align:right}
.qq.tl .qn{top:6px;left:6px}.qq.bl .qn{bottom:6px;left:6px}.qq.on .qn{color:var(--fg)}
.pt{position:absolute;width:44px;height:44px;transform:translate(-50%,50%);border-radius:50%;z-index:1}
.pt::before{content:"";position:absolute;left:50%;top:50%;width:var(--d);height:var(--d);transform:translate(-50%,-50%);
border-radius:50%;background:var(--apply);opacity:.9;box-shadow:0 0 0 1px var(--card)}
.pt.c::before{background:var(--consider)}.pt.g::before{background:var(--field)}
.pt.s::before{background:var(--card);border:2px solid var(--muted)}
.pt.decided::before{border-radius:0}.pt.y::before{background:var(--fg)}
.pt.p::before{background:var(--card);border:2px solid var(--fg)}.pt.x::before{background:var(--field)}
.pt.ring::before{box-shadow:0 0 0 1px var(--card),0 0 0 2.5px var(--bar)}
.pt.sel::before{opacity:1;box-shadow:0 0 0 2px var(--card),0 0 0 4.5px var(--fg)}
.pt.top{z-index:3}.pt.sel{z-index:5}
.pt:hover::before{opacity:1}.pt:focus-visible{outline:2px solid var(--bar);outline-offset:0;z-index:2}
.pt .lbl{position:absolute;top:50%;left:calc(50% + var(--d) / 2 + 4px);transform:translateY(-50%);white-space:nowrap;
max-width:8rem;overflow:hidden;text-overflow:ellipsis;font-size:var(--t-xs);font-weight:600;color:var(--fg);
text-shadow:0 0 3px var(--card),0 0 3px var(--card),0 0 3px var(--card)}
.pt:hover,.pt:focus-visible{z-index:5}
.tip{display:none;position:absolute;bottom:calc(50% + var(--d));left:50%;transform:translateX(-50%);width:max-content;max-width:14rem;
background:var(--card);border:1px solid var(--line);border-radius:var(--r-2);padding:var(--sp-1) var(--sp-3);box-shadow:0 2px 12px rgb(0 0 0 / .2);
text-align:left;font-size:var(--t-xs);line-height:1.3;color:var(--fg);font-weight:600;white-space:normal}
.tip.izq{left:auto;right:50%;transform:none}.tip.der{left:50%;transform:none}
.pt:focus-visible .tip{display:block}.pt:focus-visible .lbl,.pt.sel .lbl{visibility:hidden}
@media (hover:hover){.pt:hover .tip{display:block}.pt:hover .lbl{visibility:hidden}.pt.sel:hover .tip{display:none}}
.pt.decided{opacity:.45}.pt.decided:hover,.pt.decided:focus-visible,.pt.decided.sel{opacity:1}
.qmap:has(.qswitch input:not(:checked)) .pt.decided{display:none}
.qswitch{display:inline-flex;align-items:center;gap:var(--sp-2);min-height:44px;font-size:var(--t-sm)}
.qcard{position:absolute;z-index:6;width:min(14rem,calc(100% - 8px));background:var(--card);border:1px solid var(--line);
border-radius:var(--r-2);padding:var(--sp-3);box-shadow:0 4px 16px rgb(0 0 0 / .22);font-size:var(--t-sm);line-height:1.35}
.qcard[hidden]{display:none}.qcard b,.qcard>span{display:block}.qcard .hint{margin:var(--sp-1) 0 0}
.qcard .qc-go{display:flex;gap:var(--sp-2);margin-top:var(--sp-3)}
.qwrap{display:grid;grid-template-columns:minmax(0,560px) minmax(0,1fr);column-gap:var(--sp-6);align-items:start}
.qwrap .qplot{margin-right:var(--sp-5)}.qside{min-width:0}.qside .group{margin:var(--sp-4) 0 var(--sp-1)}
.qlist[hidden]{display:none}.qlist ul{list-style:none;margin:var(--sp-2) 0 0;padding:0}
.qlist li{position:relative;display:flex;flex-direction:column;justify-content:center;min-height:52px;padding:var(--sp-2) var(--sp-3);
border-radius:var(--r-1)}
/* The link's own box is a text line; its ::after makes the whole row the touch target. */
.qlist li a::after{content:"";position:absolute;inset:0}
.qlist li .hint{margin:0}
.qlist li.on{background:color-mix(in srgb,var(--bar) 12%,transparent);box-shadow:inset 3px 0 0 var(--bar)}
.qmore summary{display:flex;align-items:center;min-height:44px;padding:0 var(--sp-3);font-weight:600;cursor:pointer}
@media (max-width:1000px){.qwrap{grid-template-columns:minmax(0,1fr)}.qside .qkey{margin-top:var(--sp-4)}}
.pt .lbl.izq{left:auto;right:calc(50% + var(--d) / 2 + 4px);text-align:right}
/* The ticks cover the plot's own area: the same insets as .qplot's padding. */
.qticks{position:absolute;inset:var(--sp-5) 0 var(--sp-7);pointer-events:none;font-size:var(--t-xs);font-family:var(--font-mono);
color:var(--muted);font-variant-numeric:tabular-nums}
.tk{position:absolute}.tk.x0{left:0;bottom:-1.5rem}.tk.x5{left:50%;bottom:-1.5rem;transform:translateX(-50%)}
.tk.x1{right:0;bottom:-1.5rem}.tk.y5{bottom:50%;left:-1.9rem;transform:translateY(50%)}.tk.y1{top:0;left:-1.9rem}
.qy{position:absolute;top:0;left:0;font-size:var(--t-xs);font-weight:600;color:var(--muted)}
.qx{position:absolute;bottom:0;right:0;font-size:var(--t-xs);font-weight:600;color:var(--muted)}
.qkey{display:flex;flex-wrap:wrap;gap:var(--sp-1) var(--sp-4);margin:var(--sp-2) 0 0;font-size:var(--t-sm)}.qkey span{display:inline-flex;align-items:center;gap:var(--sp-2)}
.sw{display:inline-block;width:12px;height:12px;border-radius:50%;background:var(--apply)}.sw.c{background:var(--consider)}
.sw.g{background:var(--field)}.sw.ring{background:var(--card);box-shadow:0 0 0 2px var(--bar)}
.sw.sq{border-radius:0}.sw.y{background:var(--fg)}.sw.p{background:var(--card);box-shadow:inset 0 0 0 2px var(--fg)}
.sw.x{background:var(--field)}.qkh{font-weight:600;color:var(--muted)}
"""

SCRIPT = r"""
(() => {
  const map = document.querySelector('.qmap');
  if (!map) return;
  const area = map.querySelector('.qarea'), card = map.querySelector('.qcard');
  const quads = [...map.querySelectorAll('a.qq')], lists = [...map.querySelectorAll('.qlist')];
  const points = [...map.querySelectorAll('a.pt')];
  const wide = () => matchMedia('(min-width:1001px)').matches;
  const choose = (q) => {
    quads.forEach(a => { const on = a.dataset.q === q; a.classList.toggle('on', on); a.setAttribute('aria-pressed', on); });
    lists.forEach(l => { l.hidden = l.dataset.q !== q; });
    const u = new URL(location.href); u.searchParams.set('cuadrante', q); history.replaceState(null, '', u);
  };
  const close = () => {
    card.hidden = true;
    points.forEach(p => p.classList.remove('sel'));
    map.querySelectorAll('.qlist li.on').forEach(li => li.classList.remove('on'));
  };
  quads.forEach(a => {
    a.setAttribute('role', 'button'); a.removeAttribute('aria-current'); a.setAttribute('aria-pressed', a.classList.contains('on'));
    a.addEventListener('click', ev => { ev.preventDefault(); close(); choose(a.dataset.q); });
    a.addEventListener('keydown', ev => { if (ev.key === ' ') { ev.preventDefault(); a.click(); } });
  });
  const line = (tag, text, cls) => { const n = document.createElement(tag); n.textContent = text; if (cls) n.className = cls; return n; };
  const open = (a) => {
    close(); choose(a.dataset.q); a.classList.add('sel');
    const li = map.querySelector('.qlist li[data-pt="' + a.id + '"]');
    if (li) {
      li.classList.add('on');
      const fold = li.closest('details'); if (fold) fold.open = true;
      if (wide()) li.scrollIntoView({block: 'nearest'});
    }
    card.textContent = '';
    card.append(line('b', a.dataset.n), line('span', a.dataset.t),
                line('span', 'rol ' + a.dataset.x + ' · aprendizaje ' + a.dataset.y, 'hint'), line('span', a.dataset.s.charAt(0).toUpperCase() + a.dataset.s.slice(1), 'hint'));
    const go = line('div', '', 'qc-go');
    const link = line('a', a.dataset.o, 'btn t'); link.href = a.getAttribute('href');
    const shut = line('button', 'Cerrar', 'btn'); shut.type = 'button';
    shut.addEventListener('click', () => { close(); a.focus(); });
    go.append(link, shut); card.append(go);
    card.hidden = false;
    const box = area.getBoundingClientRect(), dot = a.getBoundingClientRect();
    const cx = dot.left + dot.width / 2 - box.left, cy = dot.top + dot.height / 2 - box.top;
    const left = Math.max(4, Math.min(cx - card.offsetWidth / 2, box.width - card.offsetWidth - 4));
    const below = cy + 14 + card.offsetHeight <= box.height - 4;
    card.style.left = left + 'px';
    card.style.top = Math.max(4, below ? cy + 14 : cy - 14 - card.offsetHeight) + 'px';
    card.focus();
  };
  points.forEach(a => a.addEventListener('click', ev => {
    if (ev.button || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
    ev.preventDefault(); open(a);
  }));
  document.addEventListener('keydown', ev => {
    if (ev.key !== 'Escape' || card.hidden) return;
    const was = points.find(p => p.classList.contains('sel')); close(); if (was) was.focus();
  });
  const sw = map.querySelector('.qswitch input'); if (sw) sw.addEventListener('change', close);
})();
"""
