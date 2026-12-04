"""Intent (Hoy and En curso panels): «Hoy, Hunter» and «En curso» show only counts Hunter already computes."""
from tooling import panels_html

TODAY = "2026-12-03"


def _rows():
    return [{"key": "a", "status": "Applied", "date_added": "2026-11-01"},      # 10 business days from 11-02 passed: stuck
            {"key": "b", "status": "Applied", "date_added": "2026-12-01"},      # 1 day old: moving, not waiting
            {"key": "c", "status": "Applied", "date_added": "2026-11-25"},      # 8 days old, due 12-09: waiting
            {"key": "g", "status": "Phone Screen", "date_added": "2026-11-28"},  # 5 days old, due 12-03: waiting
            {"key": "d", "status": "Ghosted", "date_added": "2026-10-01"},
            {"key": "e", "status": "", "date_added": "2026-12-03"}]


HIST = [{"key": "a", "status": "Applied", "snapshot_date": "2026-11-02", "op": "app-decide"},
        {"key": "c", "status": "Applied", "snapshot_date": "2026-11-25", "op": "app-decide"},
        {"key": "g", "status": "Phone Screen", "snapshot_date": "2026-11-28", "op": "app-decide"},
        {"key": "d", "status": "Ghosted", "snapshot_date": "2026-12-02", "op": "app-auto-close-30d"},
        {"key": "f", "status": "Ghosted", "snapshot_date": "2026-10-30", "op": "app-auto-close-30d"}]  # not since yesterday


def test_counts_come_from_the_existing_clocks_and_history():
    n = panels_html.counts(_rows(), HIST, [_rows()[5], _rows()[4]], TODAY)
    assert n == {"new": 1, "closed": 1, "stuck": 1, "waiting": 2}


def test_panels_render_rows_links_and_hide_empty_closed():
    html = panels_html.panels_html({"new": 14, "closed": 0, "stuck": 6, "waiting": 4}, "jueves 10 dic, 10:00")
    assert "Hoy, Hunter" in html and "Cerró sin respuesta" not in html
    assert "<span class=plabel>Encontró vacantes nuevas</span><b class=pval>14</b>" in html
    assert '<span class="dot consider"' in html and "<b class=pval>jueves 10 dic, 10:00</b>" in html
    assert panels_html.panels_html({"new": 0, "closed": 3, "stuck": 0, "waiting": 0}).count("Entrevista") == 0
    assert "<b class=pval>3</b>" in panels_html.panels_html({"new": 0, "closed": 3, "stuck": 0, "waiting": 0})
