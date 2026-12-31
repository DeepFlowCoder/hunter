"""Intent: Panorama, the approved plan of the funnel of opportunity points (the public issue «Panorama: show every
opportunity as a point on a seven-stage funnel»). One point per opportunity in seven stages; the state is
`proceso_ui.classify`'s group and step (a ring for «toca», hollow only for «empujon», never lateness read alone); a
stage with more than ten roles lists ten and folds the rest; the list searches the whole stage without accents; a row
links to its own case by key; the tracks follow the plan's counts (one up to 11, two up to 48, two arms from 49) and
turn opposite ways; a trail fades with the days. Roles are invented."""
import html
import math
import re
import sqlite3
import urllib.parse

import pytest

from tooling import grouping, panorama, panorama_ui, phone, vistas, workflow
from tests.support_app import Browser, _contrast, _db, _tokens
from tests.support_discover import TODAY


def _over(ink, ground, alpha):
    """The colour `ink` drawn at `alpha` opacity over `ground`, both #rrggbb."""
    mixed = [round(int(ink[i:i + 2], 16) * alpha + int(ground[i:i + 2], 16) * (1 - alpha)) for i in (1, 3, 5)]
    return "#" + "".join(f"{c:02x}" for c in mixed)


def _point(n, stage=0, state="sin", company=None, title=None, **kw):
    base = {"key": f"https://example.invalid/jobs/{n}", "company": company or f"Co {n:02d}", "title": title or f"Role {n}",
            "location": "Remote", "stage": stage, "state": state, "rec": "CONSIDER", "score": 60, "profile": "p", "origin": "b",
            "days": None, "href": f"/?carril=decidir&k=job{n}", "step": "", "why": ""}
    return {**base, **kw}


@pytest.mark.parametrize("n, tracks, galaxy", [(1, 1, False), (11, 1, False), (12, 2, False), (48, 2, False), (49, 0, True), (96, 0, True)])
def test_a_stage_has_the_tracks_its_count_asks_for(n, tracks, galaxy):
    geo, placed = panorama.place([_point(i) for i in range(n)])
    assert geo["galaxy"] is galaxy and len(placed) == n
    if galaxy:  # two arms: each seat's angle less its own spiral's turn leaves 0 or half a turn
        turn = lambda p: p["theta"] - 0.4 - (p["r"] - 0.217) * 2 * math.pi * 0.725 / 0.783  # noqa: E731
        assert {round(turn(p) / math.pi) % 2 for p in placed} == {0, 1}
    else:
        assert len({p["ua"] for p in placed}) == tracks
    assert {p["mode"] for p in placed} == {"arm" if galaxy else "ring"}


def test_the_two_tracks_turn_opposite_ways_and_the_arms_together():
    _, placed = panorama.place([_point(i) for i in range(30)])
    outer, inner = [p for p in placed if p["ua"] == max(q["ua"] for q in placed)], [p for p in placed if p["ua"] < max(q["ua"] for q in placed)]
    assert {round(p["speed"], 5) for p in outer} == {round(-1 / 45, 5)} and {round(p["speed"], 5) for p in inner} == {round(1 / 25.7, 5)}
    _, arms = panorama.place([_point(i) for i in range(60)])
    assert {p["speed"] for p in arms} == {-1 / 45}


def test_every_point_sits_inside_its_own_stage_ellipse():
    for n in (5, 30, 96):
        geo, placed = panorama.place([_point(i) for i in range(n)], 0.69)
        for p in placed:
            assert ((p["x"] - geo["cx"]) / geo["a"]) ** 2 + ((p["y"] - geo["cy"]) / geo["b"]) ** 2 <= 1.0001


SAMPLE = [96, 12, 14, 8, 5, 3, 2]  # the seven stages of the 140 invented roles the journeys walk


