"""The design base Hunter shares with its family: one scale, the frame, slim tabs and the shared pieces.

Intent source: the approved design base (docs/design-language.md). One type scale (13, 14, 15, 18, 24 and 40 px),
one spacing scale (4 to 48 px) and three radii (6, 10, 14); on the Mac the views of the moment you are in hang under
it in the sidebar with their counts, and on the phone the same views are slim tabs; four shared pieces: the ruler,
the figure with its basis, state chips with sign and word, and quiet notes; one palette in a light and a dark theme,
which the extension's popup wears too (docs/prellenado.md).
"""
import re
import urllib.parse
from pathlib import Path

import yaml

from tooling import agente_ui, app_core, cards_html, icono, prep_ui, second_reader, ui_base, workflow
from tests.test_app import _contrast, _key, running  # noqa: F401 (fixture)
from tests.test_discover import TODAY, env  # noqa: F401 (fixture)
from tests.test_triage import GOOD_JD, make_profile
from tests.test_ventana import _palettes

POPUP = Path(__file__).resolve().parents[1] / "extension" / "popup.html"
RULED_OUT = "Customer service representative needed."  # one of make_profile()'s disqualifiers

SHEETS = {"ui_base.CSS": ui_base.CSS, "prep_ui.FOCUS_CSS": prep_ui.FOCUS_CSS, "agente_ui.CSS": agente_ui.CSS}  # the map's sheet is part of ui_base.CSS


def _declared(css, *properties):
    """Values of every declaration of those properties, `!important` aside; an @supports condition declares nothing."""
    found = re.findall(r"(?<![\w-])([a-z-]+):([^;{}]+)", re.sub(r"@supports[^{]+", "", css))
    return [value.replace("!important", "").strip() for name, value in found if name in properties]


def test_the_scale_is_the_familys():
    scale = dict(re.findall(r"--((?:t|sp|r)-\w+):([^;}]+)", ui_base.CSS))
    assert scale == {"t-xs": ".8125rem", "t-sm": ".875rem", "t-md": ".9375rem", "t-lg": "1.125rem", "t-xl": "1.5rem",
                     "t-2xl": "2.5rem",  # 13, 14, 15, 18, 24 and 40 px at a 16 px root
                     "sp-1": "4px", "sp-2": "8px", "sp-3": "12px", "sp-4": "16px", "sp-5": "24px", "sp-6": "32px",
                     "sp-7": "48px", "r-1": "6px", "r-2": "10px", "r-3": "14px"}


def test_every_rule_takes_its_type_size_gaps_and_corners_from_the_scale():
    for name, css in SHEETS.items():
        for value in _declared(css, "font-size"):
            assert re.fullmatch(r"var\(--t-\w+\)", value), (name, value)
        for value in _declared(css, "font"):
            # a field keeps 1rem (iOS zooms into a smaller one) and iOS takes its root size from Dynamic Type
            assert re.search(r"var\(--(?:t|type)-\w+\)", value) or value in ("1rem var(--font-ui)", "-apple-system-body"), (name, value)
        for value in _declared(css, "border-radius"):
            for corner in value.split():
                assert re.fullmatch(r"var\(--r-\d\)|50%|999px|0|[1-4]px", corner), (name, value)
        spacing = ("margin", "padding", "gap", "column-gap", "row-gap") + tuple(
            f"{box}-{side}" for box in ("margin", "padding") for side in ("top", "right", "bottom", "left"))
        for value in _declared(css, *spacing):
            # what may stand beside a step of the scale: nothing, auto, a 1-2 px nudge, a whole multiple,
            # the phone's safe area and half an icon
            rest = re.sub(r"var\(--sp-\d\)|var\(--icon\)|env\(safe-area-inset-bottom\)|calc|[()+*/]", " ", value)
            assert all(re.fullmatch(r"0|auto|[12]px|-?[12]", atom) for atom in rest.split()), (name, value)


