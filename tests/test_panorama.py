"""Intent: Panorama, the approved plan of the funnel of opportunity points (the public issue «Panorama: show every
opportunity as a point on a seven-stage funnel»). One point per opportunity in seven stages; the state is
`proceso_ui.classify`'s group and step (a ring for «toca», hollow only for «empujon», never lateness read alone); a
stage with more than ten roles lists ten and folds the rest; the list searches the whole stage without accents; a row
links to its own case by key; the tracks follow the plan's counts (one up to 11, two up to 48, two arms from 49) and
turn opposite ways; a trail fades with the days. Roles are invented."""
import math
import re

import pytest

from tooling import panorama, panorama_ui, vistas, workflow
from tests.support_app import _contrast, _db, _tokens
from tests.support_discover import TODAY


def _point(n, stage=0, state="sin", company=None, title=None, **kw):
    base = {"key": f"https://example.invalid/jobs/{n}", "company": company or f"Co {n:02d}", "title": title or f"Role {n}",
            "location": "Remote", "stage": stage, "state": state, "rec": "CONSIDER", "score": 60, "profile": "p", "origin": "b",
            "days": None, "href": f"/?carril=decidir&k=job{n}", "step": "", "why": ""}
    return {**base, **kw}


@pytest.mark.parametrize("n, tracks, galaxy", [(1, 1, False), (11, 1, False), (12, 2, False), (48, 2, False), (49, 0, True), (96, 0, True)])
def test_a_stage_has_the_tracks_its_count_asks_for(n, tracks, galaxy):
    geo, placed = panorama.place([_point(i) for i in range(n)], 0)
    assert geo["galaxy"] is galaxy and len(placed) == n
    assert (len({p["ua"] for p in placed}) if not galaxy else 0) == tracks
    assert {p["mode"] for p in placed} == {"arm" if galaxy else "ring"}


def test_the_two_tracks_turn_opposite_ways_and_the_arms_together():
    _, placed = panorama.place([_point(i) for i in range(30)], 2)
    outer, inner = [p for p in placed if p["ua"] == max(q["ua"] for q in placed)], [p for p in placed if p["ua"] < max(q["ua"] for q in placed)]
    assert {round(p["speed"], 5) for p in outer} == {round(-1 / 45, 5)} and {round(p["speed"], 5) for p in inner} == {round(1 / 25.7, 5)}
    _, arms = panorama.place([_point(i) for i in range(60)], 0)
    assert {p["speed"] for p in arms} == {-1 / 45}


def test_every_point_sits_inside_its_own_stage_ellipse():
    for n in (5, 30, 96):
        geo, placed = panorama.place([_point(i) for i in range(n)], 3)
        for p in placed:
            assert ((p["x"] - geo["cx"]) / geo["a"]) ** 2 + ((p["y"] - geo["cy"]) / geo["b"]) ** 2 <= 1.0001
    widths = [panorama.place([_point(i) for i in range(5)], s)[0]["a"] for s in range(7)]
    assert [round(w / widths[0], 2) for w in widths] == [1.0, 0.87, 0.79, 0.69, 0.56, 0.43, 0.3]


def test_an_ellipse_is_filled_by_equal_length_not_equal_angle():
    cx, cy, a, b = 150, 28, 141, 20
    spots = [panorama.ring_point(cx, cy, a, b, f / 8) for f in range(8)]
    gaps = [math.dist(spots[i], spots[(i + 1) % 8]) for i in range(8)]
    assert max(gaps) / min(gaps) < 1.05
    by_angle = [(cx + a * math.cos(2 * math.pi * f / 8), cy + b * math.sin(2 * math.pi * f / 8)) for f in range(8)]
    angle_gaps = [math.dist(by_angle[i], by_angle[(i + 1) % 8]) for i in range(8)]
    assert max(angle_gaps) / min(angle_gaps) > 1.5  # what equal angles would give, the thing this avoids


def test_the_state_comes_from_the_group_and_step_never_from_lateness():
    assert panorama.state_of({"group": "toca", "step": "preparar"}) == "toca"  # a late preparation still is the person's turn
    assert panorama.state_of({"group": "toca", "step": "entrevista"}) == "toca"
    assert panorama.state_of({"group": "toca", "step": "empujon"}) == "empujon"
    assert panorama.state_of({"group": "espera", "step": "espera"}) == "marcha"
    assert panorama.state_of({"group": "pausa", "step": "pausa"}) == "pausa"


def test_a_stage_lists_ten_rows_and_folds_the_rest_and_search_covers_the_fold():
    points = [_point(i, company="Lumbre" if i == 17 else None, title="Pájaro Lead" if i == 17 else None) for i in range(26)]
    html = panorama_ui._rows(points, {"color": "estado", "forma": "origen"}, {}, {})
    assert html.count('class="pn-row') == 26 and "Ver 16 más" in html
    assert html.index("Ver 16 más") > html.index(points[9]["href"].split("&k=")[1]) and html.index("Ver 16 más") < html.index(points[10]["href"].split("&k=")[1])
    assert [p["company"] for p in panorama.search(points, "pajaro lumbre")] == ["Lumbre"]
    assert panorama.search(points, "zzz") == []


