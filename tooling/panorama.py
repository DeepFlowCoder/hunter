"""Panorama's data and geometry: one point per opportunity on a seven-stage funnel. Presentation only: it reads what the
home already holds and never scores, sends or asks a model.

A point's stage is where the role stands (`STAGES`, the same seven words as `workflow.STAGES` plus «Por decidir»). Its
state comes from `proceso_ui.classify`: the item's group and step, never lateness read on its own. «toca» wears a ring;
only the step `empujon` («sin respuesta») is hollow. Fit is the case's own triage recommendation as `core.score_row`
returns it, never a cut-off of this module.

The geometry is deterministic so the server can draw every point and the page script only moves it: `place` gives each
point of a stage its track and its place on it, `ring_point` the spot of a fraction of a flattened ellipse's length
(equal arclength, so the tips of a flat ellipse do not bunch up) and `spiral_point` the spot on one of the two arms a
stage of more than `GALAXY_FROM` points forms. Por decidir is drawn by `place_groups` instead: one cluster of rings per
recommendation, side by side. An orbit's width is the share of roles at its stage or past it (`widths`), and `reached`
gives the counts the stage-to-stage conversion is read from. The script (panorama_ui.SCRIPT) repeats this arithmetic.
"""
import bisect
import functools
import math
import unicodedata

from tooling import workflow

STAGES = ("Por decidir", "Preparando", "Postulada", "Primera llamada", "Técnica", "Final", "Oferta")
STAGE_OF_STATUS = {status: STAGES.index(label) for status, label in workflow.STAGES.items()}
WIDTH_FLOOR = 0.12  # the narrowest orbit, over the widest: a stage of one role in hundreds stays a visible ellipse
SPACING = 11  # view box units between neighbouring points: the largest point (radius 5) never touches the next
CLEAR = 17  # between neighbours of an orbit's track: two «Te toca» rings (radius 8.2) never overlap
ROUND = 0.8  # a narrow orbit's height over its width at most: it rounds out into its band rather than crowd its points
GROUP_RATIO = 0.45  # a Por decidir cluster's height over its width, flattened like the orbits
ONE_TRACK = 11  # up to this many points a stage has one track; up to GALAXY_FROM - 1, two
GALAXY_FROM = 49  # from this many points a stage draws two spiral arms
OUTER_SECONDS, INNER_SECONDS = 45.0, 25.7  # one turn of the outer track, of the inner one the other way round
INNER_SCALE = 0.6  # the inner track's size over the outer one's
TRAIL_DAYS = (1.0, 0.85, 0.7, 0.55, 0.35, 0.35, 0.35)  # strength of the recent-change trail by days since, then none
DEPTH_MIN = .78  # the far side of an orbit keeps 3:1 against the card and page in both themes (tests/test_panorama.py)
LISTED = 10  # rows of a stage list shown at once; the rest wait in a fold (quadrant.LISTED)
SAMPLES = 360

STATES = (("marcha", "En marcha"), ("toca", "Te toca"), ("empujon", "Sin respuesta"), ("sin", "Sin decidir"),
          ("pausa", "En pausa"))
STATE_WORDS = dict(STATES)
RECS = (("APPLY", "Postular"), ("CONSIDER", "Considerar"), ("SKIP", "No pasa"), ("SIN", "Sin lectura"))
REC_WORDS = dict(RECS)
ORIGINS = (("b", "Bolsa o sitio"), ("k", "Referencia confirmada"), ("r", "La trajiste tú"), ("t", "Reclutador"))
ORIGIN_WORDS = dict(ORIGINS)


def fold(text):
    """Lower case without accents: «Pájaro» is found by «pajaro»."""
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if not unicodedata.combining(c))


def recommendation(result):
    """«APPLY», «CONSIDER» or «SKIP» from a triage result, «SIN» when the role has no reading."""
    value = (result or {}).get("recommendation")
    return value if value in ("APPLY", "CONSIDER", "SKIP") else ("SKIP" if value else "SIN")


def origin(row, recruiters=()):
    """Where the role came from: a confirmed referral, a recruiter's message, a vacancy the person brought, or a board."""
    if row.get("ref_state") == "confirmed":
        return "k"
    if row.get("key") in recruiters:
        return "t"
    return "r" if row.get("captured") else "b"


def state_of(item):
    """A role in motion -> its point's state from its `proceso_ui.classify` group and step."""
    if item["group"] == "pausa":
        return "pausa"
    if item["group"] == "toca":
        return "empujon" if item["step"] == "empujon" else "toca"
    return "marcha"