def test_a_moments_views_hang_under_it_with_how_many_roles_wait_in_each(running):
    b = running.browser
    # The fixture leaves two roles to decide (one to apply, one to consider) and nothing under way.
    for path in ("/decidir", "/proceso"):
        page = b.get(path)[2]
        side = page.split("<nav class=side aria-label=Principal>")[1].split("</nav>")[0]
        assert '">En marcha<span class=n>0</span></a>' in side and '">Decidir<span class=n>2</span></a>' in side, path
    side = b.get("/embudo")[2].split("<nav class=side aria-label=Principal>")[1].split("</nav>")[0]
    assert 'href="/embudo">Tu semana</a>' in side  # a view that counts nothing shows no number
    assert b.get("/decidir?vista=todas")[2].count(" data-row>") == 2  # the number beside Decidir is its list's rows
    token = b.csrf()
    assert b.post("/disposicion", {"csrf": token, "k": _key(running, "Senior Program Manager, Operations"), "d": "aplicar"})[0] == 303
    # a role you discard leaves Decidir too, but nothing about it is under way
    assert b.post("/disposicion", {"csrf": token, "k": _key(running, "Operations Manager"), "d": "descartar"})[0] == 303
    page = b.get("/proceso")[2]
    side = page.split("<nav class=side aria-label=Principal>")[1].split("</nav>")[0]
    assert '">En marcha<span class=n>1</span></a>' in side and '">Decidir<span class=n>0</span></a>' in side
    # the phone has no sidebar: the same views and counts are a compact segmented control on the screen
    assert ('<nav class="segmented views" aria-label="Proceso"><a href="/proceso" aria-current=page>En marcha <span class=n>1</span></a>'
            '<a href="/decidir">Decidir <span class=n>0</span></a></nav>') in page


def test_a_role_page_has_a_way_back_and_the_phone_hides_its_views_strip(running):
    b = running.browser
    raw = _key(running, "Senior Program Manager, Operations")
    key = urllib.parse.quote(raw, safe="")
    page = b.get("/vacante?k=" + key)[2]
    main = page.split("<main", 1)[1].split("</main>", 1)[0]
    # the Mac shows a quiet link above the h1; the phone's top bar carries the back link and the page title
    assert '<p class=parent-link><a href="/decidir">‹ Decidir</a></p>' in main
    assert main.index("<p class=parent-link>") < main.index("<h1")
    top = page.split("<header ", 1)[1].split("</header>", 1)[0]
    assert 'class="topbar has-parent"' in top and '<a class=back href="/decidir">‹ Decidir</a>' in top
    assert '<b class=top-title>' in top and "segmented views" not in page
    # once it is under way, the way back is En marcha
    workflow.decide(raw, "To Apply", TODAY)
    page = b.get("/vacante?k=" + key)[2]
    main = page.split("<main", 1)[1].split("</main>", 1)[0]
    assert '<p class=parent-link><a href="/proceso">‹ En marcha</a></p>' in main
    assert '<a class=back href="/proceso">‹ En marcha</a>' in page and "segmented views" not in page


def test_the_count_beside_decidir_follows_a_posting_and_a_profile_saved_again(running):
    b = running.browser

    def beside_decidir():  # read on Proceso, which counts Decidir for its strip
        side = b.get("/proceso")[2].split("<nav class=side aria-label=Principal>")[1].split("</nav>")[0]
        return int(re.search(r'">Decidir<span class=n>(\d+)</span>', side).group(1))

    def listed():
        return b.get("/decidir?vista=todas")[2].count(" data-row>")
    assert beside_decidir() == 2
    # an editor saves one posting again, now as a role the profile rules out; nothing in the pipeline moved
    posting = next(r["jd_path"] for r in app_core.undispositioned(running.targets) if r["title"] == "Operations Manager")
    with open(posting, "w", encoding="utf-8") as f:
        f.write(RULED_OUT)
    assert beside_decidir() == 1 and listed() == 1
    # the profile saved again rules out the other one too
    profile = running.profiles / "test.yaml"
    edited = yaml.safe_load(profile.read_text(encoding="utf-8"))
    edited["disqualifiers"].append("program manager")
    profile.write_text(yaml.safe_dump(edited), encoding="utf-8")
    assert beside_decidir() == 0 and listed() == 0


