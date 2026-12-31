"""Intent: the home's En curso and Después lanes answer «what is in motion» and Historial «what happened» (the approved
UX plan: «Te toca» first, Historial by role or by week, Ajustes choosing its arrangement; the approved plan of the card
home: the lanes keep that order as rows beside one open case). Worked from the synthetic search of tests/test_app.py,
whose today is Wednesday 25 Nov 2026."""
import re
import urllib.parse

from tooling import historial_ui, vistas, workflow
from tests.support_app import _db, _key
from tests.support_discover import TODAY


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


def _rows(page):
    """(group, why line, company · title) of each row of a lane, in order."""
    out, group = [], ""
    for head, fold, why, name in re.findall(r'<h2 class=cohead>([^<]+)</h2>|<summary>(Esperando[^<]+)</summary>|<span class=item-t><span>(.*?)</span></span>'
                                       r'<span class=item-s><span>([^<]+)</span>', page):
        group = head or fold or group
        if why:
            out.append((group, why, name))
    return out


def test_en_curso_puts_what_is_yours_first_and_its_case_has_one_filled_step(running):
    late, fresh, talk = _apply(running)
    page = _main(running.browser.get("/?carril=curso")[2])
    # An application has ten working days (2 Nov -> 16 Nov); the interview stage has no booked day yet.
    assert _rows(page) == [
        ("Entrevistas", "Aún sin fecha de entrevista", "DemoOrg · Head of Operations"),
        ("Un empujón", '<span class="chip is-warn" title="16 nov 2026">Plazo vencido hace 9 días</span> · sin respuesta',
         "Example Co · Senior Program Manager, Operations"),
        ("Esperando respuesta · 1 · el plazo más próximo vence en 12 días", 'Desde el 23 nov · <span title="7 dic 2026">vence en 12 días</span>',
         "SampleCorp · Operations Manager")]
    # the first row's case opens on its own, with the screen's one filled button: its next step
    case = page.split("<section class=case")[1]
    assert "<b class=stage>Entrevista</b>" in case
    assert re.findall(r'<a class="btn p" href="([^"]+)">([^<]+)</a>', page) == [
        (f"/preparar?k={urllib.parse.quote(talk, safe='')}", "Preparar entrevista")]
    late_case = _main(running.browser.get("/?carril=curso&k=" + urllib.parse.quote(late, safe=""))[2]).split("<section class=case")[1]
    assert "<b class=stage>Postulada</b> · desde el 2 nov 2026 · plazo 16 nov 2026" in late_case
    assert re.findall(r'<a class="btn p" href="([^"]+)">([^<]+)</a>', late_case) == [
        (f"/mensaje?k={urllib.parse.quote(late, safe='')}&amp;tipo=followup&amp;volver="
         + urllib.parse.quote("/?carril=curso&k=" + urllib.parse.quote(late, safe=""), safe=""), "Dar seguimiento")]


def test_a_role_on_hold_waits_in_despues_with_its_return_day(running):
    key = _key(running, "Operations Manager")
    workflow.decide(key, "Hold", TODAY, return_on="2026-12-05")
    page = _main(running.browser.get("/?carril=despues")[2])
    assert _rows(page) == [("", "Vuelve el 5 dic", "SampleCorp · Operations Manager")]
    assert "<button class=p>Decidir ahora</button>" in page.split("<section class=case")[1]


def test_ajustes_saves_the_historial_arrangement_and_refuses_unknown_ones(running):
    b = running.browser
    page = b.get("/ajustes")[2]
    assert 'name=agrupar value=vacante checked' in page and "name=orden" not in page
    assert b.post("/ajustes/vistas", {"csrf": b.csrf(), "agrupar": "semana"})[0] == 303
    assert vistas.historial_agrupar() == "semana"
    b.post("/ajustes/vistas", {"csrf": b.csrf(), "agrupar": "otra"})
    assert vistas.historial_agrupar() == "semana"  # an unknown value changes nothing


def test_saving_the_window_of_misma_empresa_keeps_the_view_choice(running):
    b = running.browser
    b.post("/ajustes/vistas", {"csrf": b.csrf(), "agrupar": "semana"})
    b.post("/ajustes/misma-empresa", {"csrf": b.csrf(), "dias": "30"})
    assert vistas.historial_agrupar() == "semana"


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
    # this week is Monday 23 Nov to today: the call of the 24th and the discard of the 23rd; the application of the
    # 21st and the pause of the 22nd were last week
    assert ('<p class=eyebrow>Esta semana · desde el 23 nov</p><div class=sum-grid>'
            '<div><b>0</b><span>postulaciones</span></div><div><b>1</b><span>llamada</span></div>'
            '<div><b>1</b><span>descarte</span></div><div><b>0</b><span>para después</span>') in page
    assert re.findall(r"<li>([^<]+)<time>([^<]+)</time></li>", page) == [
        ("Decidiste postular", "20 nov"), ("Postulada", "21 nov"), ("Primera llamada", "24 nov")]
    assert '<span class="chip is-ok">Primera llamada</span>' in page
    assert "<b>1 descartada en 30 días</b>" in page and "<b>Sueldo · 1</b>" in page
    discarded = _key(running, "Operations Manager")
    assert f'<a href="/vacante?k={urllib.parse.quote(discarded, safe="")}">SampleCorp · Operations Manager</a>' in page
    assert "<b>1 para después</b><p>DemoOrg (Head of Operations) vuelve el 5 dic</p>" in page


