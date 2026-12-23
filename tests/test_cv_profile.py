"""«Arma tu perfil»: the person asked for a CV-first start with the questions as fallback.

Intent: the Bienvenida can propose a profile from the person's current CV, read only on this Mac, by fixed
rules with no model, saving nothing until «Crear perfil» and never touching an existing data/cv/maestro.md.
All CVs here are synthetic.
"""
import json
import os
import re
import urllib.parse

import pytest
import yaml

from tests.test_app import running, _wizard_form  # noqa: F401
from tests.test_discover import env  # noqa: F401
from tooling import cv_profile, providers

CV = """Lucía Prueba
Bogotá, Colombia | lucia@example.com

Resumen
Gestiono programas de operaciones.

Experiencia
Gerente de Operaciones - Ejemplo S.A.
2020 - 2024
- Lideré un equipo de 12 personas.
Senior Program Manager | Muestra Corp
Analista de datos en Otra Empresa

Habilidades
SQL, Python, Excel
Gestión de proyectos; Tableau

Idiomas
Español, Inglés
"""


def _write(tmp_path, text=CV, name="cv.md"):
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    return str(f)


def test_draft_reads_titles_skills_and_place_from_the_cv_words(tmp_path):
    d = cv_profile.draft(_write(tmp_path))
    assert d["titles"].splitlines() == ["Gerente de Operaciones: 25", "Senior Program Manager: 25", "Analista de datos: 25"]
    assert d["skills"].splitlines() == ["SQL", "Python", "Excel", "Gestión de proyectos", "Tableau"]
    assert (d["pais"], d["ciudades"], d["name"]) == ("CO", "Bogotá", "gerente-de-operaciones")


@pytest.mark.parametrize("header, place", [
    ("Analista de Operaciones · Ciudad de México · ana@example.test · +52 55 0000 0000", ("MX", "Ciudad de México")),
    ("Monterrey, Nuevo León, México | ana@example.test", ("MX", "Monterrey")),
    ("Guadalajara, Jalisco, México | ana@example.test | +52 33 0000 0000", ("MX", "Guadalajara")),
    ("**Ubicación:** Bogotá, Colombia", ("CO", "Bogotá")),
    ("Remoto, Colombia", ("CO", "")),
    ("Lideré la apertura de oficinas en México, Colombia y Perú con equipos regionales.", ("", "")),
])
def test_step_2_gets_the_country_and_city_of_the_cv_header(tmp_path, header, place):
    """Intent (Bienvenida, step 2 proposes country and cities): the place comes from the CV's header, read between its
    «|», «·» and «•» however long the contact line; a prose sentence naming countries is not a place."""
    d = cv_profile.draft(_write(tmp_path, "Ana Prueba\n" + header + "\n" + JOBS))
    assert (d["pais"], d["ciudades"]) == place


def test_markdown_heading_marks_stay_out_of_the_titles(tmp_path):
    md = ("# Ana Prueba\n\n## Experiencia\n\n### Analista Senior de Operaciones\nEjemplo S.A. · 2021 - 2024\n\n"
          "### Analista de Datos ###\n\n#### Desarrollador C#\n\n## Habilidades\n- SQL, Python\n")
    d = cv_profile.draft(_write(tmp_path, md))
    assert d["titles"].splitlines() == ["Analista Senior de Operaciones: 25", "Analista de Datos: 25", "Desarrollador C#: 25"]
    assert d["name"] == "analista-senior-de-operaciones"


def test_grouped_example_gets_one_group_of_cv_skills(tmp_path):
    assert cv_profile.draft(_write(tmp_path), True)["skills"] == "Del CV: SQL, Python, Excel, Gestión de proyectos, Tableau"


def _skills_of(tmp_path, *lines):
    return cv_profile.draft(_write(tmp_path, "\n".join(("Gerente de Operaciones",) + lines) + "\n"))["skills"].splitlines()


@pytest.mark.parametrize("gap", ["", "\n"], ids=["tight", "blank-lines-around-groups"])
def test_a_markdown_skills_section_keeps_every_group_and_never_a_group_heading(tmp_path, gap):
    section = f"## Habilidades\n{gap}### Técnicas\n- SQL, Python\n\n### Blandas\n- liderazgo\n\n## Idiomas\n- Español"
    assert _skills_of(tmp_path, *section.splitlines()) == ["SQL", "Python", "liderazgo"]


