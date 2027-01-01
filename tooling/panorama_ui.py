"""Panorama, the home's first lane: every opportunity as a point on a vertical funnel of seven stages (`panorama`).

The server draws everything: one band per stage with its disc of points as SVG, the «Vista» menu (pause, legend and the
saved choices) and the chosen stage's list as plain links, so the lane works without a script. The home's notices fold
into one line above the funnel (`notices_html`), open only while the funnel is empty. A band is one link (the whole strip is the touch target, 44 px at
least); a point is never a target of its own, so no role is ever picked by how near a finger lands. The stage opens a
list of company and position, ten rows and a fold, searched over the whole stage; each row links to the role's case by
key. The page script (SCRIPT) only moves the points inside their own stage, on one clock, and highlights a row's point.

The state in the address (`etapa`, `q`, `foco`, `resalta`) is all the lane remembers, so coming back from a case
restores the stage, the search and the focused point.
"""
import urllib.parse

from tooling import panorama, vistas
from tooling.cards_html import posting_chip
from tooling.ui_base import _e, _hidden, fill_here_html, segmented_html

CLASS_OF_STATE = {"marcha": "bar", "toca": "consider", "empujon": "consider", "sin": "muted", "pausa": "muted"}
CLASS_OF_REC = {"APPLY": "bar", "CONSIDER": "consider", "SKIP": "muted", "SIN": "muted"}
SHAPE_OF_ORIGIN = {"b": "c", "k": "d", "r": "s", "t": "t"}
SHAPES = "cdst"
COLOR_LEGEND = {"estado": panorama.STATES, "encaje": panorama.RECS}
VER_LABELS = {"color": "Color", "forma": "Forma", "agrupar": "Agrupar", "etiqueta": "Etiqueta"}
CONVERSION = "{} de {} llegaron"  # a band's stage-to-stage line: roles at this stage or past it, of those at the one before


def lane_url(current, **changes):
    """The lane's address with the request's state `current` (stage, search, focus, highlight) changed by `changes`; an empty value drops it."""
    state = {k: current.get(k, "") for k in ("etapa", "q", "foco", "resalta")}
    state.update(changes)
    pairs = [("carril", "panorama")] + [(k, v) for k, v in state.items() if v != ""]
    return "/?" + urllib.parse.urlencode(pairs)


def case_url(p, q):
    """The role's own case, remembering where it came from so the case can lead back."""
    keep = {"desde": "panorama", "etapa": str(p["stage"]), "q": q.get("q", "")}
    extra = "".join(f"&{k}={urllib.parse.quote(v, safe='')}" for k, v in keep.items() if v != "")
    return p["href"] + extra + "#caso-lugar"  # on a phone the case sits below the seven bands: land on it


def stage_of(q):
    value = q.get("etapa", "")
    return int(value) if value in {str(i) for i in range(len(panorama.STAGES))} else None


def kinds_of(names):
    """The shape of each configured type of role: the four shapes in the order of the sorted names, so up to four
    types never share one. The home passes every profile's name, which is what lets a lone case strip, the list and the
    funnel draw a type the same way whatever set of roles each one holds."""
    return {name: SHAPES[n % len(SHAPES)] for n, name in enumerate(sorted({n for n in names if n}))}


def _kinds(points, kinds=None):
    return kinds if kinds is not None else kinds_of(p["profile"] for p in points)


def _shape(kind, r):
    r = round(r, 1)
    if kind == "d":
        k = round(r * 1.3, 1)
        return f'<path d="M0 {-k}L{k} 0 0 {k}-{k} 0Z"/>'
    if kind == "s":
        return f'<rect x="{-r}" y="{-r}" width="{2 * r}" height="{2 * r}"/>'
    if kind == "t":
        return f'<path d="M0 {round(-r * 1.25, 1)}L{round(r * 1.15, 1)} {round(r * 0.95, 1)}-{round(r * 1.15, 1)} {round(r * 0.95, 1)}Z"/>'
    return f'<circle r="{r}"/>'


def _tail(strength, r, comet, today):
    """The trail behind a point that changed recently, drawn toward -x (the point's own heading turns it)."""
    if not strength:
        return ""
    length = round((10 + 22 * strength) * (1.3 if comet == "meteoro" else 1), 1)
    if comet == "chispa":
        dots = (0.55, 0.40, 0.25)
        return "".join(f'<circle cx="{-round(r + 3 + i * length / 3, 1)}" r="{round(r * (0.6 - 0.12 * i), 1)}" '
                       f'fill-opacity="{v}"/>' for i, v in enumerate(dots))
    half = round(r * (0.86 if comet == "meteoro" else 0.4), 1)
    if comet == "meteoro":
        body = f'<path d="M0 {-half}L{-length} 0 0 {half}Z" fill-opacity="{round(0.5 * strength + 0.2, 2)}"/>'
        glint = ('<path d="M0 -9L2 -2 12 0 2 2 0 9-2 2-12 0-2-2Z" fill-opacity=".55"/>' if today else "")
        return body + glint
    return (f'<path d="M0 {-half}Q{round(-length * 0.6, 1)} {-half} {-length} 0Q{round(-length * 0.5, 1)} {half} 0 {half}Z" '
            f'fill-opacity="{round(0.55 * strength + 0.15, 2)}"/>')