def test_an_orbit_is_as_wide_as_its_share_of_roles_at_its_stage_or_past_it():
    """Proposal point 3: the band widths follow each stage's real share and the funnel narrows as it does."""
    assert panorama.reached(SAMPLE) == [140, 44, 32, 18, 10, 5, 2]
    widths = panorama.widths(SAMPLE)
    assert widths[0] == 1.0 and widths[1] == pytest.approx(44 / 140) and widths[2] == pytest.approx(32 / 140)
    assert widths == sorted(widths, reverse=True) and min(widths) == panorama.WIDTH_FLOOR  # the last stages keep a visible orbit
    assert panorama.widths([0] * 7) == [panorama.WIDTH_FLOOR] * 7  # an empty search draws seven small dashed orbits
    crowded = panorama.widths([100, 0, 11, 0, 0, 0, 0])[2]  # 11 of 111 roles, more than its share's orbit can seat
    assert crowded > 11 / 111
    geo, placed = panorama.place([_point(i) for i in range(11)], crowded)
    gaps = [math.dist((p["x"], p["y"]), (q["x"], q["y"])) for p, q in zip(placed, placed[1:] + placed[:1])]
    assert min(gaps) >= panorama.CLEAR * 0.99  # its points still stand apart, «Te toca» rings and all
    for n in (5, 14, 30):  # a narrow orbit rounds out rather than lay its two tracks over each other
        geo, placed = panorama.place([_point(i) for i in range(n)], panorama.fit(n))
        assert min(math.dist((p["x"], p["y"]), (q["x"], q["y"])) for i, p in enumerate(placed) for q in placed[i + 1:]) >= panorama.SPACING * 0.99


def test_each_band_after_the_first_says_how_many_of_the_stage_before_reached_it():
    points = [_point(n, stage) for stage, count in enumerate(SAMPLE) for n in range(sum(SAMPLE[:stage]), sum(SAMPLE[:stage + 1]))]
    page = panorama_ui.lane(points, {}, "tok", vistas.panorama_ver(), "estela")
    bands = re.findall(r'<li><a class="band[^"]*"[^>]*aria-label="([^"]*)".*?</a></li>', page)
    lines = [re.search(r"class=band-conv>([^<]*)<", b) for b in page.split("<li><a class=\"band")[1:]]
    assert lines[0] is None and [m.group(1) for m in lines[1:]] == [
        "44 de 140 llegaron", "32 de 44 llegaron", "18 de 32 llegaron", "10 de 18 llegaron", "5 de 10 llegaron", "2 de 5 llegaron"]
    assert "Primera llamada, 8 oportunidades, 18 de 32 llegaron" in html.unescape(bands[3])
    assert "class=band-conv" not in panorama_ui.lane([], {}, "tok", vistas.panorama_ver(), "estela")  # nothing reached nothing


def test_por_decidir_draws_one_cluster_per_recommendation_with_its_count():
    """Proposal point 2: Por decidir grouped by recommendation (Postular, Considerar, No pasa, Sin lectura) with a count
    per group, in place of one spiral."""
    recs = ["APPLY"] * 18 + ["CONSIDER"] * 30 + ["SKIP"] * 5 + ["SIN"] * 43
    points = [_point(n, rec=rec) for n, rec in enumerate(recs)]
    geo, placed = panorama.place_groups(points)
    assert [(g["rec"], g["n"]) for g in geo["groups"]] == [("APPLY", 18), ("CONSIDER", 30), ("SKIP", 5), ("SIN", 43)]
    assert len(placed) == 96 and len({p["key"] for p in placed}) == 96
    for g in geo["groups"]:
        mine = [p for p in placed if p["rec"] == g["rec"]]
        assert {p["cx"] for p in mine} == {g["cx"]}  # one cluster per recommendation, turning about its own centre
        for p in mine:  # inside its own ellipse and its own slot, so no two clusters mix
            assert ((p["x"] - g["cx"]) / g["a"]) ** 2 + ((p["y"] - geo["cy"]) / (g["a"] * panorama.GROUP_RATIO)) ** 2 <= 1.0001
            assert g["x"] <= p["x"] <= g["x"] + g["span"]
    assert min(g["span"] for g in geo["groups"]) >= sum(g["span"] for g in geo["groups"]) / 5 * 0.99  # room for the smallest count
    page = panorama_ui.lane(points, {}, "tok", vistas.panorama_ver(), "estela")
    counts = re.search(r"<span class=band-groups[^>]*>(.*?)</span></span>", page).group(1)
    assert re.findall(r"<b>(\d+)</b> ([^<]+)", counts) == [("18", "Postular"), ("30", "Considerar"), ("5", "No pasa"), ("43", "Sin lectura")]
    assert "Por decidir, 96 oportunidades: 18 Postular, 30 Considerar, 5 No pasa, 43 Sin lectura" in page
    zoom = panorama_ui.lane(points, {"etapa": "0"}, "tok", vistas.panorama_ver(), "estela").split("class=pano-zoom>")[1]
    assert zoom.index("band-groups") < zoom.index("pano-search")  # the open stage's zoom is grouped the same way