def test_a_group_heading_with_its_skills_on_the_same_line_keeps_them(tmp_path):
    assert _skills_of(tmp_path, "## Habilidades", "### Técnicas: SQL, Python", "### Herramientas", "- Excel") == [
        "SQL", "Python", "Excel"]


def test_a_markdown_heading_at_the_skills_level_or_above_ends_the_section(tmp_path):
    assert _skills_of(tmp_path, "## Habilidades", "- SQL", "## Voluntariado", "- Cruz Roja") == ["SQL"]
    assert _skills_of(tmp_path, "## Habilidades", "- SQL", "# Otros intereses", "- ajedrez") == ["SQL"]


def test_one_blank_line_between_plain_groups_goes_on_and_two_in_a_row_end_the_section(tmp_path):
    assert _skills_of(tmp_path, "Habilidades", "", "SQL, Python", "", "Tableau", "", "", "Voluntariado") == [
        "SQL", "Python", "Tableau"]


# Bug: a group label written only in bold, such as «**Técnicas**», was offered as a skill pill, and «**Técnicas:** SQL»
# gave the pill «Técnicas:** SQL» instead of SQL.
@pytest.mark.parametrize("label", ["**Técnicas**", "**Técnicas:**", "**Técnicas**:", "__Técnicas__"])
def test_a_bold_group_label_is_never_a_skill_and_its_group_keeps_its_skills(tmp_path, label):
    assert _skills_of(tmp_path, "## Habilidades", label, "- SQL, Python", "**Blandas**", "- liderazgo") == [
        "SQL", "Python", "liderazgo"]


def test_a_bold_group_label_with_its_skills_on_the_same_line_keeps_only_the_skills(tmp_path):
    assert _skills_of(tmp_path, "## Habilidades", "**Técnicas:** SQL, Python", "**Blandas**: liderazgo",
                      "- __Herramientas:__ Excel") == ["SQL", "Python", "liderazgo", "Excel"]


# Bug: a label alone on its line with a colon, such as «Técnicas:», was offered as the skill pill «Técnicas:», in a
# Markdown CV and in the text of a plain-text or PDF one alike.
@pytest.mark.parametrize("lines", [
    ("## Habilidades", "Técnicas:", "- SQL, Python", "Blandas:", "- liderazgo"),
    ("Habilidades", "Técnicas:", "SQL, Python", "Blandas:", "liderazgo"),
    ("## Habilidades", "- Técnicas:", "  - SQL, Python", "- Blandas:", "  - liderazgo"),
], ids=["markdown", "plain-text", "bulleted-label"])
def test_a_label_alone_on_its_line_is_never_a_skill_and_its_group_keeps_its_skills(tmp_path, lines):
    assert _skills_of(tmp_path, *lines) == ["SQL", "Python", "liderazgo"]


# Bug: a skill written with its level, such as «- **SQL**: avanzado», lost the skill and offered the level as a pill:
# the «Grupo: a, b» rule read the skill as a group's name. Bug: a level in brackets or after a spaced dash, such as
# «- SQL (avanzado)» or «- Excel - intermedio», stayed inside the skill's pill.
@pytest.mark.parametrize("line, skill", [
    ("- **SQL**: avanzado", "SQL"), ("- SQL: avanzado", "SQL"), ("- **SQL:** Avanzado", "SQL"),
    ("- Python: nivel intermedio", "Python"), ("- Inglés: B2", "Inglés"), ("- Excel: 4/5", "Excel"),
    ("- Power BI: 3+ años", "Power BI"), ("- English: upper intermediate", "English"),
    ("- SQL (avanzado)", "SQL"), ("- **SQL** (Avanzado)", "SQL"), ("- Inglés (nivel C1)", "Inglés"),
    ("- Python (avanzado, 5 años)", "Python"), ("- Excel - intermedio", "Excel"), ("- Excel – Intermedio", "Excel"),
    ("- Inglés — B2", "Inglés"), ("- **SQL** - avanzado", "SQL"), ("- Excel - intermedio - 4/5", "Excel"),
])
def test_a_skill_with_its_level_keeps_the_skill_and_never_offers_the_level(tmp_path, line, skill):
    assert _skills_of(tmp_path, "## Habilidades", line) == [skill]