def _look(p, pref, kinds):
    """The colour class and shape letter a point wears under the saved «Vista»; every drawing of a role (point, row,
    case strip) takes them from here so they always mean the same thing."""
    cls = CLASS_OF_STATE[p["state"]] if pref["color"] == "estado" else CLASS_OF_REC[p["rec"]]
    kind = ("c" if pref["forma"] == "igual" else SHAPE_OF_ORIGIN[p["origin"]] if pref["forma"] == "origen"
            else kinds.get(p["profile"], "c"))
    return cls, kind


def _point(p, pref, kinds, comet, state, detail=False):
    """One point as SVG. The class names carry the state for the stylesheet; the data attributes are what the script
    needs to move it (none for a point of a still picture)."""
    cls, kind = _look(p, pref, kinds)
    r = (2.6 + (p["score"] if p["score"] is not None else 50) / 100 * 2.4) * (1.5 if detail else 1)
    marks = ["pn-pt", f"c-{cls}"]
    q = state["q"]
    if state["resalta"] and not (p["state"] == state["resalta"] or p["rec"] == state["resalta"]):
        marks.append("is-dim")
    if q is not None:
        marks.append("is-hit" if p["key"] in q else "is-dim")
    if p["key"] == state["foco"]:
        marks.append("is-focus")
    if p["state"] == "empujon":
        marks.append("is-hollow")
    if p["state"] == "pausa":
        marks.append("is-held")
    centre = f' data-cx="{p["cx"]:.1f}" data-cy="{p["cy"]:.1f}"' if "cx" in p else ""  # a Por decidir cluster's own
    move = (f' data-m=r data-f="{p["f"]:.5f}" data-a="{p["ua"]:.2f}" data-b="{p["vb"]:.2f}" data-s="{p["speed"]:.5f}"{centre}'
            if p["mode"] == "ring" else
            f' data-m=a data-th="{p["theta"]:.5f}" data-r="{p["r"]:.4f}" data-a="{state["a"]:.2f}" data-b="{state["b"]:.2f}" '
            f'data-s="{p["speed"]:.5f}"')
    ring, pause = _marks(p["state"], round(r + 3.2, 1))
    tail = _tail(panorama.trail(p), r, comet, p["days"] == 0)
    title = f'{p["title"]} · {p["company"]}'
    return (f'<g class="{" ".join(marks)}" data-k="{_e(p["key"])}" data-tag="{_e(_tag(p, pref))}" transform="translate({p["x"]:.1f} {p["y"]:.1f})"{move}>'
            f'<g class=pn-tl transform="rotate({p["angle"]:.1f})">{tail}</g>{ring}{_shape(kind, r)}{pause}'
            f'<title>{_e(title)}</title></g>')


def _disc(points, stage, pref, kinds, comet, state, detail=False, scale=1.0):
    """One stage's disc: its rings and its points, as an SVG that scales to its cell. Por decidir's is its clusters by
    recommendation with each one's count under it, in columns as wide as the clusters' slots."""
    arranged = panorama.arrange(points, pref["agrupar"])
    if stage == 0:
        geo, placed = panorama.place_groups(arranged, detail=detail)
        rings = geo["rings"]
    else:
        geo, placed = panorama.place(arranged, scale, detail=detail)
        rings = [(geo["cx"], a, b) for a, b in (geo["rings"] or [(geo["a"], geo["b"])])]
    state = {**state, "a": geo["a"], "b": geo["b"]}
    orbits = "".join(f'<ellipse class=orbit cx="{cx:.1f}" cy="{geo["cy"]:.1f}" rx="{a:.1f}" ry="{b:.1f}"/>' for cx, a, b in rings)
    dots = "".join(_point(p, pref, kinds, comet, state, detail) for p in placed)
    svg = (f'<svg class="disc{" zoom" if detail else ""}" viewBox="0 0 {geo["w"]} {geo["h"]:.1f}" aria-hidden=true focusable=false '
           f'data-cx="{geo["cx"]:.1f}" data-cy="{geo["cy"]:.1f}">{orbits}{dots}</svg>')
    if stage != 0:
        return svg
    columns = " ".join(f'{g["span"]:.1f}fr' for g in geo["groups"])
    counts = "".join(f'<span><b>{g["n"]}</b> {_e(panorama.REC_WORDS[g["rec"]])}</span>' for g in geo["groups"])
    return f'<span class=band-draw>{svg}<span class=band-groups style="grid-template-columns:{columns}">{counts}</span></span>'