def _sample():
    return [_point(n, stage, state="toca" if n % 7 == 0 else "sin", origin="r" if n % 5 == 0 else "b")
            for stage, count in enumerate(SAMPLE) for n in range(sum(SAMPLE[:stage]), sum(SAMPLE[:stage + 1]))]


def test_vista_is_one_menu_with_the_reading_the_pause_both_legends_and_the_saved_choices():
    """Proposal point 4: «Pausar giro», what the label shows and the whole legend of colour and shape in one «Vista»
    menu, which shares its row with the home's title and keeps nothing of it under the funnel."""
    page = panorama_ui.lane(_sample(), {}, "tok", vistas.panorama_ver(), "estela", head="<h1>Tus oportunidades</h1>")
    menu = re.search(r'<details class="menu pano-vista"><summary>(.*?)</summary>(.*?)</details>', page)
    assert menu.group(1) == "Vista"
    inside = menu.group(2)
    spots = [inside.index(x) for x in ("Cada punto es una oportunidad", "data-pause", "class=pano-legend", "pano-shapes", "action=/panorama/ver")]
    assert spots == sorted(spots)
    assert re.findall(r"<legend>([^<]+)</legend>", inside) == list(panorama_ui.VER_LABELS.values())  # the four saved choices
    shapes = re.search(r'<ul class="pano-legend pano-shapes"[^>]*>(.*?)</ul>', inside).group(1)
    assert [html.unescape(w) for w in re.findall(r"</svg>([^<]+)</li>", shapes)] == [w for o, w in panorama.ORIGINS if o in "br"]
    outside = page.replace(menu.group(0), "")
    assert "data-pause" not in outside and "class=pano-legend" not in outside and "Cada punto es" not in outside
    assert "pano-ver" not in page and page.index("Tus oportunidades") < page.index("pano-vista") < page.index("class=bands")
    lit = panorama_ui.lane(_sample(), {"resalta": "toca"}, "tok", vistas.panorama_ver(), "estela")
    assert '<summary>Vista <span class=pano-lit>· Te toca</span></summary>' in lit  # a highlight in force is named on the closed menu
    still = panorama_ui.lane(_sample(), {}, "tok", {**vistas.panorama_ver(), "forma": "igual"}, "estela")
    assert "pano-shapes" not in still  # one shape for all needs no key


def test_the_homes_notices_fold_into_one_line_over_the_funnel_that_opens_with_a_tap():
    """Proposal point 1: the notices and the search card become one line under the title that opens when tapped, so
    the funnel starts on the first screen; with nothing in the funnel the line comes open."""
    notices = [("Reconecta Gmail", "<p class=warn>Gmail se desconectó</p>"), ("Buscar vacantes nuevas", "<article class=dcard>la tarjeta</article>")]
    page = panorama_ui.lane(_sample(), {}, "tok", vistas.panorama_ver(), "estela", head="<h1>Tus oportunidades</h1>", notices=notices)
    line = re.search(r"<details class=pano-avisos( open)?><summary><span class=pano-avisos-t>([^<]*)</span></summary>(.*?)</details>", page)
    assert line.group(1) is None and line.group(2) == "Reconecta Gmail · Buscar vacantes nuevas"
    assert line.group(3) == '<div class=pano-avisos-body><p class=warn>Gmail se desconectó</p><article class=dcard>la tarjeta</article></div>'
    assert page.index("pano-vista") < page.index("<details class=pano-avisos") < page.index("class=bands")
    empty = panorama_ui.lane([], {}, "tok", vistas.panorama_ver(), "estela", notices=notices)
    assert "<details class=pano-avisos open>" in empty
    assert "<details class=pano-avisos" not in panorama_ui.lane(_sample(), {}, "tok", vistas.panorama_ver(), "estela")


