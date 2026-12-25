"""Decidir by company, the soft same-company guard and the quadrant map. Synthetic data only."""
import re
import urllib.parse

import pytest

from tooling import app_core
from tooling import grouping, quadrant, role_fit
from tests.support_app import _db, _key
from tests.support_role_fit import setup_roles as _fit_setup, EVAL
from tests.support_grouping import TODAY, _apply_elsewhere, _row


def test_company_key_ignores_case_accents_punctuation_and_legal_suffixes():
    assert grouping.company_key("Amazon.com, Inc.") == grouping.company_key("amazon.com") == "amazon com"
    assert grouping.company_key("Mercado Libre S.A. de C.V.") == "mercado libre"
    assert grouping.company_key("Telefónica") == "telefonica"
    assert grouping.company_key("Amazon Web Services") != grouping.company_key("Amazon")  # never a fuzzy guess
    assert grouping.company_key("Co") == "co"  # a name is never emptied


def test_applied_counts_preparing_live_and_recently_sent_within_the_window():
    rows = [{"key": "p", "company": "Prep Co", "title": "Lead", "status": "To Apply"},
            {"key": "l", "company": "Live Co", "title": "PM", "status": "Phone Screen"},
            {"key": "r", "company": "Recent Co", "title": "Ops", "status": "Rejected"},
            {"key": "o", "company": "Old Co", "title": "Ops", "status": "Ghosted"},
            {"key": "s", "company": "Skip Co", "title": "Ops", "status": "Skipped"}]
    hist = [{"key": "p", "status": "To Apply", "snapshot_date": "2026-12-01"},
            {"key": "l", "status": "Applied", "snapshot_date": "2026-11-01"},
            {"key": "r", "status": "Applied", "snapshot_date": "2026-10-01"},
            {"key": "o", "status": "Applied", "snapshot_date": "2026-06-01"}]
    done = grouping.applied(rows, hist, TODAY, window=90)
    assert set(done) == {"prep", "live", "recent"}
    assert done["live"]["sent"] and done["live"]["live"] and done["live"]["date"] == "2026-11-01"
    assert not done["prep"]["sent"] and done["prep"]["live"]
    assert done["recent"]["sent"] and not done["recent"]["live"]
    assert set(grouping.applied(rows, hist, TODAY, window=0)) == {"prep", "live"}  # 0: only live ones
    assert grouping.badge(done["live"]) == "Ya postulaste aquí: PM, 1 nov 2026"
    assert grouping.badge(done["prep"]) == "Ya elegiste postular aquí: Lead, 1 dic 2026"
    warn = grouping.warning(done["recent"], window=90)
    assert "Ya postulaste a Ops en Recent Co el 1 oct 2026 en los últimos 90 días." in warn and "tú decides" in warn


def test_applied_prefers_a_live_application_over_a_closed_one_at_the_same_company():
    rows = [{"key": "a", "company": "Acme", "title": "Old", "status": "Rejected"},
            {"key": "b", "company": "ACME Inc.", "title": "New", "status": "Applied"}]
    hist = [{"key": "a", "status": "Applied", "snapshot_date": "2026-11-28"},
            {"key": "b", "status": "Applied", "snapshot_date": "2026-11-02"}]
    assert grouping.applied(rows, hist, TODAY, window=90)["acme"]["key"] == "b"


def test_interleave_never_shows_one_company_twice_in_a_row_and_folds_the_rest():
    rows = [_row("a1", "Amazon", 95), _row("a2", "Amazon", 94), _row("a3", "Amazon", 93),
            _row("b1", "Beta", 90), _row("a4", "amazon", 80), _row("a5", "Amazon", 70)]
    out = grouping.interleave(rows)
    cards = [item[1]["key"] for item in out if item[0] == "card"]
    assert cards == ["a1", "b1", "a2"]
    assert out[-1][0] == "more" and [r["key"] for r in out[-1][2]] == ["a3", "a4", "a5"]
    companies = [grouping.company_key(item[1]["company"]) for item in out if item[0] == "card"]
    assert all(x != y for x, y in zip(companies, companies[1:]))