def _groups_said(points):
    """Por decidir's counts by recommendation in words, for the band's name to a screen reader."""
    return ", ".join(f'{len(ps)} {panorama.REC_WORDS[rec]}' for rec, ps in panorama.groups(points))


def _mini(p, pref, kinds):
    """A role's figure at list size: the funnel's own colour, shape and marks (`_look`, `_marks`)."""
    cls, kind = _look(p, pref, kinds)
    ring, pause = _marks(p["state"], 8.5)
    hollow = " is-hollow" if p["state"] == "empujon" else ""
    return (f'<svg class="pn-mini c-{cls}{hollow}{" is-held" if pause else ""}" viewBox="-11 -11 22 22" aria-hidden=true '
            f'focusable=false>{ring}{_shape(kind, 5.2)}{pause}</svg>')


def _marks(state, ring_r):
    """The ring of «Te toca» and the pause mark of «En pausa», the two things beyond colour and shape a state draws."""
    return (f'<circle class=pn-ring r="{ring_r}"/>' if state == "toca" else "",
            '<path class=glyph d="M-1.1-1.8v3.6M1.1-1.8v3.6"/>' if state == "pausa" else "")


def _tag(p, pref):
    return {"empresa": p["company"], "puntaje": f'{p["score"]} puntos' if p["score"] is not None else "Sin puntaje",
            "dias": ("Hoy" if p["days"] == 0 else f'{p["days"]} días' if p["days"] is not None else "Sin cambios"),
            "nada": ""}[pref["etiqueta"]]


def _band(i, points, pref, kinds, comet, q, state, tag_point, current, scale, step):
    """One stage's band: its name, count and label, its conversion from the stage before (`step`, (reached here,
    reached there), none for Por decidir) and its disc, `scale` of the widest orbit wide. Por decidir is the big band:
    its clusters take the band's whole width under its name."""
    n = len(points)
    name = panorama.STAGES[i]
    on = current == i
    tag = _tag(tag_point, pref) if tag_point else ""
    conversion = CONVERSION.format(*step) if step and step[1] else ""
    groups = _groups_said(points) if i == 0 and points else ""
    label = (f"{name}, {n} {'oportunidad' if n == 1 else 'oportunidades'}{': ' + groups if groups else ''}"
             f"{', ' + conversion if conversion else ''}{', ' + tag if tag else ''}. Abrir su lista.")
    disc = _disc(points, i, pref, kinds, comet, state, scale=scale) if points else (
        '<svg class=disc viewBox="0 0 300 56" aria-hidden=true focusable=false>'
        f'<ellipse class="orbit empty" cx=150 cy=28 rx="{141 * scale:.1f}" ry="{min(20.7, 141 * scale * panorama.ROUND):.1f}"/></svg>')
    line = f'<span class=band-conv>{_e(conversion)}</span>' if conversion else ""
    return (f'<li><a class="band{" big" if i == 0 else ""}{" on" if on else ""}" href="{_e(lane_url(q, etapa=i, foco="", q=""))}#etapa" '
            f'aria-label="{_e(label)}"{" aria-current=true" if on else ""}><span class=band-name><b>{_e(name)}</b><span class=band-n>{n}</span>'
            f'{line}<span class=band-tag data-rest="{_e(tag)}">{_e(tag)}</span></span>{disc}<span class=chev aria-hidden=true>›</span></a></li>')


def _legend(points, pref, q):
    """The key to the colours: each entry is a link that highlights its points and dims the rest (a second press clears it)."""
    chosen = q.get("resalta", "")
    items = []
    for value, words in COLOR_LEGEND[pref["color"]]:
        key = value
        if not any((p["state"] if pref["color"] == "estado" else p["rec"]) == key for p in points):
            continue
        cls = (CLASS_OF_STATE if pref["color"] == "estado" else CLASS_OF_REC)[key]
        on = chosen == key
        ring, pause = _marks(key, 7.5)
        hollow = " is-hollow" if key == "empujon" else ""
        items.append(f'<li><a href="{_e(lane_url(q, resalta="" if on else key))}"{" aria-current=true" if on else ""}>'
                     f'<svg class="pn-mini c-{cls}{hollow}{" is-held" if pause else ""}" viewBox="-11 -11 22 22" aria-hidden=true '
                     f'focusable=false>{ring}<circle r=5.2 />{pause}</svg>{_e(words)}</a></li>')
    return f'<ul class=pano-legend aria-label="Qué significa cada color">{"".join(items)}</ul>' if items else ""