def days_since(since, today):
    a, b = workflow.date(since), workflow.date(today)
    return max(0, (b - a).days) if a and b else None


def trail(point):
    """The strength of the recent-change trail, 0 when there is none: none for a paused role or one that waits past its
    due day, and none after six days."""
    if point["state"] in ("pausa", "empujon", "sin") or point["days"] is None:
        return 0.0
    return TRAIL_DAYS[point["days"]] if point["days"] < len(TRAIL_DAYS) else 0.0


def point(row, stage, state, result, *, origin_, days, href, step="", why="", posting=None):
    """One opportunity, all it takes to draw it and to list it. `result` is the triage result, or None."""
    score = (result or {}).get("final_score")
    return {"key": row["key"], "company": row.get("company") or "", "title": row.get("title") or "(sin título)",
            "location": row.get("location") or "", "stage": stage, "state": state, "rec": recommendation(result),
            "score": round(score) if isinstance(score, (int, float)) else None, "profile": (result or {}).get("profile") or "",
            "origin": origin_, "days": days, "href": href, "step": step, "why": why, "posting": posting}


def stage_index(item):
    """A role in motion -> the funnel stage of its status; a paused one waits with Por decidir."""
    return 0 if item["group"] == "pausa" else STAGE_OF_STATUS.get(item["row"].get("status"), 0)


def by_stage(points):
    out = [[] for _ in STAGES]
    for p in points:
        out[p["stage"]].append(p)
    return out


def arrange(points, grouping):
    """The order of a stage's points around its tracks: arrival order, or each group of a kind side by side."""
    if grouping == "tipo":
        return sorted(points, key=lambda p: (fold(p["profile"]), p["key"]))
    if grouping == "origen":
        return sorted(points, key=lambda p: ("bkrt".index(p["origin"]), p["key"]))
    return sorted(points, key=lambda p: p["key"])


def search(points, query):
    """The points whose company or position holds every word of `query`, over the whole stage, accents and case apart."""
    words = fold(query).split()
    return [p for p in points if all(w in fold(p["company"] + " " + p["title"]) for w in words)]


def reached(counts):
    """How many roles stand at each stage or past it: a role in Oferta went through every stage before it. The
    conversion a band shows is reached[i] of reached[i - 1]."""
    out, total = [], 0
    for n in reversed(counts):
        total += n
        out.append(total)
    return out[::-1]


@functools.lru_cache(maxsize=None)
def fit(n):
    """The narrowest width (over the widest orbit) whose tracks seat `n` points CLEAR apart, and every two points
    SPACING apart, measured on the very tracks `place` draws; the whole width when even that cannot. An arm stage takes
    the whole width: its arms crowd toward the centre whatever their width."""
    if n >= GALAXY_FROM:
        return 1.0
    def apart(scale):
        placed = place([{} for _ in range(n)], scale)[1]
        spots = [(p["x"], p["y"]) for p in placed]
        tracks = [[(p["x"], p["y"]) for p in placed if p["ua"] == ua] for ua in {p["ua"] for p in placed}]
        return (all(math.dist(p, q) >= CLEAR for t in tracks if len(t) > 1 for p, q in zip(t, t[1:] + t[:1]))
                and all(math.dist(p, q) >= SPACING for i, p in enumerate(spots) for q in spots[i + 1:]))
    if apart(WIDTH_FLOOR):
        return WIDTH_FLOOR
    if not apart(1.0):
        return 1.0
    low, high = WIDTH_FLOOR, 1.0
    while high - low > 0.002:  # of the widest orbit: under a third of a pixel
        mid = (low + high) / 2
        low, high = (low, mid) if apart(mid) else (mid, high)
    return high


def widths(counts):
    """Each stage's orbit width over the widest one: its share of every role (`reached`), never under WIDTH_FLOOR nor
    narrower than its own points need."""
    reach = reached(counts)
    return [max(WIDTH_FLOOR, (r / reach[0]) if reach[0] else 0.0, fit(n)) for r, n in zip(reach, counts)]


# ---- geometry ----
_TABLES = {}


def _table(a, b):
    """Cumulative length of the ellipse (a, b) sampled by angle, to place by length."""
    key = (round(a, 3), round(b, 3))
    if key not in _TABLES:
        total, arc = 0.0, [0.0]
        for i in range(1, SAMPLES + 1):
            t = 2 * math.pi * (i - 0.5) / SAMPLES
            total += math.hypot(a * math.sin(t), b * math.cos(t))
            arc.append(total)
        _TABLES[key] = arc
    return _TABLES[key]


