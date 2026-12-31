"""Panorama's data and geometry: one point per opportunity on a seven-stage funnel. Presentation only: it reads what the
home already holds and never scores, sends or asks a model.

A point's stage is where the role stands (`STAGES`, the same seven words as `workflow.STAGES` plus «Por decidir»). Its
state comes from `proceso_ui.classify`: the item's group and step, never lateness read on its own. «toca» wears a ring;
only the step `empujon` («sin respuesta») is hollow. Fit is the case's own triage recommendation as `core.score_row`
returns it, never a cut-off of this module.

The geometry is deterministic so the server can draw every point and the page script only moves it: `place` gives each
point of a stage its track and its place on it, `ring_point` the spot of a fraction of a flattened ellipse's length
(equal arclength, so the tips of a flat ellipse do not bunch up) and `spiral_point` the spot on one of the two arms a
stage of more than `GALAXY_FROM` points forms. The script (panorama_ui.SCRIPT) repeats this arithmetic.
"""
import bisect
import math
import unicodedata

from tooling import workflow

STAGES = ("Por decidir", "Preparando", "Postulada", "Primera llamada", "Técnica", "Final", "Oferta")
STAGE_OF_STATUS = {status: STAGES.index(label) for status, label in workflow.STAGES.items()}
WIDTHS = (1.0, 0.87, 0.79, 0.69, 0.56, 0.43, 0.30)  # each stage's ellipse over the first one's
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


def place(points, stage, width=300, detail=False):
    """Lays out one stage's `points` (already arranged). Returns (geometry, placed): the disc's box and its rings, and
    each point with its `x`, `y`, its motion (`mode` "ring" or "arm" and what the script needs) and `angle`, the
    direction it travels, in degrees."""
    n = len(points)
    height = shape(n, detail)
    cx, cy = width / 2, height / 2
    a = (width / 2 - 9) * (1.0 if detail else WIDTHS[stage])
    b = min(height * 0.37, a * 0.38) if not detail else height * 0.37
    geo = {"w": width, "h": height, "cx": cx, "cy": cy, "a": a, "b": b, "rings": [], "galaxy": n >= GALAXY_FROM}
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