def test_a_trail_fades_with_the_days_and_is_absent_for_a_pause_a_nudge_and_a_week():
    strengths = [panorama.trail(_point(1, state="marcha", days=d)) for d in range(8)]
    assert strengths == [1.0, 0.85, 0.7, 0.55, 0.35, 0.35, 0.35, 0.0]
    for state in ("pausa", "empujon", "sin"):
        assert panorama.trail(_point(1, state=state, days=0)) == 0


def test_hollow_and_ring_belong_to_their_states_only():
    pref = {"color": "estado", "forma": "origen", "agrupar": "juntas", "etiqueta": "empresa"}
    points = [_point(1, 1, "toca"), _point(2, 2, "empujon"), _point(3, 2, "marcha"), _point(4, 0, "pausa")]
    html = panorama_ui.lane(points, {}, "tok", pref, "estela")
    assert html.split("pano-legend")[0].count("pn-ring") == 1 and html.split("pano-legend")[0].count("is-hollow") == 1 and html.split("pano-legend")[0].count("is-held") == 1
    assert "<script" not in html and html.count("<li><a class=\"band") == 7


def test_the_colours_panorama_uses_keep_their_contrast_in_both_themes():
    import re as _re
    from tooling import ui_base
    used = set(_re.findall(r"var\(--([a-z-]+)\)", __import__("tooling.panorama_css", fromlist=["CSS"]).CSS))
    light, dark = _re.findall(r":root\{([^}]*)\}", ui_base.CSS)[:2]
    for block in (light, dark):
        t = {**_tokens(light), **_tokens(block)}
        assert {u for u in used if not u.startswith(("t-", "sp-", "r-"))} <= set(t)
        for ink in ("bar", "consider", "muted", "fg"):
            assert _contrast(t[ink], t["card"]) >= 4.5, ink
            assert _contrast(t[ink], t["bg"]) >= 4.5, ink
        assert _contrast(t["field"], t["card"]) >= 3


def test_the_front_page_opens_on_panorama_and_the_choice_to_open_on_the_deck_is_kept(running):
    b = running.browser
    page = b.get("/")[2]
    assert "data-pano" in page
    vistas.save_panorama_abre("mazo")
    assert "data-pano" not in b.get("/")[2]
    assert "data-pano" in b.get("/?carril=panorama")[2]


def test_a_stage_opens_its_list_and_each_row_opens_its_own_case_by_key(running):
    b = running.browser
    rows = _db(running, "SELECT key, company, title FROM opportunities")
    page = b.get("/?carril=panorama&etapa=0")[2]
    links = re.findall(r'class="pn-row[^"]*" data-k="([^"]+)" href="([^"]+)"', page)
    assert links, "the deck's roles are listed"
    import html
    import urllib.parse
    for key, href in links:
        assert f"/?carril=decidir&k={urllib.parse.quote(html.unescape(key), safe='')}&desde=panorama&etapa=0" in html.unescape(href)
    assert {html.unescape(k) for k, _ in links} <= {r[0] for r in rows}
    one = rows[0]
    word = re.sub(r"[^a-z]", "", one[1].lower())[:4]
    found = b.get(f"/?carril=panorama&etapa=0&q={word}")[2]
    assert "Buscar empresa o puesto" in found and 'type=search name=q' in found


def test_a_role_in_motion_is_a_point_of_its_stage_and_its_case_leads_back(running):
    b = running.browser
    keys = [r[0] for r in _db(running, "SELECT key FROM opportunities")]
    workflow.decide(keys[0], "To Apply", TODAY)
    workflow.decide(keys[1], "To Apply", TODAY)
    workflow.transition(keys[1], "Applied", "To Apply", TODAY)
    page = b.get("/?carril=panorama&etapa=2")[2]
    assert "Postulada" in page and "carril=curso&amp;k=" in page
    import urllib.parse
    quoted = urllib.parse.quote(keys[1], safe="")
    case = b.get(f"/?carril=curso&k={quoted}&desde=panorama&etapa=2&q=")[2]
    assert "‹ Panorama" in case and f"foco={quoted}" in case.replace("%2F", "%2F")


def test_ver_saves_four_choices_and_refuses_an_unknown_one(running):
    b = running.browser
    csrf = b.csrf()
    status, hdrs, _ = b.post("/panorama/ver", {"csrf": csrf, "color": "encaje", "forma": "tipo", "agrupar": "origen", "etiqueta": "puntaje"})
    assert status == 303 and hdrs["Location"] == "/?carril=panorama"
    assert vistas.panorama_ver() == {"color": "encaje", "forma": "tipo", "agrupar": "origen", "etiqueta": "puntaje"}
    b.post("/panorama/ver", {"csrf": csrf, "color": "rojo", "forma": "tipo", "agrupar": "origen", "etiqueta": "puntaje"})
    assert vistas.panorama_ver()["color"] == "encaje"  # the refused save changed nothing