def test_the_search_card_folds_into_panoramas_line_and_stays_above_the_other_lanes(running):
    b = running.browser
    home = b.get("/")[2]
    folded = home.split("<details class=pano-avisos>")[1].split("</details>")[0]
    assert "data-card=search" in folded and home.count("data-card=search") == 1
    assert html.unescape(re.search(r"<span class=pano-avisos-t>([^<]*)<", folded).group(1)) == "Buscar vacantes nuevas"
    decide = b.get("/?carril=decidir")[2]
    assert "data-card=search" in decide and "<details class=pano-avisos" not in decide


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
    funnel = html.split("<ol class=bands>")[1].split("</ol>")[0]
    assert funnel.count("pn-ring") == 1 and funnel.count("is-hollow") == 1 and funnel.count("is-held") == 1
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
        for ink in ("bar", "consider", "muted"):  # the far side of an orbit is drawn at DEPTH_MIN, over the card and the page
            for ground in ("card", "bg"):
                assert _contrast(_over(t[ink], t[ground], panorama.DEPTH_MIN), t[ground]) >= 3, (ink, ground)


def test_the_front_page_opens_on_panorama_and_the_choice_to_open_on_the_deck_is_kept(running):
    b = running.browser
    page = b.get("/")[2]
    assert "data-pano" in page
    vistas.save_settings("vacante", "mazo")
    assert "data-pano" not in b.get("/")[2]
    assert "data-pano" in b.get("/?carril=panorama")[2]


def test_a_stage_opens_its_list_and_each_row_opens_its_own_case_by_key(running):
    b = running.browser
    rows = _db(running, "SELECT key, company, title FROM opportunities")
    page = b.get("/?carril=panorama&etapa=0")[2]
    links = re.findall(r'class="pn-row[^"]*" data-k="([^"]+)" href="([^"]+)"', page)
    assert links, "the deck's roles are listed"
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


def _phone_browser(running):
    a = running.app
    b = Browser(a.port)
    b.cookie = f"{a.cookie}={a.new_session(via='phone')}"
    return b


def _enough(vac):  # a pattern the browser sees: the phone's host name is the loopback one
    return {f"127.0.0.1:{vac}"}


def _case_on_phone(running, lane, key, via_panorama=True, phone_session=True):
    b = _phone_browser(running) if phone_session else running.browser
    suffix = "&desde=panorama&etapa=2" if via_panorama else ""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(phone, "allowed_hosts", lambda cfg, port: _enough(port))
        return b.get(f"/?carril={lane}&k={urllib.parse.quote(key, safe='')}{suffix}")[2]


def _sheet(page):
    return page.split("<section class=case")[1].split("</section>")[0]


def _titled(running, key):
    return _db(running, "SELECT title FROM opportunities WHERE key=?", (key,))[0][0]


def test_a_case_opened_from_panorama_holds_the_chosen_role_and_only_its_actions(running):
    """Review finding: En curso and Después showed the whole queue, or another role's actions, for a chosen key."""
    keys = [r[0] for r in _db(running, "SELECT key FROM opportunities")]
    for k in keys[:2]:  # sent: Esperando respuesta
        workflow.decide(k, "To Apply", TODAY)
        workflow.transition(k, "Applied", "To Apply", TODAY)
    for k in keys[2:4]:  # chosen to apply, no CV yet: the roles still to prepare, one grouped case
        workflow.decide(k, "To Apply", TODAY)
    workflow.decide(keys[4], "Hold", TODAY, return_on="2026-12-05")
    workflow.decide(keys[5], "Hold", TODAY, return_on="2026-12-05")
    pairs = [("curso", keys[0], keys[1]), ("curso", keys[1], keys[0]), ("curso", keys[2], keys[3]), ("curso", keys[3], keys[2]),
             ("despues", keys[4], keys[5]), ("despues", keys[5], keys[4])]
    for via_phone in (True, False):
        for lane, key, other in pairs:
            page = _case_on_phone(running, lane, key, phone_session=via_phone)
            sheet = _sheet(page)
            quoted = urllib.parse.quote(key, safe="")
            assert _titled(running, key) in sheet and _titled(running, other) not in sheet, (lane, key, via_phone)
            sent = {html.unescape(k) for k in re.findall(r"<form method=post action=(?:/etapa|/decidir/ahora)[^>]*>.*?name=k value=\"([^\"]*)\"", sheet)}
            assert sent == {key}, (lane, key, sent)  # every form of the sheet would act on the chosen role
            assert f"foco={quoted}" in sheet and "‹ Panorama" in sheet  # the way back is inside the sheet, never under it
            assert "etapa=2" in sheet.split("data-close-case")[0].rsplit("<a", 1)[1]  # Cerrar returns to the same stage
            funnel, place = page.split("<section class=pano-side id=caso-lugar>")  # the case sits in the funnel's own place
            assert "<section class=pano " in funnel and "<section class=case" in place
    for lane, key in (("curso", keys[4]), ("despues", keys[0]), ("curso", "https://example.invalid/nobody")):
        for via_phone in (True, False):  # a role that left the list shows no role's actions
            gone = _case_on_phone(running, lane, key, phone_session=via_phone)
            assert "ya salió de esta lista" in gone and "Volver a Panorama" in gone and "<section class=case" not in gone
            way_back = re.search(r'<a href="([^"]+)">Volver a Panorama', gone).group(1)
            assert "etapa=2#etapa" in way_back and "foco=" not in html.unescape(way_back)  # the same stage, no vanished row


