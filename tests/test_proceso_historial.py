"""Intent: Proceso answers «what is in motion» and Historial «what happened» (the approved UX plan: En marcha with
«Te toca» first, Historial by role or by week, Ajustes choosing the arrangement). Worked from the synthetic search of
tests/test_app.py, whose today is Wednesday 25 Nov 2026."""
import re
import urllib.parse

from tooling import historial_ui, proceso_ui, vistas, workflow
from tests.test_app import _db, _key, running  # noqa: F401 (fixture)
from tests.test_discover import TODAY, env  # noqa: F401 (fixture)


def _main(page):
    return page.split("<main")[1].split("</main>")[0]


def _apply(running):
    """Three roles under way: an overdue application, a fresh one and a first call with no booked day."""
    late, fresh, talk = (_key(running, t) for t in ("Senior Program Manager, Operations", "Operations Manager", "Head of Operations"))
    for key, day in ((late, "2026-11-02"), (fresh, "2026-11-23"), (talk, "2026-11-18")):
        workflow.decide(key, "To Apply", day)
        workflow.transition(key, "Applied", "To Apply", day)
    workflow.transition(talk, "Phone Screen", "Applied", "2026-11-24")
    return late, fresh, talk


def test_proceso_puts_what_is_yours_first_with_one_step_each_and_only_the_first_filled(running):
    late, fresh, talk = _apply(running)
    page = _main(running.browser.get("/proceso")[2])
    toca = page.split("<h2>Te toca</h2>")[1].split("<h2>Esperando respuesta</h2>")[0]
    quoted = {k: urllib.parse.quote(k, safe="") for k in (late, fresh, talk)}
    # An application has ten working days (2 Nov -> 16 Nov); the interview stage has no booked day yet.
    assert re.findall(r'<a class="btn( p| t)" href="([^"]+)">([^<]+)</a>', toca) == [
        (" p", f"/preparar?k={quoted[talk]}", "Preparar entrevista"),
        (" t", f"/mensaje?k={quoted[late]}&amp;tipo=followup&amp;volver=/proceso", "Dar seguimiento")]
    assert '<b class=stage>Entrevista</b> · Aún sin fecha de entrevista' in toca
    assert '<b class=stage>Postulada</b> · <span class="chip is-warn" title="16 nov 2026">Plazo vencido hace 9 días</span> · sin respuesta' in toca
    waiting = page.split("<h2>Esperando respuesta</h2>")[1]
    assert 'Desde el 23 nov · <span title="7 dic 2026">vence en 12 días</span>' in waiting
    assert "Operations Manager" in waiting and "class=btn" not in waiting


def test_the_strip_counts_each_stage_and_each_one_filters(running):
    _apply(running)
    page = _main(running.browser.get("/proceso")[2])
    strip = re.findall(r'<a href="([^"]+)"( aria-current=true)?>(\d+) ([^<]+)</a>', page)
    assert strip == [("/proceso?etapa=preparando", "", "0", "preparando"),
                     ("/proceso?etapa=postulada", "", "2", "postuladas"),
                     ("/proceso?etapa=entrevista", "", "1", "entrevista"),
                     ("/proceso?etapa=oferta", "", "0", "ofertas")]
    assert "Por decidir" not in page and "paso-etapa" not in page
    only = _main(running.browser.get("/proceso?etapa=entrevista")[2])
    assert "Head of Operations" in only and "Operations Manager" not in only and "<h2>Esperando respuesta</h2>" not in only
    assert '<a href="/proceso" aria-current=true>1 entrevista</a>' in only and "Quitar filtro" in only


def test_the_interview_rate_line_reads_the_funnel_and_links_to_tu_semana(running):
    _apply(running)
    page = _main(running.browser.get("/proceso")[2])
    assert "Llegan a primera llamada: <span class=num>1 de 3 (33\u00a0%)</span> · <a href=/embudo>Ver tu semana</a>" in page


def test_a_group_shows_three_rows_and_the_rest_one_tap_away():
    def item(n):
        return {"row": {"key": f"k{n}", "title": f"Role {n}", "company": "Co"}, "clock": {"state": "waiting"}, "stage": "postulada",
                "group": "espera", "why": "Desde el 1 nov", "label": "", "href": ""}
    views, listed = proceso_ui.Views(None), [item(n) for n in range(5)]
    closed = views._group("espera", "Esperando respuesta", listed, set(), "", False)
    assert closed.count("<div class=paso-role>") == 3 and '<a href="/proceso?ver=espera">Ver 2 más</a>' in closed
    open_ = views._group("espera", "Esperando respuesta", listed, {"espera"}, "", False)
    assert open_.count("<div class=paso-role>") == 5 and '<a href="/proceso">Ver menos</a>' in open_


def test_by_stage_proceso_draws_one_column_per_stage(running):
    _apply(running)
    vistas.save("etapa", "vacante")
    page = _main(running.browser.get("/proceso")[2])
    assert re.findall(r'<section class=col aria-label="([^"]+)"><h3>[^<]+ <span class=hint>(\d+)</span>', page) == [
        ("Preparando", "0"), ("Postuladas", "2"), ("Entrevistas", "1"), ("Ofertas", "0")]
    assert "Te toca" in page and "<h2>Te toca</h2>" not in page


def test_a_role_on_hold_waits_in_its_own_group_with_its_return_day(running):
    key = _key(running, "Operations Manager")
    workflow.decide(key, "Hold", TODAY, return_on="2026-12-05")
    page = _main(running.browser.get("/proceso")[2])
    assert "<h2>En pausa</h2>" in page and "Vuelve el 5 dic" in page.split("<h2>En pausa</h2>")[1]