# A spaced dash also joins the parts of one skill's name and brackets hold its short name: only a level is cut.
@pytest.mark.parametrize("line, skill", [
    ("- Power BI - DAX", "Power BI - DAX"), ("- Google Cloud (GCP)", "Google Cloud (GCP)"),
    ("- Power BI - DAX - avanzado", "Power BI - DAX"), ("- Google Cloud (GCP) (intermedio)", "Google Cloud (GCP)"),
    ("- Front-end - avanzado", "Front-end"),
])
def test_a_dash_or_brackets_that_hold_no_level_stay_in_the_skill(tmp_path, line, skill):
    assert _skills_of(tmp_path, "## Habilidades", line) == [skill]


# Bug: a one-letter language gave no pill («- R», the C of «- C, C++», «- R (avanzado)») and «- .NET» gave «NET»: every
# skill shorter than two characters was dropped and every skill lost its leading dot.
@pytest.mark.parametrize("line, skills", [
    ("- R", ["R"]), ("- C, C++", ["C", "C++"]), ("- .NET", [".NET"]), ("- .NET Core", [".NET Core"]),
    ("- R (avanzado)", ["R"]), ("- R: avanzado", ["R"]), ("- **.NET** - intermedio", [".NET"]),
    ("Lenguajes: R, C, .NET", ["R", "C", ".NET"]),
])
def test_a_one_letter_language_and_a_name_starting_with_a_dot_keep_their_names(tmp_path, line, skills):
    assert _skills_of(tmp_path, "## Habilidades", line) == skills


# Bug: brackets that list several skills split at their commas: «- Python (Pandas, NumPy)» gave the pills «Python
# (Pandas» and «NumPy)». Each listed skill is a pill of its own, because a grouped profile keeps a group's skills split
# at their commas and a skill counts only where a posting names it, so one «Python (Pandas, NumPy)» pill cannot last.
@pytest.mark.parametrize("line, skills", [
    ("- Python (Pandas, NumPy)", ["Python", "Pandas", "NumPy"]),
    ("- Cloud (AWS; GCP / Azure)", ["Cloud", "AWS", "GCP", "Azure"]),
    ("- Python (Pandas, NumPy) - avanzado", ["Python", "Pandas", "NumPy"]),
    ("- **Python** (Pandas, NumPy): avanzado", ["Python", "Pandas", "NumPy"]),
    ("- Python (Pandas, NumPy) (avanzado)", ["Python", "Pandas", "NumPy"]),
    ("- Python (Pandas, NumPy, avanzado)", ["Python", "Pandas", "NumPy"]),
    ("- Python (Pandas - avanzado, NumPy)", ["Python", "Pandas", "NumPy"]),
    ("- Python (Pandas, NumPy), SQL, Pandas", ["Python", "Pandas", "NumPy", "SQL"]),
    ("Técnicas: Python (Pandas, NumPy), SQL", ["Python", "Pandas", "NumPy", "SQL"]),
    ("- Ofimática (Word, Excel, PowerPoint, Outlook, Access)", ["Ofimática", "Word", "Excel", "PowerPoint", "Outlook",
                                                              "Access"]),
])
def test_brackets_that_list_skills_give_each_listed_skill_whole(tmp_path, line, skills):
    assert _skills_of(tmp_path, "## Habilidades", line) == skills


@pytest.mark.parametrize("lines, skills", [
    (["- Python (Pandas (avanzado), NumPy)"], ["Python", "Pandas", "NumPy"]),
    (["- Cloud (Google Cloud (GCP), AWS)"], ["Cloud", "Google Cloud (GCP)", "AWS"]),
    # A PDF's text wraps a long line inside its bracket.
    (["Python (Pandas, NumPy,", "Matplotlib), SQL"], ["Python", "Pandas", "NumPy", "Matplotlib", "SQL"]),
    (["- Google Cloud (GCP", "  BigQuery), SQL"], ["Google Cloud (GCP)", "BigQuery", "SQL"]),
], ids=["level-inside-a-list", "name-inside-a-list", "list-wrapped", "name-wrapped"])
def test_brackets_inside_brackets_or_wrapped_over_two_lines_never_give_half_a_bracket(tmp_path, lines, skills):
    assert _skills_of(tmp_path, "## Habilidades", *lines) == skills


# Brackets that name one thing stay in the skill, also when a level beside it goes.
@pytest.mark.parametrize("line, skill", [
    ("- Google Cloud (GCP, avanzado)", "Google Cloud (GCP)"), ("- Cloud (AWS/GCP)", "Cloud (AWS/GCP)"),
    ("- Python (Pandas y NumPy)", "Python (Pandas y NumPy)"),
])
def test_brackets_that_name_one_thing_stay_in_the_skill(tmp_path, line, skill):
    assert _skills_of(tmp_path, "## Habilidades", line) == [skill]