def test_grouped_by_each_attribute_keeps_the_best_first():
    rows = [_row("1", "Amazon", 90, title="x", location="Remote - Mexico"),
            _row("2", "Beta", 85, location="Madrid, Spain", type="Hybrid"),
            _row("3", "AMAZON", 80, location="CDMX")]
    rows[0]["title"], rows[1]["title"], rows[2]["title"] = "Senior PM", "Head of Ops", "Analyst"
    assert [(name, [r["key"] for r in rs]) for name, rs in grouping.grouped(rows)] == [
        ("Amazon", ["1", "3"]), ("Beta", ["2"])]
    assert [name for name, _ in grouping.grouped(rows, "lugar")] == ["Remoto", "Híbrido · Madrid", "CDMX"]
    assert [name for name, _ in grouping.grouped(rows, "nivel")] == ["Senior", "Dirección", grouping.NO_LEVEL]
    assert [name for name, _ in grouping.grouped(rows, "perfil")] == ["Inteligencia artificial aplicada"]
    assert [name for name, _ in grouping.grouped(rows, "fuente")] == ["Bolsa oficial"]


def test_window_setting_defaults_to_90_and_validates(tmp_path):
    path = tmp_path / "misma.json"
    assert grouping.window_days(path) == 90
    assert grouping.set_window_days(" 30 ", path) == 30 and grouping.window_days(path) == 30
    for bad in ("x", "-1", "9999"):
        with pytest.raises(ValueError):
            grouping.set_window_days(bad, path)
    assert grouping.window_days(path) == 30
    path.write_text('{"window_days": true}')
    assert grouping.window_days(path) == 90


# ---------- the map ----------
def _fit(role, strengths, learning, maxima=None):
    return {"status": "ok", "parts": {"role": role, "strengths": strengths, "learning": learning},
            "maxima": maxima or {"role": 30, "strengths": 25, "learning": 15}}


def test_axes_use_only_a_verified_fit_reading_with_the_profile_maxima():
    assert quadrant.axes({"fit": _fit(1.0, 0.0, 0.4, {"role": 3, "strengths": 1, "learning": 1})}) == (75.0, 40.0)
    assert quadrant.axes({"fit": {"status": "pending"}}) is None
    assert quadrant.axes({}) is None
    assert quadrant.quadrant(50, 50) == "tr" and quadrant.quadrant(49.9, 80) == "tl"


def test_salary_ratio_needs_both_a_published_salary_and_a_minimum():
    prof = {"comp": {"hard_floor": 100000, "currency": "USD"}}
    assert quadrant.salary_ratio("Salary: USD 150,000 - USD 250,000 per year", prof) == 2.0
    assert quadrant.salary_ratio("No salary here", prof) is None
    assert quadrant.salary_ratio("Salary: $150,000 - $250,000", {"comp": {}}) is None


def test_salary_ratio_is_none_for_a_lone_minimum_paid_in_another_currency_or_monthly():
    prof = {"comp": {"hard_floor": 600000, "currency": "MXN"}}
    assert quadrant.salary_ratio("Salary: MXN 900,000 per year", prof) == 1.5
    assert quadrant.salary_ratio("Salary: USD 120,000 per year", prof) is None
    assert quadrant.salary_ratio("Salary: MXN 45,000 per month", prof) is None