def test_the_count_beside_decidir_scores_only_the_roles_whose_inputs_were_saved_again(tmp_path, monkeypatch):
    def role(key, text, **more):
        (tmp_path / f"{key}.md").write_text(text, encoding="utf-8")
        return {"key": key, "jd_path": str(tmp_path / f"{key}.md"), "captured": False, "company": "Example Co",
                "title": "Program Manager", "location": "Remote US", **more}
    rows = [role("a", GOOD_JD), role("b", GOOD_JD), role("c", RULED_OUT), role("sent", RULED_OUT, captured=True),
            {"key": "bare", "jd_path": "", "captured": False}]
    scored = []
    real = app_core.score_row
    monkeypatch.setattr(app_core, "score_row", lambda row, *a, **kw: scored.append(row["key"]) or real(row, *a, **kw))
    profiles, memo, seen = [("test", make_profile())], {}, {}

    def count(rows):
        scored.clear()
        return app_core.decide_count(profiles, rows, memo, seen), sorted(scored)
    # a and b pass the gate, c does not, the one you sent is listed whatever it scored, one without a posting is not
    assert count(rows) == (3, ["a", "b", "c", "sent"])
    assert count(rows) == (3, [])
    assert count(rows[1:]) == (2, [])  # a role you decided leaves; nothing about the others was saved again
    (tmp_path / "b.md").write_text(RULED_OUT, encoding="utf-8")
    assert count(rows[1:]) == (1, ["b"])
    assert count([{**rows[1], "contacts": [{"name": "Fictional"}]}] + rows[2:]) == (1, ["b"])  # someone you know there
    second_reader.set_enabled(False)  # the reader's switch (estado.json) is read by every score
    assert count(rows[1:]) == (1, ["b", "c", "sent"])
    second_reader._store("c", {"id": "x", "profiles": {}})  # a new saved reading
    assert count(rows[1:]) == (1, ["b", "c", "sent"])
    second_reader._store("c", {"id": "y", "profiles": {}}, "encaje")  # a new saved fit reading
    assert count(rows[1:]) == (1, ["b", "c", "sent"])
    edited = make_profile()
    edited["aim"]["title_points"]["project manager"] = 1
    profiles[:] = [("test", edited)]
    assert count(rows[1:]) == (1, ["b", "c", "sent"])


def test_tabs_mark_the_view_you_are_in_and_carry_a_count_only_when_there_is_one():
    html = ui_base.tabs_html("Vistas de Decidir", [("/decidir?vista=nuevas", "Nuevas", 0), ("/decidir?vista=todas", "Todas", 41),
                                                   ("/decidir?vista=mapa", "Mapa", None)], "/decidir?vista=todas")
    assert html == ('<nav class="tabs" aria-label="Vistas de Decidir"><a href="/decidir?vista=nuevas">Nuevas <span class=n>0</span></a>'
                    '<a aria-current=page href="/decidir?vista=todas">Todas <span class=n>41</span></a>'
                    '<a href="/decidir?vista=mapa">Mapa</a></nav>')


def test_the_ruler_keeps_its_fill_marks_and_marker_on_the_track():
    html = ui_base.ruler_html(76, "76 de 100; considerar desde 60, postular desde 75",
                              [(60, "considerar 60", "before"), (75, "75 postular", "after")], here="76")
    assert 'role=img aria-label="76 de 100; considerar desde 60, postular desde 75"' in html
    assert '<span class="ruler-fill" style="width:76%"></span>' in html
    assert '<i class="ruler-mark is-before" style="left:60%"><b>considerar 60</b></i>' in html
    assert '<span class=ruler-here style="left:76%">76</span>' in html
    over = ui_base.ruler_html(140, "140 de 100", [(-5, "inicio")], here="140", tone="warn")
    assert '<span class="ruler-fill is-warn" style="width:100%"></span>' in over and 'style="left:0%"><b>inicio</b>' in over
    assert '<span class=ruler-here style="left:100%">140</span>' in over
    assert "ruler-here" not in ui_base.ruler_html(40, "40 de 100")  # no marker unless asked for