def test_a_case_opened_from_panorama_says_where_the_role_stands(running):
    keys = [r[0] for r in _db(running, "SELECT key FROM opportunities")]
    workflow.decide(keys[0], "To Apply", TODAY)
    workflow.transition(keys[0], "Applied", "To Apply", TODAY)
    page = _case_on_phone(running, "curso", keys[0])
    strip = page.split("class=pano-back>")[1].split("</p>")[0]
    assert "Postulada" in strip and "En marcha" in strip and "Bolsa o sitio" in strip


def test_a_case_from_panorama_keeps_the_warning_that_the_posting_may_be_closed(running):
    key = _db(running, "SELECT key FROM opportunities")[1][0]
    workflow.decide(key, "To Apply", TODAY)
    con = sqlite3.connect(running.db)
    assert con.execute("UPDATE discovered SET posted_at=?1 WHERE key=?2", ("2020-01-01", key)).rowcount == 1
    con.commit()
    con.close()
    strip = _case_on_phone(running, "curso", key).split("class=pano-back>")[1].split("</p>")[0]
    assert "Puede estar cerrada: publicada hace" in strip and "is-warn" in strip


def test_a_case_opened_from_panorama_keeps_the_funnel_with_its_points_and_replaces_only_the_list(running):
    """Review: the case takes the stage list's place; the seven stages and every role's point stay in view."""
    key = _db(running, "SELECT key FROM opportunities")[1][0]
    workflow.decide(key, "To Apply", TODAY)
    for paired in (True, False):
        page = _case_on_phone(running, "curso", key, phone_session=paired)
        funnel = page.split("<section class=pano-side id=caso-lugar>")[0]
        assert funnel.count("<li><a class=\"band") == 7 and "<a class=\"pn-row" not in page.split("<section class=pano-side id=caso-lugar>")[1] and "<button type=button class=pano-pause" not in funnel and "data-still" in funnel
        counts = [int(n) for n in re.findall(r'class=band-n>(\d+)<', funnel)]
        assert counts == [2, 1, 0, 0, 0, 0, 0]  # the sample's two roles to decide and the one just sent to prepare, whatever etapa the link carried
        marked = re.findall(r'<a class="band on"[^>]*aria-label="([^"]*)"', funnel)
        assert len(marked) == 1 and marked[0].startswith("Preparando,")  # where the role stands, not the etapa=2 the link carried
        assert re.search(r'<a href="/\?carril=panorama" aria-current=page>Panorama</a>', page)  # the active view is Panorama
        assert page.index("<section class=pano ") < page.index("<details class=pano-week>")  # the week stays at the foot
        lit = [html.unescape(k) for k in re.findall(r'<g class="pn-pt[^"]*is-focus[^"]*" data-k="([^"]*)"', funnel)]
        assert set(lit) == {key}  # the role's own point, and only it, is lit


