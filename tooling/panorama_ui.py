"""Panorama, the home's first lane: every opportunity as a point on a vertical funnel of seven stages (`panorama`).

The server draws everything: one band per stage with its disc of points as SVG, the legend and the chosen stage's list
as plain links, so the lane works without a script. A band is one link (the whole strip is the touch target, 44 px at
least); a point is never a target of its own, so no role is ever picked by how near a finger lands. The stage opens a
list of company and position, ten rows and a fold, searched over the whole stage; each row links to the role's case by
key. The page script (SCRIPT) only moves the points inside their own stage, on one clock, and highlights a row's point.

The state in the address (`etapa`, `q`, `foco`, `resalta`) is all the lane remembers, so coming back from a case
restores the stage, the search and the focused point.
"""
import urllib.parse

from tooling import panorama, vistas
from tooling.cards_html import posting_chip
from tooling.ui_base import _e, _hidden, segmented_html

CLASS_OF_STATE = {"marcha": "bar", "toca": "consider", "empujon": "consider", "sin": "muted", "pausa": "muted"}
CLASS_OF_REC = {"APPLY": "bar", "CONSIDER": "consider", "SKIP": "muted", "SIN": "muted"}
SHAPE_OF_ORIGIN = {"b": "c", "k": "d", "r": "s", "t": "t"}
SHAPES = "cdst"
COLOR_LEGEND = {"estado": panorama.STATES, "encaje": panorama.RECS}
VER_LABELS = {"color": "Color", "forma": "Forma", "agrupar": "Agrupar", "etiqueta": "Etiqueta"}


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
    """The colour class and shape letter a point wears under the saved «Ver»; every drawing of a role (point, row,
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
    move = (f' data-m=r data-f="{p["f"]:.5f}" data-a="{p["ua"]:.2f}" data-b="{p["vb"]:.2f}" data-s="{p["speed"]:.5f}"'
            if p["mode"] == "ring" else
            f' data-m=a data-th="{p["theta"]:.5f}" data-r="{p["r"]:.4f}" data-a="{state["a"]:.2f}" data-b="{state["b"]:.2f}" '
            f'data-s="{p["speed"]:.5f}"')
    ring, pause = _marks(p["state"], round(r + 3.2, 1))
    tail = _tail(panorama.trail(p), r, comet, p["days"] == 0)
    title = f'{p["title"]} · {p["company"]}'
    return (f'<g class="{" ".join(marks)}" data-k="{_e(p["key"])}" data-tag="{_e(_tag(p, pref))}" transform="translate({p["x"]:.1f} {p["y"]:.1f})"{move}>'
            f'<g class=pn-tl transform="rotate({p["angle"]:.1f})">{tail}</g>{ring}{_shape(kind, r)}{pause}'
            f'<title>{_e(title)}</title></g>')


def _disc(points, stage, pref, kinds, comet, state, detail=False):
    """One stage's disc: its rings and its points, as an SVG that scales to its cell."""
    geo, placed = panorama.place(panorama.arrange(points, pref["agrupar"]), stage, detail=detail)
    state = {**state, "a": geo["a"], "b": geo["b"]}
    rings = "".join(f'<ellipse class=orbit cx="{geo["cx"]:.1f}" cy="{geo["cy"]:.1f}" rx="{a:.1f}" ry="{b:.1f}"/>'
                    for a, b in (geo["rings"] or [(geo["a"], geo["b"])]))
    dots = "".join(_point(p, pref, kinds, comet, state, detail) for p in placed)
    return (f'<svg class="disc{" zoom" if detail else ""}" viewBox="0 0 {geo["w"]} {geo["h"]}" aria-hidden=true focusable=false '
            f'data-cx="{geo["cx"]:.1f}" data-cy="{geo["cy"]:.1f}">{rings}{dots}</svg>')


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


def _band(i, points, pref, kinds, comet, q, state, tag_point, current):
    n = len(points)
    name = panorama.STAGES[i]
    on = current == i
    tag = _tag(tag_point, pref) if tag_point else ""
    label = f"{name}, {n} {'oportunidad' if n == 1 else 'oportunidades'}{', ' + tag if tag else ''}. Abrir su lista."
    disc = _disc(points, i, pref, kinds, comet, state) if points else (
        '<svg class=disc viewBox="0 0 300 56" aria-hidden=true focusable=false>'
        f'<ellipse class="orbit empty" cx=150 cy=28 rx="{141 * panorama.WIDTHS[i]:.1f}" ry="{min(20.7, 141 * panorama.WIDTHS[i] * .38):.1f}"/></svg>')
    return (f'<li><a class="band{" on" if on else ""}" href="{_e(lane_url(q, etapa=i, foco="", q=""))}#etapa" aria-label="{_e(label)}"'
            f'{" aria-current=true" if on else ""}><span class=band-name><b>{_e(name)}</b><span class=band-n>{n}</span>'
            f'<span class=band-tag data-rest="{_e(tag)}">{_e(tag)}</span></span>{disc}<span class=chev aria-hidden=true>›</span></a></li>')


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