def test_map_places_real_scores_greys_applied_companies_rings_contacts_and_counts_the_missing():
    rows = [_row("go", "Alpha", 92, result=None), _row("grow", "Beta", 70, rec="CONSIDER"),
            _row("same", "Gamma", 88), _row("none", "Delta", 85)]
    rows[0]["result"] = {"final_score": 92, "recommendation": "APPLY", "fit": _fit(0.9, 0.8, 0.7)}
    rows[1]["result"] = {"final_score": 70, "recommendation": "CONSIDER", "fit": _fit(0.2, 0.1, 0.9)}
    rows[2]["result"] = {"final_score": 88, "recommendation": "APPLY", "fit": _fit(0.6, 0.6, 0.1)}
    rows[0]["contacts"] = [{"name": "Synthetic Person"}]
    rows[0]["salary_ratio"] = 1.5
    applied = {"gamma": {"key": "x"}}
    page = quadrant.html_map(rows, applied, grouping.company_key, quadrant.case_link("mapa"), fit_on=True)
    assert "1 de 3 vacantes por decidir caen en «Ve por ella»" in page
    for name in ("Ve por ella", "Buena, sin crecer", "Apuesta de aprendizaje", "Déjala pasar"):
        assert name in page
    assert '<a class="pt a ring top" href="/decidir?vista=mapa&amp;caso=go#caso"' in page
    # only the best of «Ve por ella» carries a name, however high another quadrant's final score is
    assert '<a class="pt g" href="/decidir?vista=mapa&amp;caso=same#caso"' in page
    assert '<a class="pt c" href="/decidir?vista=mapa&amp;caso=grow#caso"' in page
    assert "caso=none" not in page and "1 vacante no aparece: les falta la evaluación de Claude" in page
    assert "--d:15px" in page  # 1.5 times the minimum is bigger than the 8 px «no salary» dot
    assert "en 50" in page  # the quadrant lines are named
    assert re.search(r'aria-label="Alpha · Role go: encaje con el rol \d+, aprendizaje 70, Ve por ella', page)
    # the text alternative: every plotted role, by quadrant
    assert re.search(r"<section class=qlist data-q=\"tr\"><h2 class=group>Ve por ella · 1", page)
    assert re.search(r"<section class=qlist data-q=\"tl\" hidden><h2 class=group>Apuesta de aprendizaje · 1", page)


def test_map_without_any_reading_says_why_and_points_to_the_list():
    rows = [_row("a", "Alpha")]
    off = quadrant.html_map(rows, {}, grouping.company_key, quadrant.case_link("mapa"), fit_on=False)
    assert "La evaluación de Claude está apagada" in off and "/decidir?vista=todas" in off and "class=\"pt" not in off
    on = quadrant.html_map(rows, {}, grouping.company_key, quadrant.case_link("mapa"), fit_on=True)
    assert "Todavía no hay evaluaciones de Claude" in on


# The ask behind the next three tests: the map shows the roles still to decide and the ones already decided,
# told apart, and stays in sight once none is left to decide.
def test_decision_reads_the_persons_own_decision_from_the_status():
    for status in ("To Apply", "Applied", "Phone Screen", "Offer", "Rejected", "Ghosted", "Withdrawn"):
        assert quadrant.decision(status) == "y", status
    assert quadrant.decision("Hold") == "p" and quadrant.decision("Skipped") == "x"
    for status in ("", None, "Expired"):  # still to decide, or closed by the app before any decision
        assert quadrant.decision(status) is None, status