def _shapes(points, pref, kinds):
    """The key to the shapes under the saved «Forma»: each origin or type of role the funnel holds and its figure."""
    if pref["forma"] == "origen":
        entries = [(SHAPE_OF_ORIGIN[o], words) for o, words in panorama.ORIGINS if any(p["origin"] == o for p in points)]
    elif pref["forma"] == "tipo":
        entries = [(kinds.get(name, "c"), name) for name in sorted({p["profile"] for p in points if p["profile"]})]
    else:
        entries = []
    items = "".join(f'<li><svg class="pn-mini c-ink" viewBox="-11 -11 22 22" aria-hidden=true focusable=false>'
                    f'{_shape(kind, 5.2)}</svg>{_e(words)}</li>' for kind, words in entries)
    return f'<ul class="pano-legend pano-shapes" aria-label="Qué significa cada forma">{items}</ul>' if items else ""


def _rows(points, pref, kinds, q, prep=None, csrf="", every=False):
    """A stage's list: ten rows and a fold with the rest, each a link to the role's case by key. With `prep`
    (Preparando's readiness, `por_enviar_ui.Views.panel`) the list is one form: a checkbox, a readiness chip and one
    action join each row, and the bar under it chooses what to do with the ticked ones."""
    number = {p["key"]: i for i, p in enumerate(points)}
    sent_forms = []

    def row(p):
        sub = " · ".join(x for x in (p["location"], panorama.STATE_WORDS[p["state"]], panorama.REC_WORDS[p["rec"]],
                                     f'{p["score"]} puntos' if p["score"] is not None else "") if x)
        on = p["key"] == q.get("foco")
        link = (f'<a class="pn-row{" on" if on else ""}" data-k="{_e(p["key"])}" href="{_e(case_url(p, q))}"'
                f'{" aria-current=true" if on else ""}>{_mini(p, pref, kinds)}<span class=pn-row-t><b>{_e(p["company"])}</b> · '
                f'{_e(p["title"])}<span class=pn-row-s>{_e(sub)}</span></span><span class=chev aria-hidden=true>›</span></a>')
        got = (prep or {}).get("rows", {}).get(p["key"])
        if got is None or prep is None:
            return f'<li>{link}</li>'
        name = f'{p["company"]} · {p["title"]}'
        ticked = p["key"] in prep["chosen"] or (every and got["kind"] == "ready")
        pick = (f'<label class=pn-pick><input type=checkbox name="k{number[p["key"]]}" value="{_e(p["key"])}"{" checked" if ticked else ""}>'
                f'<span class=pn-pick-t>Elegir {_e(name)}</span></label>')
        quoted = urllib.parse.quote(p["key"], safe="")
        if got["kind"] == "ready":
            act = (fill_here_html(p["key"], "", compact=True) if prep["mac"] else "") + \
                f'<a class="btn t" data-solo-navegador href="/vacante?k={quoted}">Abrir la vacante</a>'
        elif got["kind"] == "draft":
            act = f'<a class="btn t" href="/borrador?k={quoted}">Preparar</a>'
        else:
            act = f'<a class="btn t" href="/vacante?k={quoted}">Abrir la vacante</a>'
        ask = ""
        if got["sent"]:
            sent_forms.append(f'<form id="pn-sent-{number[p["key"]]}" method=post action=/etapa>{_hidden(csrf, k=p["key"], etapa="Applied", actual=got["status"], volver=lane_url(q))}</form>')
            ask = (f' <span class=pn-ask>¿La enviaste? <button class=t form="pn-sent-{number[p["key"]]}">Sí, la envié</button> '
                   f'<a class="btn t" href="{_e(lane_url(q))}">Todavía no</a></span>')
        line = f'<span class=pn-line>{_e(got["line"])}</span>' if got["line"] else ""
        return (f'<li class=pn-prep>{pick}{link}<div class=pn-acts><span class="chip {"is-ok" if got["kind"] == "ready" else "is-warn"}">'
                f'{_e(got["chip"])}</span>{line}{act}{ask}</div></li>')
    shown, rest = points[:panorama.LISTED], points[panorama.LISTED:]
    opened = " open" if any(p["key"] == q.get("foco") for p in rest) else ""
    more = (f'<li class=fold><details{opened}><summary>Ver {len(rest)} más</summary><ul class=plist>{"".join(row(p) for p in rest)}</ul>'
            '</details></li>') if rest else ""
    listing = f'<ul class=plist>{"".join(row(p) for p in shown)}{more}</ul>'
    if prep is None or not any(p["key"] in prep["rows"] for p in points):
        return listing
    ready = sum(prep["rows"].get(p["key"], {}).get("kind") == "ready" and (p["key"] in prep["chosen"] or every) for p in points)
    asked = sum(p["key"] in prep["chosen"] or (every and prep["rows"].get(p["key"], {}).get("kind") == "ready") for p in points if p["key"] in prep["rows"])
    window = ("" if not prep["mac"] else
              f'<button class=p name=accion value=abrir data-solo-ventana>Abrir y llenar <span data-n>{ready}</span></button>')
    browser = '' if not prep["mac"] else '<p class=hint data-solo-navegador>Los formularios se abren en la ventana de Hunter en la Mac.</p>'
    if not prep["mac"]:
        browser = '<p class=hint>Los formularios se abren en la ventana de Hunter en la Mac.</p>'
    bar = (f'<div class=pn-bar><p class=hint>Marca las que quieres mandar. Las listas se abren y se llenan en la ventana de Hunter '
           f'(Submit es tuyo); a las que les falta nota y CV Hunter las prepara antes con Claude, y tú apruebas cada borrador.</p>'
           f'<div class=row>{window}<button class=t name=accion value=preparar>Preparar <span data-n>{asked}</span> con Claude</button>'
           f'<a href="{_e(lane_url(q, todas="1"))}">Elegir las listas</a></div>{browser}</div>')
    return (f'<form class=pn-prep-form method=post action=/por-enviar/elegidas>{_hidden(csrf, volver=lane_url(q))}{listing}{bar}</form>'
            + "".join(sent_forms))