def test_a_scores_ruler_marks_the_thresholds_of_the_profile_that_scored_it():
    # Approved redesign: the score stands on the ruler with marks where considering and applying start (60 and 75
    # unless the person's profile says otherwise: the numbers are the app's, never fixed in the drawing).
    res = {"final_score": 71.4, "recommendation": "CONSIDER", "profile": "ops"}
    html = cards_html.score_ruler_html(res)
    assert html.startswith('<div class=ruler role=img aria-label="71 de 100; considerar desde 60, postular desde 75">')
    assert '<span class="ruler-fill is-warn" style="width:71%"></span>' in html
    assert '<i class="ruler-mark is-before" style="left:60%"><b>considerar 60</b></i>' in html
    assert '<i class="ruler-mark is-after" style="left:75%"><b>75 postular</b></i>' in html
    # another profile's thresholds are not this score's
    other = [("sales", {"rubric": {"thresholds": {"apply": 90, "consider_floor": 80}}})]
    assert cards_html.score_ruler_html(res, other) == html
    # an apply line too near the end for its name to follow it: both names stand before their marks
    high = cards_html.score_ruler_html(res, [("ops", {"rubric": {"thresholds": {"apply": 85, "consider_floor": 50}}})])
    assert 'aria-label="71 de 100; considerar desde 50, postular desde 85"' in high
    assert '<i class="ruler-mark is-before" style="left:50%"><b>considerar 50</b></i>' in high
    assert '<i class="ruler-mark is-before" style="left:85%"><b>postular 85</b></i>' in high
    # two lines with no room for a name between them or after them show their numbers alone
    tight = cards_html.score_ruler_html(res, [("ops", {"rubric": {"thresholds": {"apply": 90, "consider_floor": 80}}})])
    assert '<i class="ruler-mark is-before" style="left:80%"><b>80</b></i>' in tight
    assert '<i class="ruler-mark is-after" style="left:90%"><b>90</b></i>' in tight
    # a score that passes fills in the app's green; one that does not pass does not count on the ruler
    assert '<span class="ruler-fill" style="width:85%"></span>' in cards_html.score_ruler_html(
        {"final_score": 85, "recommendation": "APPLY"})
    assert '<span class="ruler-fill is-off" style="width:41%"></span>' in cards_html.score_ruler_html(
        {"final_score": 41.2, "recommendation": "SKIP"})


def test_the_figure_says_where_it_comes_from():
    html = ui_base.datum_html("Llegan a primera llamada", "3 de 12", "Postulaciones <con fecha> de las últimas 8 semanas",
                              stamp="calculado")
    assert html == ('<div class=datum><p class=eyebrow>Llegan a primera llamada</p><p class="datum-num">3 de 12</p>'
                    '<p class=datum-basis>Postulaciones &lt;con fecha&gt; de las últimas 8 semanas '
                    '<span class=stamp>calculado</span></p></div>')
    plain = ui_base.datum_html("Puntaje", "76", "de 100, por reglas", big=True)
    assert '<p class="datum-num is-big">76</p>' in plain and "stamp" not in plain


def test_tu_semana_uses_a_figure_with_its_basis_for_each_stage(running):
    b = running.browser
    empty = b.get("/embudo")[2]
    assert "Tu primera carta llega el domingo después de tu primera postulación." in empty
    assert "class=grid4" not in empty and "Carta del domingo" not in empty
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", "2026-11-15")
    workflow.transition(key, "Applied", "To Apply", "2026-11-16")
    page = b.get("/embudo")[2]
    funnel = page.split("<div class=grid4>", 1)[1].split("</details>", 1)[0]
    assert funnel.count("<div class=datum>") == 4
    for label in ("Aplicadas", "Entrevistas", "Ofertas", "Cerradas"):
        assert f"<p class=eyebrow>{label}</p>" in funnel
    assert funnel.count("Vacantes en esta etapa <span class=stamp>actual</span>") == 4
    assert "<div class=big>" not in funnel