def test_map_draws_decided_roles_as_squares_that_open_their_own_page():
    todo = [_row("todo", "Alpha", 90)]
    todo[0]["result"]["fit"] = _fit(0.9, 0.8, 0.7)
    decided = [_row("went", "Beta", 95, status="Applied"), _row("later", "Gamma", 80, status="Hold"),
               _row("no", "Delta", 60, status="Skipped"), _row("unread", "Epsilon", 99, status="Skipped")]
    for r, parts in zip(decided, ((0.8, 0.9, 0.9), (0.2, 0.2, 0.8), (0.1, 0.2, 0.1))):
        r["result"]["fit"] = _fit(*parts)
    page = quadrant.html_map(todo, {}, grouping.company_key, quadrant.case_link("mapa"), fit_on=True, decided=decided)
    assert "Tu única vacante por decidir cae en «Ve por ella»" in page
    assert "Los círculos están por decidir; los cuadros son las 3 que ya decidiste." in page
    # the role to decide keeps its circle, its name and its case in Decidir
    assert '<a class="pt a top" href="/decidir?vista=mapa&amp;caso=todo#caso"' in page
    # each decided role is a square in its decision's colour, unnamed, opening the role's own page
    assert '<a class="pt y decided" href="/vacante?k=went"' in page
    assert '<a class="pt p decided" href="/vacante?k=later"' in page
    assert '<a class="pt x decided" href="/vacante?k=no"' in page
    assert "Gamma · Role later: encaje con el rol 20, aprendizaje 80, Apuesta de aprendizaje, ya decidida: en pausa" in page
    assert "<p class=qkey><span class=qkh>Por decidir</span>" in page
    assert ("<p class=qkey><span class=qkh>Ya decididas</span><span><i class=\"sw sq y\"></i>Decidiste postular</span>"
            "<span><i class=\"sw sq p\"></i>En pausa</span><span><i class=\"sw sq x\"></i>Descartada</span>") in page
    # the text alternative names each decision and counts both kinds
    assert "<h2 class=group>Ve por ella · 1 por decidir · 1 decidida</h2>" in page
    assert '<a href="/vacante?k=no">Delta · Role no</a> <span class=hint>rol 14 · aprendizaje 10 (descartada)</span>' in page
    assert "1 vacante que ya decidiste no aparece: le falta la evaluación de Claude." in page
    assert "caso=unread" not in page and "k=unread" not in page


def test_map_stays_once_every_role_is_decided_and_names_the_best_decided():
    decided = [_row(f"d{n}", f"Company {n}", 90 - n, status="Skipped") for n in range(5)]
    for n, r in enumerate(decided):
        r["result"]["fit"] = _fit(0.2 + 0.2 * n, 0.5, 0.25 + 0.15 * n)
    page = quadrant.html_map([], {}, grouping.company_key, quadrant.case_link("mapa"), fit_on=True, decided=decided)
    assert "Ya no te queda ninguna vacante por decidir" in page and "Todavía no hay lecturas" not in page
    assert "Los cuadros son las 5 que ya decidiste." in page and "Por decidir</span>" not in page
    assert [m for m in re.findall(r'class="pt x decided( top)?"', page)] == [" top", " top", " top", "", ""]
    assert "<h2 class=group>Déjala pasar · 2 decididas</h2>" in page and "<h2 class=group>Ve por ella · 3 decididas</h2>" in page


def test_decidir_moves_an_applied_company_aside_and_the_apply_step_asks_to_confirm(running):
    b = running.browser
    _apply_elsewhere(running, "Example Co")
    k = _key(running, "Senior Program Manager, Operations")
    q = urllib.parse.quote(k, safe="")
    page = b.get("/decidir?vista=todas")[2]
    listed, case = page.split("<a class=case-dim")
    aside = listed[listed.index("<summary>Misma empresa donde ya postulaste · 1</summary>"):].split("</details>")[0]
    assert "Senior Program Manager, Operations" in aside and "Ya postulaste aquí: Earlier Role, 20 nov 2026" in aside
    # its row waits folded and decides nothing; the case beside the list is another company's
    assert f"caso={q}#caso\" data-row>" in aside and "<button" not in listed and "<h2 id=caso-t>Operations Manager</h2>" in case
    listed, case = b.get(f"/decidir?vista=todas&caso={q}")[2].split("<a class=case-dim")
    assert '<details class="box samebox" open>' in listed  # the chosen row is in sight beside its case
    assert "Ya postulaste a Earlier Role en Example Co el 20 nov 2026 y sigue en curso" in case
    # the apply step asks to confirm, in the same form as Postular
    form = case.split("<form class=btns method=post action=/disposicion>")[1].split("</form>")[0]
    assert "name=misma_empresa value=1 required" in form and "<button name=d value=aplicar class=p>Postular</button>" in form
    # without the confirmation nothing is decided; the vacancy page repeats the note and the box
    status, hdrs, _ = b.post("/disposicion", {"csrf": b.csrf(), "k": k, "d": "aplicar", "volver": "/decidir"})
    assert status == 303 and _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) in ([(None,)], [("",)])
    vacancy = b.get(hdrs["Location"])[2]
    assert "Marca «Sí, postular también a esta» para seguir." in vacancy and "name=misma_empresa" in vacancy
    b.post("/disposicion", {"csrf": b.csrf(), "k": k, "d": "aplicar", "misma_empresa": "1"})
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [("To Apply",)]