def _side(stage, in_stage, found, pref, kinds, comet, q, state, prep=None, csrf=""):
    """The open stage: its zoomed disc (on a phone it sits above the list), the search and the list."""
    name = panorama.STAGES[stage]
    query = q.get("q", "")
    if not in_stage:
        body = f'<p class=hint>Aún no hay oportunidades en {_e(name)}. Cuando una llegue aquí, aparece en esta lista.</p>'
    elif not found:
        body = f'<p class=hint>Ninguna de las {len(in_stage)} de {_e(name)} coincide con «{_e(query)}».</p>'
    else:
        body = _rows(found, pref, kinds, q, prep if stage == 1 else None, csrf, q.get("todas") == "1")
    zoom = _disc(in_stage, stage, pref, kinds, comet, state, detail=True) if in_stage else ""
    counted = (f"{len(found)} de {len(in_stage)}" if query else f"{len(in_stage)}")
    return (f'<section class=pano-side id=etapa aria-labelledby=etapa-t><div class=pano-head><h2 id=etapa-t>{_e(name)}</h2>'
            f'<p class=hint>{counted} {"oportunidad" if len(in_stage) == 1 else "oportunidades"}</p>'
            f'<a class=btn href="{_e(lane_url(q, etapa="", q="", foco=""))}">Ver todas las etapas</a></div>'
            f'<div class=pano-zoom>{zoom}</div>'
            f'<form class=pano-search method=get action="/"><input type=hidden name=carril value=panorama>'
            f'<input type=hidden name=etapa value="{stage}"><label>Buscar empresa o puesto'
            f'<input type=search name=q value="{_e(query)}" autocomplete=off></label><button>Buscar</button></form>{body}</section>')


def _vista(csrf, pref, points, q, kinds, still):
    """«Vista»: one menu with what explains and changes the drawing: the reading sentence, «Pausar giro» (not while the
    funnel is still), the legend of colour (its entries highlight) and of shape, and the four saved choices. It is a
    `details.menu`, so a saved choice reloads with the menu closed and its note at the top (ui_base.GUARD_SCRIPT). The
    summary names a highlight in force, which is cleared from the same entry."""
    lit = dict(COLOR_LEGEND[pref["color"]]).get(q.get("resalta", ""))
    groups = "".join(
        f'<fieldset><legend>{VER_LABELS[name]}</legend>{segmented_html(VER_LABELS[name], options, pref[name], name=name)}</fieldset>'
        for name, options in vistas.PANORAMA_VER.items())
    pause = "" if still else '<button type=button class=pano-pause data-pause hidden aria-pressed=false>Pausar giro</button>'
    return (f'<details class="menu pano-vista"><summary>Vista{f" <span class=pano-lit>· {_e(lit)}</span>" if lit else ""}</summary>'
            f'<div><p class=hint>{_reading(pref)}</p>{pause}{_legend(points, pref, q)}{_shapes(points, pref, kinds)}'
            f'<form method=post action=/panorama/ver>{_hidden(csrf)}{groups}<div class=row><button>Guardar</button></div></form></div></details>')


def notices_html(notices, open_):
    """The home's notices folded into one line: each one's title in the summary, the notices themselves (warnings and
    cards, with their own forms) inside. `open_` while the funnel is empty, when they are all there is to see."""
    if not notices:
        return ""
    line = " · ".join(title for title, _ in notices)
    return (f'<details class=pano-avisos{" open" if open_ else ""}><summary><span class=pano-avisos-t>{_e(line)}</span></summary>'
            f'<div class=pano-avisos-body>{"".join(body for _, body in notices)}</div></details>')