def _rows(points, pref, kinds, q):
    """A stage's list: ten rows and a fold with the rest, each a link to the role's case by key."""
    def row(p):
        sub = " · ".join(x for x in (p["location"], panorama.STATE_WORDS[p["state"]], panorama.REC_WORDS[p["rec"]],
                                     f'{p["score"]} puntos' if p["score"] is not None else "") if x)
        on = p["key"] == q.get("foco")
        return (f'<li><a class="pn-row{" on" if on else ""}" data-k="{_e(p["key"])}" href="{_e(case_url(p, q))}"'
                f'{" aria-current=true" if on else ""}>{_mini(p, pref, kinds)}<span class=pn-row-t><b>{_e(p["company"])}</b> · '
                f'{_e(p["title"])}<span class=pn-row-s>{_e(sub)}</span></span><span class=chev aria-hidden=true>›</span></a></li>')
    shown, rest = points[:panorama.LISTED], points[panorama.LISTED:]
    opened = " open" if any(p["key"] == q.get("foco") for p in rest) else ""
    more = (f'<li class=fold><details{opened}><summary>Ver {len(rest)} más</summary><ul class=plist>{"".join(row(p) for p in rest)}</ul>'
            '</details></li>') if rest else ""
    return f'<ul class=plist>{"".join(row(p) for p in shown)}{more}</ul>'


def _side(stage, in_stage, found, pref, kinds, comet, q, state):
    """The open stage: its zoomed disc (on a phone it sits above the list), the search and the list."""
    name = panorama.STAGES[stage]
    query = q.get("q", "")
    if not in_stage:
        body = f'<p class=hint>Aún no hay oportunidades en {_e(name)}. Cuando una llegue aquí, aparece en esta lista.</p>'
    elif not found:
        body = f'<p class=hint>Ninguna de las {len(in_stage)} de {_e(name)} coincide con «{_e(query)}».</p>'
    else:
        body = _rows(found, pref, kinds, q)
    zoom = _disc(in_stage, stage, pref, kinds, comet, state, detail=True) if in_stage else ""
    counted = (f"{len(found)} de {len(in_stage)}" if query else f"{len(in_stage)}")
    return (f'<section class=pano-side id=etapa aria-labelledby=etapa-t><div class=pano-head><h2 id=etapa-t>{_e(name)}</h2>'
            f'<p class=hint>{counted} {"oportunidad" if len(in_stage) == 1 else "oportunidades"}</p>'
            f'<a class=btn href="{_e(lane_url(q, etapa="", q="", foco=""))}">Ver todas las etapas</a></div>'
            f'<div class=pano-zoom>{zoom}</div>'
            f'<form class=pano-search method=get action="/"><input type=hidden name=carril value=panorama>'
            f'<input type=hidden name=etapa value="{stage}"><label>Buscar empresa o puesto'
            f'<input type=search name=q value="{_e(query)}" autocomplete=off></label><button>Buscar</button></form>{body}</section>')


def _ver(csrf, pref):
    groups = "".join(
        f'<fieldset><legend>{VER_LABELS[name]}</legend>{segmented_html(VER_LABELS[name], options, pref[name], name=name)}</fieldset>'
        for name, options in vistas.PANORAMA_VER.items())
    return (f'<details class=pano-ver><summary>Ver</summary><form method=post action=/panorama/ver>{_hidden(csrf)}{groups}'
            '<div class=row><button>Guardar</button></div></form></details>')


def _reading(pref):
    """The sentence that explains the drawing, from the same saved choices that draw it."""
    color = {"estado": "el color su estado", "encaje": "el color su encaje con tu búsqueda"}[pref["color"]]
    shape = {"origen": "la forma de dónde llegó", "tipo": "la forma el tipo de puesto",
             "igual": "todas comparten la forma"}[pref["forma"]]
    return f"Cada punto es una oportunidad: el lugar dice la etapa, {color} y {shape}."