@pytest.mark.parametrize("line", ["SQL: avanzado, Python: intermedio", "Técnicas: SQL: avanzado, Python: intermedio",
                                  "SQL (avanzado), Python - intermedio",
                                  "Técnicas: SQL (avanzado, 5 años); Python - intermedio"],
                         ids=["pairs", "pairs-after-a-group-label", "brackets-and-dash",
                              "brackets-and-dash-after-a-group-label"])
def test_several_skills_with_their_levels_on_one_line_keep_every_skill(tmp_path, line):
    assert _skills_of(tmp_path, "Habilidades", line) == ["SQL", "Python"]


def test_a_skill_written_in_bold_stays_a_skill(tmp_path):
    assert _skills_of(tmp_path, "## Habilidades", "- **Python**", "- **SQL**", "**Tableau, Excel**") == [
        "Python", "SQL", "Tableau", "Excel"]


JOBS = """
Experiencia
Gerente de Operaciones - Ejemplo S.A.
Consultora en Muestra Inc. (2018 - 2020)

Habilidades
SQL, Python
"""


def test_a_summary_sentence_starting_with_a_role_word_is_never_a_title_or_the_name(tmp_path):
    # No heading above them: each line ends a sentence, one with its period after a year.
    cv = "Lucía Prueba\nAnalista con experiencia en operaciones y datos.\nAnalista de datos desde 2015.\n" + JOBS
    d = cv_profile.draft(_write(tmp_path, cv))
    assert d["titles"].splitlines() == ["Gerente de Operaciones: 25", "Consultora: 25"]
    assert d["name"] == "gerente-de-operaciones"


def test_a_summary_paragraph_wrapped_without_periods_proposes_no_title(tmp_path):
    # pdftotext wraps a paragraph over lines that each lack a period; «Resumen: …» keeps it on the heading's line.
    for summary in ("Perfil profesional\n\nAnalista con experiencia en operaciones y\nlogística, con foco en tableros\n",
                    "## Resumen\nGerente con experiencia en equipos de\nventas y servicio\n",
                    "Resumen: Analista con experiencia en datos\n"):
        d = cv_profile.draft(_write(tmp_path, "Lucía Prueba\n" + summary + JOBS))
        assert d["titles"].splitlines() == ["Gerente de Operaciones: 25", "Consultora: 25"], summary


def test_a_cv_with_no_titles_or_skills_is_refused_with_the_fallback(tmp_path):
    with pytest.raises(ValueError, match="llena las preguntas"):
        cv_profile.draft(_write(tmp_path, "Solo un párrafo sin nada reconocible\n"))


def test_missing_and_unsupported_files_are_refused(tmp_path):
    with pytest.raises(ValueError, match="no encontré"):
        cv_profile.draft(str(tmp_path / "no-existe.pdf"))
    with pytest.raises(ValueError, match="Usa HTML"):
        cv_profile.draft(_write(tmp_path, "x", "cv.exe"))


def test_pdf_goes_through_pdftotext_runner(tmp_path):
    f = tmp_path / "cv.pdf"
    f.write_bytes(b"%PDF-synthetic")

    class Done:
        returncode, stdout = 0, CV.encode()
    d = cv_profile.draft(str(f), runner=lambda *a, **k: Done)
    assert "Gerente de Operaciones: 25" in d["titles"]


def _upload(b, name, data, base="ai-fde"):
    from tests.test_recordings import raw_upload
    return raw_upload(b, "/bienvenida/cv/subir?" + urllib.parse.urlencode({"nombre": name, "base": base}), data, b.csrf("/bienvenida"))