def _reading(pref):
    """The sentence that explains the drawing, from the same saved choices that draw it."""
    color = {"estado": "el color su estado", "encaje": "el color su encaje con tu búsqueda"}[pref["color"]]
    shape = {"origen": "la forma de dónde llegó", "tipo": "la forma el tipo de puesto",
             "igual": "todas comparten la forma"}[pref["forma"]]
    return f"Cada punto es una oportunidad: el lugar dice la etapa, {color} y {shape}."


def lane(points, q, csrf, pref, comet, kinds=None, case=None, notice="", head="", notices=(), prep=None):
    """The lane's body for these `points` (panorama.point dicts) and the request's query `q`. With `case` (a role's own
    case, already built) it takes the place of the stage list: the funnel stays, that role's point is lit and no stage is open.
    `notice` (`said_html`) opens the side column. `head` (the home's date and title) shares its row with «Vista», and
    `notices` ((title, html) of each warning and card the home holds) fold into one line under it."""
    stages = panorama.by_stage(points)
    stage = None if case is not None else stage_of(q)
    kinds = _kinds(points, kinds)
    query = q.get("q", "")
    in_stage = sorted(stages[stage], key=lambda p: (panorama.fold(p["company"]), panorama.fold(p["title"]), p["key"])) if stage is not None else []
    found = panorama.search(in_stage, query) if query else in_stage
    state = {"q": {p["key"] for p in found} if query and stage is not None else None, "foco": q.get("k", "") if case is not None else q.get("foco", ""),
             "resalta": q.get("resalta", "")}
    # The stage the funnel marks is where the role stands now; the stage in the address is only where the way back goes.
    current = stage if case is None else next((p["stage"] for p in points if p["key"] == q.get("k")), None)
    counts = [len(s) for s in stages]
    scales, reach = panorama.widths(counts), panorama.reached(counts)
    bands = "".join(_band(i, stages[i], pref, kinds, comet, q, state if i == stage else {**state, "q": None},
                          panorama.arrange(stages[i], pref["agrupar"])[0] if stages[i] else None, current, scales[i],
                          (reach[i], reach[i - 1]) if i else None)
                    for i in range(len(panorama.STAGES)))
    still = " data-still" if stage is not None or case is not None else ""
    side = (f'<section class=pano-side id=caso-lugar>{notice}{case}</section>' if case is not None else
            _side(stage, in_stage, found, pref, kinds, comet, q, state, prep, csrf).replace(">", ">" + notice, 1) if stage is not None else
            f'<section class=pano-side>{notice}<p class="hint pano-hint">Toca una etapa para elegir una oportunidad por su nombre.</p></section>')
    top = f'<div class=pano-top>{head}{_vista(csrf, pref, points, q, kinds, bool(still))}</div>{notices_html(notices, not points)}'
    return (f'<section class=pano data-pano{still} aria-label="Panorama de tus oportunidades">{top}'
            f'<div class=pano-grid><div class=pano-funnel><ol class=bands>{bands}</ol></div>{side}</div></section>')


def said_html(text, key, code, warn):
    """What Hunter answered to the decision the person left or stayed on: its sentence and, after a Postular, the way to
    open the role, or, when Hunter saved it but could not prepare it, to resume the preparation."""
    link = ""
    if key and (warn or code == "aplicar"):
        link = f' <a href="/vacante?k={urllib.parse.quote(key, safe="")}">{"Retomar la preparación" if warn else "Abrir ahora"}</a>'
    return f'<p class=flash role=status>{_e(text)}{link}</p>'


def back_url(q, focus=True):
    """Where «‹ Panorama» and «Cerrar» of a case opened from here lead: the same stage, search and, while the role is
    still there, its row."""
    return (lane_url({}, etapa=q.get("etapa", ""), q=q.get("q", ""), foco=q.get("k", "") if focus else "")
            + ("#etapa" if q.get("etapa", "") != "" else ""))


def back_strip(q, points, kinds=None):
    """The line a case opened from Panorama starts with: the role's figure and name, and the way back to the same stage,
    search and focus. Empty when the case was not opened from there or the role is not in the funnel."""
    if q.get("desde") != "panorama":
        return ""
    p = next((x for x in points if x["key"] == q.get("k")), None)
    if p is None:
        return ""
    pref = vistas.panorama_ver()
    back = back_url(q)
    stage = panorama.STAGES[p["stage"]]
    facts = " · ".join(x for x in (stage, p["location"], panorama.STATE_WORDS[p["state"]],
                                   panorama.ORIGIN_WORDS[p["origin"]], panorama.REC_WORDS[p["rec"]],
                                   f'{p["score"]} puntos' if p["score"] is not None else "") if x)
    return (f'<p class=pano-back><a href="{_e(back)}">‹ Panorama</a>{_mini(p, pref, _kinds(points, kinds))}'
            f'<span><b>{_e(p["company"])}</b> · {_e(p["title"])}<span class=pn-row-s>{_e(facts)}</span>'
            f'{posting_chip(p)}</span></p>')