def test_the_deck_of_a_role_to_decide_drawn_in_the_funnel_goes_back_to_its_stage_and_leaves_the_case_the_one_filled_button(running):
    """Review: Escape presses the strip's one link back to the stage, and the first search's closing card, whose way to the
    roles is only tinted while the case holds the filled button, does not take it over because the tab is Panorama."""
    import time
    key = _db(running, "SELECT key FROM opportunities")[0][0]
    running.app.search.status = {"running": False, "started": "09:00", "finished": "09:04", "finished_on": TODAY,
                                 "lines": [], "first": True, "ended": time.monotonic()}
    page = _case_on_phone(running, "decidir", key)
    back = html.unescape(re.search(r'<p class=pano-back><a href="([^"]*)"', page).group(1))
    assert "data-embedded" in page and back == panorama_ui.back_url({"etapa": "2", "k": key})  # Escape presses this one link
    assert "id=primera-busqueda aria-live=polite data-tint" in page  # the page's own refresh keeps the card tinted too
    assert '<a class="btn t" href="/?carril=decidir">Ver las que pasan</a>' in page


def test_the_weeks_sentence_closes_panoramas_page_instead_of_leading_it(running):
    page = running.browser.get("/?carril=panorama")[2]
    assert "<h1 class=voice>Tus oportunidades</h1>" in page
    foot = page.split("<details class=pano-week>")[1].split("</details>")[0]
    assert "<a href=/embudo>" in foot and page.index("<section class=pano ") < page.index("<details class=pano-week>")


def test_an_empty_search_still_opens_on_panorama_with_its_seven_empty_stages():
    page = panorama_ui.lane([], {}, "token", vistas.panorama_ver(), "estela")
    assert page.count("<li><a class=\"band") == 7 and all(f">{name}</b><span class=band-n>0<" in page for name in panorama.STAGES)


def test_the_reading_of_the_drawing_follows_the_saved_choices_and_the_miniatures_share_its_symbols():
    pref = {**vistas.panorama_ver(), "color": "encaje", "forma": "tipo"}
    sentence = panorama_ui._reading(pref)
    assert "encaje" in sentence and "tipo de puesto" in sentence and "estado" not in sentence
    held = panorama_ui._mini(_point(1, state="pausa"), pref, {"p": "s"})
    assert "glyph" in held and "is-held" in held and "<rect" in held  # a square: the type's own shape, not the default circle
    assert "glyph" not in panorama_ui._mini(_point(1, state="marcha"), pref, {})


def test_the_strip_of_a_case_draws_the_figure_of_its_type_and_not_the_default_circle(monkeypatch):
    monkeypatch.setattr(vistas, "panorama_ver", lambda path=None: {"color": "estado", "forma": "tipo", "agrupar": "juntas", "etiqueta": "empresa"})
    point = _point(1, state="marcha")
    strip = panorama_ui.back_strip({"desde": "panorama", "k": point["key"]}, [point], {"p": "s"})
    assert "<rect" in strip.split("<svg", 1)[1]


def test_the_fold_opens_on_the_focused_row_and_a_stage_link_lands_on_its_list():
    points = [_point(i) for i in range(14)]
    pref = vistas.panorama_ver()
    q = {"etapa": "0", "foco": points[12]["key"]}
    rows = panorama_ui._rows(points, pref, {}, q)
    assert "<details open>" in rows and "<details>" not in rows
    assert "<details>" in panorama_ui._rows(points, pref, {}, {"etapa": "0"})
    page = panorama_ui.lane(points, {}, "token", pref, "estela")
    assert 'href="/?carril=panorama&amp;etapa=0#etapa"' in page


def test_an_invalid_stage_in_the_address_shows_the_whole_funnel(running):
    for etapa in ("%C2%B2", "7", "-1", "99999999999999999999", "x"):
        status, _, page = running.browser.get(f"/?carril=panorama&etapa={etapa}")
        assert status == 200 and "Toca una etapa" in page, etapa


def test_a_preference_that_is_a_list_or_an_object_reads_as_the_default(running):
    grouping.write_state({"panorama_ver": {"color": ["encaje"], "forma": {"a": 1}}, "panorama_abre": ["mazo"],
                          "panorama_cometa": {"x": 1}, "historial_agrupar": ["semana"]})
    assert vistas.panorama_ver() == {"color": "estado", "forma": "origen", "agrupar": "juntas", "etiqueta": "empresa"}
    assert (vistas.panorama_abre(), vistas.panorama_cometa(), vistas.historial_agrupar()) == ("panorama", "estela", "vacante")
    assert running.browser.get("/")[0] == 200 and running.browser.get("/ajustes")[0] == 200


