"""Pulido de las pantallas de uso diario (plan de pulido de pantallas). Synthetic data only.

Each test names the criterion of that piece it guards: lists of 25 in the same order, steps, error pages,
the Mapa tab, texts and the dollar budget field.
"""
import re
import sqlite3

from tooling import app_core, paging, referrals, role_fit, ui_text
from tests.test_app import _db, running  # noqa: F401 (running is a fixture)
from tests.test_discover import env  # noqa: F401
from tests.test_grouping import TODAY, _row


def _rows(n, **extra):
    """n roles from n different companies, best score first, so the stream keeps the given order."""
    rows = [_row(f"r{i:03d}", f"Company {i:03d}", 99 - i // 2, jd_path="x", captured=False, location="Remote")
            for i in range(n)]
    for r in rows:
        r.update(date_added=TODAY, contacts=[], li={}, ref_state="", **extra)
    return rows


def _order(page):
    return re.findall(r'caso=(r\d{3})#caso" data-row>', page)


def test_take_cuts_the_item_that_crosses_the_line_and_counts_exactly():
    groups = [("a", list(range(10))), ("b", list(range(10))), ("c", list(range(10)))]
    shown, used = paging.take(groups, 25, lambda g: len(g[1]), lambda g, room: (g[0], g[1][:room]))
    assert [(label, len(rows)) for label, rows in shown] == [("a", 10), ("b", 10), ("c", 5)] and used == 25
    assert paging.limit({"n": "60"}) == 50 and paging.limit({"n": "x"}) == 25 and paging.limit({"n": "-3"}) == 25
    assert paging.footer("/decidir", {"vista": "todas"}, 25, 25, 25) == ""
    last = paging.footer("/x", {}, 60, 60, 75)
    assert "60 de 60" in last and "Ver" not in last
    assert 'Ver 10 más' in paging.footer("/x", {}, 50, 60, 50)


def test_decidir_lists_show_25_then_25_more_in_the_same_order(running, monkeypatch):
    rows = _rows(60)
    monkeypatch.setattr(app_core, "queues", lambda *a, **k: ([dict(r) for r in rows], []))
    monkeypatch.setattr(app_core, "_today", lambda: TODAY)
    b = running.browser
    for vista in ("todas",):  # Nuevas is a deck, which tests/test_deck.py covers
        first = b.get(f"/decidir?vista={vista}")[2]
        assert _order(first) == [f"r{i:03d}" for i in range(25)], vista
        assert "<p class=count role=status>25 de 60</p>" in first and "Ver 25 más" in first
        assert "Viste" not in first and "Llegaste al final" not in first
        link = re.search(r'href="(/decidir\?[^"]*n=50[^"]*)"', first).group(1).replace("&amp;", "&")
        assert f"vista={vista}" in link and link.endswith("#desde-25")
        second = b.get(link.split("#")[0])[2]
        assert _order(second) == [f"r{i:03d}" for i in range(50)] and "50 de 60" in second
        assert 'id=desde-25' in second
        last = b.get(f"/decidir?vista={vista}&n=75")[2]
        assert len(_order(last)) == 60 and "60 de 60" in last and "Ver " not in last.split("60 de 60")[1][:80]
        assert "Llegaste al final" in last


def test_sin_descripcion_lists_25_at_a_time(running, monkeypatch):
    needs = [{**r, "source_es": "LinkedIn"} for r in _rows(40)]
    monkeypatch.setattr(app_core, "queues", lambda *a, **k: ([], needs))
    b = running.browser
    page = b.get("/decidir?vista=sin-descripcion")[2]
    assert page.count('class=ttl href="/vacante') == 25 and "25 de 40" in page and "Ver 15 más" in page
    assert b.get("/decidir?vista=sin-descripcion&n=50")[2].count('class=ttl href="/vacante') == 40


def test_historial_and_contactos_list_25_at_a_time(running, monkeypatch):
    con = sqlite3.connect(running.db)
    for i in range(30):
        con.execute("INSERT INTO opportunities(key, company, title, status, date_added) VALUES(?,?,?,?,?)",
                    (f"synthetic-live-{i:02d}", f"Live Co {i:02d}", f"Role {i}", "Applied", "2026-11-20"))
        con.execute("INSERT INTO status_history(key, company, title, status, snapshot_date) VALUES(?,?,?,?,?)",
                    (f"synthetic-live-{i:02d}", f"Live Co {i:02d}", f"Role {i}", "Applied", "2026-11-20"))
    con.commit()
    con.close()
    b = running.browser
    page = b.get("/historial")[2]
    assert page.count("<div class=paso-role>") == 25 and "25 de 30" in page and "Ver 5 más" in page
    assert b.get("/historial?n=50")[2].count("<div class=paso-role>") == 30
    entries = [{"company": f"Co {i:02d}", "roles": [{"key": f"k{i}", "title": "Role", "score": 80, "asks": []}],
                "suggested": None, "contacts": []} for i in range(40)]
    monkeypatch.setattr(referrals, "company_map", lambda *a, **k: entries)
    page = b.get("/contactos")[2]
    assert page.count("<div class=box><h3>Co ") == 25 and "25 de 40" in page and "Ver 15 más" in page


def test_error_pages_keep_the_menu_have_a_title_and_lead_back_to_como_va(running):
    status, _, page = running.browser.get("/no-existe")
    assert status == 404
    assert "<title>No lo encuentro — Hunter</title>" in page and "<h1>No lo encuentro</h1>" in page
    assert "No existe esa pantalla." in page and 'href="/">Volver a la Conversación</a>' in page
    assert "aria-label=Principal" in page and 'href="/proceso"' in page


def test_the_map_tab_exists_only_while_fit_by_role_is_on(running):
    b = running.browser
    role_fit.set_enabled(False)
    off = b.get("/decidir")[2]
    assert "Mapa" not in off and "vista=mapa" not in off
    assert 'aria-current=page href="/decidir?vista=nuevas"' in b.get("/decidir?vista=mapa")[2]
    role_fit.set_enabled(True)
    assert 'href="/decidir?vista=mapa">Mapa</a>' in b.get("/decidir")[2]


def test_plurals_and_the_dollar_budget_field(running):
    assert ui_text.n(1, "vacante", "vacantes") == "1 vacante" and ui_text.n(0, "vacante", "vacantes") == "0 vacantes"
    assert ui_text.usd(1) == "US$1.00" and ui_text.usd(0.121) == "US$0.13" and ui_text.usd(0) == "US$0.00"
    page = running.browser.get("/ajustes/claude")[2]
    assert "(s)" not in page and "estadounidenses" not in page
    assert re.search(r'name=usd min=0 step=0.01 value="\d+\.\d\d"', page)
    assert "Hoy llevas un gasto estimado de US$0.00 de tu tope de US$" in page
    token = running.browser.csrf("/ajustes/claude")
    assert running.browser.post("/perfil/presupuesto", {"csrf": token, "usd": "1.5"})[0] == 303
    assert 'value="1.50"' in running.browser.get("/ajustes/claude")[2]


def test_library_tab_and_page_share_the_documents_name(running):
    b = running.browser
    page = b.get("/documentos")[2]
    assert re.search(r">Documentos( <span class=n>\d+</span>|<span class=n>\d+</span>)?</a>", page) and "<title>Documentos — Hunter</title>" in page
    assert ">CV</a>" not in b.get("/biblioteca")[2]


def test_apply_steps_markup_keeps_three_list_items_and_marks_the_current_one(running):
    """Intent (the UX audit's part `primer-vistazo`): each step has one name, the current step is marked, and every step link
    lands on the step section itself."""
    from tooling import flow_html
    row = {"key": "k", "status": "To Apply"}
    html = flow_html.apply_steps_html(row, {}, "t", "2")
    items = re.findall(r'<li><a href="([^"]+)"(?: class=is-done)?( aria-current=step)?>([^<]+)', html)
    assert [label for *_, label in items] == ["Revisa tu CV", "Abre y llena", "Confírmala"]
    assert [bool(cur) for _, cur, _ in items] == [False, True, False]
    assert all(href.endswith("#postular") for href, *_ in items)
    assert html.startswith('<section class=box id=postular>')


def test_the_count_is_the_tabs_even_when_some_roles_wait_in_their_own_group(running, monkeypatch):
    rows = _rows(30) + [_row(f"s{i}", f"Skip {i}", 10, rec="SKIP", jd_path="x", captured=False, location="Madrid",
                             date_added=TODAY, contacts=[], li={}, ref_state="") for i in range(5)]
    monkeypatch.setattr(app_core, "queues", lambda *a, **k: ([dict(r) for r in rows], []))
    monkeypatch.setattr(app_core, "_today", lambda: TODAY)
    b = running.browser
    deck = b.get("/decidir")[2]
    assert "Nuevas <span class=n>35</span>" in deck and deck.count("<article class=deck-card") == 35
    first = b.get("/decidir?vista=todas")[2]
    assert "Todas <span class=n>35</span>" in first and "25 de 35" in first and "Las mandaste tú y no pasan" not in first
    last = b.get("/decidir?vista=todas&n=50")[2]
    assert "35 de 35" in last and "Las mandaste tú y no pasan" in last and "Llegaste al final" in last