def test_historial_filters_show_only_what_they_name(running):
    _history(running)
    b = running.browser
    post, desc, desp = (_main(b.get("/historial?filtro=" + f)[2]) for f in ("post", "desc", "desp"))
    assert "Senior Program Manager" in post and "descartada" not in post and "para después" not in post.split("<div class=rows>")[1]
    assert "<details class=tap open>" in desc and "Senior Program Manager" not in desc
    assert "vuelve el 5 dic" in desp and "descartada" not in desp
    assert b.get("/historial?filtro=otra")[0] == 200


def test_historial_by_week_is_an_event_book_with_one_linked_line_per_event_newest_first(running):
    applied, discarded, held = _history(running)
    vistas.save("semana")
    page = _main(running.browser.get("/historial")[2])
    this, before = page.split("<h2>Esta semana</h2>")[1].split("<h2>Semana del 16 al 22 nov</h2>")
    assert "<p class=hint>1 llamada · 1 descarte</p>" in this
    call = f'<a class=ev href="/vacante?k={urllib.parse.quote(applied, safe="")}"><time datetime=2026-11-24>24 nov</time>' \
           '<span>Te llamaron de Example Co <span>· Senior Program Manager, Operations</span></span></a>'
    assert call in this
    skip = this.split("<time datetime=2026-11-23>23 nov</time>")[1].split("</div>")[0]
    assert "Descartaste 1 · sueldo" in skip and f'<a href="/vacante?k={urllib.parse.quote(discarded, safe="")}">SampleCorp · Operations Manager</a>' in skip
    assert this.index("24 nov") < this.index("23 nov")  # newest first
    assert "<p class=hint>1 postulación · 1 para después</p>" in before
    for line in ("Postulaste a Example Co", "Decidiste postular a Example Co", "Dejaste DemoOrg para el 5 dic"):
        assert line in before
    assert before.index("22 nov") < before.index("21 nov") < before.index("20 nov")


def test_a_page_can_ask_for_either_view_whatever_ajustes_chose(running):
    _history(running)
    b = running.browser
    assert vistas.historial_agrupar() == "vacante"
    book = _main(b.get("/historial?vista=semana")[2])
    assert "<h2>Esta semana</h2>" in book and "<div class=paso-role>" not in book
    assert '<a href="/historial?vista=semana" aria-current=page>Por semana</a>' in book
    vistas.save("semana")
    roles = _main(b.get("/historial?vista=vacante")[2])
    assert "<div class=paso-role>" in roles and "<h2>Esta semana</h2>" not in roles
    assert '<a href="/historial?vista=vacante" aria-current=page>Por vacante</a>' in roles
    assert 'href="/historial?vista=vacante&amp;filtro=desc"' in roles  # a filter keeps the view the page asked for


def test_historial_and_en_curso_write_lateness_the_same_way_and_a_role_in_preparation_is_never_late(running):
    late, fresh, talk = _apply(running)
    chip = '<span class="chip is-warn" title="16 nov 2026">Plazo vencido hace 9 días</span>'
    assert chip in _main(running.browser.get("/?carril=curso")[2])
    assert chip in _main(running.browser.get("/historial")[2])
    # a role decided to apply two weeks ago and still not sent is being prepared: no overdue chip, its stage instead
    other = _key(running, "Product Designer")
    workflow.decide(other, "To Apply", "2026-11-05")
    page = _main(running.browser.get("/historial")[2])
    assert "Plazo vencido" in page and page.count("Plazo vencido") == 1
    assert "Decidiste postular" in page


def test_this_week_runs_from_monday_with_the_same_numbers_on_the_home_and_in_historial(running):
    """Intent: the walk-through with test data found three counts of «esta semana»: the home's sentence and Historial's
    summary counted the last seven days, Historial's week block counted from Monday, and the block left out a role's
    second interview. One period and one count now: Monday 23 Nov to Wednesday 25 Nov."""
    last_week, fresh, onward = (_key(running, t) for t in ("Senior Program Manager, Operations", "Operations Manager", "Head of Operations"))
    workflow.decide(last_week, "To Apply", "2026-11-20")
    workflow.transition(last_week, "Applied", "To Apply", "2026-11-21")  # Saturday: last week, inside the last 7 days
    workflow.decide(fresh, "To Apply", "2026-11-23")
    workflow.transition(fresh, "Applied", "To Apply", "2026-11-23")
    workflow.transition(fresh, "Phone Screen", "Applied", "2026-11-24")
    workflow.decide(onward, "To Apply", "2026-11-09")
    workflow.transition(onward, "Applied", "To Apply", "2026-11-10")
    workflow.transition(onward, "Phone Screen", "Applied", "2026-11-17")
    workflow.transition(onward, "Technical", "Phone Screen", "2026-11-24")
    b = running.browser
    home = b.get("/?carril=decidir")[2]
    assert "<h1 class=voice><a href=/embudo>Vas bien. Esta semana mandaste 1 postulación y tuviste 2 llamadas.</a></h1>" in home
    by_role = _main(b.get("/historial")[2])
    assert ('<p class=eyebrow>Esta semana · desde el 23 nov</p><div class=sum-grid><div><b>1</b><span>postulación</span>'
            '</div><div><b>2</b><span>llamadas</span></div>') in by_role
    vistas.save("semana")
    by_week = _main(b.get("/historial")[2])
    assert "Últimos 7 días" not in by_week
    this = by_week.split("<h2>Esta semana</h2>")[1].split("<h2>")[0]
    assert "<p class=hint>1 postulación · 2 llamadas</p>" in this
    # the second interview of a role that called last week counts this week, as it does on the home
    assert "Te llamaron de SampleCorp" in this and "Pasaste a técnica con DemoOrg" in this
    assert this.count("Postulaste a") == 1 and "Postulaste a SampleCorp" in this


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
    assert running.browser.get("/en-curso")[1]["Location"] == "/?carril=curso"
    assert _db(running, "SELECT COUNT(*) FROM opportunities")[0][0] > 0