def ring_angle(a, b, fraction):
    arc = _table(a, b)
    goal = (fraction % 1.0) * arc[-1]
    i = bisect.bisect_left(arc, goal)
    i = min(max(i, 1), SAMPLES)
    lo, hi = arc[i - 1], arc[i]
    return 2 * math.pi * (i - 1 + ((goal - lo) / (hi - lo) if hi > lo else 0)) / SAMPLES


def ring_point(cx, cy, a, b, fraction):
    t = ring_angle(a, b, fraction)
    return cx + a * math.cos(t), cy + b * math.sin(t)


def spiral_point(cx, cy, a, b, theta, radius):
    """A spot of a spiral arm: `radius` is the share (0 to 1) of the ellipse's axes, `theta` its angle."""
    return cx + a * radius * math.cos(theta), cy + b * radius * math.sin(theta)


def arm_angles(count, arm):
    """The (angle, share of the axes) of each seat of one of the two arms, evenly along it."""
    seats = max(1, math.ceil((count - arm) / 2))
    out = []
    for j in range(seats):
        f = j / (seats - 1) if seats > 1 else 0.5
        r = math.sqrt(0.047 + (1 - 0.047) * f)
        out.append((arm * math.pi + 0.4 + (r - 0.217) * 2 * math.pi * 0.725 / 0.783, r))
    return out


def shape(n, detail=False):
    """(view box height, axis ratio) of a stage's disc by how many points it holds: a stage grows before its points
    would overlap."""
    if detail:
        return 200
    return 56 if n <= ONE_TRACK else 84 if n < GALAXY_FROM else 150


def place(points, scale=1.0, width=300, detail=False):
    """Lays out one stage's `points` (already arranged) on an orbit `scale` of the widest one wide (`widths`). Returns
    (geometry, placed): the disc's box and its rings, and each point with its `x`, `y`, its motion (`mode` "ring" or
    "arm" and what the script needs) and `angle`, the direction it travels, in degrees."""
    n = len(points)
    height = shape(n, detail)
    cx, cy = width / 2, height / 2
    a = (width / 2 - 9) * (1.0 if detail else scale)
    galaxy = n >= GALAXY_FROM
    b = height * 0.37 if detail else min(height * 0.37, a * (0.38 if galaxy else ROUND))
    geo = {"w": width, "h": height, "cx": cx, "cy": cy, "a": a, "b": b, "rings": [], "galaxy": galaxy}
    placed = []
    if n == 0:
        return geo, placed
    if geo["galaxy"]:
        geo["rings"] = [(a, b)]
        order = iter(points)
        for arm in (0, 1):
            for theta, r in arm_angles(n, arm):
                p = next(order, None)
                if p is None:
                    break
                x, y = spiral_point(cx, cy, a, b, theta, r)
                placed.append({**p, "x": x, "y": y, "mode": "arm", "theta": theta, "r": r, "speed": -1 / OUTER_SECONDS,
                               "angle": _heading(a, b, theta, r)})
        return geo, placed
    tracks = 1 if n <= ONE_TRACK else 2
    outer = n if tracks == 1 else round(n / (1 + INNER_SCALE))
    for k, (chunk, scale, speed) in enumerate(((points[:outer], 1.0, -1 / OUTER_SECONDS),
                                              (points[outer:], INNER_SCALE, 1 / INNER_SECONDS))[:tracks]):
        ua, vb = a * scale, b * scale
        geo["rings"].append((ua, vb))
        for i, p in enumerate(chunk):
            f = (i + 0.5 + k * 0.41) / len(chunk)
            x, y = ring_point(cx, cy, ua, vb, f)
            x2, y2 = ring_point(cx, cy, ua, vb, f + (0.002 if speed > 0 else -0.002))
            placed.append({**p, "x": x, "y": y, "mode": "ring", "f": f, "ua": ua, "vb": vb, "speed": speed,
                           "angle": math.degrees(math.atan2(y2 - y, x2 - x))})
    return geo, placed


def _heading(a, b, theta, r):
    """The direction a point of an arm travels, in degrees: the arm turns by decreasing angle, as the outer track does."""
    return math.degrees(math.atan2(-b * r * math.cos(theta), a * r * math.sin(theta)))


# ---- Por decidir by recommendation ----
GROUPS = ("APPLY", "CONSIDER", "SKIP", "SIN")  # Por decidir's clusters, left to right