def test_an_old_closed_application_outside_the_window_changes_nothing(running):
    b = running.browser
    _apply_elsewhere(running, "Example Co", status="Rejected", day="2026-06-01")
    assert "Misma empresa donde ya postulaste" not in b.get("/decidir?vista=todas")[2]
    assert b.post("/ajustes/misma-empresa", {"csrf": b.csrf("/ajustes"), "dias": "365"})[0] == 303
    assert grouping.window_days() == 365 and 'value="365"' in b.get("/ajustes")[2]
    assert "Misma empresa donde ya postulaste" in b.get("/decidir?vista=todas")[2]
    b.post("/ajustes/misma-empresa", {"csrf": b.csrf("/ajustes"), "dias": "nope"})
    assert grouping.window_days() == 365 and "Escribe un número entero" in b.get("/ajustes")[2]


def test_decidir_groups_by_company_and_offers_one_group_by_control(running, monkeypatch):
    rows = [_row(f"a{n}", "Amazon", 95 - n, jd_path="x", captured=False, location="Remote") for n in range(4)]
    rows += [_row("b", "Beta", 93, jd_path="x", captured=False, location="Madrid")]
    for r in rows:
        r.update(date_added=TODAY, contacts=[], li={}, ref_state="")
    monkeypatch.setattr(app_core, "queues", lambda *a, **k: ([dict(r) for r in rows], []))
    monkeypatch.setattr(app_core, "_today", lambda: TODAY)
    b = running.browser
    page = b.get("/decidir?vista=todas")[2]
    assert "<h2 class=cohead>Amazon · 4 vacantes</h2>" in page
    assert "la mejor:" not in page  # the best role is the next row, so the header does not repeat its title
    assert '<details class=groupby-phone><summary>Agrupar: Empresa ▾</summary>' in page
    assert "<details class=more><summary>Ver 3 otras de Amazon</summary>" in page and page.count("<section class=company>") == 1
    assert 'href="/decidir?vista=todas&amp;agrupar=empresa" aria-current=page>Empresa</a>' in page
    # the case beside the list is the first row in sight: the company's best role, never one inside a closed group
    assert '<a class="item on" href="/decidir?vista=todas&amp;caso=a0#caso" data-row>' in page
    assert "<h2 id=caso-t>Role a0</h2>" in page
    assert "Descripción del puesto" not in page  # these roles' posting file is not there: the case is drawn without it
    # choosing a role inside a closed group opens that group, so its row is in sight beside its case
    chosen = b.get("/decidir?vista=todas&caso=a2")[2]
    assert "<details class=more open><summary>Ver 3 otras de Amazon</summary>" in chosen
    assert '<a class=item aria-current=true href="/decidir?vista=todas&amp;caso=a2#caso" data-row>' in chosen
    assert "<h2 id=caso-t>Role a2</h2>" in chosen
    page = b.get("/decidir?vista=todas&agrupar=lugar")[2]
    assert "<h2 class=cohead>Remoto · 4</h2>" in page and "<h2 class=cohead>Madrid · 1</h2>" in page
    # a decision made from a grouped list comes back to the same grouping
    assert 'name=volver value="/decidir?vista=todas&amp;agrupar=lugar"' in page
    deck = b.get("/?carril=decidir")[2]  # the deck keeps the stream's order: no company twice in a row while another waits
    assert re.findall(r'<article class=deck-card data-k="(a\d|b)"', deck) == ["a0", "b", "a1", "a2", "a3"]
    role_fit.set_enabled(True)
    mapa = b.get("/decidir?vista=mapa")[2]
    assert 'aria-current=page href="/decidir?vista=mapa">Mapa</a>' in mapa and "Todavía no hay evaluaciones de Claude" in mapa