def lane(points, q, csrf, pref, comet, kinds=None, case=None):
    """The lane's body for these `points` (panorama.point dicts) and the request's query `q`. With `case` (a role's own
    case, already built) it takes the place of the stage list: the funnel stays, that role's point is lit and no stage is open."""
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
    bands = "".join(_band(i, stages[i], pref, kinds, comet, q, state if i == stage else {**state, "q": None},
                          panorama.arrange(stages[i], pref["agrupar"])[0] if stages[i] else None, current)
                    for i in range(len(panorama.STAGES)))
    still = " data-still" if stage is not None or case is not None else ""
    side = (f'<section class=pano-side id=caso-lugar>{case}</section>' if case is not None else
            _side(stage, in_stage, found, pref, kinds, comet, q, state) if stage is not None else
            '<p class="hint pano-hint">Toca una etapa para elegir una oportunidad por su nombre.</p>')
    pause = "" if stage is not None or case is not None else '<button type=button class=pano-pause data-pause hidden aria-pressed=false>Pausar giro</button>'
    head = (f'<div class=pano-bar><p class=hint>{_reading(pref)}</p>{pause}{_ver(csrf, pref)}</div>')
    return (f'<section class=pano data-pano{still} aria-label="Panorama de tus oportunidades">{head}'
            f'<div class=pano-grid><div class=pano-funnel><ol class=bands>{bands}</ol>{_legend(points, pref, q)}</div>{side}</div></section>')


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
           cx: +svg.dataset.cx, cy: +svg.dataset.cy, x: 0, y: 0 };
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
// A decision the embedded deck had Hunter confirm changes the funnel: the page is loaded again once the server has
// answered (never while Deshacer can still take it back) and says what Hunter answered, with the same link the deck's
// notice had: «Abrir ahora» after a Postular, «Retomar la preparación» when Hunter saved it but could not prepare it.
const say = d => {
  const note = document.createElement('p');
  note.className = 'flash'; note.setAttribute('role', 'status'); note.textContent = d.text + ' ';
  if (d.k && (d.warn || d.d === 'aplicar')) {
    const link = document.createElement('a');
    link.href = '/vacante?k=' + encodeURIComponent(d.k);
    link.textContent = d.warn ? 'Retomar la preparación' : 'Abrir ahora';
    note.append(link);
  }
  const side = root.querySelector('.pano-side');
  if (side) side.prepend(note);
};
// Where the tab keeps no storage the funnel is drawn again from the server's answer instead (the deck's own notice, with
// its link, stays the one notice) and the page is not loaded again.
const redraw = async () => {
  try {
    const res = await fetch(location.href, {credentials: 'same-origin', headers: {Accept: 'text/html'}});
    const page = new DOMParser().parseFromString(await res.text(), 'text/html');
    const fresh = page.querySelector('.pano-funnel'), mine = root.querySelector('.pano-funnel');
    if (!res.ok || !fresh || !mine) return;
    mine.replaceWith(document.importNode(fresh, true));
    // The strip over the case says where the role stands: draw it again, or drop its figure and facts when the role
    // has left the funnel (a discard), keeping the way back and the name.
    const strip = root.querySelector('.pano-back'), now = page.querySelector('.pano-back');
    if (strip && now) strip.replaceWith(document.importNode(now, true));
    else if (strip) for (const x of strip.querySelectorAll('.pn-mini,.pn-row-s')) x.remove();
    points = collect(); place(); wake();
  } catch (e) { /* the notice already says what Hunter saved */ }
};
// The notice crosses a page change in the tab's storage; where the browser refuses it, in the tab's window name, which
// needs no storage, for a minute at most so no later, unrelated Panorama says it.
const NAME = 'hunter-said:';
document.addEventListener('hunter:decided', ev => {
  const d = ev.detail || {}, mine = {text: d.text || '', k: d.k || '', d: d.d || '', warn: !!d.warn};
  try { sessionStorage.setItem('pano-said', JSON.stringify(mine)); } catch (e) {
    if (!d.leaving) { redraw(); return; }
    window.name = NAME + JSON.stringify(Object.assign({at: Date.now()}, mine));
    return;
  }
  if (!d.leaving) location.reload();  // a page already leaving shows the notice at its destination
});
let said = null;
try { said = JSON.parse(sessionStorage.getItem('pano-said')); sessionStorage.removeItem('pano-said'); } catch (e) { said = null; }
if (!said && window.name.startsWith(NAME)) {
  try { said = JSON.parse(window.name.slice(NAME.length)); } catch (e) { said = null; }
  window.name = '';
  if (said && Date.now() - said.at > 60000) said = null;
}
if (said && said.text) say(said);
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
reduced.addEventListener('change', () => { if (button) button.hidden = reduced.matches; last = 0; wake(); });
document.addEventListener('visibilitychange', () => { last = 0; wake(); });
if (window.IntersectionObserver) new IntersectionObserver(items => { visible = items[0].isIntersecting; last = 0; wake(); }).observe(root);
wake();
})();""".replace("DEPTH_MIN", str(panorama.DEPTH_MIN))