def test_bienvenida_with_cv_fills_the_form_and_saves_nothing_until_crear_perfil(running, tmp_path, monkeypatch):
    b = running.browser
    maestro = tmp_path / "cv" / "maestro.md"
    maestro.parent.mkdir()
    maestro.write_text("MAESTRO SINTETICO", encoding="utf-8")
    monkeypatch.setattr(providers, "call", lambda *a, **k: pytest.fail("the CV must not call a model"))
    before = sorted(os.listdir(running.profiles)), open(running.targets, "rb").read()
    status, answer = _upload(b, "cv.md", CV.encode())
    assert status == 200 and json.loads(answer)["url"] == "/bienvenida?paso=2&base=ai-fde"
    place = b.get("/bienvenida?paso=2&base=ai-fde")[2]
    assert 'value="CO" selected' in place and "Bogotá" in place
    page = b.get("/bienvenida?paso=3&base=ai-fde&pais=CO&ciudades=Bogot%C3%A1")[2]
    assert "Armé un borrador" in page and "Gerente de Operaciones: 25" in page and "Tableau" in page
    assert (sorted(os.listdir(running.profiles)), open(running.targets, "rb").read()) == before
    assert maestro.read_text(encoding="utf-8") == "MAESTRO SINTETICO"
    # The person corrects the draft and creates the profile from the same fields.
    form = _wizard_form(b, name="operaciones", titles="gerente de operaciones: 25", pais="CO", ciudades="Bogotá")
    assert b.post("/bienvenida", form)[0] == 303
    saved = yaml.safe_load(open(os.path.join(running.profiles, "operaciones.yaml"), encoding="utf-8"))
    assert saved["aim"]["title_points"] == {"gerente de operaciones": 25}


def test_step_3_names_the_cv_skill_group_del_cv_with_its_capitals(running):
    """Intent: step 3 of a grouped example shows the CV's skills under «Del CV», not «Del cv»."""
    b = running.browser
    assert _upload(b, "cv.md", CV.encode())[0] == 200
    page = b.get("/bienvenida?paso=3&base=ai-fde&pais=CO&ciudades=Bogot%C3%A1")[2]
    assert re.findall(r"<fieldset><legend>([^<]*)</legend>", page) == ["Del CV"]


def test_a_grouped_markdown_cv_offers_each_group_skill_as_a_pill_and_no_group_heading(running):
    b = running.browser
    cv = "## Experiencia\nGerente de Operaciones\n\n## Habilidades\n\n### Técnicas\n- SQL, Python\n\n### Blandas\n- liderazgo\n"
    assert _upload(b, "cv.md", cv.encode())[0] == 200
    page = b.get("/bienvenida?paso=3&base=ai-fde&pais=CO&ciudades=Bogot%C3%A1")[2]
    pills = re.findall(r'name=hab_\d+_\d+ value="([^"]*)"', page)
    assert pills == ["SQL", "Python", "liderazgo"]


def test_step_3_offers_each_skill_a_bracket_lists_as_its_own_pill(running):
    # The example is grouped: the draft reaches step 3 as «Del CV: a, b», split again at its commas.
    b = running.browser
    cv = "## Experiencia\nGerente de Operaciones\n\n## Habilidades\n- Python (Pandas, NumPy)\n- Google Cloud (GCP)\n"
    assert _upload(b, "cv.md", cv.encode())[0] == 200
    page = b.get("/bienvenida?paso=3&base=ai-fde&pais=CO&ciudades=Bogot%C3%A1")[2]
    pills = re.findall(r'name=hab_\d+_\d+ value="([^"]*)"', page)
    assert pills == ["Python", "Pandas", "NumPy", "Google Cloud (GCP)"]


def test_a_cv_that_cannot_be_read_says_why_and_keeps_the_other_ways_in(running):
    b = running.browser
    status, answer = _upload(b, "cv.exe", b"MZ")
    assert status == 400 and "no sirve aquí" in json.loads(answer)["error"]
    status, answer = _upload(b, "cv.md", b"Solo un parrafo sin nada reconocible\n")
    assert status == 400 and "llena las preguntas a mano" in json.loads(answer)["error"]
    page = b.get("/bienvenida")[2]
    assert "Elegir mi CV…" in page and "O empieza de un ejemplo" in page


def test_bienvenida_step_3_proposes_the_cv_jobs_and_not_its_summary_sentence(running):
    b = running.browser
    cv = "# Lucía Prueba\n\n## Resumen\n\nAnalista con experiencia en operaciones y datos.\n" + JOBS
    assert _upload(b, "cv.md", cv.encode())[0] == 200
    page = b.get("/bienvenida?paso=3&base=ai-fde&pais=CO&ciudades=Bogot%C3%A1")[2]
    assert '<input name=name required value="gerente-de-operaciones">' in page
    assert re.findall(r'name=puesto_\d+ value="([^"]*)"', page) == ["Gerente de Operaciones", "Consultora"]