def groups(points):
    """(recommendation, its points) for each recommendation Por decidir holds, in GROUPS order."""
    return [(rec, [p for p in points if p["rec"] == rec]) for rec in GROUPS if any(p["rec"] == rec for p in points)]


def _seats(a, m, spacing):
    """How many points each of `m` rings of a cluster of half width `a` seats, innermost first."""
    b = a * GROUP_RATIO
    return [max(1, int(_length(a * k / m, b * k / m) / spacing)) for k in range(1, m + 1)]


def _length(a, b):
    return 2 * math.pi * math.sqrt((a * a + b * b) / 2)


def _cluster(n, room, spacing):
    """(half width, rings) of the smallest cluster that seats `n` points, rings never closer than 0.8 spacing apart,
    within `room`; past it the cluster takes the whole room and its rings share what they can."""
    a = spacing
    while True:
        rings = max(1, min(8, int(a * GROUP_RATIO / (0.8 * spacing))))
        if sum(_seats(a, rings, spacing)) >= n or a >= room:
            return min(a, room), rings
        a += 2


def _share(n, seats):
    """`n` points over rings of these seats, as near their seats' proportions as whole points allow."""
    total = sum(seats)
    exact = [n * s / total for s in seats]
    out = [int(x) for x in exact]
    for i in sorted(range(len(seats)), key=lambda i: out[i] - exact[i])[:n - sum(out)]:
        out[i] += 1
    return out


def _floored(roots, part):
    """The roots as weights, those under a `part`-th of the weights' own sum raised to it: raising one raises the sum,
    so the floor is taken again over what stays above it until none falls under."""
    low = set()
    while True:
        floor = sum(r for i, r in enumerate(roots) if i not in low) / (part - len(low))
        under = {i for i, r in enumerate(roots) if i not in low and r < floor}
        if not under:
            return [floor if i in low else r for i, r in enumerate(roots)]
        low |= under


def place_groups(points, width=300, detail=False):
    """Lays out Por decidir: one cluster of rings per recommendation (`groups`, each already arranged), side by side.
    Each cluster's slot is as wide as the square root of its count over the others' (a cluster's area follows its
    count), never under a fifth of their sum so its count fits under it, and the cluster is as small as its points
    allow inside it. Returns (geometry, placed) as `place` does, the
    geometry with `groups`: each recommendation, its count and its slot (`x`, `span`), which the counts under the
    drawing line up with; each point carries its own cluster's centre (`cx`, `cy`)."""
    parts = groups(points)
    spacing = SPACING * (1.5 if detail else 1)
    weights = _floored([math.sqrt(len(ps)) for _, ps in parts], 5)
    x, slots = 0.0, []
    for (rec, ps), w in zip(parts, weights):
        span = width * w / sum(weights)
        a, rings = _cluster(len(ps), max(spacing, span / 2 - 6), spacing)
        slots.append((rec, ps, x, span, a, rings))
        x += span
    height = max([56] + [2 * a * GROUP_RATIO + 2 * spacing for *_, a, _ in slots])
    geo = {"w": width, "h": height, "cx": width / 2, "cy": height / 2, "a": width / 2 - 9, "b": height * 0.37,
           "rings": [], "galaxy": False, "groups": []}
    placed = []
    for rec, ps, x, span, a, m in slots:
        cx, cy, b = x + span / 2, height / 2, a * GROUP_RATIO
        geo["groups"].append({"rec": rec, "n": len(ps), "x": x, "span": span, "cx": cx, "a": a})
        seats = _seats(a, m, spacing)
        counts = _share(len(ps), seats)
        order = iter(ps)
        for k in range(m - 1, -1, -1):  # the outer ring first, as `place` fills the outer track first
            ua, vb = a * (k + 1) / m, b * (k + 1) / m
            speed = -1 / OUTER_SECONDS if (m - 1 - k) % 2 == 0 else 1 / INNER_SECONDS
            if counts[k]:
                geo["rings"].append((cx, ua, vb))
            for i in range(counts[k]):
                p = next(order)
                f = (i + 0.5 + k * 0.41) / counts[k]
                px, py = ring_point(cx, cy, ua, vb, f)
                x2, y2 = ring_point(cx, cy, ua, vb, f + (0.002 if speed > 0 else -0.002))
                placed.append({**p, "x": px, "y": py, "mode": "ring", "f": f, "ua": ua, "vb": vb, "speed": speed,
                               "cx": cx, "cy": cy, "angle": math.degrees(math.atan2(y2 - py, x2 - px))})
    return geo, placed
