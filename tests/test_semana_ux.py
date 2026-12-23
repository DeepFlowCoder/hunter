"""Intent (approved UX plan, «Semana e Historial» and the Decidir/Por enviar rows): Tu semana opens on the week with a
stepper, the figure that matters and eight columns by week; Sin descripción is a list of compact rows with one paste
sheet; Por enviar reads like Decidir's rows; the map names the best of «Ve por ella» and says which role to open.
Worked from the synthetic search of tests/test_app.py, whose today is Wednesday 25 Nov 2026."""
import html
import re
import urllib.parse

from tooling import outreach, workflow
from tests.test_app import _key, running  # noqa: F401 (fixture)
from tests.test_discover import TODAY, env  # noqa: F401 (fixture)

ROLES = ("Senior Program Manager, Operations", "Operations Manager", "Head of Operations")


def _main(page):
    return page.split("<main")[1].split("</main>")[0]


def _week(running):
    """Three applications in the week of 16 Nov, one of which reached a first call."""
    keys = [_key(running, t) for t in ROLES]
    for k in keys:
        workflow.decide(k, "To Apply", "2026-11-16")
        workflow.transition(k, "Applied", "To Apply", "2026-11-17")
    workflow.transition(keys[0], "Phone Screen", "Applied", "2026-11-20")
    return keys


def test_tu_semana_steps_between_weeks_and_never_forward_past_the_current_sunday(running):
    _week(running)
    b = running.browser
    page = _main(b.get("/embudo")[2])
    assert "<input" not in page.split("<details")[0] and "Domingo del resumen" not in page
    assert ('<nav class=stepper aria-label="Semana"><a href="/embudo?domingo=2026-11-15" aria-label="Semana 9–15 nov">‹ 9–15 nov</a>'
            '<b aria-current=page>16–22 nov</b><span class=off aria-disabled=true>›</span></nav>') in page
    before = _main(b.get("/embudo?domingo=2026-11-15")[2])
    assert '<a href="/embudo?domingo=2026-11-22" aria-label="Semana 16–22 nov">16–22 nov ›</a>' in before
    assert "No hay postulaciones con fecha" in before


def test_tu_semana_leads_with_one_figure_and_eight_weekly_columns(running):
    _week(running)
    page = _main(running.browser.get("/embudo")[2])
    assert '<p class="datum-num is-big">1 de 3</p>' in page and "Llegaron a primera llamada" in page
    columns = re.findall(r'<li class=wk><span class=wk-n>(\d+/\d+)</span>', page)
    assert len(columns) == 8 and columns[-1] == "1/3" and columns[:-1] == ["0/0"] * 7
    assert 'aria-label="Primeras llamadas por semana de postulación. semana del 28 sep: 0 de 0;' in page
    assert "semana del 16 nov: 1 de 3" in page and "<p class=legend>" in page
    axis = re.search(r"<div class=weeks-axis[^>]*>(.*?)</div>", page)[1]
    # the month is named where it changes
    assert re.findall(r"<span>([^<]+)</span>", axis) == ["28 sep", "5 oct", "12", "19", "26", "2 nov", "9", "16"]


def test_tu_semana_writes_the_letter_in_short_sentences_without_years_and_lanes_as_bars(running):
    _week(running)
    page = _main(running.browser.get("/embudo")[2])
    letter = page.split("<section class=\"box letter\">")[1].split("</section>")[0]
    assert "22 nov" in letter and "Del 16 nov al 22 nov: 3 postulaciones y 0 descartes con decisión registrada." in letter
    assert letter.count("<p>") == 3 and "2026" not in letter
    assert re.search(r'<div class=lane><b>[^<]+</b><span>1 de 3 \(33 %\) · muestra pequeña</span><div class=bar><i style="width:33%"></i></div></div>', page)