def test_the_map_keeps_every_role_you_decide_in_sight(running, stub_credential_store, monkeypatch):
    """The ask: the map shows the roles still to decide and the ones already decided, and once none is left to
    decide it still shows the map. Real fit readings, bought through «Revisar vacantes»; decisions through Decidir."""
    # 70 points clear the consider line (60), so Decidir lists the three pasted roles; the fixture's own 57.5 does not.
    strong = {"profiles": [{**EVAL["profiles"][0], "criteria": [
        {**c, "points": 25.0} if c["criterion"] == "strengths" else c for c in EVAL["profiles"][0]["criteria"]]}]}
    b, calls = _fit_setup(running, stub_credential_store, monkeypatch, raw=strong)
    keys = sorted(re.findall(r'caso=([^"#]+)#caso" style', b.get("/decidir?vista=mapa")[2]))
    assert len(keys) == 3
    first, second, last = (urllib.parse.unquote(k) for k in keys)

    def decide(key, choice):
        status, _, _ = b.post("/disposicion", {"csrf": b.csrf("/decidir"), "k": key, "d": choice,
                                                "volver": "/decidir?vista=mapa"})
        assert status == 303

    decide(first, "descartar")
    decide(second, "despues")
    mixed = b.get("/decidir?vista=mapa")[2]
    assert "Tu única vacante por decidir" in mixed
    assert sorted(re.findall(r'<a class="pt (\w)[^"]*" href="([^"]+)"', mixed)) == [
        ("c", f"/decidir?vista=mapa&amp;caso={keys[2]}#caso"), ("p", "/vacante?k=" + keys[1]), ("x", "/vacante?k=" + keys[0])]

    decide(last, "descartar")
    done = b.get("/decidir?vista=mapa")[2]
    assert 'aria-current=page href="/decidir?vista=mapa">Mapa</a>' in done
    assert "Ya no te queda ninguna vacante por decidir" in done and "Todavía no hay lecturas" not in done
    squares = re.findall(r'<a class="pt (\w) decided(?: top)?" href="(/vacante\?k=[^"]+)"[^>]* aria-label="[^:]* · ([^:]+):', done)
    assert sorted(sq[:2] for sq in squares) == [
        ("p", "/vacante?k=" + keys[1]), ("x", "/vacante?k=" + keys[0]), ("x", "/vacante?k=" + keys[2])]
    _, href, title = squares[0]
    status, _, page = b.get(href)
    assert status == 200 and f"<h1>{title}</h1>" in page  # a square opens its role, whose case has left Decidir


def test_map_names_the_best_of_ve_por_ella_not_the_highest_final_scores():
    rows = [_row("best", "Alpha", 70), _row("fine", "Beta", 71), _row("high", "Gamma", 99)]
    for r, parts in zip(rows, ((1.0, 1.0, 1.0), (0.7, 0.7, 0.7), (0.9, 0.9, 0.1))):  # the last: highest score, no growth
        r["result"]["fit"] = _fit(*parts)
    page = quadrant.html_map(rows, {}, grouping.company_key, quadrant.case_link("mapa"), fit_on=True)
    named = {key for top, key in re.findall(r'class="pt a( top)?" href="[^"]*caso=(\w+)#caso"', page) if top}
    assert named == {"best", "fine"} and page.count('<span class="lbl') == 2


def _map_page(**kw):
    todo = [_row("todo", "Alpha", 90)]
    todo[0]["result"]["fit"] = _fit(0.9, 0.8, 0.7)
    decided = [_row("went", "Beta", 95, status="Applied")]
    decided[0]["result"]["fit"] = _fit(0.8, 0.9, 0.9)
    return quadrant.html_map(todo, {}, grouping.company_key, quadrant.case_link("mapa"), fit_on=True, decided=decided, **kw)