def test_the_verdict_is_a_state_chip_with_its_word(running):
    b = running.browser
    page = b.get("/decidir?vista=todas")[2]
    cases = dict(re.findall(r'caso=([^#"]+)#caso" data-row>.*?<span class=item-t><span>([^<]+)</span>', page))
    words = {}
    for quoted, title in cases.items():
        sheet = b.get("/decidir?vista=todas&caso=" + quoted)[2].split("<section class=case id=caso")[1].split("</section>")[0]
        words[title] = re.search(r'<div class=verdict><p class=verdict-num>\d+</p><span class=("chip [\w-]+"|chip)>([^<]+)</span>',
                                 sheet).groups()
    assert words == {"Senior Program Manager, Operations": ('"chip is-ok"', "Postular"),
                     "Operations Manager": ('"chip is-warn"', "Considerar")}


def test_a_state_never_shares_its_class_with_something_styled_on_its_own():
    # The bug this keeps out: a chip marked `warn` also took the padding and the sign of `.warn`, the note.
    css = re.sub(r"/\*.*?\*/", "", ui_base.CSS, flags=re.S)
    selectors = {" ".join(one.split()) for group in re.findall(r"([^{}]+)\{", css) for one in group.split(",")}
    for piece in ("chip", "ruler-fill", "ruler-mark", "datum-num"):
        states = {state for one in selectors for state in re.findall(rf"\.{piece}\.([\w-]+)", one)}
        assert states, piece
        for state in states:
            elsewhere = [one for one in selectors if re.search(rf"(?<![\w-])\.{state}(?![\w-])", one.replace(f".{piece}.{state}", ""))]
            assert not elsewhere, (piece, state, elsewhere)


def test_the_sidebars_mark_is_the_icons_own_drawing_in_the_pages_colours(running):
    mark = icono.svg("var(--bar)", "var(--on-apply)")
    # the H's two posts, its crossbar and the dot are filled; the ring is a stroke; the body and the gap around
    # the ring take the other colour
    assert mark.count('fill="var(--on-apply)"') == 4 and mark.count('stroke="var(--on-apply)"') == 1
    assert mark.count('fill="var(--bar)"') == 2
    assert f"<div class=logo>{mark}Hunter</div>" in running.browser.get("/")[2]


def _popup_colours():
    """The popup's own colour roles in its light and its dark theme; its font role is not a colour."""
    return [{role: value for role, value in theme.items() if value.startswith("#")}
            for theme in _palettes(POPUP.read_text(encoding="utf-8"))]


def test_the_extensions_popup_wears_the_apps_palette_in_both_themes():
    # the popup cannot load the app's sheet (it opens with the app closed), so it repeats the roles it uses
    for theme, popup, app in zip(("light", "dark"), _popup_colours(), _palettes(ui_base.CSS)):
        assert {"--bg", "--fg", "--apply", "--consider", "--err"} <= popup.keys(), theme
        assert popup == {role: app.get(role) for role in popup}, theme


def test_the_popups_own_colour_pairs_keep_aa_contrast():
    # tests/test_app.py's contrast test owns the pairs it measures for the app; these three it does not: the accent
    # on the page (links, the outlined button) and on its soft fill (the APLICAR chip), and the look colour on that
    # fill (the CONSIDERAR chip)
    for theme, popup in zip(("light", "dark"), _popup_colours()):
        for ink, fill in (("--apply", "--bg"), ("--apply", "--chip"), ("--consider", "--chip")):
            assert _contrast(popup[ink], popup[fill]) >= 4.5, (theme, ink, fill)