def test_tu_semana_leaves_out_the_referral_column_until_one_was_confirmed_and_folds_every_method_note(running):
    keys = _week(running)
    page = _main(running.browser.get("/embudo")[2])
    table = page.split("<table class=review-table>")[1].split("</table>")[0]
    assert "Con referencia" not in table and "<th>Llegaron a primera llamada</th>" in table
    assert 'data-label="Semana"' in table and 'data-label="Llegaron a primera llamada"' in table
    assert page.count("Ninguna postulación tuvo una referencia confirmada") == 1
    assert page.count("<details class=box><summary>Cómo se cuenta</summary>") == 1
    outside = page.split("<details class=box><summary>Cómo se cuenta</summary>")[0]
    assert "Comparación descriptiva" not in outside and "Semanas de lunes a domingo" not in outside
    inside = page.split("<details class=box><summary>Cómo se cuenta</summary>")[1].split("</details>")[0]
    assert "Comparación descriptiva" in inside and "sin fecha de postulación registrada" in inside
    # once a referral was confirmed by the day of applying, the comparison and its column come back
    outreach.confirm(keys[1], "referral", "", "", today="2026-11-15")
    outreach.confirm(keys[1], "referral", "", "", "confirmed", "2026-11-16")
    warm = _main(running.browser.get("/embudo")[2])
    assert "Con referencia confirmada" in warm and "<th>Con referencia</th>" in warm
    assert "Ninguna postulación tuvo una referencia confirmada" not in warm


SIN = "/decidir?vista=sin-descripcion"
LI = "https://www.linkedin.com/jobs/view/41000000{}/"


def test_sin_descripcion_is_a_list_of_compact_rows_with_the_instruction_once_and_one_paste_sheet(running):
    page = _main(running.browser.get(SIN)[2])
    rows = re.findall(r'<div class="pd-row[^"]*"><a class=pd-pick href="([^"]+)"[^>]*><b>([^<]+)</b>', page)
    assert len(rows) == 3
    assert page.count("ábrela en tu navegador, copia la descripción completa") == 1
    assert page.count("nunca abre LinkedIn") == 1  # the head says it; the list does not repeat it
    assert page.count("Pega la descripción del puesto…") == 1 and page.count("Descartar sin leer") == 1
    assert page.count("Abrir ↗") == 3 and page.count("Puntaje por reglas") == 3
    assert '<div class="pd-row on">' in page and page.index("<div class=paste>") > page.index('<div class="pd-row on">')
    # picking another row moves the sheet to it
    other = _main(running.browser.get(SIN + "&caso=" + urllib.parse.quote(LI.format("05"), safe=""))[2])
    assert other.count("<div class=paste>") == 1
    assert re.search(r'<div class="pd-row on"><a class=pd-pick href="[^"]*caso=[^"]*4100000005', other)
    assert f'name=k value="{LI.format("05")}"' in other


def test_sin_descripcion_rows_and_the_handover_keep_the_length_of_the_list(running):
    page = _main(running.browser.get(SIN + "&n=50")[2])
    picks = re.findall(r'class=pd-pick href="([^"]+)"', page)
    assert len(picks) == 3 and all("vista=sin-descripcion&amp;n=50&amp;caso=" in p for p in picks)
    nxt = html.unescape(re.search(r'name=siguiente value="([^"]+)"', page)[1])
    assert nxt.startswith("/decidir?vista=sin-descripcion&n=50&caso=")
    assert 'name=volver value="/decidir?vista=sin-descripcion&amp;n=50&amp;caso=' in page


def test_a_discarded_sin_descripcion_role_hands_over_to_the_next_row(running):
    b = running.browser
    first = re.search(r'name=k value="([^"]+)"', b.get(SIN)[2])[1]
    nxt = html.unescape(re.search(r'name=siguiente value="([^"]+)"', b.get(SIN)[2])[1])
    assert "caso=" in nxt and urllib.parse.quote(first, safe="") not in nxt
    status, headers, _ = b.post("/disposicion", {"csrf": b.csrf(), "k": first, "d": "descartar", "jd": "",
                                                 "volver": SIN, "siguiente": nxt})
    assert status == 303 and headers["Location"] == nxt
    assert first not in running.browser.get(SIN)[2]
    # a paste that cannot be scored stays on the same row
    again = re.search(r'name=k value="([^"]+)"', b.get(nxt)[2])[1]
    status, headers, _ = b.post("/pegar", {"csrf": b.csrf(), "k": again, "jd": "too short",
                                           "volver": SIN + "&caso=" + urllib.parse.quote(again, safe=""), "siguiente": SIN})
    assert status == 303 and headers["Location"].endswith(urllib.parse.quote(again, safe=""))