def test_one_save_in_ajustes_writes_both_choices_or_neither(running):
    b = running.browser
    csrf = b.csrf()
    b.post("/ajustes/vistas", {"csrf": csrf, "agrupar": "semana", "abre": "mazo"})
    assert (vistas.historial_agrupar(), vistas.panorama_abre()) == ("semana", "mazo")
    b.post("/ajustes/vistas", {"csrf": csrf, "agrupar": "vacante", "abre": "nube"})
    assert (vistas.historial_agrupar(), vistas.panorama_abre()) == ("semana", "mazo")  # the refusal kept both as they were
    b.post("/ajustes/vistas", {"csrf": csrf, "agrupar": "vacante"})  # an older form without the new field
    assert (vistas.historial_agrupar(), vistas.panorama_abre()) == ("vacante", "mazo")


def test_each_configured_type_of_role_gets_its_own_shape_and_the_strip_agrees_with_the_list():
    """Review findings: with two types of role the list drew both as triangles, and a lone case strip drew a circle."""
    kinds = panorama_ui.kinds_of(["ops", "data"])
    assert set(kinds) == {"ops", "data"} and kinds["ops"] != kinds["data"] and set(kinds.values()) <= set(panorama_ui.SHAPES)
    assert len(set(panorama_ui.kinds_of(["a", "b", "c", "d"]).values())) == 4
    pref = {**vistas.panorama_ver(), "forma": "tipo"}
    ops, data = _point(1, profile="ops"), _point(2, profile="data")
    shapes = {name: panorama_ui._mini(p, pref, kinds) for name, p in (("ops", ops), ("data", data))}
    assert shapes["ops"] != shapes["data"]  # two types draw two figures
    strip = panorama_ui.back_strip({"desde": "panorama", "k": data["key"]}, [data], kinds)
    assert shapes["data"] in strip  # a lone strip draws the type as the list does


def test_the_pause_mark_is_drawn_in_the_legend_and_the_list_figure_not_only_the_funnel():
    pref = vistas.panorama_ver()
    paused = _point(1, state="pausa")
    assert "glyph" in panorama_ui._legend([paused], pref, {})
    assert "glyph" in panorama_ui._mini(paused, pref, {})
    assert "glyph" not in panorama_ui._legend([_point(2, state="sin")], pref, {})


def test_a_receipt_is_said_once_and_its_mark_leaves_with_it_when_decidir_drops_it():
    """Review: Panorama's «said» mark lives in Decidir's receipt (the last 200 sends): other sessions cannot read it, a
    retry of the same send still gets the first answer without deciding again, and once the real limit drops the
    receipt a new send under the same id is a new receipt that can be said once more."""
    from types import SimpleNamespace
    from tooling import decidir_ui
    views = decidir_ui.Views(SimpleNamespace())
    decided = []

    def decide(h, form):
        decided.append(form["envio"])
        return True, f"Postular: Invented Co {len(decided)} — Analyst", None, False

    views._decide = decide
    mine, theirs = SimpleNamespace(sess={"csrf": "s"}), SimpleNamespace(sess={"csrf": "t"})
    form = {"envio": "a", "k": "k1", "d": "aplicar"}
    first = views._once(mine, form)
    assert views.receipt_once("t", "a") is None  # another session reads nothing, and takes nothing
    assert views.receipt_once("s", "a") == (("k1", "aplicar", "", "", "", "", ""), first)
    assert views.receipt_once("s", "a") is None  # said once
    assert views._once(mine, form) == first and decided == ["a"]  # a retry gets the first answer and decides nothing
    assert views.receipt_once("s", "a") is None  # and does not bring the notice back
    views._once(theirs, {"envio": "a", "k": "k2", "d": "aplicar"})
    assert views.receipt_once("t", "a")[0][0] == "k2"  # the same id in another session is its own receipt
    for n in range(200):  # the real limit drops the oldest receipts
        views._once(mine, {"envio": f"n{n}", "k": f"k{n}", "d": "aplicar"})
    assert ("s", "a") not in views.sent
    again = views._once(mine, form)
    assert decided[-1] == "a" and again != first  # a dropped receipt is a new send, decided again
    assert views.receipt_once("s", "a") == (("k1", "aplicar", "", "", "", "", ""), again)  # with a fresh mark