def test_ajustes_saves_both_arrangements_and_refuses_unknown_ones(running):
    b = running.browser
    page = b.get("/ajustes")[2]
    assert 'name=orden value=urgencia checked' in page and 'name=agrupar value=vacante checked' in page
    assert b.post("/ajustes/vistas", {"csrf": b.csrf(), "orden": "etapa", "agrupar": "semana"})[0] == 303
    assert (vistas.proceso_orden(), vistas.historial_agrupar()) == ("etapa", "semana")
    b.post("/ajustes/vistas", {"csrf": b.csrf(), "orden": "otra", "agrupar": "semana"})
    assert vistas.proceso_orden() == "etapa"  # an unknown value changes nothing


def test_saving_the_window_of_misma_empresa_keeps_the_view_choices(running):
    b = running.browser
    b.post("/ajustes/vistas", {"csrf": b.csrf(), "orden": "etapa", "agrupar": "semana"})
    b.post("/ajustes/misma-empresa", {"csrf": b.csrf(), "dias": "30"})
    assert vistas.proceso_orden() == "etapa" and vistas.historial_agrupar() == "semana"


def _history(running):
    """An application that reached a first call, a discard with its reason and a paused role."""
    applied, discarded, held = (_key(running, t) for t in ("Senior Program Manager, Operations", "Operations Manager", "Head of Operations"))
    workflow.decide(applied, "To Apply", "2026-11-20")
    workflow.transition(applied, "Applied", "To Apply", "2026-11-21")
    workflow.transition(applied, "Phone Screen", "Applied", "2026-11-24")
    workflow.decide(discarded, "Skipped", "2026-11-23", reason="sueldo")
    workflow.decide(held, "Hold", "2026-11-22", return_on="2026-12-05")
    return applied, discarded, held


def test_historial_by_role_gives_each_role_one_dated_path_and_one_row_each_for_discards_and_later(running):
    _history(running)
    page = _main(running.browser.get("/historial")[2])
    assert ('<b>1</b><span>postulación</span></div><div><b>1</b><span>llamada</span></div>'
            '<div><b>1</b><span>descarte</span></div><div><b>1</b><span>para después</span>') in page
    assert re.findall(r"<li>([^<]+)<time>([^<]+)</time></li>", page) == [
        ("Decidiste postular", "20 nov"), ("Postulada", "21 nov"), ("Primera llamada", "24 nov")]
    assert '<span class="chip is-ok">Primera llamada</span>' in page
    assert '<b>1 descartada en 30 días</b><p><span class=chip>Sueldo 1</span></p>' in page
    assert "<b>Sueldo:</b> SampleCorp · Operations Manager" in page
    assert "<b>1 para después</b><p>DemoOrg (Head of Operations) vuelve el 5 dic</p>" in page


def test_historial_filters_show_only_what_they_name(running):
    _history(running)
    b = running.browser
    post, desc, desp = (_main(b.get("/historial?filtro=" + f)[2]) for f in ("post", "desc", "desp"))
    assert "Senior Program Manager" in post and "descartada" not in post and "para después" not in post.split("<div class=rows>")[1]
    assert "<details class=tap open>" in desc and "Senior Program Manager" not in desc
    assert "vuelve el 5 dic" in desp and "descartada" not in desp
    assert b.get("/historial?filtro=otra")[0] == 200


def test_historial_by_week_gives_one_block_per_week_with_its_numbers_and_sentences(running):
    _history(running)
    vistas.save("urgencia", "semana")
    page = _main(running.browser.get("/historial")[2])
    this, before = page.split("<h2>Esta semana · desde el 23 nov</h2>")[1].split("<h2>Semana del 16 nov al 22 nov</h2>")
    assert "<b>1 llamada · 1 descarte</b>" in this
    for line in ("Te llamaron de Example Co (24 nov).", "Descartaste 1: sueldo 1."):
        assert f"<p class=hint>{line}</p>" in this
    assert "<b>1 postulación · 1 para después</b>" in before
    for line in ("Postulaste a Example Co.", "Decidiste postular a Example Co.", "Dejaste DemoOrg para el 5 dic."):
        assert f"<p class=hint>{line}</p>" in before


def test_a_week_summary_counts_only_the_persons_own_moves():
    hist = [{"key": "a", "status": "Applied", "snapshot_date": "2026-11-24", "op": "app-decision"},
            {"key": "b", "status": "Applied", "snapshot_date": "2026-11-24", "op": "app-auto-close-30d"},
            {"key": "c", "status": "Phone Screen", "snapshot_date": "2026-11-10", "op": "app-decision"}]
    decisions = [{"key": "d", "day": "2026-11-23", "choice": "Skipped", "reason": ""}]
    today = workflow.date("2026-11-25")
    assert historial_ui.week_numbers(hist, decisions, workflow.date("2026-11-19"), today) == {
        "applications": 1, "calls": 0, "discards": 1, "later": 0}


def test_the_sunday_letter_is_historials_second_view(running):
    page = running.browser.get("/embudo")[2]
    assert ('<nav class="segmented views" aria-label="Historial"><a href="/historial">Historial</a>'
            '<a href="/embudo" aria-current=page>Tu semana</a></nav>') in page
    assert running.browser.get("/en-curso")[1]["Location"] == "/proceso"
    assert _db(running, "SELECT COUNT(*) FROM opportunities")[0][0] > 0