def test_the_shared_switcher_empty_head_and_focus_bar_are_the_one_pieces():
    """Intent (one voice audit, shared pieces): view and value switchers come only as tabs_html and segmented_html;
    empty places and the not-found page use empty_html; every screen head and full-screen bar is shared."""
    from tooling import ui_text
    seg = ui_base.segmented_html("Agrupar por", [("/decidir?vista=todas&agrupar=empresa", "Empresa"),
                                                 ("/decidir?vista=todas&agrupar=puesto", "Tipo de puesto")],
                                 "/decidir?vista=todas&agrupar=puesto")
    assert seg == ('<nav class=segmented aria-label="Agrupar por">'
                   '<a href="/decidir?vista=todas&amp;agrupar=empresa">Empresa</a>'
                   '<a href="/decidir?vista=todas&amp;agrupar=puesto" aria-current=page>Tipo de puesto</a></nav>')
    views = ui_base.segmented_html("Proceso", [("/proceso", "En marcha", 1), ("/decidir", "Decidir", 0)], "/decidir",
                                   cls="segmented views")
    assert views == ('<nav class="segmented views" aria-label="Proceso"><a href="/proceso">En marcha <span class=n>1</span></a>'
                     '<a href="/decidir" aria-current=page>Decidir <span class=n>0</span></a></nav>')
    radios = ui_base.segmented_html("Cómo ver", [("urgencia", "Por urgencia"), ("etapa", "Por etapa")], "etapa",
                                    name="orden")
    assert radios == ('<div class=segmented role=radiogroup aria-label="Cómo ver">'
                      '<label><input type=radio name=orden value=urgencia><span>Por urgencia</span></label>'
                      '<label><input type=radio name=orden value=etapa checked><span>Por etapa</span></label></div>')
    empty = ui_base.empty_html("/documentos", "Aún no hay documentos",
                               "Cuando prepares una postulación, sus documentos aparecerán aquí.",
                               ("/decidir", "Ir a Decidir"))
    assert '<div class=empty><div class=empty-icon aria-hidden=true>' in empty
    assert "<h2>Aún no hay documentos</h2><p>Cuando prepares una postulación, sus documentos aparecerán aquí.</p>" in empty
    assert '<a class="btn t" href="/decidir">Ir a Decidir</a>' in empty
    head = ui_base.head_html("Ajustes", "Lo que puedes cambiar.", '<a class="btn t" href="/">Volver</a>')
    assert head == ('<div class=head><div><h1>Ajustes</h1><p class=sub>Lo que puedes cambiar.</p></div>'
                    '<div class="head-act"><a class="btn t" href="/">Volver</a></div></div>')
    bar = ui_base.focus_bar_html("/vacante?k=1", "Cerrar", "Aurora · Técnica")
    assert bar == '<header class=fbar><a href="/vacante?k=1">‹ Cerrar</a><b>Aurora · Técnica</b><div class=fmenu></div></header>'
    assert ui_text.rate(1, 3) == "1 de 3 (33\u00a0%)" and ui_text.rate(0, 0) == "sin postulaciones"


def test_every_screen_has_one_eyebrow_above_its_title(running):
    """Intent (one voice audit, screen type): one uppercase mono eyebrow above each screen's title."""
    b = running.browser
    for path in ("/proceso", "/decidir", "/historial", "/embudo", "/biblioteca", "/documentos", "/banco",
                 "/contactos", "/ajustes", "/perfil", "/fuentes", "/capturar", "/por-enviar"):
        page = b.get(path)[2]
        if "<main" not in page:
            continue  # a focus mode has its own bar instead of a screen title
        main = page.split("<main", 1)[1].split("</main>", 1)[0]
        assert main.count("<p class=screen-eyebrow>") == 1, path
        assert main.index("<p class=screen-eyebrow>") < main.index("<h1"), path
    assert running.browser.get("/")[2].count("<p class=screen-eyebrow>") == 1