# The ask (the map's click-and-tap part of the third UX wave): pointing at a dot shows its name, decided squares dim
# with a switch, the legend and one list share the row with the plot.
def test_pointing_at_a_dot_shows_its_name_and_decided_squares_dim_with_a_switch():
    page = _map_page()
    name = re.search(r'caso=todo#caso".*?<span class="tip[^"]*" aria-hidden=true>([^<]+)</span>', page)
    assert name.group(1) == "Alpha · Role todo"
    assert "<label class=qswitch><input type=checkbox checked> Mostrar decididas</label>" in page
    assert "Mostrar decididas" not in quadrant.html_map(
        [_row("t", "Alpha", 90)], {}, grouping.company_key, quadrant.case_link("mapa"), fit_on=True)
    assert page.index("<div class=qplot>") < page.index("<div class=qside>") < page.index("<section class=qlist")


# The ask: a click on a quadrant chooses it and shows its list beside the plot, not stacked under all four; without
# script the quadrants are links (?cuadrante=) with a name, the dots are links to the case, each with an accessible name.
def test_quadrants_are_named_links_and_only_the_chosen_one_lists_its_roles():
    page = _map_page()
    for q, name in (("tr", "Ve por ella"), ("br", "Buena, sin crecer"), ("tl", "Apuesta de aprendizaje"), ("bl", "Déjala pasar")):
        assert f'href="/decidir?vista=mapa&amp;cuadrante={q}"' in page and f"<span class=qn>{name}</span>" in page
        assert f'aria-label="{name} · ' in page
    assert re.search(r'<a class="qq tr on" href="[^"]+" data-q="tr" aria-label="Ve por ella · 1 por decidir · 1 decidida" aria-current=true>', page)
    assert page.count("<section class=qlist") == 4 and page.count(" hidden>") == 3 + 1  # three lists and the card
    chosen = _map_page(selected="tl")
    assert 'class="qq tl on"' in chosen and 'class="qq tr on"' not in chosen
    assert re.search(r'<section class=qlist data-q="tl"><h2', chosen) and re.search(r'<section class=qlist data-q="tr" hidden>', chosen)
    assert 'class="qq tr on"' in _map_page(selected="../x")  # anything but a quadrant falls back to «Ve por ella»


def test_the_dots_carry_what_their_card_shows_and_each_list_row_points_back_to_its_dot():
    page = _map_page()
    dot = re.search(r'<a class="pt a top" href="/decidir\?vista=mapa&amp;caso=todo#caso"[^>]* id=(pt\d+) '
                    r'data-n="Alpha" data-t="Role todo" data-x="(\d+)" data-y="(\d+)" data-s="postular" data-q="tr" '
                    r'data-o="Abrir el caso">', page)
    assert dot and (dot.group(2), dot.group(3)) == ("86", "70")  # (30*.9+25*.8)/55 = 85.5 and learning .7 of 100, shown rounded
    assert f"<li data-pt={dot.group(1)}><a href=\"/decidir?vista=mapa&amp;caso=todo#caso\">Alpha · Role todo</a>" in page
    assert 'data-o="Abrir la vacante"' in page  # a decided square opens the role's own page, not a case
    assert 'class=qcard role=group aria-label="Detalle de la vacante" tabindex=-1 hidden' in page


def test_a_long_list_shows_ten_rows_and_folds_the_rest():
    rows = [_row(f"r{n}", f"Company {n}", 90 - n) for n in range(14)]
    for r in rows:
        r["result"]["fit"] = _fit(0.9, 0.8, 0.7)
    page = quadrant.html_map(rows, {}, grouping.company_key, quadrant.case_link("mapa"), fit_on=True)
    tr = re.search(r'<section class=qlist data-q="tr">.*?</section>', page, re.S).group(0)
    assert tr.count("<li ") == 14 and "<details class=qmore><summary>Ver 4 más</summary>" in tr
    assert tr.index("Company 9 ") < tr.index("<details class=qmore>") < tr.index("Company 10 ")