SCRIPT = r"""(() => {
const root = document.querySelector('[data-pano]');
if (!root) return;
const TAU = Math.PI * 2, SAMPLES = 360, tables = {};
const table = (a, b) => {
  const key = a.toFixed(3) + ',' + b.toFixed(3);
  if (tables[key]) return tables[key];
  let total = 0; const arc = [0];
  for (let i = 1; i <= SAMPLES; i++) { const t = TAU * (i - .5) / SAMPLES; total += Math.hypot(a * Math.sin(t), b * Math.cos(t)); arc.push(total); }
  return (tables[key] = arc);
};
const angle = (a, b, f) => {
  const arc = table(a, b), goal = (f - Math.floor(f)) * arc[SAMPLES];
  let lo = 1, hi = SAMPLES;
  while (lo < hi) { const m = (lo + hi) >> 1; if (arc[m] < goal) lo = m + 1; else hi = m; }
  const span = arc[lo] - arc[lo - 1];
  return TAU * (lo - 1 + (span > 0 ? (goal - arc[lo - 1]) / span : 0)) / SAMPLES;
};
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const collect = () => [...root.querySelectorAll('.pn-pt[data-m]')].map(el => {
  const svg = el.ownerSVGElement, d = el.dataset;
  return { el, svg, tail: el.querySelector('.pn-tl'), glow: el.querySelector('.pn-ring'), m: d.m, f: +d.f, th: +d.th, r: +d.r, a: +d.a, b: +d.b, s: +d.s,
           cx: +(d.cx || svg.dataset.cx), cy: +(d.cy || svg.dataset.cy), x: 0, y: 0 };
});
let points = collect();
const where = (p, t) => {
  if (p.m === 'r') { const th = angle(p.a, p.b, p.f + p.s * t); return [p.cx + p.a * Math.cos(th), p.cy + p.b * Math.sin(th)]; }
  const th = p.th + p.s * t * TAU;
  return [p.cx + p.a * p.r * Math.cos(th), p.cy + p.b * p.r * Math.sin(th)];
};
let shown = null, t = 0, rate = 1, target = 1, last = 0, frame = 0, paused = false, visible = true, near = new Set(), held = new Set();
const button = root.querySelector('[data-pause]');
const moving = () => !paused && visible && !reduced.matches && !root.hasAttribute('data-still') && !document.hidden;
const paint = () => {
  for (const p of points) {
    const [x, y] = where(p, t), dx = x - p.x, dy = y - p.y;
    p.el.setAttribute('transform', 'translate(' + x.toFixed(1) + ' ' + y.toFixed(1) + ')');
    if (p.tail && Math.hypot(dx, dy) > .01) p.tail.setAttribute('transform', 'rotate(' + (Math.atan2(dy, dx) * 180 / Math.PI).toFixed(1) + ')');
    p.x = x; p.y = y;
    const depth = Math.max(-1, Math.min(1, (y - p.cy) / (p.b * (p.m === 'r' ? 1 : p.r || 1))));
    p.el.style.setProperty('--d', (DEPTH_MIN + (1 - DEPTH_MIN) * (1 + depth) / 2).toFixed(2));
    if (p.glow) p.glow.setAttribute('opacity', (.48 + .48 * (1 - Math.cos(t * TAU / 3.2 + (p.m === 'r' ? p.f : p.th) * TAU)) / 2).toFixed(2));
  }
};
const tick = now => {
  frame = 0;
  if (!moving()) { last = 0; return; }
  const dt = last ? Math.min(.08, (now - last) / 1000) : 0; last = now;
  target = held.size || document.activeElement && document.activeElement.matches('input,.band:focus-visible,.pn-row:focus-visible') ? 0 : near.size ? .1 : 1;
  const tau = target < rate ? .11 : .23, blend = 1 - Math.exp(-dt / tau);
  t += target * dt + (rate - target) * tau * blend;
  rate += (target - rate) * blend;
  if (Math.abs(rate - target) < .01) rate = target;
  paint();
  if (target === 0 && rate === 0) return;
  frame = requestAnimationFrame(tick);
};
const wake = () => { if (!frame && moving()) frame = requestAnimationFrame(tick); };
const place = () => { for (const p of points) { const [x, y] = where(p, 0); p.x = x; p.y = y; } };
place();
// A decision the embedded deck had Hunter confirm changes the funnel: the page is loaded again with the answer's
// receipt (`dijo`, the decision's own send id), which the server turns into Hunter's sentence once, with its link. A
// page that is already leaving takes the same id along in the address it was going to (`deck_ui`), so nothing is
// kept in the browser and no other visit says it.
document.addEventListener('hunter:decided', ev => {
  const d = ev.detail || {};
  if (d.leaving || !d.id) return;
  const next = new URL(location.href);
  next.searchParams.set('dijo', d.id);
  location.replace(next.href);
});
root.addEventListener('pointermove', ev => {
  if (ev.pointerType === 'touch') return;
  const svg = ev.target.closest('.band') && ev.target.closest('.band').querySelector('.disc');
  near.clear(); held.clear();
  let nearest = null, best = 30;
  if (svg) {
    const spot = svg.createSVGPoint(); spot.x = ev.clientX; spot.y = ev.clientY;
    const { x, y } = spot.matrixTransform(svg.getScreenCTM().inverse());
    for (const p of points) if (p.svg === svg) { const d = Math.hypot(p.x - x, p.y - y); if (d < 30) near.add(p); if (d < 8) held.add(p); if (d < best) { best = d; nearest = p; } }
  }
  const band = ev.target.closest('.band'), tag = band && band.querySelector('.band-tag');
  if (shown && shown !== tag) shown.textContent = shown.dataset.rest;
  shown = tag;
  if (tag) tag.textContent = nearest ? nearest.el.dataset.tag : tag.dataset.rest;
  wake();
});
root.addEventListener('pointerleave', () => {
  near.clear(); held.clear(); shown = null;
  for (const tag of root.querySelectorAll('.band-tag')) tag.textContent = tag.dataset.rest;
  wake();
});
root.addEventListener('focusin', wake); root.addEventListener('focusout', () => setTimeout(wake));
const mark = (key, on) => { for (const el of root.querySelectorAll('.pn-pt[data-k="' + CSS.escape(key) + '"]')) el.classList.toggle('is-focus', on); };
for (const row of root.querySelectorAll('.pn-row[data-k]')) {
  const k = row.dataset.k;
  row.addEventListener('pointerenter', () => mark(k, true)); row.addEventListener('pointerleave', () => mark(k, false));
  row.addEventListener('focus', () => mark(k, true)); row.addEventListener('blur', () => mark(k, false));
}
const rows = [...root.querySelectorAll('.pn-row[data-k]')];
const here = root.querySelector('.pn-row.on');
if (here) {
  const land = () => { here.scrollIntoView({ block: 'center' }); here.focus({ preventScroll: true }); };
  if (document.readyState === 'complete') land(); else addEventListener('load', land);
}
root.addEventListener('keydown', ev => {
  const row = ev.target.closest && ev.target.closest('.pn-row');
  if (ev.key === 'Escape' && row) {
    const band = root.querySelector('.band.on'); if (band) { ev.preventDefault(); band.focus(); }
  } else if (row && (ev.key === 'ArrowDown' || ev.key === 'ArrowUp')) {
    const at = rows.indexOf(row), next = rows[at + (ev.key === 'ArrowDown' ? 1 : -1)];
    if (next) { ev.preventDefault(); const fold = next.closest('details'); if (fold) fold.open = true; next.focus(); }
  }
});
if (button) {
  button.hidden = reduced.matches;
  button.addEventListener('click', () => {
    paused = !paused; button.setAttribute('aria-pressed', String(paused));
    button.textContent = paused ? 'Reanudar giro' : 'Pausar giro';
    root.classList.toggle('is-paused', paused); last = 0; wake();
  });
}
// «Vista» is a menu over the funnel: Escape closes it and gives the keyboard back to its summary, and a press anywhere
// else closes it, so it never stays over the points by accident. Without a script it opens and closes on its summary.
const vista = root.querySelector('.pano-vista');
if (vista) {
  vista.addEventListener('keydown', ev => {
    if (ev.key === 'Escape' && vista.open) { ev.preventDefault(); vista.open = false; vista.querySelector('summary').focus(); }
  });
  document.addEventListener('click', ev => { if (vista.open && !vista.contains(ev.target)) vista.open = false; });
}
const prepForm = root.querySelector('.pn-prep-form');
if (prepForm) {
  const count = () => {
    const n = prepForm.querySelectorAll('input[type=checkbox]:checked').length;
    for (const o of prepForm.querySelectorAll('[data-n]')) o.textContent = String(n);
  };
  prepForm.addEventListener('change', count);
}
reduced.addEventListener('change', () => { if (button) button.hidden = reduced.matches; last = 0; wake(); });
document.addEventListener('visibilitychange', () => { last = 0; wake(); });
if (window.IntersectionObserver) new IntersectionObserver(items => { visible = items[0].isIntersecting; last = 0; wake(); }).observe(root);
wake();
})();""".replace("DEPTH_MIN", str(panorama.DEPTH_MIN))
